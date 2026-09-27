"""
Windows system audio transcriber.

Usage:
    python windows_transcriber.py [--device N] [--model tiny] [--gpu]

This captures from a recording device that carries system audio, which on
most machines means enabling "Stereo Mix" (Sound settings > Recording) or
installing a virtual cable. It is not true WASAPI loopback: sounddevice does
not expose that. The `soundcard` or `PyAudioWPatch` packages do, and would
slot in as another source in audio_sources.py.

Devices that refuse a 16 kHz stream are opened at their native rate and
resampled.
"""

import argparse
import sys
import time
from pathlib import Path

from audio_sources import SOUNDDEVICE_AVAILABLE, find_loopback_device, list_input_devices
from realtime_transcriber import RealtimeTranscriber, run_cli


def print_devices():
    print("\nAvailable Audio Devices:\n")
    for dev in list_input_devices():
        print(f"  [{dev['index']}] {dev['name']}")
    print("\n  Tip: Look for 'Stereo Mix', 'What U Hear', or 'Loopback' devices")
    print("  These capture system audio output.\n")


def main():
    parser = argparse.ArgumentParser(description="Windows System Audio Transcriber")
    parser.add_argument("-m", "--model", default="tiny",
                        choices=["tiny", "base", "small", "medium", "large-v2", "large-v3"],
                        help="Whisper model size (default: tiny)")
    parser.add_argument("-d", "--device", type=int, default=None, help="Audio device index")
    parser.add_argument("-l", "--language", default=None, help="Language code, e.g. en")
    parser.add_argument("--list-devices", action="store_true", help="List available audio devices")
    parser.add_argument("--gpu", action="store_true", help="Use GPU (requires CUDA)")
    args = parser.parse_args()

    if not SOUNDDEVICE_AVAILABLE:
        sys.exit("ERROR: sounddevice not installed. Run: pip install sounddevice")

    if args.list_devices:
        print_devices()
        return

    print("\n" + "=" * 50)
    print("  WINDOWS SYSTEM AUDIO TRANSCRIBER")
    print("=" * 50)

    device = args.device if args.device is not None else find_loopback_device()
    if device is None:
        print("\nNo loopback device found automatically.")
        print("Please specify a device index with --device")
        print_devices()
        sys.exit(1)

    transcriber = RealtimeTranscriber(
        model_size=args.model,
        device="auto" if args.gpu else "cpu",
        language=args.language,
        on_transcription=lambda s: print(f"[{time.strftime('%H:%M:%S')}] {s.text}"),
    )

    print("\n  LISTENING - Play any audio to transcribe")
    print("  Press Ctrl+C to stop\n")

    out = Path(__file__).parent / "output" / f"transcript_{int(time.time())}.txt"
    run_cli(transcriber, save_to=out, device_index=device)
    if transcriber.error:
        print("\nTry a different device with --device <index>")
        print_devices()
        sys.exit(1)


if __name__ == "__main__":
    main()
