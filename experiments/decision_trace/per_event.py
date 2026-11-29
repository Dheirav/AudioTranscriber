"""Per-event citation accuracy: of the events within 60 s of a gold step, how many cite a gold
line exactly, and how many cite a line by a speaker who spoke one of that step's gold lines."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ami import series_meetings  # noqa: E402
from traces_gold import TRACES  # noqa: E402


def per_event(split, results):
    near = exact = spk = 0
    cache = {}
    for tid, series, kind, _, steps in TRACES[split]:
        if kind == "not_found" or tid not in results:
            continue
        ms = cache.setdefault(series, {m.id: m for m in series_meetings(series)})
        act = {a.id: a for m in ms.values() for a in m.acts}
        golds = [(m, set(ms[m].gold[i - 1]["acts"])) for m, i in steps if ms[m].gold[i - 1]["acts"]]
        for e in results[tid]["events"]:
            hit = [g for m, g in golds if m == e["meeting"] and any(
                abs(act[x].start - act[y].start) <= 60 for x in e["evidence_acts"] for y in g if y in act)]
            if not hit:
                continue
            near += 1
            exact += any(set(e["evidence_acts"]) & g for g in hit)
            spk += any({act[x].speaker for x in e["evidence_acts"]} & {act[y].speaker for y in g if y in act}
                       for g in hit)
    return {"events_near_gold": near, "cite_gold_line": round(exact / near, 3),
            "speaker_of_gold_line": round(spk / near, 3)}
