"""
WER on LibriSpeech test-clean through this repo's own pipeline.

See EXTERNAL_BENCHMARK.md for why. Runs, in order of cost:

  file/<model>/loudnorm  audio_utils.prepared_audio -> transcriber.transcribe_audio
                         (exactly what main.py and app_ui.py do)
  file/<model>/raw       the same, but faster-whisper decodes the FLAC itself,
                         to find out whether the FFmpeg loudnorm step earns its place
  realtime/<model>       each utterance streamed through chunker.SpeechChunker and
                         RealtimeTranscriber, the path the live UI uses

Both hypothesis and reference go through Whisper's EnglishTextNormalizer
(the whisper-normalizer port), because raw string comparison against
LibriSpeech's uppercase references inflates WER by several points and makes
the number incomparable with published ones.

Per-utterance results are appended to results/<run>.jsonl as they finish, so
an interrupted run resumes where it stopped. Progress for
tools/bench_progress.sh is written to results/progress.json.

Usage:
    venv/bin/python benchmarks/librispeech.py [--models tiny base] [--limit 50]
"""

import argparse
import gc
import json
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import transcriber  # noqa: E402
from audio_utils import prepared_audio  # noqa: E402
from chunker import SpeechChunker  # noqa: E402
from realtime_transcriber import RealtimeTranscriber  # noqa: E402

BENCH = Path(__file__).resolve().parent
DATA = BENCH / "data"
RESULTS = BENCH / "results"
URL = "https://www.openslr.org/resources/12/test-clean.tar.gz"
SPLIT = "test-clean"

DEFAULT_MODELS = ["tiny", "base", "small", "medium", "large-v3"]
REALTIME_MODELS = ["tiny", "base"]


class Progress:
    """Writes results/progress.json; the only interface to the progress reader."""

    def __init__(self, stages):
        self.path = RESULTS / "progress.json"
        self.state = {"started": time.time(), "stages": stages, "current": None}
        self._last = 0.0
        # preprocess advances from worker threads
        self._lock = threading.RLock()
        self.flush(force=True)

    def stage(self, name):
        return next(s for s in self.state["stages"] if s["name"] == name)

    def begin(self, name, total=None, done=0, status="running"):
        s = self.stage(name)
        s.update(status=status, done=done, done_at_start=done, started=time.time())
        if total is not None:
            s["total"] = total
        self.state["current"] = name
        self.flush(force=True)

    def status(self, name, status):
        self.stage(name)["status"] = status
        self.flush(force=True)

    def advance(self, name, n=1):
        with self._lock:
            self.stage(name)["done"] += n
            self.flush()

    def finish(self, name, **extra):
        s = self.stage(name)
        s.update(status="done", finished=time.time(), **extra)
        self.flush(force=True)

    def flush(self, force=False):
        with self._lock:
            now = time.time()
            if not force and now - self._last < 1.0:
                return
            self._last = now
            self.state["updated"] = now
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, indent=1))
            tmp.replace(self.path)


class VramSampler:
    """Peak GPU memory above the pre-load baseline, sampled with nvidia-smi."""

    def __init__(self):
        self.baseline = self._used()
        self.peak = self.baseline
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    @staticmethod
    def _used():
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
            ).stdout
            return int(out.split()[0])
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            return 0

    def _run(self):
        while not self._stop.wait(0.5):
            self.peak = max(self.peak, self._used())

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()

    @property
    def peak_mb(self):
        return self.peak - self.baseline


# Data

def download(progress):
    tar_path = DATA / f"{SPLIT}.tar.gz"
    split_dir = DATA / "LibriSpeech" / SPLIT
    if split_dir.is_dir():
        progress.finish("download")
        progress.finish("extract")
        return split_dir

    DATA.mkdir(parents=True, exist_ok=True)
    if not tar_path.exists():
        part = tar_path.with_suffix(".part")
        with urllib.request.urlopen(URL, timeout=60) as resp:
            total = -(-int(resp.headers.get("Content-Length", 0)) // 2**20)  # ceil
            progress.begin("download", total=total)
            with open(part, "wb") as f:
                while block := resp.read(2**20):
                    f.write(block)
                    progress.advance("download")
        part.replace(tar_path)
    progress.finish("download")

    with tarfile.open(tar_path) as tar:
        members = tar.getmembers()
        progress.begin("extract", total=len(members))
        for m in members:
            tar.extract(m, DATA, filter="data")
            progress.advance("extract")
    progress.finish("extract")
    return split_dir


def load_utterances(split_dir, limit=None):
    utts = []
    for trans in sorted(split_dir.glob("*/*/*.trans.txt")):
        for line in trans.read_text().splitlines():
            uid, text = line.split(" ", 1)
            utts.append({"id": uid, "ref": text, "flac": str(trans.parent / f"{uid}.flac")})
    return utts[:limit] if limit else utts


def prepare(utts, progress):
    """Run every utterance through the repo's prepared_audio once and keep the
    output, so each model's loudnorm run measures the same audio."""
    out_dir = DATA / "prepared" / SPLIT
    out_dir.mkdir(parents=True, exist_ok=True)
    todo = [u for u in utts if not (out_dir / f"{u['id']}.wav").exists()]
    progress.begin("preprocess", total=len(utts), done=len(utts) - len(todo))

    def one(u):
        t0 = time.perf_counter()
        with prepared_audio(u["flac"]) as wav:
            shutil.copy(wav, out_dir / f"{u['id']}.wav")
        progress.advance("preprocess")
        return time.perf_counter() - t0

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        per_file = list(pool.map(one, todo))
    progress.finish(
        "preprocess",
        wall_s=round(time.perf_counter() - t0, 1),
        mean_per_file_s=round(float(np.mean(per_file)), 3) if per_file else None,
    )
    for u in utts:
        u["wav"] = str(out_dir / f"{u['id']}.wav")
        with wave.open(u["wav"]) as w:
            u["duration"] = w.getnframes() / w.getframerate()


# Runs

def read_wav(path):
    with wave.open(path) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0


def transcribe_file(model, u, variant):
    audio = u["wav"] if variant == "loudnorm" else u["flac"]
    segments, _ = transcriber.transcribe_audio(
        model, audio, fast_mode=False, language="en", on_progress=lambda *_: None
    )
    return " ".join(s.text.strip() for s in segments)


def transcribe_realtime(model, u, _variant):
    # Streams the raw decoded audio in 0.1 s blocks, as a live source would.
    from faster_whisper.audio import decode_audio

    audio = decode_audio(u["flac"], sampling_rate=16000)
    rt = RealtimeTranscriber(language="en")
    rt._model = model
    chunker = SpeechChunker()
    chunks = []
    for i in range(0, len(audio), 1600):
        chunks += chunker.feed(audio[i:i + 1600])
    tail = chunker.flush()
    if tail is not None:
        chunks.append(tail)
    for chunk in chunks:
        rt._transcribe_chunk(model, chunk)
    return rt.get_full_transcript()


def run(name, model_size, variant, fn, utts, progress):
    out = RESULTS / f"{name.replace('/', '_')}.jsonl"
    done_ids = set()
    if out.exists():
        done_ids = {json.loads(l)["id"] for l in out.read_text().splitlines() if l.strip()}
    todo = [u for u in utts if u["id"] not in done_ids]

    progress.begin(name, total=len(utts), done=len(utts) - len(todo), status="loading model")
    transcriber._model_cache.clear()
    gc.collect()

    with VramSampler() as vram:
        t_load = time.perf_counter()
        model = transcriber.load_model(model_size, "cuda", "float16")
        load_s = time.perf_counter() - t_load
        progress.begin(name, total=len(utts), done=len(utts) - len(todo))

        with open(out, "a") as f:
            for u in todo:
                t0 = time.perf_counter()
                hyp = fn(model, u, variant)
                elapsed = time.perf_counter() - t0
                f.write(json.dumps({
                    "id": u["id"], "hyp": hyp, "seconds": round(elapsed, 4),
                    "duration": round(u["duration"], 3),
                }) + "\n")
                f.flush()
                progress.advance(name)

    progress.finish(name, load_s=round(load_s, 1), peak_vram_mb=vram.peak_mb)
    del model
    transcriber._model_cache.clear()
    gc.collect()


def score(runs, utts):
    import jiwer
    from whisper_normalizer.english import EnglishTextNormalizer

    norm = EnglishTextNormalizer()
    refs = {u["id"]: norm(u["ref"]) for u in utts}
    progress_state = json.loads((RESULTS / "progress.json").read_text())
    stages = {s["name"]: s for s in progress_state["stages"]}

    rows = []
    for name, *_ in runs:
        path = RESULTS / f"{name.replace('/', '_')}.jsonl"
        recs = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
        recs = [r for r in recs if r["id"] in refs]
        m = jiwer.process_words([refs[r["id"]] for r in recs], [norm(r["hyp"]) for r in recs])
        audio_s = sum(r["duration"] for r in recs)
        compute_s = sum(r["seconds"] for r in recs)
        rows.append({
            "run": name,
            "utterances": len(recs),
            "wer_pct": round(100 * m.wer, 2),
            "sub_pct": round(100 * m.substitutions / max(1, m.substitutions + m.deletions + m.hits), 2),
            "del_pct": round(100 * m.deletions / max(1, m.substitutions + m.deletions + m.hits), 2),
            "ins_pct": round(100 * m.insertions / max(1, m.substitutions + m.deletions + m.hits), 2),
            "audio_h": round(audio_s / 3600, 2),
            "compute_min": round(compute_s / 60, 1),
            "speed_x_realtime": round(audio_s / compute_s, 1),
            "peak_vram_mb": stages.get(name, {}).get("peak_vram_mb"),
            "load_s": stages.get(name, {}).get("load_s"),
        })
    return rows


def versions():
    import importlib.metadata as md

    pkgs = ["faster-whisper", "ctranslate2", "jiwer", "whisper-normalizer", "av"]
    v = {p: md.version(p) for p in pkgs}
    v["ffmpeg"] = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.split("\n")[0]
    v["gpu"] = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
        capture_output=True, text=True,
    ).stdout.strip()
    return v


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    ap.add_argument("--realtime-models", nargs="*", default=REALTIME_MODELS)
    ap.add_argument("--limit", type=int, default=None, help="Only the first N utterances (smoke test)")
    args = ap.parse_args()

    RESULTS.mkdir(parents=True, exist_ok=True)
    runs = []
    for m in args.models:
        runs.append((f"file/{m}/loudnorm", m, "loudnorm", transcribe_file))
        runs.append((f"file/{m}/raw", m, "raw", transcribe_file))
    for m in args.realtime_models:
        runs.append((f"realtime/{m}", m, "raw", transcribe_realtime))

    stages = [{"name": n, "status": "pending", "done": 0, "total": None}
              for n in ["download", "extract", "preprocess"] + [r[0] for r in runs]]
    for s in stages:
        s["unit"] = "MB" if s["name"] == "download" else ("files" if s["name"] == "extract" else "utt")
    progress = Progress(stages)

    split_dir = download(progress)
    utts = load_utterances(split_dir, args.limit)
    prepare(utts, progress)

    for name, model_size, variant, fn in runs:
        run(name, model_size, variant, fn, utts, progress)

    rows = score(runs, utts)
    summary = {"split": SPLIT, "limit": args.limit, "language": "en", "beam_size_file": 5,
               "normalizer": "whisper-normalizer EnglishTextNormalizer",
               "versions": versions(), "rows": rows}
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=1))
    progress.state["current"] = "complete"
    progress.flush(force=True)

    print(f"\n{'run':26} {'WER%':>6} {'x RT':>6} {'VRAM MB':>8}")
    for r in rows:
        print(f"{r['run']:26} {r['wer_pct']:6.2f} {r['speed_x_realtime']:6.1f} {str(r['peak_vram_mb']):>8}")


if __name__ == "__main__":
    main()
