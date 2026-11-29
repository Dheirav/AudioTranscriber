"""
Measure agreement detectors against AMI's manual annotations.

AMI links each reply to the utterance it answers and types the link positive, negative, partial
or uncertain; backchannels are not linked. For every act AMI tags Suggest or Offer, gold "agreed"
means another speaker's reply is linked to it as positive. A detector sees only text, speakers and
timing, as it would on a real meeting.

Usage:
    venv/bin/python experiments/decision_trace/agreement_eval.py dev           # all variants
    venv/bin/python experiments/decision_trace/agreement_eval.py test "<name>"  # one variant
"""

import glob
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import agreement_rules  # noqa: E402
import query  # noqa: E402
from ami import DEV_SERIES, TEST_SERIES, series_meetings  # noqa: E402

AMI = HERE / "data" / "ami"
PAIR_TYPES = {m.group(1): m.group(2) for m in re.finditer(
    r'nite:id="(apt_\d)" name="(\w+)"', (AMI / "ontologies" / "ap-types.xml").read_text())}
DA_TYPES = dict(re.findall(r'nite:id="(ami_da_\d+)" name="\w+" gloss="([^"]+)"',
                           (AMI / "ontologies" / "da-types.xml").read_text()))


def act_types(meeting_id):
    out = {}
    for f in glob.glob(str(AMI / "dialogueActs" / f"{meeting_id}.*.dialog-act.xml")):
        for blk in re.findall(r"<dact .*?</dact>", Path(f).read_text(encoding="latin-1"), re.S):
            t = re.search(r"da-types.xml#id\((\w+)\)", blk)
            out[re.search(r'nite:id="([^"]+)"', blk).group(1)] = DA_TYPES.get(t.group(1)) if t else None
    return out


def pairs(meeting_id):
    text = (AMI / "dialogueActs" / f"{meeting_id}.adjacency-pairs.xml").read_text(encoding="latin-1")
    for blk in re.findall(r"<adjacency-pair.*?</adjacency-pair>", text, re.S):
        t = re.search(r'role="type"\s+href="ap-types.xml#id\((\w+)\)', blk)
        src = re.search(r'role="source"\s+href="[^#]+#id\(([^)]+)\)', blk)
        tgt = re.search(r'role="target"\s+href="[^#]+#id\(([^)]+)\)', blk)
        if t and src and tgt:
            yield PAIR_TYPES[t.group(1)], src.group(1), tgt.group(1)


def evaluate(detect, all_series, episode=False):
    """episode=True: people make one proposal over several lines, and AMI links the reply to the
    last of them. Then the unit is the proposal line plus the proposer's lines up to the next
    AGREE_WINDOW acts, the detector sees all of them, and gold is any agreement linked to any."""
    tp = fp = fn = tn = named_ok = named_bad = objected = objected_agreed = 0
    for series in all_series:
        for m in series_meetings(series):
            by = {a.id: a for a in m.acts}
            types = act_types(m.id)
            agreed_by, objected_to = {}, set()
            for t, src, tgt in pairs(m.id):
                if src in by and tgt in by and by[tgt].speaker != by[src].speaker:
                    if t == "POS":
                        agreed_by.setdefault(src, set()).add(by[tgt].speaker)
                    elif t == "NEG":
                        objected_to.add(src)
            for k, a in enumerate(m.acts):
                if types.get(a.id) not in ("Suggest", "Offer"):
                    continue
                unit = [a]
                if episode:
                    unit += [b for b in m.acts[k + 1:k + 1 + query.AGREE_WINDOW] if b.speaker == a.speaker]
                gold_who = set().union(*(agreed_by.get(b.id, set()) for b in unit))
                status, who = detect(m, unit)
                pred, gold = status == "agreed", bool(gold_who)
                tp += pred and gold
                fp += pred and not gold
                fn += gold and not pred
                tn += not (pred or gold)
                if any(b.id in objected_to for b in unit):
                    objected += 1
                    objected_agreed += pred
                named_ok += sum(w in gold_who for w in who)
                named_bad += sum(w not in gold_who for w in who)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"proposals": tp + fp + fn + tn, "gold_agreed": tp + fn, "said_agreed": tp + fp,
            "precision": round(p, 3), "recall": round(r, 3),
            "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
            "objections_called_agreed": f"{objected_agreed}/{objected}",
            "named_agreers_right": f"{named_ok}/{named_ok + named_bad}"}


VARIANTS = {
    "current": query.agreement_from_code,
    "+veto": lambda m, c: agreement_rules.agreement(m, c, veto=True, backchannels=False, first_reply=False),
    "+veto+backchannel": lambda m, c: agreement_rules.agreement(m, c, veto=True, backchannels=True,
                                                                 first_reply=False),
    "+veto+backchannel+stop": lambda m, c: agreement_rules.agreement(m, c),
}

if __name__ == "__main__":
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    for episode in (False, True):
        print("unit:", "proposal episode" if episode else "single proposal line")
        for name in sys.argv[2:] or list(VARIANTS):
            print(f"  {name:26s}", evaluate(VARIANTS[name], DEV_SERIES if split == "dev" else TEST_SERIES, episode))
