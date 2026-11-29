"""
Decision-trace experiment on the AMI meeting corpus, part A (human transcripts).

Stages, all against a local model served by Ollama:
  extract  windows of the transcript -> decisions citing line ids (dN)
  verify   drop any decision whose citations do not exist
  merge    combine duplicates found in overlapping windows
  link     relate each decision to decisions from the series' earlier meetings
  judge    match predictions to AMI's gold decisions, one call per prediction

The same local model judges its own extractions. That biases the scores in an
unknown direction, so the judgements are written out in full and a sample was
checked by hand on the dev split (see RESULTS.md).

Usage:
    venv/bin/python experiments/decision_trace/run.py --split dev
    ./tools/bench_progress.sh --file experiments/decision_trace/results/dev/progress.json --watch
"""

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ami import DEV_SERIES, TEST_SERIES, render, series_meetings, short_id_map  # noqa: E402

OLLAMA = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:7b"
NUM_CTX = 8192
WINDOW_ACTS = 280      # about 4,000 to 5,000 tokens of transcript
OVERLAP_ACTS = 40      # so a decision spanning a boundary is seen whole once
PROMPT_VERSION = "v2"  # overridden by --prompt
JUDGE_VERSION = "j2"

EXTRACT_SYSTEM = """You extract decisions from a section of a meeting transcript.

A decision is something the group commits to: a choice about what they will do, build, or how
the product will be. Suggestions nobody takes up, questions, opinions and status reports are not
decisions.

For each decision return:
- statement: one self-contained sentence, naming the thing decided (no "it", "that", "this").
- status: "agreed" if the group clearly settled it, "tentative" if they lean towards it but
  leave it open, "proposed" if someone suggested it and it was not settled.
- evidence: the ids (like d42) of the lines where it was proposed and where it was settled,
  at most 6. Only use ids that appear in the transcript.

Return an empty list if the section contains no decisions. Do not invent decisions."""

EXTRACT_SYSTEM_V2 = """You extract decisions from a section of a meeting transcript.

A decision is something the group settles and commits to. In a product meeting that includes:
- features the product will have, and features it will NOT have ("no LCD screen", "no stand")
- shape, materials, colours, buttons, power source and other design choices
- who the product is for (target users) and price, cost or sales targets
- how the project itself will proceed ("we will evaluate after production")

These are NOT decisions, and must not be listed as decisions:
- task assignments ("the designer will prepare the next presentation") go in action_items
- the meeting agenda or the overall project ("we are going to make a remote control")
- opinions, questions, and suggestions nobody takes up

If a decision changes during the section (for example a battery is chosen and then replaced by a
dynamo), report only the final version, with evidence from where it was settled.

For each decision return:
- statement: one self-contained sentence naming what was decided (no "it", "that", "this").
- status: "agreed" only if someone other than the proposer accepts it, or the chair confirms it;
  "tentative" if they lean towards it but leave it open; "proposed" if nobody responds.
- evidence: the ids (like d42) of the line where it was proposed and the line where it was
  accepted, at most 6. Only use ids that appear in the transcript.

List every decision in the section. Return empty lists if there are none. Do not invent."""

MERGE_SYSTEM = """You are given decisions extracted from overlapping parts of one meeting.
Group together entries that describe the same decision. Return every index exactly once."""

LINK_SYSTEM = """You are given decisions from earlier meetings of a project, and decisions from
the latest meeting. For each latest decision, say how it relates to earlier ones:
"same" (restates an earlier decision), "refines" (adds detail to one), "reverses" (changes or
overturns one), or "new" (no earlier decision is related). Give the earlier id when not "new"."""

JUDGE_SYSTEM = """You compare one decision extracted by a system with the reference decisions a
human wrote for the same meeting. List the numbers of every reference decision that states the
same choice as the extracted one.

Reference decisions often bundle several choices into one sentence ("the remote will have X, Y
and Z"). The extracted decision matches if it states any one of those choices, even if it is
worded differently or gives more detail. It does not match if it contradicts the reference (for
example "will include" against "will not include"), or if it only concerns the same topic
without the same choice. Return an empty list if nothing matches."""

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {"decisions": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "statement": {"type": "string"},
            "status": {"type": "string", "enum": ["agreed", "tentative", "proposed"]},
            "evidence": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["statement", "status", "evidence"]}}},
    "required": ["decisions"],
}
MERGE_SCHEMA = {
    "type": "object",
    "properties": {"groups": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}},
    "required": ["groups"],
}
LINK_SCHEMA = {
    "type": "object",
    "properties": {"links": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "latest": {"type": "string"},
            "relation": {"type": "string", "enum": ["same", "refines", "reverses", "new"]},
            "earlier": {"type": "string"},
        },
        "required": ["latest", "relation"]}}},
    "required": ["links"],
}
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"matches": {"type": "array", "items": {"type": "integer"}}},
    "required": ["matches"],
}

EXTRACT_SCHEMA_V2 = {
    "type": "object",
    "properties": {
        "decisions": EXTRACT_SCHEMA["properties"]["decisions"],
        "action_items": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["decisions", "action_items"],
}

PROMPTS = {"v1": (EXTRACT_SYSTEM, EXTRACT_SCHEMA), "v2": (EXTRACT_SYSTEM_V2, EXTRACT_SCHEMA_V2)}


def chat(system, user, schema, num_predict=1024):
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": schema,
        "stream": False,
        "options": {"temperature": 0, "seed": 0, "num_ctx": NUM_CTX, "num_predict": num_predict},
    }).encode()
    req = urllib.request.Request(OLLAMA, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        out = json.load(resp)
    try:
        return json.loads(out["message"]["content"])
    except json.JSONDecodeError as e:
        # Usually the output ran into num_predict mid-string; callers decide how to recover.
        raise TruncatedOutput(str(e)) from e


class TruncatedOutput(Exception):
    pass


class Progress:
    """Same progress.json shape as benchmarks/librispeech.py, read by tools/bench_progress.py."""

    def __init__(self, path, stages):
        self.path = path
        self.state = {"started": time.time(), "current": None,
                      "stages": [{"name": n, "status": "pending", "done": 0, "total": t, "unit": u}
                                 for n, t, u in stages]}
        self.flush()

    def _s(self, name):
        return next(s for s in self.state["stages"] if s["name"] == name)

    def begin(self, name, done=0):
        self._s(name).update(status="running", started=time.time(), done=done, done_at_start=done)
        self.state["current"] = name
        self.flush()

    def advance(self, name):
        self._s(name)["done"] += 1
        self.flush()

    def status(self, name, status):
        """Show a stage's state, e.g. "loading model" or "waiting RAM"; the reader prints it."""
        if self._s(name)["status"] != status:
            self._s(name)["status"] = status
            self.flush()

    def finish(self, name):
        self._s(name).update(status="done", finished=time.time())
        self.flush()

    def flush(self):
        self.state["updated"] = time.time()
        # One temp file per thread, so concurrent writers (asr.py's download threads) cannot
        # rename each other's file away mid-write.
        import threading
        tmp = self.path.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(self.state, indent=1))
        tmp.replace(self.path)


def windows(meeting):
    step = WINDOW_ACTS - OVERLAP_ACTS
    for start in range(0, len(meeting.acts), step):
        yield meeting.acts[start:start + WINDOW_ACTS]
        if start + WINDOW_ACTS >= len(meeting.acts):
            break


def extract_meeting(meeting):
    ids = short_id_map(meeting)
    back = {v: k for k, v in ids.items()}
    raw, dropped, retries = [], 0, 0

    def ask(acts):
        # A window whose output cannot be parsed is retried as two halves, once.
        nonlocal retries
        view = type(meeting)(meeting.id, acts)
        system, schema = PROMPTS[PROMPT_VERSION]
        try:
            return chat(system, render(view, ids), schema, num_predict=2048)["decisions"]
        except TruncatedOutput:
            if len(acts) < WINDOW_ACTS // 2:
                raise
            retries += 1
            half = len(acts) // 2
            return ask(acts[:half + OVERLAP_ACTS // 2]) + ask(acts[half - OVERLAP_ACTS // 2:])

    for acts in windows(meeting):
        window_ids = {ids[a.id] for a in acts}
        found = ask(acts)
        for d in found:
            # Verifier: keep only citations that exist in the section the model saw,
            # and drop decisions left with no support at all.
            ev = [e for e in d.get("evidence", []) if e in window_ids]
            if not ev or not d.get("statement", "").strip():
                dropped += 1
                continue
            raw.append({"statement": d["statement"].strip(), "status": d["status"], "evidence": ev})

    merged = raw
    if len(raw) > 1:
        listing = "\n".join(f"{i}: {d['statement']}" for i, d in enumerate(raw))
        try:
            groups = chat(MERGE_SYSTEM, listing, MERGE_SCHEMA, num_predict=2048)["groups"]
        except TruncatedOutput:
            groups = []  # fall back to no merging; duplicates then count against precision
        seen, merged = set(), []
        rank = {"agreed": 2, "tentative": 1, "proposed": 0}
        for g in groups + [[i] for i in range(len(raw))]:
            g = [i for i in g if 0 <= i < len(raw) and i not in seen]
            if not g:
                continue
            seen.update(g)
            members = [raw[i] for i in g]
            best = max(members, key=lambda d: rank[d["status"]])
            merged.append({"statement": best["statement"], "status": best["status"],
                           "evidence": sorted({e for d in members for e in d["evidence"]},
                                              key=lambda x: int(x[1:]))})

    for i, d in enumerate(merged):
        d["id"] = f"{meeting.id}.{i + 1}"
        d["evidence_acts"] = [back[e] for e in d["evidence"]]
        first = min(a.start for a in meeting.acts if a.id in set(d["evidence_acts"]))
        d["time"] = f"{int(first // 60):02d}:{int(first % 60):02d}"
    return {"meeting": meeting.id, "decisions": merged, "dropped_unsupported": dropped,
            "raw_count": len(raw), "split_retries": retries}


def link_series(extractions):
    """Relate each meeting's decisions to all earlier ones in the same series."""
    links, earlier = [], []
    for ext in extractions:
        current = [d for d in ext["decisions"] if d["status"] != "proposed"]
        if earlier and current:
            user = ("EARLIER:\n" + "\n".join(f"{d['id']}: {d['statement']}" for d in earlier) +
                    "\n\nLATEST:\n" + "\n".join(f"{d['id']}: {d['statement']}" for d in current))
            try:
                found = chat(LINK_SYSTEM, user, LINK_SCHEMA, num_predict=2048)["links"]
            except TruncatedOutput:
                links.append({"meeting": ext["meeting"], "error": "link output unreadable, skipped"})
                found = []
            for l in found:
                valid_earlier = {d["id"] for d in earlier}
                if l["relation"] != "new" and l.get("earlier") not in valid_earlier:
                    l = {**l, "relation": "new", "earlier": None, "note": "invalid earlier id dropped"}
                links.append(l)
        earlier += current
    return links


def judge_meeting(meeting, extraction):
    gold = meeting.gold
    listing = "\n".join(f"{i + 1}: {g['text']}" for i, g in enumerate(gold))
    out = []
    for d in extraction["decisions"]:
        if not gold:
            out.append({"id": d["id"], "matches": []})
            continue
        ms = chat(JUDGE_SYSTEM, f"REFERENCE:\n{listing}\n\nEXTRACTED:\n{d['statement']}",
                  JUDGE_SCHEMA, num_predict=60)["matches"]
        out.append({"id": d["id"], "matches": sorted({m for m in ms if 1 <= m <= len(gold)})})
    return out


def score(meetings, extractions, judgements, statuses):
    """Micro-averaged precision/recall over the chosen statuses, plus grounding.

    AMI's gold decisions often bundle several choices in one sentence, while a model
    tends to state them separately. So matching is many-to-one: precision is the share
    of predictions that state some gold decision, recall the share of gold decisions
    covered at least once.
    """
    n_pred = n_gold = pred_ok = gold_hit = grounded = grounded_near = 0
    for m in meetings:
        preds = {d["id"]: d for d in extractions[m.id]["decisions"] if d["status"] in statuses}
        n_pred += len(preds)
        n_gold += len(m.gold)
        covered = set()
        start = {a.id: a.start for a in m.acts}
        for j in judgements[m.id]:
            if j["id"] not in preds or not j["matches"]:
                continue
            pred_ok += 1
            covered.update(j["matches"])
            gold_acts = set().union(*(m.gold[k - 1]["acts"] for k in j["matches"]))
            ev = set(preds[j["id"]]["evidence_acts"])
            if ev & gold_acts:
                grounded += 1
            if any(abs(start[e] - start[a]) <= 60 for e in ev for a in gold_acts if a in start):
                grounded_near += 1
        gold_hit += len(covered)
    p = pred_ok / n_pred if n_pred else 0.0
    r = gold_hit / n_gold if n_gold else 0.0
    return {"statuses": sorted(statuses), "predicted": n_pred, "gold": n_gold,
            "predictions_matching_gold": pred_ok, "gold_covered": gold_hit,
            "precision": round(p, 3), "recall": round(r, 3),
            "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
            "grounded_exact": round(grounded / pred_ok, 3) if pred_ok else None,
            "grounded_within_60s": round(grounded_near / pred_ok, 3) if pred_ok else None}


def main():
    global PROMPT_VERSION
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--series", nargs="*", help="subset of series, for a smoke test")
    ap.add_argument("--skip-link", action="store_true", help="re-score only; keep existing links")
    ap.add_argument("--prompt", choices=sorted(PROMPTS), default=PROMPT_VERSION)
    args = ap.parse_args()
    PROMPT_VERSION = args.prompt

    series = args.series or (DEV_SERIES if args.split == "dev" else TEST_SERIES)
    out_dir = HERE / "results" / args.split
    (out_dir / "extract").mkdir(parents=True, exist_ok=True)

    all_meetings = {s: series_meetings(s) for s in series}
    meetings = [m for s in series for m in all_meetings[s]]
    progress = Progress(out_dir / "progress.json", [
        ("extract", len(meetings), "mtg"), ("link", len(series), "series"), ("judge", len(meetings), "mtg")])

    # Extraction is cached per meeting and keyed by prompt version, so a crash resumes.
    extractions = {}
    cached = lambda m: out_dir / "extract" / f"{m.id}.{PROMPT_VERSION}.json"
    progress.begin("extract", done=sum(cached(m).exists() for m in meetings))
    for m in meetings:
        if cached(m).exists():
            extractions[m.id] = json.loads(cached(m).read_text())
            continue
        t0 = time.time()
        ext = extract_meeting(m)
        ext["seconds"] = round(time.time() - t0, 1)
        cached(m).write_text(json.dumps(ext, indent=1))
        extractions[m.id] = ext
        progress.advance("extract")
    progress.finish("extract")

    if not args.skip_link:
        progress.begin("link")
        traces = {}
        for s in series:
            traces[s] = link_series([extractions[m.id] for m in all_meetings[s]])
            progress.advance("link")
        progress.finish("link")
        (out_dir / f"links.{PROMPT_VERSION}.json").write_text(json.dumps(traces, indent=1))
    else:
        progress.finish("link")

    progress.begin("judge")
    judgements = {}
    for m in meetings:
        judgements[m.id] = judge_meeting(m, extractions[m.id])
        progress.advance("judge")
    progress.finish("judge")
    (out_dir / f"judgements.{PROMPT_VERSION}.{JUDGE_VERSION}.json").write_text(json.dumps(judgements, indent=1))

    metrics = {
        "split": args.split, "series": series, "model": MODEL, "prompt_version": PROMPT_VERSION,
        "judge_version": JUDGE_VERSION,
        "agreed": score(meetings, extractions, judgements, {"agreed"}),
        "agreed_or_tentative": score(meetings, extractions, judgements, {"agreed", "tentative"}),
        "all": score(meetings, extractions, judgements, {"agreed", "tentative", "proposed"}),
        "dropped_unsupported": sum(e["dropped_unsupported"] for e in extractions.values()),
        "raw_before_merge": sum(e["raw_count"] for e in extractions.values()),
        "split_retries": sum(e.get("split_retries", 0) for e in extractions.values()),
        "extract_seconds": round(sum(e.get("seconds", 0) for e in extractions.values()), 1),
    }
    (out_dir / f"metrics.{PROMPT_VERSION}.{JUDGE_VERSION}.json").write_text(json.dumps(metrics, indent=1))
    progress.state["current"] = "complete"
    progress.flush()
    print(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()
