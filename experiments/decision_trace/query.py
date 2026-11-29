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
READER_VERSION = "r5"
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

# r6: same reader as r4, with rules on how statements are written. On dev a third of r4's events
# were not supported by their own lines, mostly "the team agreed/decided" where one person had only
# proposed something, plus wrong speakers and details that were not in the lines.
READ_SYSTEM_R6 = READ_SYSTEM + """

How to write each statement:
- Report what the lines say, as speech: "C proposed ...", "B said ...", "A and D agreed that ...".
- Name speakers only by the letter shown on the line they spoke.
- Keep specifics exactly as the lines give them; do not add details that are not in the lines.
- Do not write that the team or group agreed, decided, deferred or changed something unless the
  lines themselves show several people agreeing or someone saying it was decided. Whether it was
  agreed is worked out separately from the transcript."""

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

# r5: quote first. The model only points at lines and copies a quote; it writes no statement,
# so it cannot attach a real quote to an invented claim (attribute-first, ACL 2024).
QUOTE_SYSTEM = """You help trace how a project team reached its decisions. You are given a question
and passages from ONE meeting of the project, with line ids like d42.

Find every place in these passages where the topic of the question is discussed: something
proposed, agreed, changed, rejected or deferred about it. For each, return:
- evidence: the ids of the lines (at most 4), only ids that appear in the passages
- quote: a short quote copied exactly, word for word, from those lines
- type: "proposed", "agreed", "changed", "rejected" or "deferred"

If the topic of the question is not discussed in these passages, return an empty list.
It is normal for most meetings to contain nothing about a given topic."""

QUOTE_SCHEMA = {
    "type": "object",
    "properties": {"events": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "evidence": {"type": "array", "items": {"type": "string"}},
            "quote": {"type": "string"},
            "type": {"type": "string", "enum": ["proposed", "agreed", "changed", "rejected", "deferred"]},
        },
        "required": ["evidence", "quote", "type"]}}},
    "required": ["events"],
}

# The statement is written in a separate call that sees only the located lines, so it can only
# describe what those lines say (factored verification, CoVe).
STATEMENT_SYSTEM = """Write one sentence saying what these meeting lines show, as it relates to the
question. Use only what the lines say. If they do not say anything about the question's topic,
say plainly what they are about instead. Also say whether the lines address the question's
topic. Return JSON {"statement": "...", "addresses_question": true or false}."""

STATEMENT_SCHEMA = {"type": "object",
                    "properties": {"statement": {"type": "string"}, "addresses_question": {"type": "boolean"}},
                    "required": ["statement", "addresses_question"]}

# Agreement words used to decide "agreed" in code: a different speaker must say one of these
# within AGREE_WINDOW turns after the cited lines. Crude, but it is checkable and it does not
# ask the model, which marked over 90 percent of events "agreed" in part A.
# Everyone in AMI says "yeah" and "okay" constantly, so a bare "yeah" from one person is not
# agreement: it takes a strong cue, or two different people using a weak one.
STRONG_AGREE = re.compile(r"\b(agreed|agree|let's go|lets go|go for it|go with|sounds good|that's it|"
                          r"definitely|exactly|fine by me|good idea|settled|decided)\b", re.I)
WEAK_AGREE = re.compile(r"\b(yes|yeah|yep|okay|ok|sure|fine|good|right)\b", re.I)
AGREE_WINDOW = 6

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

    def __init__(self, series, cache_dir, transcript="human"):
        if transcript != "human":
            from asr import load_asr_meeting, meeting_ids
            self.meetings = [load_asr_meeting(m, transcript) for m in meeting_ids([series])]
        else:
            self.meetings = series_meetings(series)
        cache = cache_dir / (f"{series}.emb.npy" if transcript == "human" else f"{series}.{transcript}.emb.npy")
        self._build(series, cache)

    @classmethod
    def from_meetings(cls, name, meetings, cache_path):
        """An index over any list of meetings (the demo app's projects), not only AMI series."""
        index = cls.__new__(cls)
        index.meetings = list(meetings)
        index._build(name, cache_path)
        return index

    def _build(self, series, cache):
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

    def search(self, question, with_scores=False):
        """Reciprocal rank fusion of BM25 and dense ranks, then the best windows per meeting.

        Fusion keeps only ranks, which throws away the absolute score that could say "nothing
        here is relevant", so with_scores also returns the raw maxima for an evidence gate.
        """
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
        if not with_scores:
            return picked
        top_dense = np.sort(dense)[::-1]
        return picked, {"dense_max": round(float(top_dense[0]), 4),
                        "dense_top3": round(float(top_dense[:3].mean()), 4),
                        "bm25_max": round(float(sparse.max()), 4)}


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


def agreement_from_code(meeting, cited):
    """('agreed', who) if someone other than the cited speakers agrees within the next few turns:
    one strong cue, or weak cues from two people. Otherwise ('stated', [])."""
    pos = {a.id: k for k, a in enumerate(meeting.acts)}
    last = max(pos[a.id] for a in cited)
    speakers = {a.speaker for a in cited}
    strong, weak = set(), set()
    for a in meeting.acts[last + 1:last + 1 + AGREE_WINDOW]:
        if a.speaker in speakers:
            continue
        if STRONG_AGREE.search(a.text):
            strong.add(a.speaker)
        elif WEAK_AGREE.search(a.text):
            weak.add(a.speaker)
    if strong or len(weak) >= 2:
        return "agreed", sorted(strong | weak)
    return "stated", []


def status_from_code(meeting, cited):
    return agreement_from_code(meeting, cited)[0]


def trace_r5(index, question):
    """Quote first, statement second, status from code, retrieval scores recorded for gating."""
    picked, scores = index.search(question, with_scores=True)
    events, dropped, retrieved_acts = [], 0, set()
    for pos, m in enumerate(index.meetings):
        if m.id not in picked:
            continue
        passages, shown = read_meeting(index, m, picked[m.id])
        back = {v: k for k, v in index.ids[m.id].items()}
        retrieved_acts.update(back[s] for s in shown)
        user = f"QUESTION: {question}\n\nMEETING {pos + 1} of {len(index.meetings)} ({m.id}):\n{passages}"
        try:
            found = _chat(QUOTE_SYSTEM, user, QUOTE_SCHEMA, num_predict=1024)["events"]
        except TruncatedOutput:
            found, dropped = [], dropped + 1
        shown_acts = [a for a in m.acts if index.ids[m.id][a.id] in shown]
        seen = set()
        for e in found:
            cited = locate_quote(e.get("quote", ""), shown_acts)
            if not cited:
                dropped += 1
                continue
            key = tuple(a.id for a in cited)
            if key in seen:
                continue  # the same lines quoted twice
            seen.add(key)
            lines = "\n".join(f"{a.speaker}: {a.text}" for a in cited)
            try:
                written = _chat(STATEMENT_SYSTEM, f"QUESTION: {question}\nLINES:\n{lines}",
                                STATEMENT_SCHEMA, num_predict=160)
                statement = written["statement"].strip()
            except TruncatedOutput:
                dropped += 1
                continue
            events.append({"meeting": m.id, "position": pos, "type": status_from_code(m, cited),
                           "model_type": e.get("type"), "statement": statement, "quote": e["quote"],
                           "addresses_question": bool(written.get("addresses_question")),
                           "speakers": sorted({a.speaker for a in cited}),
                           "evidence": [index.ids[m.id][a.id] for a in cited],
                           "evidence_acts": [a.id for a in cited],
                           "time": min(a.start for a in cited)})
    events.sort(key=lambda e: (e["position"], e["time"]))
    if events:
        qv = embed([question], "query")[0]
        for e, v in zip(events, embed([e["statement"] for e in events], "doc")):
            e["relevance"] = round(float(v @ qv), 4)
    return {"events": events, "dropped": dropped, "retrieved_acts": sorted(retrieved_acts),
            "not_found": not events, "retrieval_scores": scores}


# r7: r4's events, with each statement rewritten in a separate call that sees only that event's
# cited lines. On dev, telling the reader how to write statements (r6) was followed about half the
# time by the 7B model; a factored rewrite cannot describe more than the lines it is given.
REWRITE_SYSTEM = """Rewrite one finding from a meeting so it says only what these transcript lines
show, as reported speech with the speaker letter: "C proposed ...", "B said ...", "A and D agreed
that ...". Keep the specifics exactly as the lines give them. Do not say the team or group agreed,
decided, deferred or changed something unless the lines show several people agreeing or someone
saying it was decided. Return JSON {"statement": "..."}."""

REWRITE_SCHEMA = {"type": "object", "properties": {"statement": {"type": "string"}}, "required": ["statement"]}


def rewrite_statement(question, statement, cited_acts):
    lines = "\n".join(f"{a.speaker}: {a.text}" for a in cited_acts)
    try:
        out = _chat(REWRITE_SYSTEM, f"QUESTION: {question}\nFINDING: {statement}\nLINES:\n{lines}",
                    REWRITE_SCHEMA, num_predict=160)["statement"].strip()
        return out or statement
    except TruncatedOutput:
        return statement


# r8: r7 asked the model who said what, and it named the wrong person in 13 of 76 dev events while
# still adding agreement the lines do not show. Here the model writes only the content, and code
# attaches the speakers of the cited lines and, from agreement_from_code, who agreed.
CONTENT_SYSTEM = """You are given transcript lines from a meeting and a finding drawn from them.
Write what the lines put forward, as one short phrase with the specifics exactly as the lines give
them, e.g. "use a radio signal for the locator instead of infrared". Do not say who said it. Do not
say anyone agreed, decided, rejected or changed anything. Return JSON {"content": "..."}."""

CONTENT_SCHEMA = {"type": "object", "properties": {"content": {"type": "string"}}, "required": ["content"]}


def join_names(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def compose_statement(meeting, cited, content):
    """Speakers and agreement come from the transcript; only the content comes from the model."""
    status, agreed_by = agreement_from_code(meeting, cited)
    said = join_names(sorted({a.speaker for a in cited}))
    tail = f" ({join_names(agreed_by)} agreed)" if status == "agreed" else ""
    return f"{said}: {content.rstrip('.')}{tail}.", status


def restate_content(question, statement, cited_acts):
    lines = "\n".join(f"{a.speaker}: {a.text}" for a in cited_acts)
    try:
        return _chat(CONTENT_SYSTEM, f"QUESTION: {question}\nFINDING: {statement}\nLINES:\n{lines}",
                     CONTENT_SCHEMA, num_predict=120)["content"].strip()
    except TruncatedOutput:
        return ""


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
            system = READ_SYSTEM_R6 if READER_VERSION == "r6" else READ_SYSTEM
            found = _chat(system, user, READ_SCHEMA, num_predict=1024)["events"]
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


def score(split, results, transcript="human"):
    """transcript="asr": gold steps point at human dialogue acts that do not exist in our ASR
    transcript, so a cited ASR segment matches a gold act by time: overlapping it counts as
    exact, and starting within 60 s of it counts as near."""
    gold_meetings = {}
    per = {"trace": [], "lookup": [], "not_found": []}
    for tid, series, kind, question, steps in TRACES[split]:
        if series not in gold_meetings:
            if transcript != "human":
                from asr import load_asr_meeting, meeting_ids
                gold_meetings[series] = {m: load_asr_meeting(m, transcript) for m in meeting_ids([series])}
            else:
                gold_meetings[series] = {m.id: m for m in series_meetings(series)}
        ms = gold_meetings[series]
        r = results[tid]
        start = {a.id: a.start for m in ms.values() for a in m.acts}
        span = {a.id: (a.start, a.end) for m in ms.values() for a in m.acts}
        if transcript != "human":
            for m in ms.values():
                start.update({k: v[0] for k, v in m.gold_times.items()})
                span.update(m.gold_times)

        def overlaps(cited, gold):
            if transcript == "human":
                return bool(set(cited) & gold)
            return any(span[c][0] <= span[g][1] and span[g][0] <= span[c][1]
                       for c in cited for g in gold if c in span and g in span)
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
                got_retrieved += overlaps(retrieved, g)
                hit_exact = [k for k, e in enumerate(r["events"]) if e["meeting"] == m and overlaps(e["evidence_acts"], g)]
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
    global READER_VERSION
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--reader", choices=["r4", "r5", "r6"], default=READER_VERSION)
    ap.add_argument("--transcript", choices=["human", "asr", "asr_dedup"], default="human")
    ap.add_argument("--rep", type=int, default=1,
                    help="repeat number; the reader is not reproducible, so repeats need their own files")
    ap.add_argument("--until", default=None, help="stop cleanly at this IST time, e.g. 04:30")
    ap.add_argument("--gate", type=float, default=None,
                    help="answer only if the best reranker score reaches this (chosen on dev: -5.0)")
    args = ap.parse_args()
    READER_VERSION = args.reader
    run.MODEL, run.NUM_CTX = args.model, args.num_ctx

    tag = f"{args.model.replace(':', '_')}.{READER_VERSION}" + (f".gate{args.gate}" if args.gate is not None else "")
    if args.transcript != "human":
        tag += f".{args.transcript}"
    if args.rep > 1:
        tag += f".rep{args.rep}"
    gate_scores = {}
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
        indexes[series] = SeriesIndex(series, cache_dir, args.transcript)
        progress.advance("index")
    progress.finish("index")

    results = {}
    cached = lambda tid: out_dir / "traces" / f"{tid}.{tag}.json"
    if args.until:
        # Wait for RAM before loading anything heavy (the reranker comes first).
        from asr import Deadline, IST, guard
        import datetime as dt
        hh, mm = map(int, args.until.split(":"))
        deadline = dt.datetime.now(IST).replace(hour=hh, minute=mm, second=0, microsecond=0)
        if deadline < dt.datetime.now(IST) - dt.timedelta(hours=12):
            deadline += dt.timedelta(days=1)
        try:
            guard(deadline, progress, "trace")
        except Deadline:
            print("deadline reached before starting; rerun to resume", flush=True)
            return
    if args.gate is not None:
        # Score every question with the reranker first, then free the GPU before the language
        # model runs: sharing the 8 GB card pushed the 7B model partly onto the CPU and doubled
        # the time per question.
        import torch
        import rerank  # imported here because rerank imports this module
        reranker = rerank.Reranker()
        for tid, series, kind, question, _ in todo:
            if cached(tid).exists():
                continue
            cands = rerank.fused_candidates(indexes[series], question)
            texts = [indexes[series].windows[i]["text"] for ids in cands.values() for i in ids]
            gate_scores[tid] = round(max(reranker.score(question, texts)), 4)
        del reranker
        torch.cuda.empty_cache()
        # Ollama keeps a model loaded with whatever CPU/GPU split it got at load time, so unload it
        # now; the first question then reloads it with the reranker's memory already free.
        body = json.dumps({"model": run.MODEL, "keep_alive": 0}).encode()
        urllib.request.urlopen(urllib.request.Request(f"{OLLAMA}/api/generate", body,
                                                      {"Content-Type": "application/json"}), timeout=60).read()
    progress.begin("trace", done=sum(cached(t[0]).exists() for t in todo))
    for tid, series, kind, question, _ in todo:
        if cached(tid).exists():
            results[tid] = json.loads(cached(tid).read_text())
            continue
        if args.until:
            # Same safeguards as asr.py for the shared overnight machine.
            from asr import Deadline, guard, IST
            import datetime as dt
            hh, mm = map(int, args.until.split(":"))
            deadline = dt.datetime.now(IST).replace(hour=hh, minute=mm, second=0, microsecond=0)
            if deadline < dt.datetime.now(IST) - dt.timedelta(hours=12):
                deadline += dt.timedelta(days=1)
            try:
                guard(deadline, progress, "trace")
            except Deadline:
                print("deadline reached, stopping; rerun to resume", flush=True)
                progress.state["current"] = f"stopped at deadline {args.until} IST; rerun to resume"
                progress.flush()
                return
        t0 = time.time()
        # Evidence gate: a cross-encoder decides whether anything in the project is about the
        # question before the language model sees a single passage.
        gate_score = gate_scores.get(tid)
        if gate_score is not None and gate_score < args.gate:
            r = {"events": [], "dropped": 0, "retrieved_acts": [], "not_found": True, "gated": True}
        else:
            r = (trace_r5 if READER_VERSION == "r5" else trace)(indexes[series], question)
        r["gate_score"] = gate_score
        r.update(question=question, series=series, seconds=round(time.time() - t0, 1))
        cached(tid).write_text(json.dumps(r, indent=1))
        results[tid] = r
        progress.advance("trace")
    progress.finish("trace")

    summary, rows = score(args.split, apply_threshold(results, RELEVANCE_THRESHOLD), args.transcript)
    summary["relevance_threshold"] = RELEVANCE_THRESHOLD
    summary.update(model=args.model, reader=READER_VERSION, split=args.split,
                   seconds_per_question=round(sum(r["seconds"] for r in results.values()) / len(results), 1))
    (out_dir / f"metrics.{tag}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    progress.state["current"] = "complete"
    progress.flush()
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
