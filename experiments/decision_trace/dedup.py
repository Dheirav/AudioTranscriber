"""
Remove microphone bleed from per-person transcripts.

Each AMI headset also hears the other people at the table, and Whisper transcribes that too, so
most speech appears in two to four channels, each credited to a different speaker (123 percent
insertions on test; see RESULTS.md). A person's own microphone hears them loudest, so a segment
is kept only if its channel's energy over the segment is within MARGIN_DB of the loudest channel.

The margin is chosen on dev by word error rate against the human transcript and by speaker
attribution: the share of kept speech credited to the person the human transcript says was
speaking. Audio is read in short slices from disk, so memory stays small.

Usage:
    venv/bin/python experiments/decision_trace/dedup.py --choose     # dev: compare margins
    venv/bin/python experiments/decision_trace/dedup.py --margin 3   # write results/asr_dedup/
"""

import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ami import DEV_SERIES, TEST_SERIES, load_meeting  # noqa: E402
from asr import AUDIO, OUT, meeting_ids, speaker_channels  # noqa: E402

DEDUP_OUT = HERE / "results" / "asr_dedup"


class Channels:
    """Energy of each speaker's headset over a time span, read lazily from the wav files."""

    def __init__(self, meeting_id):
        self.files = {agent: wave.open(str(AUDIO / meeting_id / f"{meeting_id}.Headset-{ch}.wav"))
                      for agent, ch in speaker_channels(meeting_id).items()}
        self.rate = next(iter(self.files.values())).getframerate()

    def energy_db(self, agent, start, end):
        w = self.files[agent]
        a = max(0, int(start * self.rate))
        n = max(1, min(int((end - start) * self.rate), w.getnframes() - a))
        w.setpos(min(a, w.getnframes() - 1))
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32)
        return float(10 * np.log10(np.mean(x * x) + 1e-6)) if len(x) else -120.0

    def close(self):
        for w in self.files.values():
            w.close()


def annotate(meeting_id):
    """Every ASR segment with its own-channel energy and the loudest other channel's energy."""
    segs = json.loads((OUT / f"{meeting_id}.json").read_text())
    ch = Channels(meeting_id)
    for s in segs:
        e = {a: ch.energy_db(a, s["start"], s["end"]) for a in ch.files}
        s["own_db"] = round(e[s["speaker"]], 2)
        s["best_other_db"] = round(max(v for a, v in e.items() if a != s["speaker"]), 2)
    ch.close()
    return segs


def keep(segs, margin_db):
    return [s for s in segs if s["own_db"] >= s["best_other_db"] - margin_db]


def evaluate(meeting_segments):
    """Per-speaker WER against the human transcript, and speaker attribution by time."""
    import jiwer
    from whisper_normalizer.english import EnglishTextNormalizer
    norm = EnglishTextNormalizer()
    refs, hyps, right, total = [], [], 0.0, 0.0
    for m, segs in meeting_segments.items():
        human = load_meeting(m)
        for spk in sorted({a.speaker for a in human.acts}):
            r = norm(" ".join(a.text for a in human.acts if a.speaker == spk))
            if r.strip():
                refs.append(r)
                hyps.append(norm(" ".join(s["text"] for s in segs if s["speaker"] == spk)))
        # Attribution: for each kept segment, who does the human transcript say was talking?
        acts = sorted(human.acts, key=lambda a: a.start)
        starts = np.array([a.start for a in acts])
        for s in segs:
            lo = np.searchsorted(starts, s["start"] - 30)
            talk = {}
            for a in acts[lo:]:
                if a.start > s["end"]:
                    break
                ov = min(a.end, s["end"]) - max(a.start, s["start"])
                if ov > 0:
                    talk[a.speaker] = talk.get(a.speaker, 0) + ov
            if talk:
                dur = s["end"] - s["start"]
                total += dur
                right += dur if max(talk, key=talk.get) == s["speaker"] else 0
    o = jiwer.process_words(refs, hyps)
    n = o.hits + o.substitutions + o.deletions
    return {"wer": round(100 * o.wer, 1), "sub": round(100 * o.substitutions / n, 1),
            "del": round(100 * o.deletions / n, 1), "ins": round(100 * o.insertions / n, 1),
            "speaker_right": round(right / total, 3) if total else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--choose", action="store_true", help="compare margins on dev")
    ap.add_argument("--margin", type=float, help="write deduplicated transcripts with this margin")
    ap.add_argument("--split", choices=["dev", "test"], default="test")
    args = ap.parse_args()

    if args.choose:
        dev = [m for m in meeting_ids(DEV_SERIES) if (OUT / f"{m}.json").exists()]
        annotated = {m: annotate(m) for m in dev}
        print(f"dev meetings with transcripts: {len(dev)}")
        print("no dedup:", evaluate(annotated))
        for margin in [0, 3, 6, 10, 15]:
            print(f"margin {margin} dB:", evaluate({m: keep(s, margin) for m, s in annotated.items()}))
        return

    DEDUP_OUT.mkdir(parents=True, exist_ok=True)
    ms = meeting_ids(TEST_SERIES if args.split == "test" else DEV_SERIES)
    out = {}
    for m in ms:
        if not (OUT / f"{m}.json").exists():
            continue
        segs = keep(annotate(m), args.margin)
        (DEDUP_OUT / f"{m}.json").write_text(json.dumps(segs, indent=0))
        out[m] = segs
    print(f"{args.split} margin {args.margin} dB:", evaluate(out))


if __name__ == "__main__":
    main()
