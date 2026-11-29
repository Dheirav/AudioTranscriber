"""
A learned agreement detector: does this reply agree with that proposal?

Word rules cannot separate an agreeing "Yeah." from a backchannel "Yeah." (RESULTS.md, agreement
check): AMI tags the same word both ways, and the difference is in timing and position. Galley et
al. (2004) got most of their accuracy from word features plus position, so this starts there:
logistic regression over the reply's words and a few timing features, trained on AMI's reply links
from every annotated meeting outside the dev and test series. Everything used exists at run time
on a real meeting (text, speaker, time); AMI's dialogue-act tags are used only for labels.

Usage:
    venv/bin/python experiments/decision_trace/agreement_model.py --choose    # fit, pick threshold on dev
    venv/bin/python experiments/decision_trace/agreement_model.py --test T   # score test once at threshold T
"""

import argparse
import pickle
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import agreement_eval as ev  # noqa: E402
from agreement_rules import content_words  # noqa: E402
from ami import DEV_SERIES, TEST_SERIES, load_meeting  # noqa: E402
from query import AGREE_WINDOW  # noqa: E402

MODEL_PATH = HERE / "results" / "agreement_model.pkl"


def training_meetings():
    held_out = tuple(DEV_SERIES + TEST_SERIES)
    ids = sorted(p.name.split(".")[0] for p in (ev.AMI / "dialogueActs").glob("*.adjacency-pairs.xml"))
    return [m for m in ids if not m.startswith(held_out)]


def episode(meeting, k):
    """The proposal act and the proposer's own acts over the next AGREE_WINDOW acts."""
    a = meeting.acts[k]
    return [a] + [b for b in meeting.acts[k + 1:k + 1 + AGREE_WINDOW] if b.speaker == a.speaker]


def replies(meeting, unit):
    """Acts by other speakers in the AGREE_WINDOW acts after the proposal's last act."""
    pos = {a.id: k for k, a in enumerate(meeting.acts)}
    first, last = pos[unit[0].id], max(pos[a.id] for a in unit)
    speakers = {a.speaker for a in unit}
    return [(k - first, a) for k, a in enumerate(meeting.acts[last + 1:last + 1 + AGREE_WINDOW], start=last + 1)
            if a.speaker not in speakers]


def features(unit, dist, reply, earlier_replies):
    words = reply.text.lower()
    toks = re.findall(r"[a-z']+", words)
    prop = set(content_words(" ".join(a.text for a in unit)))
    own = content_words(reply.text)
    feats = {f"w={t}": 1.0 for t in toks[:12]}
    feats.update({f"first={toks[0]}" if toks else "first=": 1.0})
    feats.update({f"bi={a}_{b}": 1.0 for a, b in zip(toks, toks[1:6])})
    feats.update({
        "n_words": min(len(toks), 30) / 30,
        "n_content": min(len(own), 15) / 15,
        "shares_content": float(bool(prop & set(own))),
        "dist": min(dist, 10) / 10,
        "overlaps_proposer": float(reply.start < max(a.end for a in unit)),
        "gap_s": float(np.clip(reply.start - max(a.end for a in unit), -5, 5)) / 5,
        "duration_s": min(reply.end - reply.start, 10) / 10,
        "first_reply": float(not earlier_replies),
        f"dist={min(dist, 6)}": 1.0,
    })
    return feats


def examples(meeting_ids):
    X, y = [], []
    for mid in meeting_ids:
        m = load_meeting(mid)
        by = {a.id: a for a in m.acts}
        types = ev.act_types(mid)
        pos_links = {(s, t) for kind, s, t in ev.pairs(mid) if kind == "POS" and s in by and t in by}
        for k, a in enumerate(m.acts):
            if types.get(a.id) not in ("Suggest", "Offer"):
                continue
            unit = episode(m, k)
            ids = {b.id for b in unit}
            seen = []
            for dist, r in replies(m, unit):
                X.append(features(unit, dist, r, seen))
                y.append(int(any((s, r.id) in pos_links for s in ids)))
                seen.append(r)
    return X, y


class Detector:
    """Same interface as query.agreement_from_code: (meeting, cited) -> (status, agreers)."""

    def __init__(self, vec, clf, threshold):
        self.vec, self.clf, self.threshold = vec, clf, threshold

    def __call__(self, meeting, cited):
        rs = replies(meeting, cited)
        if not rs:
            return "stated", []
        seen, X = [], []
        for dist, r in rs:
            X.append(features(cited, dist, r, seen))
            seen.append(r)
        p = self.clf.predict_proba(self.vec.transform(X))[:, 1]
        who = sorted({r.speaker for (_, r), q in zip(rs, p) if q >= self.threshold})
        return ("agreed", who) if who else ("stated", [])


def fit():
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.linear_model import LogisticRegression
    train = training_meetings()
    X, y = examples(train)
    vec = DictVectorizer()
    clf = LogisticRegression(max_iter=2000, C=0.5, class_weight="balanced").fit(vec.fit_transform(X), y)
    print(f"trained on {len(train)} meetings: {len(y)} replies, {sum(y)} agreeing")
    return vec, clf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--choose", action="store_true")
    ap.add_argument("--test", type=float, help="threshold chosen on dev")
    args = ap.parse_args()
    if args.choose:
        vec, clf = fit()
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        MODEL_PATH.write_bytes(pickle.dumps((vec, clf)))
        print("current rule (episode):", ev.evaluate(ev.VARIANTS["current"], DEV_SERIES, episode=True))
        for t in (0.5, 0.6, 0.7, 0.8, 0.9):
            print(f"threshold {t} (episode):", ev.evaluate(Detector(vec, clf, t), DEV_SERIES, episode=True))
    elif args.test is not None:
        vec, clf = pickle.loads(MODEL_PATH.read_bytes())
        print("current rule (episode):", ev.evaluate(ev.VARIANTS["current"], TEST_SERIES, episode=True))
        print(f"threshold {args.test} (episode):", ev.evaluate(Detector(vec, clf, args.test), TEST_SERIES, episode=True))


if __name__ == "__main__":
    main()
