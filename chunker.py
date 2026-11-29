"""
Split a live audio stream into utterances at pauses.

The earlier design cut a fixed 3 s window and kept half of it for the next
one. Nothing removed the words the two windows shared, so every phrase was
transcribed twice, and fixed cuts also split words in half. Cutting where the
speaker pauses avoids both: each stretch of audio is transcribed exactly once
and boundaries fall between words.
"""

from dataclasses import dataclass
from typing import Callable, List, Optional

import numpy as np

SAMPLE_RATE = 16000


def silero_speech(audio: np.ndarray) -> List[dict]:
    """Speech spans (sample offsets) from faster-whisper's bundled Silero VAD.

    A short min_silence keeps the spans fine-grained; deciding what counts as
    the end of an utterance is SpeechChunker's job, not the VAD's.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    return get_speech_timestamps(
        audio,
        VadOptions(min_silence_duration_ms=100, speech_pad_ms=100),
        sampling_rate=SAMPLE_RATE,
    )


@dataclass
class Chunk:
    audio: np.ndarray
    start: float  # seconds since the stream started

    @property
    def end(self) -> float:
        return self.start + len(self.audio) / SAMPLE_RATE


class SpeechChunker:
    """
    Buffer audio and emit a chunk once the speaker pauses, or once the buffer
    reaches max_chunk seconds without a long enough pause.

    Args:
        max_chunk: Hard cap on chunk length, which bounds latency during
                   continuous speech. On hitting it the chunk is cut at the
                   latest short gap between speech spans, so words are still
                   not split unless there is no gap at all.
        min_silence: Trailing silence that ends an utterance.
        check_every: How much new audio to collect before re-running VAD.
        speech_fn: VAD function; injectable so tests can run without a model.
    """

    def __init__(
        self,
        max_chunk: float = 6.0,
        min_silence: float = 0.4,
        check_every: float = 0.3,
        pad: float = 0.1,
        speech_fn: Optional[Callable[[np.ndarray], List[dict]]] = None,
    ):
        self.max_samples = int(max_chunk * SAMPLE_RATE)
        self.min_silence = int(min_silence * SAMPLE_RATE)
        self.check_every = int(check_every * SAMPLE_RATE)
        self.pad = int(pad * SAMPLE_RATE)
        self.speech_fn = speech_fn or silero_speech

        self._buf = np.zeros(0, dtype=np.float32)
        self._buf_start = 0  # absolute sample index of _buf[0]
        self._unchecked = 0

    def feed(self, audio: np.ndarray) -> List[Chunk]:
        """Add audio (16 kHz mono float32) and return any finished chunks."""
        self._buf = np.concatenate([self._buf, np.asarray(audio, np.float32).ravel()])
        self._unchecked += len(audio)
        out = []
        while self._unchecked >= self.check_every or len(self._buf) >= self.max_samples:
            self._unchecked = 0
            chunk = self._next_chunk()
            if chunk is None:
                break
            out.append(chunk)
        return out

    def flush(self) -> Optional[Chunk]:
        """Emit whatever speech is left, for use when the stream stops."""
        if len(self._buf) and self.speech_fn(self._buf):
            return self._cut(len(self._buf))
        self._buf = self._buf[:0]
        return None

    def _next_chunk(self) -> Optional[Chunk]:
        spans = self.speech_fn(self._buf)

        if not spans:
            # Pure silence: drop it, keeping a little so a word starting
            # right at the boundary is not clipped.
            self._drop(max(0, len(self._buf) - self.pad))
            return None

        # Trim leading silence so chunk start times stay accurate.
        lead = spans[0]["start"] - self.pad
        if lead > 0:
            self._drop(lead)
            spans = [{"start": s["start"] - lead, "end": s["end"] - lead} for s in spans]

        last_end = spans[-1]["end"]
        if len(self._buf) - last_end >= self.min_silence:
            return self._cut(min(len(self._buf), last_end + self.pad))

        if len(self._buf) >= self.max_samples:
            # Cut in the middle of the latest gap that fits under the cap.
            gaps = [
                (a["end"] + b["start"]) // 2
                for a, b in zip(spans, spans[1:])
                if (a["end"] + b["start"]) // 2 <= self.max_samples
            ]
            return self._cut(gaps[-1] if gaps else self.max_samples)

        return None

    def _drop(self, n: int):
        self._buf = self._buf[n:]
        self._buf_start += n

    def _cut(self, n: int) -> Chunk:
        chunk = Chunk(self._buf[:n].copy(), self._buf_start / SAMPLE_RATE)
        self._drop(n)
        return chunk
