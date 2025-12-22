from faster_whisper import WhisperModel
from tqdm import tqdm

# Cache model to avoid reloading
_cached_model = None
_cached_model_size = None


def load_model(model_size="small", device="cuda", compute_type="float16"):
    """
    Load the Whisper model with caching.
    
    Args:
        model_size: tiny, base, small, medium, large-v2, large-v3
                    tiny/base = fastest, large = most accurate
        device: cuda or cpu
        compute_type: float16 (GPU), int8 (CPU), float32 (fallback)
    """
    global _cached_model, _cached_model_size
    
    if _cached_model is not None and _cached_model_size == model_size:
        return _cached_model
    
    _cached_model = WhisperModel(
        model_size,
        device=device,
        compute_type=compute_type
    )
    _cached_model_size = model_size
    return _cached_model


def transcribe_audio(model, audio_path, fast_mode=False):
    """
    Transcribe audio using the Whisper model.

    Args:
        model: The loaded Whisper model.
        audio_path: Path to the audio file.
        fast_mode: If True, use greedy decoding (faster but less accurate)

    Returns:
        List of transcription segments.
    """
    # Fast mode: beam_size=1 (greedy), otherwise beam_size=5
    beam = 1 if fast_mode else 5
    
    segments, info = model.transcribe(
        str(audio_path),
        beam_size=beam,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),  # Skip longer silences
    )

    collected = []
    for seg in tqdm(segments, desc="Transcribing", unit="segment"):
        collected.append(seg)

    return collected


def segments_to_text(segments):
    """
    Convert transcription segments to timestamped text.

    Args:
        segments: List of transcription segments.

    Returns:
        Formatted string with timestamps and text.
    """
    lines = []
    for seg in segments:
        lines.append(
            f"[{seg.start:.2f} - {seg.end:.2f}] {seg.text.strip()}"
        )
    return "\n".join(lines)
