"""
Part B: our own transcription of AMI's per-person headset audio.

Every decision-trace result so far used AMI's human transcripts. This transcribes each person's
headset channel with the repo's own pipeline (faster-whisper with VAD) so the same questions can be
run on imperfect text. One channel per person is the enterprise design's one-microphone-per-person
case, so speakers come from the channel, not from speaker separation. Headset microphones also pick
up other people nearby (bleed), which is left in, because real per-person capture has it too.

Safeguards, because the machine is shared overnight with CPU-heavy jobs:
  - before each file, wait while less than MIN_FREE_MB of RAM is available;
  - stop cleanly at the deadline (--until, IST) and resume later from the saved files.

Usage:
    venv/bin/python experiments/decision_trace/asr.py --until 04:30
    ./tools/bench_progress.sh --file experiments/decision_trace/results/asr/progress.json --watch
"""

import argparse
import datetime as dt
import json
import queue
import re
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

from ami import DEV_SERIES, NITE, ROOT as AMI_ROOT, TEST_SERIES, DialogueAct, Meeting, load_meeting  # noqa: E402
from run import Progress  # noqa: E402

AUDIO = HERE / "data" / "audio"
OUT = HERE / "results" / "asr"
URL = "https://groups.inf.ed.ac.uk/ami/AMICorpusMirror/amicorpus/{m}/audio/{m}.Headset-{ch}.wav"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MIN_FREE_MB = 3000
WHISPER_MODEL = "small"
# The AMI mirror limits each connection to about 0.5 MB/s (measured 28 Sep), so downloads run in
# parallel while transcription works through the meetings that have already arrived.
DOWNLOAD_WORKERS = 8


def mem_available_mb():
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable"):
            return int(line.split()[1]) // 1024
    return 0


def speaker_channels(meeting_id):
    """nxt_agent letter -> headset channel, from AMI's meetings.xml (it is not always A=0)."""
    text = (AMI_ROOT / "corpusResources" / "meetings.xml").read_text(encoding="latin-1")
    block = re.search(rf'observation="{meeting_id}".*?</meeting>', text, re.S).group(0)
    return {m.group(2): int(m.group(1)) for m in re.finditer(r'channel="(\d+)" nxt_agent="(\w)"', block)}


def meeting_ids(series_list):
    return [f"{s}{x}" for s in series_list for x in "abcd"
            if (AMI_ROOT / "words" / f"{s}{x}.A.words.xml").exists()]


def download(url, path):
    part = path.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=120) as resp, open(part, "wb") as f:
        while block := resp.read(1 << 20):
            f.write(block)
    part.replace(path)


class Deadline(Exception):
    pass


def guard(deadline, progress, stage):
    """Stop at the deadline; wait while RAM is short rather than push other jobs into swap."""
    while True:
        if deadline and dt.datetime.now(IST) >= deadline:
            raise Deadline()
        free = mem_available_mb()
        if free >= MIN_FREE_MB:
            progress.status(stage, "running")
            return
        progress.status(stage, f"waiting RAM {free}MB")  # main thread; downloads only advance counts
        time.sleep(30)


def load_asr_meeting(meeting_id, variant="asr"):
    """A Meeting whose acts are our ASR segments, with gold decisions from the human annotation.

    Gold decisions point at human dialogue acts, which do not exist in the ASR transcript, so the
    human acts' times are kept (gold_times) and scoring matches by time instead of by id.
    """
    human = load_meeting(meeting_id)
    # variant "asr" is the raw transcript; "asr_dedup" has microphone bleed removed (dedup.py).
    segments = json.loads((OUT.parent / variant / f"{meeting_id}.json").read_text())
    acts = [DialogueAct(s["id"], s["speaker"], s["start"], s["end"], s["text"]) for s in segments]
    acts.sort(key=lambda a: (a.start, a.id))
    m = Meeting(meeting_id, acts, human.gold)
    m.gold_times = {a.id: (a.start, a.end) for a in human.acts}
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", default=None, help="stop at this IST time, e.g. 04:30")
    ap.add_argument("--splits", nargs="+", default=["test", "dev"])
    args = ap.parse_args()

    deadline = None
    if args.until:
        hh, mm = map(int, args.until.split(":"))
        now = dt.datetime.now(IST)
        deadline = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if deadline <= now:
            deadline += dt.timedelta(days=1)

    series = [s for split in args.splits for s in (TEST_SERIES if split == "test" else DEV_SERIES)]
    meetings = meeting_ids(series)
    files = [(m, agent, ch) for m in meetings for agent, ch in sorted(speaker_channels(m).items())]
    OUT.mkdir(parents=True, exist_ok=True)
    progress = Progress(OUT / "progress.json", [("download", len(files), "files"),
                                                ("transcribe", len(meetings), "mtg")])

    wav = lambda m, ch: AUDIO / m / f"{m}.Headset-{ch}.wav"
    lock = threading.Lock()  # progress.json is written from the download threads too
    failed = []
    todo = queue.Queue()
    for m, _, ch in files:
        if not wav(m, ch).exists():
            todo.put((m, ch))

    def worker():
        # Daemon threads, so reaching the deadline does not wait for downloads in flight;
        # their .part files are discarded and fetched again next time.
        while True:
            try:
                m, ch = todo.get_nowait()
            except queue.Empty:
                return
            try:
                wav(m, ch).parent.mkdir(parents=True, exist_ok=True)
                download(URL.format(m=m, ch=ch), wav(m, ch))
                with lock:
                    progress.advance("download")
            except Exception as e:  # a failed file is retried on the next run
                failed.append((m, ch, repr(e)))

    try:
        progress.begin("download", done=sum(wav(m, ch).exists() for m, _, ch in files))
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(DOWNLOAD_WORKERS)]
        for t in threads:
            t.start()

        def wait_for(m):
            while not all(wav(m, ch).exists() for ch in speaker_channels(m).values()):
                if deadline and dt.datetime.now(IST) >= deadline:
                    raise Deadline()
                if not any(t.is_alive() for t in threads):
                    raise RuntimeError(f"downloads finished but {m} is incomplete: {failed}")
                time.sleep(5)

        from transcriber import load_model, transcribe_audio
        done = lambda m: (OUT / f"{m}.json").exists()
        progress.begin("transcribe", done=sum(done(m) for m in meetings))
        progress.status("transcribe", "loading model")
        model = load_model(WHISPER_MODEL, "cuda", "float16")
        progress.status("transcribe", "running")
        for m in meetings:
            if done(m):
                continue
            with lock:
                progress.status("transcribe", "waiting for audio")
            wait_for(m)
            segments, t0 = [], time.time()
            for agent, ch in sorted(speaker_channels(m).items()):
                guard(deadline, progress, "transcribe")
                segs, _ = transcribe_audio(model, wav(m, ch), fast_mode=False, language="en",
                                           on_progress=lambda *_: None)
                for i, s in enumerate(segs):
                    if s.text.strip():
                        segments.append({"id": f"{m}.{agent}.asr.{i}", "speaker": agent,
                                         "start": round(s.start, 2), "end": round(s.end, 2),
                                         "text": s.text.strip()})
            segments.sort(key=lambda s: (s["start"], s["id"]))
            (OUT / f"{m}.json").write_text(json.dumps(segments, indent=0))
            with lock:
                progress.advance("transcribe")
            print(f"{m}: {len(segments)} segments in {time.time() - t0:.0f}s", flush=True)
        progress.finish("transcribe")
        progress.finish("download")
        progress.state["current"] = "complete"
        progress.flush()
    except Deadline:
        progress.state["current"] = f"stopped at deadline {args.until} IST; rerun to resume"
        progress.flush()
        print("deadline reached, stopping; rerun to resume", flush=True)


if __name__ == "__main__":
    main()
