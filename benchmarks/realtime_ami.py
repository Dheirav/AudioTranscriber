"""
Real-time path on real meeting speech, and what a smaller --max-chunk costs.

Every other number in this repo comes from clean read speech. Here the real
chunker and worker run on AMI headset audio (people designing a remote
control, with overlap, hesitations and bleed from the neighbouring seats),
at max-chunk caps of 3, 4 and 6 s. Each slice is one person's headset channel,
scored against that same person's own words in the human transcript.

Bleed matters for reading the table. A headset also hears the people sitting
nearby, so Whisper transcribes some of their speech, and against one speaker's
own words that shows up as insertions. The substitution and deletion rates
are the cleaner signal about the person actually wearing the headset, and
every cap sees the same bleed, so differences between caps are comparable.

Slices are unpaced (as fast as the GPU goes), because accuracy does not depend
on pacing. A short paced run at the end measures real delay on this audio.

Dev meetings are for comparing caps and test meetings are the check, so a
default is chosen on one and confirmed on the other.

Usage: venv/bin/python benchmarks/realtime_ami.py [--models tiny base]
Progress: ./tools/realtime_ami_progress.sh --watch
"""

import argparse
import json
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "decision_trace"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import transcriber  # noqa: E402,F401  (preloads the pip CUDA libraries)
from ami import load_meeting  # noqa: E402
from asr import AUDIO, speaker_channels  # noqa: E402
from chunker import SAMPLE_RATE, SpeechChunker  # noqa: E402
from latency import Progress, stream, summarise  # noqa: E402
from realtime_transcriber import RealtimeTranscriber  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
CAPS = [3.0, 4.0, 6.0]
SLICE_START, SLICE_LEN = 60.0, 300.0
PACED_LEN = 120.0
SPLITS = {
    "dev": ["ES2011a", "IS1008a", "TS3004a", "TS3006a"],
    "test": ["ES2004a", "IS1009a", "TS3003a", "TS3007a"],
}


def slice_for(meeting_id):
    """Audio and own-speech reference for the busiest speaker in the slice."""
    m = load_meeting(meeting_id)
    t0, t1 = SLICE_START, SLICE_START + SLICE_LEN
    words = {}
    for a in m.acts:
        if a.start >= t0 and a.end <= t1:
            words.setdefault(a.speaker, []).append(a.text)
    speaker = max(words, key=lambda s: sum(len(t.split()) for t in words[s]))
    channel = speaker_channels(meeting_id)[speaker]
    path = AUDIO / meeting_id / f"{meeting_id}.Headset-{channel}.wav"
    with wave.open(str(path)) as w:
        assert w.getframerate() == SAMPLE_RATE and w.getnchannels() == 1
        w.setpos(int(t0 * SAMPLE_RATE))
        raw = w.readframes(int(SLICE_LEN * SAMPLE_RATE))
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    return {"id": meeting_id, "speaker": speaker, "audio": audio, "ref": " ".join(words[speaker])}


def run_slice(model, audio, cap):
    rt = RealtimeTranscriber(language="en", max_chunk_duration=cap)
    rt._model = model
    chunker = SpeechChunker(max_chunk=cap)
    chunks = []
    for i in range(0, len(audio), 1600):
        chunks += chunker.feed(audio[i:i + 1600])
    tail = chunker.flush()
    if tail is not None:
        chunks.append(tail)
    decode = []
    for chunk in chunks:
        t = time.monotonic()
        rt._transcribe_chunk(model, chunk)
        decode.append(time.monotonic() - t)
    return rt.get_full_transcript(), [len(c.audio) / SAMPLE_RATE for c in chunks], decode


def pct(values, q):
    v = sorted(values)
    return round(v[min(len(v) - 1, int(q * len(v)))], 2)


def main():
    import jiwer
    from faster_whisper import WhisperModel  # noqa: F401
    from whisper_normalizer.english import EnglishTextNormalizer

    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["tiny", "base"])
    ap.add_argument("--no-paced", action="store_true")
    args = ap.parse_args()

    norm = EnglishTextNormalizer()
    slices = {sp: [slice_for(m) for m in ids] for sp, ids in SPLITS.items()}
    n_slices = sum(len(v) for v in slices.values())

    stages = [(f"{m}/cap{c:g}", n_slices) for m in args.models for c in CAPS]
    if not args.no_paced:
        stages += [(f"paced/{args.models[0]}/cap{c:g}", PACED_LEN) for c in CAPS]
    RESULTS.mkdir(exist_ok=True)
    progress = Progress(stages, "realtime_ami_progress.json")
    for s in progress.state["stages"]:
        s["unit"] = "slices" if not s["name"].startswith("paced") else "audio-s"
    progress.flush()

    out = {"slice_start_s": SLICE_START, "slice_len_s": SLICE_LEN, "caps_s": CAPS,
           "slices": {sp: [{"id": s["id"], "speaker": s["speaker"]} for s in v]
                      for sp, v in slices.items()},
           "runs": {}, "paced": {}}

    for model_size in args.models:
        progress.update(f"{model_size}/cap{CAPS[0]:g}", status="loading model")
        rt0 = RealtimeTranscriber(model_size, "auto", language="en")
        model = rt0._load_model()
        list(model.transcribe(slices["dev"][0]["audio"][:2 * SAMPLE_RATE], beam_size=1,
                              language="en")[0])
        for cap in CAPS:
            stage = f"{model_size}/cap{cap:g}"
            progress.update(stage, status="running", started=time.time(), done=0, done_at_start=0)
            res = {}
            for split, items in slices.items():
                refs, hyps, lengths, firstword = [], [], [], []
                for s in items:
                    hyp, chunk_len, decode = run_slice(model, s["audio"], cap)
                    refs.append(norm(s["ref"]))
                    hyps.append(norm(hyp))
                    lengths += chunk_len
                    firstword += [a + b for a, b in zip(chunk_len, decode)]
                    progress.update(stage, done=progress.stage(stage)["done"] + 1)
                m = jiwer.process_words(refs, hyps)
                n = m.hits + m.substitutions + m.deletions
                res[split] = {
                    "wer": round(100 * (m.substitutions + m.deletions + m.insertions) / n, 2),
                    "sub": round(100 * m.substitutions / n, 2),
                    "del": round(100 * m.deletions / n, 2),
                    "ins": round(100 * m.insertions / n, 2),
                    "ref_words": n,
                    "chunks": len(lengths),
                    "chunk_len_median": pct(lengths, 0.5),
                    "chunk_len_p95": pct(lengths, 0.95),
                    "first_word_wait_median": pct(firstword, 0.5),
                    "first_word_wait_p95": pct(firstword, 0.95),
                }
            out["runs"][f"{model_size}/cap{cap:g}"] = res
            progress.update(stage, status="done", finished=time.time())
            print(stage, json.dumps(res), flush=True)
            (RESULTS / "realtime_ami.json").write_text(json.dumps(out, indent=1))
        if model_size == args.models[0] and not args.no_paced:
            audio = slices["dev"][0]["audio"][:int(PACED_LEN * SAMPLE_RATE)]
            for cap in CAPS:
                stage = f"paced/{model_size}/cap{cap:g}"
                rt = RealtimeTranscriber(model_size, "auto", language="en", max_chunk_duration=cap)
                rt._model = model
                progress.update(stage, status="running", started=time.time(), done=0,
                                done_at_start=0)
                records, behind = stream(rt, audio, progress, stage)
                res = summarise(records)
                res["feed_fell_behind_s"] = round(behind, 2)
                out["paced"][f"{model_size}/cap{cap:g}"] = res
                progress.update(stage, status="done", finished=time.time(), done=PACED_LEN)
                print(stage, json.dumps(res), flush=True)
                (RESULTS / "realtime_ami.json").write_text(json.dumps(out, indent=1))
        del rt0, model

    progress.state["current"] = "complete"
    progress.flush()


if __name__ == "__main__":
    main()
