"""
Simple Windows System Audio Transcriber

Requirements:
    pip install faster-whisper sounddevice numpy

Usage:
    python windows_transcriber.py

This captures system audio using WASAPI loopback and transcribes in real-time.
"""

import numpy as np
import sounddevice as sd
import tempfile
import wave
import time
import threading
import queue
from pathlib import Path

try:
    from faster_whisper import WhisperModel
except ImportError:
    print("ERROR: faster-whisper not installed")
    print("Run: pip install faster-whisper")
    exit(1)


class WindowsTranscriber:
    def __init__(self, model_size="tiny", use_gpu=False):
        self.model_size = model_size
        self.device = "cuda" if use_gpu else "cpu"
        self.compute_type = "float16" if use_gpu else "int8"
        
        self.sample_rate = 16000
        self.chunk_duration = 3  # seconds
        self.audio_queue = queue.Queue()
        self.is_running = False
        
        print(f"Loading {model_size} model on {self.device}...")
        self.model = WhisperModel(model_size, device=self.device, compute_type=self.compute_type)
        print("Model loaded!")
    
    def list_devices(self):
        """List audio devices that support loopback capture."""
        print("\nAvailable Audio Devices:\n")
        devices = sd.query_devices()
        
        for i, dev in enumerate(devices):
            if dev['max_input_channels'] > 0:
                marker = " [LOOPBACK]" if "loopback" in dev['name'].lower() else ""
                print(f"  [{i}] {dev['name']}{marker}")
        
        print("\n  Tip: Look for 'Stereo Mix', 'What U Hear', or 'Loopback' devices")
        print("  These capture system audio output.\n")
    
    def find_loopback_device(self):
        """Try to find a loopback/stereo mix device automatically."""
        devices = sd.query_devices()
        
        # Keywords that indicate loopback capability
        loopback_keywords = ['loopback', 'stereo mix', 'what u hear', 'wave out', 'wasapi']
        
        for i, dev in enumerate(devices):
            if dev['max_input_channels'] > 0:
                name_lower = dev['name'].lower()
                for keyword in loopback_keywords:
                    if keyword in name_lower:
                        return i
        
        return None
    
    def transcribe_chunk(self, audio_data):
        """Transcribe a chunk of audio."""
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            temp_path = f.name
            
            # Save as WAV
            audio_int16 = (audio_data * 32768).astype(np.int16)
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(self.sample_rate)
                wf.writeframes(audio_int16.tobytes())
        
        try:
            segments, _ = self.model.transcribe(
                temp_path,
                beam_size=1,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=300),
            )
            
            text = " ".join(seg.text.strip() for seg in segments)
            return text.strip()
        finally:
            Path(temp_path).unlink(missing_ok=True)
    
    def audio_callback(self, indata, frames, time_info, status):
        """Callback for audio capture."""
        if status:
            pass  # Ignore status messages
        self.audio_queue.put(indata.copy())
    
    def transcription_loop(self):
        """Process audio chunks and transcribe."""
        chunk_samples = int(self.chunk_duration * self.sample_rate)
        audio_buffer = np.array([], dtype=np.float32)
        
        while self.is_running:
            try:
                data = self.audio_queue.get(timeout=0.5)
                
                # Convert to mono if stereo
                if len(data.shape) > 1:
                    data = np.mean(data, axis=1)
                
                audio_buffer = np.concatenate([audio_buffer, data.flatten()])
                
                if len(audio_buffer) >= chunk_samples:
                    chunk = audio_buffer[:chunk_samples]
                    audio_buffer = audio_buffer[chunk_samples // 2:]  # 50% overlap
                    
                    # Skip silence
                    if np.max(np.abs(chunk)) < 0.01:
                        continue
                    
                    text = self.transcribe_chunk(chunk)
                    if text:
                        timestamp = time.strftime("%H:%M:%S")
                        print(f"[{timestamp}] {text}")
                        
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Error: {e}")
    
    def start(self, device_index=None):
        """Start transcription."""
        if device_index is None:
            device_index = self.find_loopback_device()
            if device_index is None:
                print("\nNo loopback device found automatically.")
                print("Please specify a device index with --device")
                self.list_devices()
                return False
        
        device_info = sd.query_devices(device_index)
        print(f"\nCapturing from: {device_info['name']}")
        
        self.is_running = True
        
        # Start transcription thread
        transcribe_thread = threading.Thread(target=self.transcription_loop, daemon=True)
        transcribe_thread.start()
        
        # Start audio capture
        chunk_samples = int(self.chunk_duration * self.sample_rate)
        
        try:
            with sd.InputStream(
                device=device_index,
                channels=1,
                samplerate=self.sample_rate,
                blocksize=chunk_samples,
                dtype=np.float32,
                callback=self.audio_callback
            ):
                print("\n" + "=" * 50)
                print("  LISTENING - Play any audio to transcribe")
                print("  Press Ctrl+C to stop")
                print("=" * 50 + "\n")
                
                while self.is_running:
                    time.sleep(0.1)
                    
        except KeyboardInterrupt:
            pass
        except Exception as e:
            print(f"Audio capture error: {e}")
            print("\nTry a different device with --device <index>")
            self.list_devices()
        
        self.is_running = False
        return True
    
    def stop(self):
        self.is_running = False


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Windows System Audio Transcriber")
    parser.add_argument("-m", "--model", default="tiny", 
                        choices=["tiny", "base", "small", "medium", "large-v2", "large-v3"],
                        help="Whisper model size (default: tiny)")
    parser.add_argument("-d", "--device", type=int, default=None,
                        help="Audio device index")
    parser.add_argument("--list-devices", action="store_true",
                        help="List available audio devices")
    parser.add_argument("--gpu", action="store_true",
                        help="Use GPU (requires CUDA)")
    args = parser.parse_args()
    
    if args.list_devices:
        transcriber = WindowsTranscriber.__new__(WindowsTranscriber)
        transcriber.list_devices()
        return
    
    print("\n" + "=" * 50)
    print("  WINDOWS SYSTEM AUDIO TRANSCRIBER")
    print("=" * 50)
    
    transcriber = WindowsTranscriber(model_size=args.model, use_gpu=args.gpu)
    transcriber.start(device_index=args.device)


if __name__ == "__main__":
    main()
