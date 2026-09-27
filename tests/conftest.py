import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURES = Path(__file__).parent / "fixtures"

# The six Harvard sentences spoken in fixtures/harvard_16k.wav.
HARVARD_TEXT = (
    "The stale smell of old beer lingers. It takes heat to bring out the odor. "
    "A cold dip restores health and zest. A salt pickle tastes fine with ham. "
    "Tacos al pastor are my favorite. A zestful food is the hot cross bun."
)


@pytest.fixture(scope="session")
def harvard_audio():
    with wave.open(str(FIXTURES / "harvard_16k.wav")) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


@pytest.fixture(scope="session")
def tiny_model():
    """The real tiny model on CPU; skipped when it cannot be loaded (offline, first run)."""
    try:
        from transcriber import load_model
        return load_model("tiny", "cpu", "int8")
    except Exception as e:  # network or cache problems are not test failures
        pytest.skip(f"tiny model unavailable: {e}")
