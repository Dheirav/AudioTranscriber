"""
Query-time decision tracing over stored transcripts (the architecture in ARCHITECTURE.md).

Nothing is traced when a meeting is recorded. When someone asks a question, this:
  1. retrieves passages from the project's meetings with hybrid search (BM25 plus
     nomic-embed-text embeddings, fused by reciprocal rank), best few per meeting;
  2. reads each meeting's passages in date order and records events that answer
     the question, each citing line ids and quoting the transcript;
  3. drops any event whose citations or quote do not match the transcript;
  4. orders the surviving events by meeting and timestamp in code.

Scoring is mechanical against traces_gold.py: a gold step counts as found when an
event cites one of its supporting lines (exact) or a line within 60 s (near).
No model judges anything.

Usage:
    venv/bin/python experiments/decision_trace/query.py --split dev --model qwen2.5:7b
    ./tools/bench_progress.sh --file experiments/decision_trace/results/query/dev/progress.json --watch
"""

import argparse
import json
import math
import re
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ami import series_meetings, short_id_map  # noqa: E402
from run import Progress, TruncatedOutput, chat as _chat  # noqa: E402
import run  # noqa: E402
from traces_gold import TRACES  # noqa: E402

OLLAMA = "http://localhost:11434"
EMBED_MODEL = "nomic-embed-text"
WINDOW, STRIDE = 8, 4          # dialogue acts per retrieval window, and step between windows
PER_MEETING = 15              # windows kept per meeting; 3 reached only 34% of gold passages on dev, 15 reached 69%
CONTEXT = 2                    # extra acts shown either side of a retrieved window
READER_VERSION = "r4"
# Events whose statement is less similar than this to the question are treated as off-topic.
# Chosen on dev (see RESULTS_QUERY.md); None keeps every verified event.
RELEVANCE_THRESHOLD = 0.6  # dev: trims off-topic events with no loss of gold steps; cannot catch confident false answers

READ_SYSTEM = """You help trace how a project team reached its decisions. You are given a question
and passages from ONE meeting of the project, with line ids like d42.

Record every event in these passages that helps answer the question: something proposed, agreed,
changed, rejected or deferred about the topic asked. For each event give:
- type: "proposed", "agreed", "changed", "rejected" or "deferred"
- statement: one self-contained sentence saying what happened
- evidence: the ids of the lines it rests on (at most 4), only ids that appear in the passages
- quote: a short verbatim quote copied exactly from one of those lines

If the passages do not discuss the topic of the question, return an empty list. Do not use
knowledge from outside the passages and do not guess."""

READ_SCHEMA = {
    "type": "object",
    "properties": {"events": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": ["proposed", "agreed", "changed", "rejected", "deferred"]},
            "statement": {"type": "string"},
            "evidence": {"type": "array", "items": {"type": "string"}},
            "quote": {"type": "string"},
        },
        "required": ["type", "statement", "evidence", "quote"]}}},
    "required": ["events"],
}

RELEVANCE_SYSTEM = """You check whether an event from a meeting is about the topic of a question.
Answer true only if the event is about the specific thing the question asks about (the same
feature, component, material, target or decision), not merely another decision about the product."""

RELEVANCE_SCHEMA = {"type": "object", "properties": {"relevant": {"type": "boolean"}}, "required": ["relevant"]}

TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text):
    return TOKEN.findall(text.lower())


def embed(texts, kind):
    """nomic-embed-text wants a task prefix on every input."""
    prefix = "search_document: " if kind == "doc" else "search_query: "
    out = []
    for i in range(0, len(texts), 64):
        body = json.dumps({"model": EMBED_MODEL, "input": [prefix + t for t in texts[i:i + 64]]}).encode()
        req = urllib.request.Request(f"{OLLAMA}/api/embed", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as resp:
            out += json.load(resp)["embeddings"]
    v = np.array(out, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


class SeriesIndex:
    """Windows over one project's meetings, searchable by BM25 and by embedding."""

    def __init__(self, series, cache_dir):
        self.meetings = series_meetings(series)
        self.ids = {m.id: short_id_map(m) for m in self.meetings}
        self.windows = []
        for pos, m in enumerate(self.meetings, start=1):
            acts = m.acts
            for start in range(0, len(acts), STRIDE):
                span = acts[start:start + WINDOW]
                if not span:
                    break
                header = f"Project {series}, meeting {pos} of {len(self.meetings)} ({m.id})."
                body = " ".join(f"{a.speaker}: {a.text}" for a in span)
                self.windows.append({"meeting": m.id, "start": start, "end": start + len(span),
                                     "text": header + " " + body, "tokens": tokens(body)})
                if start + WINDOW >= len(acts):
                    break
        cache = cache_dir / f"{series}.emb.npy"
        if cache.exists():
            self.vectors = np.load(cache)
        else:
            self.vectors = embed([w["text"] for w in self.windows], "doc")
            np.save(cache, self.vectors)
        self.df = Counter(t for w in self.windows for t in set(w["tokens"]))
        self.avg_len = sum(len(w["tokens"]) for w in self.windows) / len(self.windows)

    def bm25(self, query, k1=1.5, b=0.75):
        q = tokens(query)
        n = len(self.windows)
        scores = np.zeros(n)
        for i, w in enumerate(self.windows):
            tf = Counter(w["tokens"])
            for t in q:
                if t in tf:
                    idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                    scores[i] += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(w["tokens"]) / self.avg_len))
        return scores

    def search(self, question):
        """Reciprocal rank fusion of BM25 and dense ranks, then the best windows per meeting."""
        dense = self.vectors @ embed([question], "query")[0]
        sparse = self.bm25(question)
        fused = np.zeros(len(self.windows))
        for scores in (dense, sparse):
            for rank, i in enumerate(np.argsort(-scores)):
                fused[i] += 1.0 / (60 + rank)
        picked = {}
        for i in np.argsort(-fused):
            m = self.windows[i]["meeting"]
            if len(picked.setdefault(m, [])) < PER_MEETING:
                picked[m].append(i)
        return picked


def read_meeting(index, meeting, window_ids):
    """Return passages text and the set of act ids shown, merging overlapping windows."""
    acts = meeting.acts
    shown = set()
    for i in window_ids:
        w = index.windows[i]
        shown.update(range(max(0, w["start"] - CONTEXT), min(len(acts), w["end"] + CONTEXT)))
    ids = index.ids[meeting.id]
    lines, prev = [], None
    for k in sorted(shown):
        if prev is not None and k != prev + 1:
            lines.append("...")
        a = acts[k]
        mm, ss = divmod(int(a.start), 60)
        lines.append(f"[{ids[a.id]} {mm:02d}:{ss:02d}] {a.speaker}: {a.text}")
        prev = k
    return "\n".join(lines), {ids[acts[k].id] for k in shown}


def quote_ok(quote, cited_texts):
    """The quote must be (nearly) verbatim from the cited lines: 80% of its words present."""
    q = tokens(quote)
    if not q:
        return False
    pool = Counter(t for text in cited_texts for t in tokens(text))
    hit = sum(min(c, pool[t]) for t, c in Counter(q).items())
    return hit / len(q) >= 0.8


def locate_quote(quote, shown_acts, max_span=3):
    """Find the run of up to max_span consecutive shown lines that contains the quote.

    The model's quotes are usually verbatim while its line ids are often off by a line or
    two, so the citation is taken from where the quote actually is, computed here rather
    than trusted from the model. Returns the acts, or None if no run matches well enough.
    """
    best, best_score = None, 0.0
    for i in range(len(shown_acts)):
        for j in range(i + 1, min(i + max_span, len(shown_acts)) + 1):
            span = shown_acts[i:j]
            if quote_ok(quote, [a.text for a in span]):
                score = len(span)  # prefer the shortest run that contains it
                if best is None or score < best_score:
                    best, best_score = span, score
    return best


def relevant(question, statement):
    try:
        return bool(_chat(RELEVANCE_SYSTEM, f"QUESTION: {question}\nEVENT: {statement}",
                          RELEVANCE_SCHEMA, num_predict=20)["relevant"])
    except TruncatedOutput:
        return False


def trace(index, question):
    picked = index.search(question)
    events, dropped, off_topic, retrieved_acts = [], 0, 0, set()
    for pos, m in enumerate(index.meetings):
        if m.id not in picked:
            continue
        passages, shown = read_meeting(index, m, picked[m.id])
        back = {v: k for k, v in index.ids[m.id].items()}
        retrieved_acts.update(back[s] for s in shown)
        user = f"QUESTION: {question}\n\nMEETING {pos + 1} of {len(index.meetings)} ({m.id}):\n{passages}"
        try:
            found = _chat(READ_SYSTEM, user, READ_SCHEMA, num_predict=1024)["events"]
        except TruncatedOutput:
            found = []
            dropped += 1
        act_by_short = {index.ids[m.id][a.id]: a for a in m.acts}
        shown_acts = [a for a in m.acts if index.ids[m.id][a.id] in shown]
        for e in found:
            # Verifier: the quote must be (nearly) verbatim transcript text among the lines
            # shown, and the citation is wherever it actually is.
            cited = locate_quote(e.get("quote", ""), shown_acts)
            if not cited:
                dropped += 1
                continue
            # r3 asked the 7B model a yes/no relevance question; it discarded too many real
            # events, so relevance is now an embedding similarity, thresholded at scoring time.
            ev = [index.ids[m.id][a.id] for a in cited]
            events.append({"meeting": m.id, "position": pos, "type": e["type"],
                           "statement": e["statement"].strip(), "quote": e["quote"],
                           "evidence": ev, "evidence_acts": [a.id for a in cited],
                           "time": min(a.start for a in cited)})
    if events:
        qv = embed([question], "query")[0]
        for e, v in zip(events, embed([e["statement"] for e in events], "doc")):
            e["relevance"] = round(float(v @ qv), 4)
    events.sort(key=lambda e: (e["position"], e["time"]))  # order comes from timestamps, not the model
    return {"events": events, "dropped": dropped, "off_topic": off_topic,
            "retrieved_acts": sorted(retrieved_acts), "not_found": not events}


def apply_threshold(results, threshold):
    if threshold is None:
        return results
    out = {}
    for tid, r in results.items():
        kept = [e for e in r["events"] if e.get("relevance", 1.0) >= threshold]
        out[tid] = {**r, "events": kept, "not_found": not kept}
    return out


def score(split, results):
    gold_meetings = {}
    per = {"trace": [], "lookup": [], "not_found": []}
    for tid, series, kind, question, steps in TRACES[split]:
        if series not in gold_meetings:
            gold_meetings[series] = {m.id: m for m in series_meetings(series)}
        ms = gold_meetings[series]
        r = results[tid]
        start = {a.id: a.start for m in ms.values() for a in m.acts}
        row = {"id": tid, "kind": kind, "events": len(r["events"]), "dropped": r["dropped"],
               "said_not_found": r["not_found"]}
        if kind != "not_found":
            scorable = [(m, i) for m, i in steps if ms[m].gold[i - 1]["acts"]]
            row["steps"] = len(steps)
            row["scorable_steps"] = len(scorable)
            retrieved = set(r["retrieved_acts"])
            exact = near = got_retrieved = 0
            matched_events = set()
            for m, i in scorable:
                g = ms[m].gold[i - 1]["acts"]
                got_retrieved += bool(g & retrieved)
                hit_exact = [k for k, e in enumerate(r["events"]) if e["meeting"] == m and set(e["evidence_acts"]) & g]
                hit_near = [k for k, e in enumerate(r["events"]) if e["meeting"] == m and any(
                    abs(start[x] - start[y]) <= 60 for x in e["evidence_acts"] for y in g if y in start)]
                exact += bool(hit_exact)
                near += bool(hit_near)
                matched_events.update(hit_near)
            row.update(retrieved=got_retrieved, found_exact=exact, found_near=near,
                       events_on_gold=len(matched_events))
        per[kind].append(row)

    def agg(rows):
        s = lambda k: sum(r.get(k, 0) for r in rows)
        out = {"n": len(rows)}
        if rows and "scorable_steps" in rows[0]:
            steps = s("scorable_steps")
            out.update(
                gold_steps=s("steps"), scorable_steps=steps,
                retrieval_recall=round(s("retrieved") / steps, 3) if steps else None,
                step_recall_exact=round(s("found_exact") / steps, 3) if steps else None,
                step_recall_near=round(s("found_near") / steps, 3) if steps else None,
                events=s("events"),
                events_on_gold_near=round(s("events_on_gold") / s("events"), 3) if s("events") else None,
                complete_traces_near=sum(r["found_near"] == r["scorable_steps"] > 0 for r in rows),
                wrongly_not_found=sum(r["said_not_found"] for r in rows))
        else:
            out.update(correctly_not_found=sum(r["said_not_found"] for r in rows))
        out["dropped_by_verifier"] = s("dropped")
        return out

    return {k: agg(v) for k, v in per.items()}, per


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--num-ctx", type=int, default=8192)
    args = ap.parse_args()
    run.MODEL, run.NUM_CTX = args.model, args.num_ctx

    tag = f"{args.model.replace(':', '_')}.{READER_VERSION}"
    out_dir = HERE / "results" / "query" / args.split
    (out_dir / "traces").mkdir(parents=True, exist_ok=True)
    cache_dir = HERE / "results" / "query" / "index"
    cache_dir.mkdir(parents=True, exist_ok=True)

    todo = TRACES[args.split]
    progress = Progress(out_dir / "progress.json", [("index", len({t[1] for t in todo}), "series"),
                                                     ("trace", len(todo), "q")])
    progress.begin("index")
    indexes = {}
    for series in dict.fromkeys(t[1] for t in todo):
        indexes[series] = SeriesIndex(series, cache_dir)
        progress.advance("index")
    progress.finish("index")

    results = {}
    cached = lambda tid: out_dir / "traces" / f"{tid}.{tag}.json"
    progress.begin("trace", done=sum(cached(t[0]).exists() for t in todo))
    for tid, series, kind, question, _ in todo:
        if cached(tid).exists():
            results[tid] = json.loads(cached(tid).read_text())
            continue
        t0 = time.time()
        r = trace(indexes[series], question)
        r.update(question=question, series=series, seconds=round(time.time() - t0, 1))
        cached(tid).write_text(json.dumps(r, indent=1))
        results[tid] = r
        progress.advance("trace")
    progress.finish("trace")

    summary, rows = score(args.split, apply_threshold(results, RELEVANCE_THRESHOLD))
    summary["relevance_threshold"] = RELEVANCE_THRESHOLD
    summary.update(model=args.model, reader=READER_VERSION, split=args.split,
                   seconds_per_question=round(sum(r["seconds"] for r in results.values()) / len(results), 1))
    (out_dir / f"metrics.{tag}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    progress.state["current"] = "complete"
    progress.flush()
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
