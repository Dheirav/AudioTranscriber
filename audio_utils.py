import tempfile
from contextlib import contextmanager
from pathlib import Path

import ffmpeg


@contextmanager
def prepared_audio(input_path):
    """
    Extract audio from a media file and normalise it in a single FFmpeg pass,
    yielding the path to a 16 kHz mono WAV that is deleted afterwards.

    Each call gets its own temp directory. A fixed output/audio_processed.wav
    meant two runs at once (two browser tabs, or the CLI and the UI)
    overwrote each other's audio mid-transcription.

    Whether loudnorm helps accuracy at all is unmeasured; see
    EXTERNAL_BENCHMARK.md before relying on it.
    """
    with tempfile.TemporaryDirectory(prefix="transcriber_") as tmp:
        audio_path = Path(tmp) / "audio.wav"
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
        yield audio_path
