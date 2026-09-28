"""
Score cached extractions against hand labels, and report how far the automatic
7B judge agrees with them.

Hand labels are the reference because the 7B judge missed about half the real
matches in a checked sample (see RESULTS.md). A prediction without a label is
reported, never silently counted as wrong.

Usage:
    venv/bin/python experiments/decision_trace/score.py --split dev --version v1
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ami import DEV_SERIES, TEST_SERIES, series_meetings  # noqa: E402
from run import JUDGE_VERSION, score  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--version", required=True, help="prompt version, e.g. v1")
    args = ap.parse_args()

    out_dir = HERE / "results" / args.split
    labels = json.loads((HERE / f"hand_labels.{args.split}.json").read_text())
    labels.pop("_note", None)
    meetings = [m for s in (DEV_SERIES if args.split == "dev" else TEST_SERIES) for m in series_meetings(s)]
    extractions = {m.id: json.loads((out_dir / "extract" / f"{m.id}.{args.version}.json").read_text())
                   for m in meetings}

    # v1 labels are keyed by prediction id; later versions reuse the same numbering, so
    # their labels carry a "<version>:" prefix.
    key = (lambda pid: pid) if args.version == "v1" else (lambda pid: f"{args.version}:{pid}")
    unlabelled = [d["id"] for e in extractions.values() for d in e["decisions"] if key(d["id"]) not in labels]
    if unlabelled:
        print(f"UNLABELLED ({len(unlabelled)}), label these before trusting the score:", unlabelled)
        # Namespaced by version so labels for different prompt versions never collide.
    hand = {m.id: [{"id": d["id"], "matches": labels.get(key(d["id"]), [])} for d in extractions[m.id]["decisions"]]
            for m in meetings}

    result = {"split": args.split, "prompt_version": args.version, "reference": "hand labels",
              "unlabelled": len(unlabelled)}
    for name, statuses in [("agreed", {"agreed"}), ("agreed_or_tentative", {"agreed", "tentative"}),
                           ("all", {"agreed", "tentative", "proposed"})]:
        result[name] = score(meetings, extractions, hand, statuses)

    judge_file = out_dir / f"judgements.{args.version}.{JUDGE_VERSION}.json"
    if judge_file.exists():
        auto = {j["id"]: j["matches"] for lst in json.loads(judge_file.read_text()).values() for j in lst}
        both = [k for k in auto if key(k) in labels]
        result["auto_judge_vs_hand"] = {
            "judge_version": JUDGE_VERSION, "compared": len(both),
            "match_or_not_agrees": sum(bool(auto[k]) == bool(labels[key(k)]) for k in both),
            "judge_missed_real_match": sum(bool(labels[key(k)]) and not auto[k] for k in both),
            "judge_invented_match": sum(not labels[key(k)] and bool(auto[k]) for k in both),
        }
    (out_dir / f"hand_metrics.{args.version}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
