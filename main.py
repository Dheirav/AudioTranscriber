import argparse
from pathlib import Path
from audio_utils import prepared_audio
from transcriber import FORMATTERS, cuda_available, load_model, transcribe_audio, unused_path
from hardware_utils import recommend_settings, print_hardware_summary, print_recommendation


MODELS = [
    ("tiny",     "Fastest, least accurate (~0.5GB VRAM)"),
    ("base",     "Fast, basic accuracy (~0.5GB VRAM)"),
    ("small",    "Balanced speed/accuracy (~1GB VRAM)"),
    ("medium",   "Good accuracy, slower (~2.5GB VRAM)"),
    ("large-v2", "High accuracy (VRAM not measured)"),
    ("large-v3", "Best accuracy, slowest (~5GB VRAM)"),
]


def list_media_files(input_dir="input"):
    video_exts = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv"}
    audio_exts = {".wav", ".mp3", ".flac", ".aac", ".ogg", ".m4a", ".wma"}
    all_exts = video_exts | audio_exts

    # input/ is not guaranteed to exist on a fresh clone.
    if not Path(input_dir).is_dir():
        return []
    media_files = [
        f for f in Path(input_dir).iterdir()
        if f.suffix.lower() in all_exts
    ]
    return sorted(media_files)


def choose_media(media_files):
    print("\nSelect a file to transcribe:\n")
    for i, f in enumerate(media_files, start=1):
        print(f"  {i}. {f.name}")

    while True:
        choice = input("\nEnter number: ").strip()
        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(media_files):
                return media_files[idx]
        print("Invalid selection. Try again.")


def choose_model():
    print("\nSelect a model:\n")
    for i, (name, desc) in enumerate(MODELS, start=1):
        print(f"  {i}. {name:10} - {desc}")

    while True:
        choice = input("\nEnter number [default=3 (small)]: ").strip()
        if choice == "":
            return "small"
        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(MODELS):
                return MODELS[idx][0]
        print("Invalid selection. Try again.")


def choose_mode():
    print("\nSelect transcription mode:\n")
    print("  1. Quality  - More accurate (beam search)")
    print("  2. Fast     - Faster, slightly less accurate (greedy)")

    while True:
        choice = input("\nEnter number [default=1]: ").strip()
        if choice == "" or choice == "1":
            return False  # Not fast mode
        if choice == "2":
            return True   # Fast mode
        print("Invalid selection. Try again.")


def choose_device():
    print("\nSelect device:\n")
    print("  1. CUDA (GPU) - Faster, requires NVIDIA GPU")
    print("  2. CPU        - Slower, works everywhere")

    while True:
        choice = input("\nEnter number [default=1]: ").strip()
        if choice == "" or choice == "1":
            return "cuda", "float16"
        if choice == "2":
            return "cpu", "int8"
        print("Invalid selection. Try again.")


def choose_auto_or_manual():
    """Let user choose between auto-detection or manual selection."""
    print("\nHow would you like to configure settings?\n")
    print("  1. Auto    - Detect hardware and use optimal settings")
    print("  2. Manual  - Choose model, mode, and device yourself")

    while True:
        choice = input("\nEnter number [default=1]: ").strip()
        if choice == "" or choice == "1":
            return "auto"
        if choice == "2":
            return "manual"
        print("Invalid selection. Try again.")


def parse_args():
    parser = argparse.ArgumentParser(description="Transcribe audio/video files using Whisper")
    parser.add_argument("-m", "--model", default=None,
                        choices=["tiny", "base", "small", "medium", "large-v2", "large-v3"],
                        help="Model size (skip interactive menu)")
    parser.add_argument("-f", "--fast", action="store_true",
                        help="Fast mode: use greedy decoding (less accurate)")
    parser.add_argument("--cpu", action="store_true",
                        help="Force CPU mode (slower but no GPU needed)")
    parser.add_argument("-i", "--interactive", action="store_true",
                        help="Force interactive mode (show all menus)")
    parser.add_argument("-a", "--auto", action="store_true",
                        help="Auto-detect hardware and use optimal settings")
    parser.add_argument("-l", "--language", default=None,
                        help="Language code, e.g. en (default: detect)")
    parser.add_argument("--format", default="txt", choices=sorted(FORMATTERS),
                        help="Output format (default: txt)")
    parser.add_argument("--overwrite", action="store_true",
                        help="Replace an existing transcript instead of saving as name-2")
    parser.add_argument("file", nargs="?", help="Input file (optional, will prompt if not given)")
    return parser.parse_args()


def main():
    args = parse_args()
    
    print("=" * 50)
    print("       AUDIO TRANSCRIBER (Whisper)")
    print("=" * 50)
    
    # Determine if we should show menus
    interactive = args.interactive or (args.model is None and args.file is None and not args.auto)
    use_auto = args.auto
    
    # 1. Select file
    if args.file:
        media = Path(args.file)
        if not media.exists():
            print(f"Error: File not found: {media}")
            return
    else:
        media_files = list_media_files()
        if not media_files:
            print("No media files found in input directory")
            return
        media = choose_media(media_files)
    
    # 2. Decide auto vs manual (if interactive and not already set)
    if interactive and not use_auto and not args.model:
        config_mode = choose_auto_or_manual()
        use_auto = (config_mode == "auto")
    
    # 3. Get settings (auto or manual)
    if use_auto:
        # Auto-detect hardware and recommend settings
        print_hardware_summary()
        rec = recommend_settings()
        print_recommendation(rec)
        
        # -a on the command line means accept, so it can be scripted; only
        # ask when we got here through the interactive menu.
        confirm = ""
        if not args.auto:
            confirm = input("\nUse recommended settings? [Y/n]: ").strip().lower()
        if confirm in ("", "y", "yes"):
            model_size = rec["model"]
            device = rec["device"]
            compute_type = rec["compute_type"]
            fast_mode = rec["fast_mode"]
        else:
            # Fall back to manual
            model_size = choose_model()
            fast_mode = choose_mode()
            device, compute_type = choose_device()
    else:
        # Manual selection
        if args.model:
            model_size = args.model
        elif interactive:
            model_size = choose_model()
        else:
            model_size = "small"
        
        if args.fast:
            fast_mode = True
        elif interactive:
            fast_mode = choose_mode()
        else:
            fast_mode = False
        
        if args.cpu:
            device, compute_type = "cpu", "int8"
        elif interactive:
            device, compute_type = choose_device()
        else:
            device, compute_type = ("cuda", "float16") if cuda_available() else ("cpu", "int8")
    
    # Summary
    print("\n" + "-" * 50)
    print(f"  File:   {media.name}")
    print(f"  Model:  {model_size}")
    print(f"  Mode:   {'Fast (greedy)' if fast_mode else 'Quality (beam search)'}")
    print(f"  Device: {device.upper()}")
    print("-" * 50 + "\n")

    print("Loading model...")
    model = load_model(model_size, device, compute_type)

    print("Processing audio...")
    with prepared_audio(media) as audio:
        segments, info = transcribe_audio(
            model, audio, fast_mode=fast_mode, language=args.language
        )
    print(f"Language: {info.language} ({info.language_probability:.0%})")

    print("Saving transcript...")
    text = FORMATTERS[args.format](segments)

    out_file = Path("output") / f"{media.stem}.{args.format}"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    if not args.overwrite:
        out_file = unused_path(out_file)
    out_file.write_text(text + "\n")

    print(f"\n✓ Done. Transcript saved to {out_file}")


if __name__ == "__main__":
    main()
