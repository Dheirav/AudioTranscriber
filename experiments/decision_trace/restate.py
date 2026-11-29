"""
Restate a finished run's event statements with speakers and agreement taken from the transcript
(query.compose_statement). Events, times and cited lines are copied unchanged, so recall and the
gate cannot move; only the wording does. The original wording is kept as "statement_<source>".

Usage:
    venv/bin/python experiments/decision_trace/restate.py dev r4 r8
"""

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import query  # noqa: E402
from ami import series_meetings  # noqa: E402
from run import Progress  # noqa: E402
from traces_gold import TRACES  # noqa: E402


def main():
    split, source, tag = sys.argv[1:4]
    folder = HERE / "results" / "query" / split / "traces"
    jobs = [(tid, series) for tid, series, *_ in TRACES[split]
            if (folder / f"{tid}.qwen2.5_7b.{source}.json").exists()]
    stage = f"restate {split} {tag}"
    progress = Progress(HERE / "results" / "query" / split / f"progress.restate.{tag}.json",
                        [(stage, len(jobs), "traces")])
    progress.begin(stage)
    meetings, t0 = {}, time.time()
    for tid, series in jobs:
        out = folder / f"{tid}.qwen2.5_7b.{tag}.json"
        if out.exists():
            progress.advance(stage)
            continue
        if series not in meetings:
            meetings[series] = {m.id: m for m in series_meetings(series)}
        result = json.loads((folder / f"{tid}.qwen2.5_7b.{source}.json").read_text())
        for e in result["events"]:
            m = meetings[series][e["meeting"]]
            cited = [a for a in m.acts if a.id in set(e["evidence_acts"])]
            content = query.restate_content(result["question"], e["statement"], cited)
            e[f"statement_{source}"] = e["statement"]
            e["content"] = content
            if content:
                e["statement"], e["type"] = query.compose_statement(m, cited, content)
        result["restated_from"] = source
        out.write_text(json.dumps(result, indent=1))
        progress.advance(stage)
    progress.finish(stage)
    print(f"{len(jobs)} traces restated in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
