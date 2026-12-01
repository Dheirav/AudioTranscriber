"""
Real-time latency: how long after the end of speech does its text appear?

benchmarks/librispeech.py measures accuracy and compute but streams as fast as
the CPU allows, so it says nothing about delay. Here a clip is fed to the
real engine pieces (SpeechChunker and the RealtimeTranscriber worker) at
exactly real-time pace, one 0.1 s block per 0.1 s of wall clock, and every
chunk is timed through its three stages:

  detect   audio end -> chunker emits the chunk (pause detection, VAD, cadence)
  wait     chunk queued -> worker starts it (queueing behind earlier chunks)
  decode   worker start -> all of its text delivered

total = detect + wait + decode, measured from the end of the chunk's audio.
The chunker pads each chunk by 0.1 s past the last speech, so true delay from
the last spoken sound is about 0.1 s more than reported. The UI's own refresh
(app_live.py polls every 0.5 s) is not included.

Two scenarios, because the cap matters only when nobody pauses:
  paused      the clip as recorded, with 1 s of silence between repeats
  continuous  the same speech with the pauses cut down to 0.15 s, below the
              0.4 s that ends an utterance, so chunks end at the 6 s cap

The input is one speaker reading Harvard sentences (tests/fixtures), so this
says what the engine costs on this GPU, not how it behaves on a noisy meeting.

Usage: venv/bin/python benchmarks/latency.py [--models tiny base] [--reps 4]
Progress: ./tools/latency_progress.sh --watch
"""

import argparse
import json
import queue
import statistics
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import transcriber  # noqa: E402,F401  (preloads the pip CUDA libraries)
from chunker import SAMPLE_RATE, SpeechChunker, silero_speech  # noqa: E402
from realtime_transcriber import RealtimeTranscriber  # noqa: E402

CLIP = ROOT / "tests" / "fixtures" / "harvard_16k.wav"
RESULTS = Path(__file__).resolve().parent / "results"
BLOCK = 0.1  # seconds of audio per feed, like a capture callback


def load_clip():
    with wave.open(str(CLIP)) as w:
        assert w.getframerate() == SAMPLE_RATE and w.getnchannels() == 1
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def silence(seconds):
    return np.zeros(int(seconds * SAMPLE_RATE), dtype=np.float32)


def scenarios(clip, reps):
    paused = np.concatenate([np.concatenate([clip, silence(1.0)]) for _ in range(reps)])
    spans = silero_speech(clip)
    speech = [clip[s["start"]:s["end"]] for s in spans]
    one = np.concatenate([np.concatenate([x, silence(0.15)]) for x in speech])
    continuous = np.tile(one, reps)
    return {"paused": paused, "continuous": continuous}


class Progress:
    """Same file shape as benchmarks/librispeech.py, so tools/bench_progress.py reads it."""

    def __init__(self, stages, filename="latency_progress.json"):
        self.path = RESULTS / filename
        self.state = {"started": time.time(), "current": None, "stages": [
            {"name": n, "total": round(t, 1), "done": 0, "status": "pending", "unit": "audio-s"}
            for n, t in stages]}
        self.flush()

    def stage(self, name):
        return next(s for s in self.state["stages"] if s["name"] == name)

    def update(self, name, **kw):
        self.stage(name).update(kw)
        self.state["current"] = name
        self.flush()

    def flush(self):
        self.state["updated"] = time.time()
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=1))
        tmp.replace(self.path)


def stream(rt, audio, progress, stage):
    """Feed audio at real-time pace; return one timing record per chunk."""
    records = {}
    real_transcribe = rt._transcribe_chunk

    def timed(model, chunk):
        rec = records[id(chunk)]
        rec["started"] = time.monotonic() - t0
        real_transcribe(model, chunk)
        rec["done"] = time.monotonic() - t0

    rt._transcribe_chunk = timed
    rt._chunker = SpeechChunker(max_chunk=rt.max_chunk_duration)
    rt._chunks = queue.Queue()
    rt.transcript_history = []
    worker = threading.Thread(target=rt._worker_loop, daemon=True)
    worker.start()

    step = int(BLOCK * SAMPLE_RATE)
    n_blocks = -(-len(audio) // step)
    behind = 0.0
    t0 = time.monotonic()
    for i in range(n_blocks):
        due = (i + 1) * BLOCK
        lag = time.monotonic() - t0 - due
        if lag < 0:
            time.sleep(-lag)
        else:
            behind = max(behind, lag)
        for chunk in rt._chunker.feed(audio[i * step:(i + 1) * step]):
            records[id(chunk)] = {
                "audio_end": chunk.end,
                "length": len(chunk.audio) / SAMPLE_RATE,
                "enqueued": time.monotonic() - t0,
            }
            rt._chunks.put(chunk)
        if i % 10 == 0:
            progress.update(stage, done=round((i + 1) * BLOCK, 1), status="running")
    # The stream's tail is cut by stopping, not by a pause, so its "detect"
    # delay is an artefact of the clip ending and it is left out of the stats.
    rt._chunks.put(None)
    worker.join(timeout=120)
    rt._transcribe_chunk = real_transcribe
    out = [r for r in records.values() if "done" in r]
    return out, behind


def summarise(records):
    def stat(values):
        v = sorted(values)
        return {
            "median": round(statistics.median(v), 2),
            "p95": round(v[min(len(v) - 1, int(0.95 * len(v)))], 2),
            "max": round(v[-1], 2),
        }

    detect = [r["enqueued"] - r["audio_end"] for r in records]
    wait = [r["started"] - r["enqueued"] for r in records]
    decode = [r["done"] - r["started"] for r in records]
    total = [r["done"] - r["audio_end"] for r in records]
    # The first word of a chunk has waited for the whole chunk to be spoken,
    # so this is the longest any word sat before it appeared.
    oldest = [r["done"] - (r["audio_end"] - r["length"]) for r in records]
    return {
        "chunks": len(records),
        "chunk_length_s": stat([r["length"] for r in records]),
        "detect_s": stat(detect),
        "wait_s": stat(wait),
        "decode_s": stat(decode),
        "total_s": stat(total),
        "oldest_word_s": stat(oldest),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["tiny", "base"])
    ap.add_argument("--reps", type=int, default=4)
    ap.add_argument("--max-chunk", type=float, default=6.0)
    args = ap.parse_args()

    RESULTS.mkdir(exist_ok=True)
    clip = load_clip()
    streams = scenarios(clip, args.reps)
    names = [(f"{m}/{s}", len(a) / SAMPLE_RATE) for m in args.models for s, a in streams.items()]
    progress = Progress(names)

    out = {"clip": CLIP.name, "reps": args.reps, "max_chunk_s": args.max_chunk,
           "block_s": BLOCK, "runs": {}}
    for model in args.models:
        rt = RealtimeTranscriber(model, "auto", language="en", max_chunk_duration=args.max_chunk)
        progress.update(f"{model}/paused", status="loading model")
        m = rt._load_model()
        # First CUDA call pays for kernel setup; a user would hit it before
        # speaking, not mid-sentence.
        list(m.transcribe(clip[:2 * SAMPLE_RATE], beam_size=1, language="en")[0])
        for scen, audio in streams.items():
            stage = f"{model}/{scen}"
            progress.update(stage, status="running", started=time.time(), done=0, done_at_start=0)
            records, behind = stream(rt, audio, progress, stage)
            res = summarise(records)
            res["feed_fell_behind_s"] = round(behind, 2)
            res["stream_s"] = round(len(audio) / SAMPLE_RATE, 1)
            res["records"] = [{k: round(v, 3) for k, v in r.items()} for r in records]
            out["runs"][stage] = res
            progress.update(stage, done=res["stream_s"], status="done", finished=time.time())
            print(f"{stage}: {json.dumps({k: v for k, v in res.items() if k != 'records'})}", flush=True)
        del rt, m

    out["device"] = "cuda via auto (see benchmarks/RESULTS.md for the GPU)"
    (RESULTS / "latency.json").write_text(json.dumps(out, indent=1))
    progress.state["current"] = "complete"
    progress.flush()


if __name__ == "__main__":
    main()
