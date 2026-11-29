#!/usr/bin/env python3
"""
Always-on system audio transcriber for Linux (PulseAudio/PipeWire).

Usage:
    ./run.sh system            # or venv/bin/python transcribe_system.py

Picks the monitor source most likely to carry system audio (CombinedSink,
then VirtualSink, then RDPSink, then the first monitor found) and runs the
shared real-time engine on it. The transcript is saved to output/ on exit.
"""

import argparse
import sys
import time
from pathlib import Path

from audio_sources import PAREC_AVAILABLE, list_pulseaudio_sources, pick_monitor_source
from realtime_transcriber import RealtimeTranscriber, run_cli


def main():
    parser = argparse.ArgumentParser(description="System audio transcriber (PulseAudio)")
    parser.add_argument("-m", "--model", default="tiny", help="Model size (default: tiny)")
    parser.add_argument("-l", "--language", default=None, help="Language code, e.g. en")
    parser.add_argument("--source", default=None, help="Monitor source (default: auto)")
    parser.add_argument("--gpu", action="store_true", help="Use CUDA if available (default: CPU)")
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("  SYSTEM AUDIO TRANSCRIBER")
    print("=" * 60)

    if not PAREC_AVAILABLE:
        sys.exit("ERROR: parec not found. Install pulseaudio-utils.")

    source = args.source or pick_monitor_source()
    if not source:
        print(f"Sources found: {list_pulseaudio_sources()}")
        sys.exit("ERROR: No PulseAudio monitor sources found. Is PulseAudio running?")
    print(f"\nUsing source: {source}")

    transcriber = RealtimeTranscriber(
        model_size=args.model,
        device="auto" if args.gpu else "cpu",
        language=args.language,
        on_transcription=lambda s: print(f"[{time.strftime('%H:%M:%S')}] {s.text}"),
    )

    print("\n" + "-" * 60)
    print("  LISTENING - Play any audio to transcribe")
    print("  Press Ctrl+C to stop")
    print("-" * 60 + "\n")

    out = Path(__file__).parent / "output" / f"transcript_{int(time.time())}.txt"
    run_cli(transcriber, save_to=out, use_parec=True, parec_source=source)
    if transcriber.error:
        sys.exit(1)


if __name__ == "__main__":
    main()
