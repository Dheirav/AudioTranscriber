"""
Progress for a long job that writes a progress.json (benchmarks/librispeech.py by
default, or any file given with --file, such as the decision-trace experiment).

ETAs come only from measured rates. The current stage uses its own rate.
A file/<model>/raw run is predicted from the finished file/<model>/loudnorm
run of the same model, since they decode the same way. Anything else not yet
started has no honest estimate and is counted as "not yet measurable".
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRESS = ROOT / "benchmarks" / "results" / "progress.json"
if "--file" in sys.argv:
    PROGRESS = (Path.cwd() / sys.argv[sys.argv.index("--file") + 1]).resolve()
IST_OFFSET = 5.5 * 3600


def fmt(seconds):
    if seconds is None:
        return "-"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m{s:02d}s"


def ist(ts):
    return time.strftime("%H:%M", time.gmtime(ts + IST_OFFSET)) + " IST"


def rate(stage, now):
    """Units per second measured in this session, or None."""
    measured = stage["done"] - stage.get("done_at_start", 0)
    end = stage.get("finished") or now
    if not stage.get("started") or measured <= 0 or stage.get("status") == "loading model":
        return None
    return measured / max(end - stage["started"], 1e-6)


def report():
    if not PROGRESS.exists():
        return f"No progress file yet at {PROGRESS}: the job has not started."
    state = json.loads(PROGRESS.read_text())
    now = time.time()
    stages = {s["name"]: s for s in state["stages"]}

    lines = [f"{PROGRESS.parent.name}  started {ist(state['started'])}, "
             f"elapsed {fmt(now - state['started'])}, "
             f"last update {int(now - state.get('updated', now))}s ago", ""]
    lines.append(f"  {'stage':24} {'status':14} {'done/total':>13} {'rate':>11} {'ETA':>8}")

    remaining_known, unknown = 0.0, 0
    for s in state["stages"]:
        total = s.get("total")
        done = s.get("done", 0)
        r = rate(s, now)
        eta = None
        status = s.get("status", "pending")

        if status == "done":
            eta = 0
        elif status in ("running", "loading model") and r and total:
            eta = (total - done) / r
        elif status == "pending" and s["name"].endswith("/raw"):
            twin = stages.get(s["name"].replace("/raw", "/loudnorm"), {})
            tr = rate(twin, now) if twin.get("status") == "done" else None
            if tr and twin.get("total"):
                eta = twin["total"] / tr + (twin.get("load_s") or 0)
                status = "pending (est)"

        if eta is None and status != "done":
            unknown += 1
        elif eta:
            remaining_known += eta

        unit = s.get("unit", "")
        rate_txt = f"{r:.1f} {unit}/s" if r else "-"
        count = f"{done}/{total}" if total else f"{done}/?"
        lines.append(f"  {s['name']:24} {status:14} {count:>13} {rate_txt:>11} {fmt(eta):>8}")

    lines.append("")
    if state.get("current") == "complete":
        lines.append(f"Complete. Results are next to {PROGRESS}")
    elif unknown:
        lines.append(f"Remaining: at least {fmt(remaining_known)}; "
                     f"{unknown} stage(s) not yet measurable, so no overall ETA.")
    else:
        lines.append(f"Remaining: {fmt(remaining_known)}, "
                     f"finishing around {ist(now + remaining_known)}")
    if now - state.get("updated", now) > 300 and state.get("current") != "complete":
        lines.append("WARNING: no update for over 5 minutes; the process may have stopped.")
    return "\n".join(lines)


if __name__ == "__main__":
    if "--watch" in sys.argv:
        try:
            while True:
                print("\033[2J\033[H" + report(), flush=True)
                time.sleep(5)
        except KeyboardInterrupt:
            pass
    else:
        print(report())
