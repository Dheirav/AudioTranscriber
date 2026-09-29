"""
Backend for the meeting-memory demo (meeting_memory_app.py).

A thin layer over the pieces measured in experiments/decision_trace: transcription with
faster-whisper, bleed removal for per-person recordings (dedup.py), a cross-encoder evidence gate
(rerank.py) and the query-time reader (query.py). Nothing here is new modelling; it wires the
tested pipeline to projects and meetings a person can add to.

Principles carried over from ARCHITECTURE.md: audio is deleted once transcribed; traces are built
on request and marked unreviewed; "not discussed" is decided by the gate before the reader sees
anything; speakers and status come from code, not from the model.
"""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "experiments" / "decision_trace"))

import query  # noqa: E402
from ami import DialogueAct, Meeting  # noqa: E402

STORE = ROOT / "demo_data" / "projects"
OLLAMA = "http://localhost:11434"
READER = "qwen2.5:7b"
GATE = -5.0            # chosen on AMI dev; see RESULTS.md round 3
BLEED_MARGIN_DB = 3.0  # chosen on AMI dev; see RESULTS.md part B


# Projects and meetings

def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "project"


def list_projects():
    STORE.mkdir(parents=True, exist_ok=True)
    return sorted(p.name for p in STORE.iterdir() if p.is_dir())


def create_project(name):
    path = STORE / slug(name)
    (path / "meetings").mkdir(parents=True, exist_ok=True)
    return path.name


def list_meetings(project):
    folder = STORE / project / "meetings"
    metas = [json.loads(f.read_text()) for f in sorted(folder.glob("*.json"))] if folder.exists() else []
    return sorted(metas, key=lambda m: (m["date"], m["title"]))


def save_meeting(project, title, date, segments, source):
    folder = STORE / project / "meetings"
    folder.mkdir(parents=True, exist_ok=True)
    meeting_id = f"{date}-{slug(title)}"[:60]
    record = {"id": meeting_id, "title": title, "date": date, "source": source,
              "segments": segments, "draft_decisions": None}
    (folder / f"{meeting_id}.json").write_text(json.dumps(record, indent=0))
    return meeting_id


def update_meeting(project, meeting_id, **fields):
    path = STORE / project / "meetings" / f"{meeting_id}.json"
    record = json.loads(path.read_text())
    record.update(fields)
    path.write_text(json.dumps(record, indent=0))


def as_meeting(record):
    acts = [DialogueAct(s["id"], s["speaker"], s["start"], s["end"], s["text"]) for s in record["segments"]]
    acts.sort(key=lambda a: (a.start, a.id))
    return Meeting(record["id"], acts)


def import_ami_example(series="ES2004"):
    """The four-meeting AMI test series, from our own bleed-cleaned transcription (part B)."""
    import datetime as dt
    src = ROOT / "experiments" / "decision_trace" / "results" / "asr_dedup"
    if not src.exists():
        raise FileNotFoundError("run experiments/decision_trace/asr.py and dedup.py first")
    project = create_project(f"AMI {series} remote control design")
    names = {"a": "Kick-off", "b": "Functional design", "c": "Conceptual design", "d": "Detailed design"}
    start = dt.date(2026, 9, 1)
    for k, letter in enumerate("abcd"):
        segs = json.loads((src / f"{series}{letter}.json").read_text())
        segs = [{k2: s[k2] for k2 in ("id", "speaker", "start", "end", "text")} for s in segs]
        save_meeting(project, f"{names[letter]} ({series}{letter})",
                     (start + dt.timedelta(days=7 * k)).isoformat(), segs, "AMI corpus, our transcription")
    return project


# GPU hand-off: an 8 GB card cannot hold the 7B reader, the reranker and Whisper at once

def unload_reader():
    body = json.dumps({"model": READER, "keep_alive": 0}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(f"{OLLAMA}/api/generate", body,
                                                      {"Content-Type": "application/json"}), timeout=60).read()
    except OSError:
        pass


# Adding a meeting from audio

def _to_wav(src, dst, normalise):
    """16 kHz mono WAV. Per-person files skip loudness normalisation: the bleed check compares
    loudness between channels, and normalising would equalise exactly that."""
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "16000"]
    if normalise:
        cmd += ["-af", "loudnorm"]
    subprocess.run(cmd + [str(dst)], check=True)


def _energy_db(path, start, end):
    with wave.open(str(path)) as w:
        rate = w.getframerate()
        a = max(0, int(start * rate))
        n = max(1, min(int((end - start) * rate), w.getnframes() - a))
        w.setpos(min(a, w.getnframes() - 1))
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32)
    return float(10 * np.log10(np.mean(x * x) + 1e-6)) if len(x) else -120.0


def transcribe_meeting(files, on_progress=None):
    """files: list of (speaker_name, path). One file is a single mixed recording; several files are
    one per person, with bleed removed. Audio is converted into a temporary folder and deleted."""
    from transcriber import load_model, transcribe_audio
    unload_reader()
    model = load_model("small", "cuda", "float16")
    per_person = len(files) > 1
    segments = []
    with tempfile.TemporaryDirectory(prefix="meeting_memory_") as tmp:
        wavs = {}
        for k, (speaker, path) in enumerate(files):
            wav = Path(tmp) / f"{k}.wav"
            _to_wav(path, wav, normalise=not per_person)
            wavs[speaker] = wav
        for k, (speaker, wav) in enumerate(wavs.items()):
            if on_progress:
                on_progress(k, len(wavs), speaker)
            segs, _ = transcribe_audio(model, wav, fast_mode=False, language="en", on_progress=lambda *_: None)
            for i, s in enumerate(segs):
                if s.text.strip():
                    segments.append({"id": f"{slug(speaker)}.{i}", "speaker": speaker,
                                     "start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
        if per_person:
            kept = []
            for s in segments:
                e = {spk: _energy_db(w, s["start"], s["end"]) for spk, w in wavs.items()}
                if e[s["speaker"]] >= max(v for k2, v in e.items() if k2 != s["speaker"]) - BLEED_MARGIN_DB:
                    kept.append(s)
            segments = kept
    segments.sort(key=lambda s: (s["start"], s["id"]))
    return segments


# Asking

@dataclass
class Answer:
    question: str
    found: bool
    gate_score: float
    meetings_searched: list
    events: list
    seconds: float


def _index(project, meetings):
    key = hashlib.sha1(json.dumps([(m.id, len(m.acts)) for m in meetings]).encode()).hexdigest()[:12]
    cache = STORE / project / f"index.{key}.npy"
    return query.SeriesIndex.from_meetings(project, meetings, cache)


def ask(project, question):
    t0 = time.time()
    records = list_meetings(project)
    meetings = [as_meeting(r) for r in records]
    titles = {r["id"]: (r["title"], r["date"]) for r in records}
    index = _index(project, meetings)

    # Evidence gate first, with the reader unloaded so the reranker fits on the GPU.
    import torch
    import rerank
    unload_reader()
    rr = rerank.Reranker()
    cands = rerank.fused_candidates(index, question)
    texts = [index.windows[i]["text"] for ids in cands.values() for i in ids]
    gate_score = max(rr.score(question, texts)) if texts else -99.0
    del rr
    torch.cuda.empty_cache()
    searched = [titles[m.id][0] for m in meetings]
    if gate_score < GATE:
        return Answer(question, False, round(gate_score, 2), searched, [], round(time.time() - t0, 1))

    result = query.trace(index, question)
    by_id = {m.id: m for m in meetings}
    events = []
    for e in result["events"]:
        m = by_id[e["meeting"]]
        cited = [a for a in m.acts if a.id in set(e["evidence_acts"])]
        title, date = titles[e["meeting"]]
        events.append({
            "meeting": title, "date": date, "time": e["time"],
            "speakers": sorted({a.speaker for a in cited}),
            "status": query.status_from_code(m, cited),
            "statement": e["statement"], "quote": e["quote"],
            "lines": [f"{a.speaker}: {a.text}" for a in cited],
        })
    return Answer(question, bool(events), round(gate_score, 2), searched, events, round(time.time() - t0, 1))


def draft_decisions(project, meeting_id):
    """The part-A extraction, stored as an unreviewed draft for a person to approve or reject."""
    import run
    record = json.loads((STORE / project / "meetings" / f"{meeting_id}.json").read_text())
    extraction = run.extract_meeting(as_meeting(record))
    drafts = [{"statement": d["statement"], "time": d["time"], "status": "unreviewed"}
              for d in extraction["decisions"]]
    update_meeting(project, meeting_id, draft_decisions=drafts)
    return drafts
