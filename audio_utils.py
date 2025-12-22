import ffmpeg
from pathlib import Path


def extract_and_normalize_audio(input_path, output_dir="output"):
    """
    Extracts audio from media file and normalizes in a single FFmpeg pass.

    Args:
        input_path: Path to the input media file.
        output_dir: Directory to save the processed audio file.

    Returns:
        Path to the processed audio file.
    """
    input_path = Path(input_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    audio_path = out_dir / "audio_processed.wav"

    # Single pass: extract, normalize volume, convert to 16kHz mono
    (
        ffmpeg
        .input(str(input_path))
        .output(
            str(audio_path),
            format='wav',
            acodec='pcm_s16le',
            ac=1,
            ar=16000,
            af="loudnorm"
        )
        .overwrite_output()
        .run(quiet=True)
    )

    return audio_path


# Keep old functions for backwards compatibility
def extract_audio(input_video_path, output_dir="output"):
    """Legacy: Use extract_and_normalize_audio instead."""
    return extract_and_normalize_audio(input_video_path, output_dir)


def normalize_audio(audio_path):
    """Legacy: Normalization now done in extract_and_normalize_audio."""
    return audio_path  # No-op, already normalized


