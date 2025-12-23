#!/usr/bin/env python3
"""
Simple always-on system audio transcriber.

Usage:
    python3 transcribe_system.py

This will automatically detect and capture system audio.
Works by trying multiple PulseAudio sources until one works.
"""

import subprocess
import numpy as np
import time
import tempfile
import wave
import sys
from pathlib import Path

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent))
from transcriber import load_model


def get_available_sources():
    """Get list of PulseAudio monitor sources."""
    try:
        result = subprocess.run(
            ['pactl', 'list', 'short', 'sources'],
            capture_output=True, text=True
        )
        sources = []
        for line in result.stdout.strip().split('\n'):
            if line and 'monitor' in line.lower():
                parts = line.split('\t')
                if len(parts) >= 2:
                    sources.append(parts[1])
        return sources
    except Exception:
        return []


def test_source(source, duration=2):
    """Test if a source has audio activity."""
    try:
        cmd = [
            'parec',
            f'--device={source}',
            '--rate=16000',
            '--channels=1',
            '--format=s16le',
            '--raw'
        ]
        
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        # Read for duration seconds
        samples = 16000 * duration
        data = process.stdout.read(samples * 2)
        process.terminate()
        
        if data:
            audio = np.frombuffer(data, dtype=np.int16)
            max_amp = np.max(np.abs(audio))
            return max_amp > 100  # Has actual audio
        return False
    except Exception:
        return False


def transcribe_chunk(model, audio_data, sample_rate=16000):
    """Transcribe a chunk of audio."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        temp_path = f.name
        
        # Save as WAV
        audio_int16 = (audio_data * 32768).astype(np.int16)
        with wave.open(temp_path, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(audio_int16.tobytes())
    
    try:
        segments, _ = model.transcribe(
            temp_path,
            beam_size=1,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=300),
        )
        
        text = " ".join(seg.text.strip() for seg in segments)
        return text.strip()
    finally:
        Path(temp_path).unlink(missing_ok=True)


def main():
    print("\n" + "=" * 60)
    print("  SYSTEM AUDIO TRANSCRIBER")
    print("=" * 60)
    
    # Find available sources
    sources = get_available_sources()
    print(f"\nFound audio sources: {sources}")
    
    if not sources:
        print("ERROR: No PulseAudio monitor sources found!")
        print("Make sure PulseAudio is running.")
        sys.exit(1)
    
    # Preferred order
    preferred = ['CombinedSink.monitor', 'VirtualSink.monitor', 'RDPSink.monitor']
    source = None
    
    for pref in preferred:
        if pref in sources:
            source = pref
            break
    
    if not source:
        source = sources[0]
    
    print(f"\nUsing source: {source}")
    print("\nLoading Whisper model (tiny)...")
    
    model = load_model("tiny", "cpu", "int8")
    
    print("\n" + "-" * 60)
    print("  LISTENING - Play any audio to transcribe")
    print("  Press Ctrl+C to stop")
    print("-" * 60 + "\n")
    
    # Start capture
    sample_rate = 16000
    chunk_duration = 3  # seconds
    chunk_samples = sample_rate * chunk_duration
    bytes_per_chunk = chunk_samples * 2
    
    cmd = [
        'parec',
        f'--device={source}',
        f'--rate={sample_rate}',
        '--channels=1',
        '--format=s16le',
        '--raw'
    ]
    
    try:
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        transcript_log = []
        start_time = time.time()
        
        while True:
            # Read chunk
            data = process.stdout.read(bytes_per_chunk)
            if not data:
                break
            
            # Convert to float
            audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            
            # Check if there's actual audio (not silence)
            max_amp = np.max(np.abs(audio))
            if max_amp < 0.01:
                continue  # Skip silence
            
            # Transcribe
            elapsed = time.time() - start_time
            text = transcribe_chunk(model, audio, sample_rate)
            
            if text:
                timestamp = time.strftime("%H:%M:%S")
                print(f"[{timestamp}] {text}")
                transcript_log.append(f"[{timestamp}] {text}")
        
    except KeyboardInterrupt:
        print("\n" + "-" * 60)
        print("Stopped.")
        
        if transcript_log:
            # Save transcript
            output_path = Path(__file__).parent / "output" / f"transcript_{int(time.time())}.txt"
            output_path.parent.mkdir(exist_ok=True)
            output_path.write_text("\n".join(transcript_log))
            print(f"Transcript saved to: {output_path}")
    
    finally:
        process.terminate()


if __name__ == "__main__":
    main()
