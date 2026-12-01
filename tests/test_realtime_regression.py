"""
End-to-end check of the real-time engine on real speech.

Before the pause-based chunker, this audio came out as 14 segments with most
phrases repeated, because 50% window overlap was transcribed twice.
"""

import re

from chunker import SpeechChunker
from conftest import HARVARD_TEXT
from realtime_transcriber import RealtimeTranscriber


def words(text):
    return re.findall(r"[a-z']+", text.lower())


def run_engine(model, audio, block=0.1):
    rt = RealtimeTranscriber("tiny", "cpu", "int8", language="en")
    rt._model = model
    rt._chunker = SpeechChunker()
    chunks = []
    step = int(block * 16000)
    for i in range(0, len(audio), step):
        chunks += rt._chunker.feed(audio[i:i + step])
    tail = rt._chunker.flush()
    if tail is not None:
        chunks.append(tail)
    for chunk in chunks:
        rt._transcribe_chunk(model, chunk)
    return rt


def test_no_duplicated_text(tiny_model, harvard_audio):
    rt = run_engine(tiny_model, harvard_audio)
    got = words(rt.get_full_transcript())
    ref = words(HARVARD_TEXT)

    # Duplication roughly doubled the word count; allow for tiny's small errors.
    assert 0.8 * len(ref) <= len(got) <= 1.2 * len(ref), rt.get_full_transcript()

    trigrams = list(zip(got, got[1:], got[2:]))
    repeated = {t for t in trigrams if trigrams.count(t) > 1}
    assert not repeated, f"repeated phrases {repeated} in: {rt.get_full_transcript()}"


def test_timestamps_are_monotonic_and_in_range(tiny_model, harvard_audio):
    rt = run_engine(tiny_model, harvard_audio)
    duration = len(harvard_audio) / 16000
    starts = [s.start_time for s in rt.transcript_history]
    assert starts == sorted(starts)
    assert all(0 <= s.start_time < s.end_time <= duration + 0.5 for s in rt.transcript_history)
    ends = [s.end_time for s in rt.transcript_history]
    assert all(b >= a for a, b in zip(ends, starts[1:])), "segments overlap"


class FakeModel:
    """Returns one looping segment and one normal one, as faster-whisper can."""

    def transcribe(self, audio, **kwargs):
        from types import SimpleNamespace
        loop = SimpleNamespace(text=" nd we were" * 80, start=0.0, end=4.0, compression_ratio=8.3)
        fine = SimpleNamespace(text="we start with the remote", start=4.0, end=5.0,
                               compression_ratio=1.0)
        return [loop, fine], None


def test_runaway_repetition_is_dropped_and_does_not_reach_the_prompt():
    import numpy as np

    from chunker import Chunk

    rt = RealtimeTranscriber("tiny", "cpu", "int8", language="en")
    rt._transcribe_chunk(FakeModel(), Chunk(np.zeros(16000 * 5, np.float32), 10.0))
    assert rt.get_full_transcript() == "we start with the remote"
    assert rt.dropped_segments == 1
