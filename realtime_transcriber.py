"""
Real-time audio transcription engine.

Capture (audio_sources) -> pause-based chunking (chunker) -> Whisper. Each
stretch of audio is transcribed exactly once, straight from memory; the old
temp-WAV round trip per chunk was unnecessary because faster-whisper accepts
numpy arrays.

The CLI here, transcribe_system.py, windows_transcriber.py and app_live.py
are all thin front ends over RealtimeTranscriber.
"""

import queue
import threading
import time
import traceback
from dataclasses import dataclass
from typing import Callable, Optional

from audio_sources import (
    PAREC_AVAILABLE,
    SOUNDDEVICE_AVAILABLE,
    ParecSource,
    SoundDeviceSource,
    list_input_devices,
    list_pulseaudio_sources,
)
from chunker import Chunk, SpeechChunker
from transcriber import load_model

# Enough previous text to carry names and topic across chunk boundaries,
# short enough not to crowd Whisper's 224-token prompt window.
PROMPT_CHARS = 200

# Whisper's own test for a runaway repetition. faster-whisper retries a window
# at higher temperatures when it fails, but accepts the last attempt whatever
# it looks like, so on bled or noisy audio a loop ("nd we were nd we were ...",
# one segment of hundreds of words) gets through. Dropping it loses that
# chunk's speech but keeps the loop out of the transcript and out of the next
# chunk's prompt, which is how it would otherwise feed itself.
MAX_COMPRESSION_RATIO = 2.4


@dataclass
class TranscriptionSegment:
    """A single transcription segment."""
    text: str
    start_time: float
    end_time: float
    is_partial: bool = False


class RealtimeTranscriber:
    """Real-time transcription using Whisper, fed by any audio source."""

    def __init__(
        self,
        model_size: str = "tiny",
        device: str = "auto",
        compute_type: Optional[str] = None,
        max_chunk_duration: float = 6.0,
        language: Optional[str] = None,
        on_transcription: Optional[Callable[[TranscriptionSegment], None]] = None,
    ):
        """
        Args:
            model_size: Whisper model size (tiny/base recommended for real-time)
            device: auto, cuda or cpu
            compute_type: None picks one to suit the device
            max_chunk_duration: Longest stretch of continuous speech held
                before transcribing; this bounds latency when nobody pauses.
            language: ISO code such as "en". Worth setting, because language
                detection on a few seconds of audio is unreliable.
            on_transcription: Called from the worker thread with each segment.
        """
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.max_chunk_duration = max_chunk_duration
        self.language = language
        self.on_transcription = on_transcription

        self.is_running = False
        self.error: Optional[str] = None
        self.dropped_segments = 0
        self.source_description = ""
        self.transcript_history = []

        self._chunks: "queue.Queue[Optional[Chunk]]" = queue.Queue()
        self._chunker = None
        self._source = None
        self._worker = None
        self._model = None

    def _load_model(self):
        if self._model is None:
            print(f"Loading {self.model_size} model for real-time transcription...")
            self._model = load_model(self.model_size, self.device, self.compute_type)
        return self._model

    # Capture side: runs on the source's thread, so keep it cheap. VAD on a
    # few seconds of audio takes milliseconds; transcription happens elsewhere.
    def _on_audio(self, block):
        for chunk in self._chunker.feed(block):
            self._chunks.put(chunk)

    def _on_source_error(self, message: str):
        self.error = message
        print(message)
        # The owner notices is_running go false and calls stop(), which
        # still transcribes whatever was buffered before the failure.
        self.is_running = False

    def _transcribe_chunk(self, model, chunk: Chunk):
        prompt = self.get_full_transcript()[-PROMPT_CHARS:] or None
        segments, _ = model.transcribe(
            chunk.audio,
            beam_size=1,  # Greedy for speed
            language=self.language,
            initial_prompt=prompt,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=300),
        )
        for seg in segments:
            text = seg.text.strip()
            if not text:
                continue
            if getattr(seg, "compression_ratio", 0) > MAX_COMPRESSION_RATIO:
                self.dropped_segments += 1
                print(f"Dropped a repeating segment at {chunk.start:.1f}s "
                      f"({len(text.split())} words)")
                continue
            segment = TranscriptionSegment(
                text=text,
                # Whisper's segment ends can overrun the audio it was given;
                # clamp so consecutive chunks never appear to overlap.
                start_time=min(chunk.start + seg.start, chunk.end),
                end_time=min(chunk.start + seg.end, chunk.end),
            )
            self.transcript_history.append(segment)
            if self.on_transcription:
                try:
                    self.on_transcription(segment)
                except Exception:
                    # A broken callback must not take the transcriber down
                    # with it, but it must not be silent either: a swallowed
                    # callback error is how the live UI showed nothing.
                    traceback.print_exc()

    def _worker_loop(self):
        try:
            model = self._load_model()
        except Exception as e:
            self._on_source_error(f"Model load failed: {e}")
            if self._source is not None:
                self._source.stop()
            return
        while True:
            chunk = self._chunks.get()
            if chunk is None:
                break
            try:
                self._transcribe_chunk(model, chunk)
            except Exception:
                traceback.print_exc()

    def start(self, device_index: Optional[int] = None, use_parec: bool = False,
              parec_source: str = "VirtualSink.monitor"):
        """
        Start real-time transcription.

        Args:
            device_index: sounddevice input index (None for default)
            use_parec: If True, capture via PulseAudio parec (system audio)
            parec_source: PulseAudio source for parec
        """
        if self.is_running:
            print("Already running")
            return

        self._source = ParecSource(parec_source) if use_parec else SoundDeviceSource(device_index)
        self._chunker = SpeechChunker(max_chunk=self.max_chunk_duration)
        self._chunks = queue.Queue()
        self.transcript_history = []
        self.error = None
        self.dropped_segments = 0
        self.is_running = True

        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()
        self._source.start(self._on_audio, self._on_source_error)
        self.source_description = getattr(self._source, "description", "")
        print(f"Real-time transcription started ({self.source_description})")

    def stop(self, timeout: float = 30):
        """Stop capture, transcribe what is still buffered, and return the history."""
        self.is_running = False
        if self._source is not None:
            self._source.stop()
            self._source = None
        if self._chunker is not None:
            tail = self._chunker.flush()
            if tail is not None:
                self._chunks.put(tail)
        self._chunks.put(None)
        if self._worker is not None:
            self._worker.join(timeout=timeout)
        print("Real-time transcription stopped")
        return self.transcript_history

    def get_full_transcript(self) -> str:
        """Get the full transcript as a single string."""
        return " ".join(seg.text for seg in self.transcript_history)


def print_transcription(segment: TranscriptionSegment):
    """Simple callback to print transcriptions."""
    print(f"[{segment.start_time:.1f}s] {segment.text}")


def run_cli(transcriber: RealtimeTranscriber, save_to=None, **start_kwargs):
    """Run until Ctrl+C or a capture error, then print and optionally save."""
    try:
        transcriber.start(**start_kwargs)
        while transcriber.is_running:
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    print("\n" + "-" * 50)
    transcriber.stop()

    if transcriber.transcript_history and save_to is not None:
        save_to.parent.mkdir(parents=True, exist_ok=True)
        save_to.write_text("\n".join(
            f"[{s.start_time:.1f}s - {s.end_time:.1f}s] {s.text}"
            for s in transcriber.transcript_history
        ) + "\n")
        print(f"Transcript saved to: {save_to}")
    return transcriber.transcript_history


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Real-time audio transcription")
    parser.add_argument("-m", "--model", default="tiny", help="Model size")
    parser.add_argument("-d", "--device", type=int, default=None, help="Audio device index (for sounddevice)")
    parser.add_argument("-l", "--language", default=None, help="Language code, e.g. en (default: detect)")
    parser.add_argument("--max-chunk", type=float, default=6.0,
                        help="Longest continuous speech to buffer before transcribing, seconds")
    parser.add_argument("--list-devices", action="store_true", help="List audio devices")
    parser.add_argument("--cpu", action="store_true", help="Use CPU")
    parser.add_argument("--parec", action="store_true", help="Use PulseAudio parec for system audio capture")
    parser.add_argument("--source", default="VirtualSink.monitor", help="PulseAudio source (default: VirtualSink.monitor)")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Save the transcript here on exit")
    args = parser.parse_args()

    if args.list_devices:
        print("\n=== sounddevice input devices ===\n")
        if SOUNDDEVICE_AVAILABLE:
            for dev in list_input_devices():
                print(f"  [{dev['index']}] {dev['name']}")
        else:
            print("  sounddevice not available")

        print("\n=== PulseAudio sources (for --parec) ===\n")
        if PAREC_AVAILABLE:
            for src in list_pulseaudio_sources():
                print(f"  {src}")
            print("\n  Tip: Use VirtualSink.monitor for system audio")
        else:
            print("  parec not available")
        raise SystemExit(0)

    transcriber = RealtimeTranscriber(
        model_size=args.model,
        device="cpu" if args.cpu else "auto",
        max_chunk_duration=args.max_chunk,
        language=args.language,
        on_transcription=print_transcription,
    )

    print("\n" + "=" * 50)
    print("  REAL-TIME TRANSCRIPTION")
    print("=" * 50)
    print(f"\nModel: {args.model}")
    print(f"Capture: {'PulseAudio (parec) ' + args.source if args.parec else 'sounddevice'}")
    print("\nPress Ctrl+C to stop\n")
    print("-" * 50)

    try:
        run_cli(transcriber, save_to=args.output, device_index=args.device,
                use_parec=args.parec, parec_source=args.source)
    except RuntimeError as e:
        raise SystemExit(f"Error: {e}")

    print("\nFull transcript:")
    print("-" * 50)
    print(transcriber.get_full_transcript())
    if transcriber.error:
        raise SystemExit(1)
