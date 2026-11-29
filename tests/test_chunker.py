import numpy as np

from chunker import SAMPLE_RATE, SpeechChunker

SR = SAMPLE_RATE


def energy_speech(audio, threshold=0.05):
    """Stand-in VAD: runs of loud samples are speech. Keeps tests model-free."""
    loud = np.abs(audio) > threshold
    spans, start = [], None
    for i, flag in enumerate(np.append(loud, False)):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            spans.append({"start": start, "end": i})
            start = None
    return spans


def tone(seconds):
    return np.full(int(seconds * SR), 0.5, dtype=np.float32)


def silence(seconds):
    return np.zeros(int(seconds * SR), dtype=np.float32)


def stream(chunker, audio, block=0.1):
    out = []
    step = int(block * SR)
    for i in range(0, len(audio), step):
        out += chunker.feed(audio[i:i + step])
    return out


def make(**kw):
    return SpeechChunker(speech_fn=energy_speech, **kw)


def test_splits_at_pauses_with_correct_times():
    audio = np.concatenate([silence(1), tone(1.5), silence(0.8), tone(1.0), silence(0.8)])
    chunks = stream(make(), audio)
    assert len(chunks) == 2
    # Each chunk starts one pad (0.1 s) before its speech.
    assert abs(chunks[0].start - 0.9) < 0.02
    assert abs(chunks[1].start - 3.2) < 0.02


def test_every_sample_of_speech_is_emitted_once():
    """The old fixed-window design sent overlapping audio twice."""
    audio = np.concatenate([tone(1.0), silence(0.6), tone(2.0), silence(0.6), tone(0.7), silence(0.6)])
    chunks = stream(make(), audio)
    speech = sum(int((np.abs(c.audio) > 0.05).sum()) for c in chunks)
    assert speech == int((audio > 0.05).sum())
    ends = [c.end for c in chunks]
    starts = [c.start for c in chunks]
    assert all(s >= e for s, e in zip(starts[1:], ends))  # no overlap


def test_continuous_speech_is_capped_and_cut_in_a_gap():
    # 2 s phrases separated by 0.2 s gaps: too short to count as a pause.
    phrase = np.concatenate([tone(2.0), silence(0.2)])
    audio = np.tile(phrase, 5)
    chunks = stream(make(max_chunk=6.0), audio)
    assert chunks, "cap should force a chunk out during continuous speech"
    first = chunks[0]
    assert len(first.audio) <= 6.0 * SR
    # The cut lands in a gap, so the chunk ends on silence, not mid-tone.
    assert abs(first.audio[-1]) < 0.05


def test_silence_does_not_accumulate():
    c = make()
    assert stream(c, silence(30)) == []
    assert len(c._buf) < 0.5 * SR


def test_flush_returns_trailing_speech():
    c = make()
    stream(c, np.concatenate([silence(0.5), tone(1.0)]))
    tail = c.flush()
    assert tail is not None and abs(tail.start - 0.4) < 0.02
    assert c.flush() is None
