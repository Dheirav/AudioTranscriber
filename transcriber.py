import ctypes
import glob
import os
from pathlib import Path


def _preload_cuda_libraries():
    """Load the pip-installed cuBLAS and cuDNN into this process before CTranslate2 needs them.

    CTranslate2 looks for libcudnn_ops.so.9 and friends by name at the first GPU inference. When
    they come from the nvidia-* pip packages they are not on the loader path, the lookup fails and
    the process aborts, which no exception handler can catch. run.sh worked around that with
    LD_LIBRARY_PATH, so anything launched another way crashed. Loading them here, globally, means
    the later lookup finds them already in the process. Harmless on CPU-only machines.
    """
    try:
        import nvidia.cublas.lib
        import nvidia.cudnn.lib
    except ImportError:
        return
    dirs = [nvidia.cublas.lib.__path__[0], nvidia.cudnn.lib.__path__[0]]
    # cuBLAS first, then the cuDNN core library, then its sub-libraries that depend on it.
    patterns = ["libcublasLt.so.*", "libcublas.so.*", "libcudnn.so.*", "libcudnn_*.so.*"]
    for pattern in patterns:
        for d in dirs:
            for path in sorted(glob.glob(os.path.join(d, pattern))):
                try:
                    ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass  # an optional sub-library that cannot load is not fatal here


_preload_cuda_libraries()

from faster_whisper import WhisperModel  # noqa: E402
from tqdm import tqdm  # noqa: E402

# Keyed on (size, device, compute_type): keying on size alone handed back a
# CUDA model after the user had switched to CPU.
_model_cache = {}


def cuda_available():
    """True only if CTranslate2 can actually see a CUDA device.

    nvidia-smi existing is not enough; the driver can be present while the
    CUDA runtime that CTranslate2 needs is not.
    """
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def resolve_device(device="auto", compute_type=None):
    """Turn "auto" into a concrete device and pick a matching compute type."""
    if device == "auto":
        device = "cuda" if cuda_available() else "cpu"
    if compute_type is None:
        compute_type = "float16" if device == "cuda" else "int8"
    return device, compute_type


def load_model(model_size="small", device="auto", compute_type=None):
    """
    Load the Whisper model with caching.

    Args:
        model_size: tiny, base, small, medium, large-v2, large-v3
                    tiny/base = fastest, large = most accurate
        device: auto, cuda or cpu
        compute_type: float16 (GPU), int8 (CPU), float32 (fallback);
                      None picks one to suit the device

    A CUDA load failure falls back to CPU rather than crashing, because the
    CUDA stack being half-installed is the most common setup problem here.
    """
    device, compute_type = resolve_device(device, compute_type)
    key = (model_size, device, compute_type)
    if key in _model_cache:
        return _model_cache[key]

    try:
        model = WhisperModel(model_size, device=device, compute_type=compute_type)
    except (RuntimeError, ValueError) as e:
        if device != "cuda":
            raise
        print(f"CUDA load failed ({e}); falling back to CPU int8")
        return load_model(model_size, "cpu", "int8")

    _model_cache[key] = model
    return model


def transcribe_audio(model, audio, fast_mode=False, language=None, on_progress=None):
    """
    Transcribe audio using the Whisper model.

    Args:
        model: The loaded Whisper model.
        audio: Path to an audio file, or a 16 kHz mono float32 numpy array.
        fast_mode: If True, use greedy decoding (faster but less accurate)
        language: ISO code such as "en"; None lets Whisper detect it.
        on_progress: Optional callback(done_seconds, total_seconds).
                     Defaults to a tqdm bar with a real total and ETA.

    Returns:
        (segments, info) where info carries the detected language and duration.
    """
    beam = 1 if fast_mode else 5

    segments, info = model.transcribe(
        audio if not hasattr(audio, "__fspath__") else str(audio),
        beam_size=beam,
        language=language,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),  # Skip longer silences
    )

    bar = None
    if on_progress is None:
        bar = tqdm(total=round(info.duration, 1), desc="Transcribing", unit="s")

    collected = []
    for seg in segments:
        collected.append(seg)
        done = min(seg.end, info.duration)
        if bar is not None:
            bar.update(round(done - bar.n, 1))
        else:
            on_progress(done, info.duration)

    if bar is not None:
        bar.update(round(bar.total - bar.n, 1))
        bar.close()
    return collected, info


def unused_path(path):
    """Return path, or path with -2, -3, ... before the suffix if it is taken.

    Both front ends used to overwrite an earlier transcript of a file with
    the same name without saying so. Numbering instead of asking keeps the
    CLI scriptable and the UI from blocking, and nothing is ever lost.
    """
    path = Path(path)
    candidate, n = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}-{n}{path.suffix}")
        n += 1
    return candidate


def segments_to_text(segments):
    """Timestamped plain text, one segment per line."""
    return "\n".join(
        f"[{seg.start:.2f} - {seg.end:.2f}] {seg.text.strip()}" for seg in segments
    )


def _clock(seconds, sep):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def segments_to_srt(segments):
    blocks = []
    for i, seg in enumerate(segments, start=1):
        blocks.append(
            f"{i}\n{_clock(seg.start, ',')} --> {_clock(seg.end, ',')}\n{seg.text.strip()}\n"
        )
    return "\n".join(blocks)


def segments_to_vtt(segments):
    cues = [
        f"{_clock(seg.start, '.')} --> {_clock(seg.end, '.')}\n{seg.text.strip()}\n"
        for seg in segments
    ]
    return "WEBVTT\n\n" + "\n".join(cues)


FORMATTERS = {
    "txt": segments_to_text,
    "srt": segments_to_srt,
    "vtt": segments_to_vtt,
}
