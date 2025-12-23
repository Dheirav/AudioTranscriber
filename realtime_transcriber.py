"""
Real-time audio transcription module.

Captures system audio (or microphone) and transcribes in near real-time
using Whisper with a sliding window approach.

Supports two capture methods:
1. PulseAudio (parec) - for capturing system audio via virtual sinks
2. sounddevice - for microphone input
"""

import numpy as np
import threading
import queue
import time
import subprocess
import shutil
from pathlib import Path
from dataclasses import dataclass
from typing import Callable, Optional
import wave
import tempfile

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    SOUNDDEVICE_AVAILABLE = False

# Check if parec (PulseAudio) is available
PAREC_AVAILABLE = shutil.which('parec') is not None

from transcriber import load_model


@dataclass
class TranscriptionSegment:
    """A single transcription segment."""
    text: str
    start_time: float
    end_time: float
    is_partial: bool = False


class RealtimeTranscriber:
    """
    Real-time audio transcription using Whisper.
    
    Captures audio in chunks and transcribes with minimal delay.
    """
    
    def __init__(
        self,
        model_size: str = "tiny",
        device: str = "cuda",
        compute_type: str = "float16",
        chunk_duration: float = 3.0,
        sample_rate: int = 16000,
        on_transcription: Optional[Callable[[TranscriptionSegment], None]] = None,
    ):
        """
        Initialize the real-time transcriber.
        
        Args:
            model_size: Whisper model size (tiny recommended for real-time)
            device: cuda or cpu
            compute_type: float16 or int8
            chunk_duration: Duration of each audio chunk in seconds (3-5 recommended)
            sample_rate: Audio sample rate (16000 for Whisper)
            on_transcription: Callback function called with each transcription
        """
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.chunk_duration = chunk_duration
        self.sample_rate = sample_rate
        self.on_transcription = on_transcription
        
        # Audio buffer
        self.audio_queue = queue.Queue()
        self.is_running = False
        self.start_time = 0
        
        # Threads
        self._capture_thread = None
        self._transcribe_thread = None
        
        # Model (lazy loaded)
        self._model = None
        
        # Transcript history
        self.transcript_history = []
    
    def _load_model(self):
        """Load Whisper model if not already loaded."""
        if self._model is None:
            print(f"Loading {self.model_size} model for real-time transcription...")
            self._model = load_model(self.model_size, self.device, self.compute_type)
        return self._model
    
    def list_audio_devices(self):
        """List available audio input devices."""
        if not SOUNDDEVICE_AVAILABLE:
            return []
        
        devices = []
        for i, dev in enumerate(sd.query_devices()):
            if dev['max_input_channels'] > 0:
                devices.append({
                    'index': i,
                    'name': dev['name'],
                    'channels': dev['max_input_channels'],
                    'sample_rate': dev['default_samplerate']
                })
        return devices
    
    def _audio_callback(self, indata, frames, time_info, status):
        """Callback for audio capture."""
        if status:
            print(f"Audio status: {status}")
        # Add audio data to queue
        self.audio_queue.put(indata.copy())
    
    def _capture_loop(self, device_index: Optional[int] = None):
        """Main audio capture loop."""
        chunk_samples = int(self.chunk_duration * self.sample_rate)
        
        try:
            with sd.InputStream(
                device=device_index,
                channels=1,
                samplerate=self.sample_rate,
                blocksize=chunk_samples,
                dtype=np.float32,
                callback=self._audio_callback
            ):
                while self.is_running:
                    time.sleep(0.1)
        except Exception as e:
            print(f"Audio capture error: {e}")
            self.is_running = False
    
    def _capture_loop_parec(self, source: str = "VirtualSink.monitor"):
        """
        Audio capture loop using PulseAudio's parec.
        This is more reliable for capturing system audio.
        """
        chunk_samples = int(self.chunk_duration * self.sample_rate)
        bytes_per_chunk = chunk_samples * 2  # 16-bit = 2 bytes per sample
        
        try:
            # Start parec process
            cmd = [
                'parec',
                '--device=' + source,
                '--rate=' + str(self.sample_rate),
                '--channels=1',
                '--format=s16le',
                '--raw'
            ]
            
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            
            print(f"Capturing from: {source}")
            
            while self.is_running:
                # Read a chunk of audio data
                data = process.stdout.read(bytes_per_chunk)
                if not data:
                    break
                
                # Convert to float32 array
                audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                self.audio_queue.put(audio)
            
            process.terminate()
            process.wait()
            
        except Exception as e:
            print(f"PulseAudio capture error: {e}")
            self.is_running = False
    
    def _transcribe_loop(self):
        """Main transcription loop - processes audio chunks."""
        model = self._load_model()
        audio_buffer = np.array([], dtype=np.float32)
        chunk_samples = int(self.chunk_duration * self.sample_rate)
        chunk_count = 0
        
        while self.is_running or not self.audio_queue.empty():
            try:
                # Get audio data from queue (with timeout)
                audio_data = self.audio_queue.get(timeout=0.5)
                audio_buffer = np.concatenate([audio_buffer, audio_data.flatten()])
                
                # Process when we have enough audio
                if len(audio_buffer) >= chunk_samples:
                    # Extract chunk
                    chunk = audio_buffer[:chunk_samples]
                    audio_buffer = audio_buffer[chunk_samples // 2:]  # Overlap for continuity
                    
                    # Save to temp file (faster-whisper needs file path)
                    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                        temp_path = f.name
                        self._save_wav(temp_path, chunk)
                    
                    try:
                        # Transcribe
                        segments, info = model.transcribe(
                            temp_path,
                            beam_size=1,  # Greedy for speed
                            vad_filter=True,
                            vad_parameters=dict(min_silence_duration_ms=300),
                        )
                        
                        # Process segments
                        for seg in segments:
                            # Calculate absolute time
                            abs_start = chunk_count * (self.chunk_duration / 2) + seg.start
                            abs_end = chunk_count * (self.chunk_duration / 2) + seg.end
                            
                            segment = TranscriptionSegment(
                                text=seg.text.strip(),
                                start_time=abs_start,
                                end_time=abs_end,
                                is_partial=False
                            )
                            
                            if segment.text:
                                self.transcript_history.append(segment)
                                if self.on_transcription:
                                    self.on_transcription(segment)
                        
                        chunk_count += 1
                        
                    finally:
                        # Cleanup temp file
                        Path(temp_path).unlink(missing_ok=True)
                        
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Transcription error: {e}")
    
    def _save_wav(self, path: str, audio: np.ndarray):
        """Save audio array to WAV file."""
        audio_int16 = (audio * 32767).astype(np.int16)
        with wave.open(path, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio_int16.tobytes())
    
    def start(self, device_index: Optional[int] = None, use_parec: bool = False, 
              parec_source: str = "VirtualSink.monitor"):
        """
        Start real-time transcription.
        
        Args:
            device_index: Audio device index for sounddevice (None for default)
            use_parec: If True, use PulseAudio parec for system audio capture
            parec_source: PulseAudio source to capture from (default: VirtualSink.monitor)
        """
        if use_parec:
            if not PAREC_AVAILABLE:
                raise RuntimeError("parec not found. Install PulseAudio: apt install pulseaudio-utils")
        else:
            if not SOUNDDEVICE_AVAILABLE:
                raise RuntimeError("sounddevice not installed. Run: pip install sounddevice")
        
        if self.is_running:
            print("Already running")
            return
        
        self.is_running = True
        self.start_time = time.time()
        self.transcript_history = []
        
        # Clear queue
        while not self.audio_queue.empty():
            self.audio_queue.get()
        
        # Start capture thread (parec or sounddevice)
        if use_parec:
            self._capture_thread = threading.Thread(
                target=self._capture_loop_parec,
                args=(parec_source,),
                daemon=True
            )
        else:
            self._capture_thread = threading.Thread(
                target=self._capture_loop,
                args=(device_index,),
                daemon=True
            )
        
        self._transcribe_thread = threading.Thread(
            target=self._transcribe_loop,
            daemon=True
        )
        
        self._capture_thread.start()
        self._transcribe_thread.start()
        
        print("Real-time transcription started")
    
    def stop(self):
        """Stop real-time transcription."""
        self.is_running = False
        
        if self._capture_thread:
            self._capture_thread.join(timeout=2)
        if self._transcribe_thread:
            self._transcribe_thread.join(timeout=5)
        
        print("Real-time transcription stopped")
        return self.transcript_history
    
    def get_full_transcript(self) -> str:
        """Get the full transcript as a single string."""
        return " ".join(seg.text for seg in self.transcript_history)


def print_transcription(segment: TranscriptionSegment):
    """Simple callback to print transcriptions."""
    print(f"[{segment.start_time:.1f}s] {segment.text}")


def list_pulseaudio_sources():
    """List available PulseAudio sources."""
    try:
        result = subprocess.run(
            ['pactl', 'list', 'short', 'sources'],
            capture_output=True, text=True
        )
        sources = []
        for line in result.stdout.strip().split('\n'):
            if line:
                parts = line.split('\t')
                if len(parts) >= 2:
                    sources.append(parts[1])
        return sources
    except Exception:
        return []


# CLI for testing
if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Real-time audio transcription")
    parser.add_argument("-m", "--model", default="tiny", help="Model size")
    parser.add_argument("-d", "--device", type=int, default=None, help="Audio device index (for sounddevice)")
    parser.add_argument("--list-devices", action="store_true", help="List audio devices")
    parser.add_argument("--cpu", action="store_true", help="Use CPU")
    parser.add_argument("--parec", action="store_true", help="Use PulseAudio parec for system audio capture")
    parser.add_argument("--source", default="VirtualSink.monitor", help="PulseAudio source (default: VirtualSink.monitor)")
    args = parser.parse_args()
    
    if args.list_devices:
        print("\n=== sounddevice input devices ===\n")
        if SOUNDDEVICE_AVAILABLE:
            for dev in sd.query_devices():
                if dev['max_input_channels'] > 0:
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
        exit(0)
    
    # Validate requirements
    if args.parec:
        if not PAREC_AVAILABLE:
            print("Error: parec not found")
            print("Install PulseAudio: apt install pulseaudio-utils")
            exit(1)
    else:
        if not SOUNDDEVICE_AVAILABLE:
            print("Error: sounddevice not installed")
            print("Run: pip install sounddevice")
            exit(1)
    
    # Create transcriber
    device = "cpu" if args.cpu else "cuda"
    compute_type = "int8" if args.cpu else "float16"
    
    transcriber = RealtimeTranscriber(
        model_size=args.model,
        device=device,
        compute_type=compute_type,
        chunk_duration=3.0,
        on_transcription=print_transcription
    )
    
    print("\n" + "=" * 50)
    print("  REAL-TIME TRANSCRIPTION")
    print("=" * 50)
    print(f"\nModel: {args.model}")
    print(f"Device: {device}")
    print(f"Capture: {'PulseAudio (parec)' if args.parec else 'sounddevice'}")
    if args.parec:
        print(f"Source: {args.source}")
    print(f"Chunk duration: 3.0s")
    print("\nPress Ctrl+C to stop\n")
    print("-" * 50)
    
    try:
        transcriber.start(
            device_index=args.device,
            use_parec=args.parec,
            parec_source=args.source
        )
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\n" + "-" * 50)
        transcriber.stop()
        
        print("\n\nFull transcript:")
        print("-" * 50)
        print(transcriber.get_full_transcript())
