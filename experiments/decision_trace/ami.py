"""
AMI meeting corpus reader for the decision-trace experiment.

Gold decisions come from the abstractive summaries (<decisions> section),
and each decision sentence is tied to the dialogue acts that support it by
the extractive summary links. That gives ground truth for two separate
questions: was the decision found, and was it cited in the right place.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "data" / "ami"
NITE = "{http://nite.sourceforge.net/}"

# Scenario series (four meetings, a to d, same team) from the standard AMI
# full-corpus partition. Prompts are tuned on DEV only; TEST is run once.
DEV_SERIES = ["ES2011", "IS1008", "TS3004", "TS3006"]
TEST_SERIES = ["ES2004", "IS1009", "TS3003", "TS3007"]

_HREF = re.compile(r"#id\(([^)]+)\)(?:\.\.id\(([^)]+)\))?")


@dataclass
class DialogueAct:
    id: str
    speaker: str
    start: float
    end: float
    text: str


@dataclass
class Meeting:
    id: str
    acts: list                      # DialogueAct, sorted by start time
    gold: list = field(default_factory=list)  # [{"id", "text", "acts": set(ids)}]

    @property
    def series(self):
        return self.id[:-1]


def _words(meeting_id, speaker):
    path = ROOT / "words" / f"{meeting_id}.{speaker}.words.xml"
    order, words = [], {}
    for el in ET.parse(path).getroot():
        wid = el.get(f"{NITE}id")
        order.append(wid)
        if el.tag == "w":
            words[wid] = (float(el.get("starttime") or "nan"), float(el.get("endtime") or "nan"),
                          el.text or "", el.get("punc") == "true")
    return order, words


def _join(tokens):
    out = ""
    for text, punc in tokens:
        out += text if (punc or not out) else " " + text
    return out


def load_meeting(meeting_id):
    acts = []
    for da_file in sorted((ROOT / "dialogueActs").glob(f"{meeting_id}.*.dialog-act.xml")):
        speaker = da_file.name.split(".")[1]
        order, words = _words(meeting_id, speaker)
        index = {wid: i for i, wid in enumerate(order)}
        for dact in ET.parse(da_file).getroot():
            child = dact.find(f"{NITE}child")
            if child is None:
                continue
            m = _HREF.search(child.get("href"))
            first, last = m.group(1), m.group(2) or m.group(1)
            span = [words[w] for w in order[index[first]:index[last] + 1] if w in words]
            if not span:
                continue
            times = [t for s, e, *_ in span for t in (s, e) if t == t]
            if not times:
                continue
            acts.append(DialogueAct(dact.get(f"{NITE}id"), speaker, min(times), max(times),
                                    _join([(t, p) for _, _, t, p in span])))
    acts.sort(key=lambda a: (a.start, a.id))
    return Meeting(meeting_id, acts, _gold(meeting_id))


def _gold(meeting_id):
    abs_path = ROOT / "abstractive" / f"{meeting_id}.abssumm.xml"
    if not abs_path.exists():
        return []
    root = ET.parse(abs_path).getroot()
    decisions = root.find("decisions")
    if decisions is None:
        return []
    gold = {s.get(f"{NITE}id"): {"id": s.get(f"{NITE}id"), "text": (s.text or "").strip(), "acts": set()}
            for s in decisions.findall("sentence")
            # "NA." is the annotators' placeholder for "no decisions in this meeting".
            if (s.text or "").strip().rstrip(".").upper() not in ("NA", "N/A", "")}

    link_path = ROOT / "extractive" / f"{meeting_id}.summlink.xml"
    if link_path.exists():
        for link in ET.parse(link_path).getroot():
            ptrs = {p.get("role"): _HREF.search(p.get("href")).group(1) for p in link.findall(f"{NITE}pointer")}
            if ptrs.get("abstractive") in gold and "extractive" in ptrs:
                gold[ptrs["abstractive"]]["acts"].add(ptrs["extractive"])
    return list(gold.values())


def series_meetings(series):
    ids = sorted({p.name.split(".")[0] for p in (ROOT / "words").glob(f"{series}?.A.words.xml")})
    return [load_meeting(m) for m in ids]


def render(meeting, short_ids):
    """Transcript as the model sees it: '[d12 03:41] B: text'."""
    lines = []
    for act in meeting.acts:
        mm, ss = divmod(int(act.start), 60)
        lines.append(f"[{short_ids[act.id]} {mm:02d}:{ss:02d}] {act.speaker}: {act.text}")
    return "\n".join(lines)


def short_id_map(meeting):
    return {act.id: f"d{i}" for i, act in enumerate(meeting.acts, start=1)}
