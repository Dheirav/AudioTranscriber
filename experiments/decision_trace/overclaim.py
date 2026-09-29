"""
Mechanical measure of overstated outcomes: events whose statement claims the group agreed,
decided, chose, deferred or changed something while the code finds no agreement in the lines
after the cited ones (query.status_from_code). A proxy, not a judgement: it catches the most
common unsupported pattern found by hand on dev, and misses wrong details and wrong speakers.
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import query  # noqa: E402
from ami import series_meetings  # noqa: E402
from traces_gold import TRACES  # noqa: E402

CLAIM = re.compile(r"\b(team|group|they|everyone|all)\b[^.]*\b(agreed|decided|chose|settled|deferred|"
                   r"changed|opted|concluded)\b|\bit was (agreed|decided)\b", re.I)


def overclaims(split, tag, transcript="human"):
    ms, total, claims, unsupported = {}, 0, 0, 0
    for tid, series, kind, _, _ in TRACES[split]:
        path = HERE / "results" / "query" / split / "traces" / f"{tid}.qwen2.5_7b.{tag}.json"
        if kind == "not_found" or not path.exists():
            continue
        if series not in ms:
            if transcript == "human":
                ms[series] = {m.id: m for m in series_meetings(series)}
            else:
                from asr import load_asr_meeting, meeting_ids
                ms[series] = {m: load_asr_meeting(m, transcript) for m in meeting_ids([series])}
        for e in json.loads(path.read_text())["events"]:
            m = ms[series][e["meeting"]]
            cited = [a for a in m.acts if a.id in set(e["evidence_acts"])]
            total += 1
            if CLAIM.search(e["statement"]):
                claims += 1
                unsupported += query.status_from_code(m, cited) == "stated"
    return {"events": total, "agreement_claims": claims, "claims_without_agreement": unsupported,
            "overclaim_rate": round(unsupported / total, 3) if total else None}


if __name__ == "__main__":
    split, tag = sys.argv[1], sys.argv[2]
    print(tag, overclaims(split, tag, sys.argv[3] if len(sys.argv) > 3 else "human"))
