"""
Re-cite each event to the single line that best carries its statement.

The 7B reader finds the right moment but often cites the line next to the right one: a listener's
"yeah", or the turn after the proposal (exact line 0.46 on test against 0.70 within 60 s). Since
speakers are taken from the cited line, that also gives the wrong speaker (RESULTS.md, r8). The
literature favours selecting among numbered candidates over generating a quote (LITERATURE.md,
section 8), so here a cross-encoder scores the lines around the citation against the statement,
backchannels are skipped, and the best line becomes the event's anchor. No language model runs,
so recall of events cannot change; only which line each event points at.

Usage:
    venv/bin/python experiments/decision_trace/refine.py --split dev --source r4.gate-5.0 --choose
    venv/bin/python experiments/decision_trace/refine.py --split test --source r4.gate-5.0 --radius 3
"""

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import query  # noqa: E402
from ami import series_meetings  # noqa: E402
from traces_gold import TRACES  # noqa: E402

FILLER = re.compile(r"\b(yeah|yes|yep|okay|ok|mm|hmm|uh|um|right|sure|so|well|oh|alright|mm-hmm|uh-huh)\b", re.I)


def substantive(text, min_words=4):
    """Backchannels and stalls ("Yeah.", "Okay, fine.") cannot carry a proposal."""
    words = re.findall(r"[a-z']+", FILLER.sub(" ", text.lower()))
    return len(words) >= min_words


def candidates(meeting, cited_ids, radius):
    pos = {a.id: k for k, a in enumerate(meeting.acts)}
    ks = [pos[i] for i in cited_ids if i in pos]
    lo, hi = max(0, min(ks) - radius), min(len(meeting.acts), max(ks) + radius + 1)
    return [a for a in meeting.acts[lo:hi] if substantive(a.text)]


def load(split, tag):
    folder = HERE / "results" / "query" / split / "traces"
    return {tid: json.loads((folder / f"{tid}.qwen2.5_7b.{tag}.json").read_text())
            for tid, *_ in TRACES[split] if (folder / f"{tid}.qwen2.5_7b.{tag}.json").exists()}


def refine(results, split, reranker, radius, keep_margin=None):
    """keep_margin: keep the original citation when its best line scores within this much of the
    overall best, so a correct citation is not moved for a marginal difference."""
    meetings = {}
    out = {}
    for tid, series, *_ in TRACES[split]:
        if tid not in results:
            continue
        if series not in meetings:
            meetings[series] = {m.id: m for m in series_meetings(series)}
        r = json.loads(json.dumps(results[tid]))
        for e in r["events"]:
            m = meetings[series][e["meeting"]]
            cands = candidates(m, e["evidence_acts"], radius)
            if not cands:
                continue
            scores = reranker.score(e["statement"], [a.text for a in cands])
            best = max(range(len(cands)), key=scores.__getitem__)
            orig = [k for k, a in enumerate(cands) if a.id in set(e["evidence_acts"])]
            if keep_margin is not None and orig and max(scores[k] for k in orig) >= scores[best] - keep_margin:
                best = max(orig, key=scores.__getitem__)
            e["evidence_acts_reader"] = e["evidence_acts"]
            e["evidence_acts"] = [cands[best].id]
            e["time"] = cands[best].start
        out[tid] = r
    return out


def summary(split, results):
    agg, _ = query.score(split, results)
    t = agg["trace"]
    return {"exact": t["step_recall_exact"], "near": t["step_recall_near"],
            "complete": t["complete_traces_near"], "lookup_exact": agg["lookup"].get("step_recall_exact")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--source", default="r4.gate-5.0")
    ap.add_argument("--choose", action="store_true", help="compare settings (dev only)")
    ap.add_argument("--radius", type=int, default=3)
    ap.add_argument("--keep-margin", type=float, default=None)
    args = ap.parse_args()

    import rerank
    rr = rerank.Reranker()
    base = load(args.split, args.source)
    print("reader citations:", summary(args.split, base))
    if args.choose:
        for radius in (1, 2, 3, 5):
            for margin in (None, 1.0, 3.0):
                got = summary(args.split, refine(base, args.split, rr, radius, margin))
                print(f"radius {radius} keep_margin {margin}:", got)
        return
    refined = refine(base, args.split, rr, args.radius, args.keep_margin)
    print(f"radius {args.radius} keep_margin {args.keep_margin}:", summary(args.split, refined))
    tag = f"{args.source}.refined"
    folder = HERE / "results" / "query" / args.split / "traces"
    for tid, r in refined.items():
        (folder / f"{tid}.qwen2.5_7b.{tag}.json").write_text(json.dumps(r, indent=1))


if __name__ == "__main__":
    main()
