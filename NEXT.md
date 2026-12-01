# Handover: where AudioTranscriber stands

Written on 29 November 2026. This is the live state of the repo. The README is the pitch for
the transcriber and `REVIEW.md` is a dated code review (its status block at the top is current,
the findings below it describe the code as it was on 27 September).

## Branches

There is one branch, `main`, which is also GitHub's default. Until 29 November 2026 there were
two: `main` stayed frozen at `3198fc4` (15 August) while the September work went onto a local
`master`, so visitors saw the old README with its latency claims. `master` was merged into
`main` and then deleted on 1 December 2026. Do not recreate it.

## Two separate things live here

1. **The transcriber.** File and real-time transcription with faster-whisper. This is finished,
   tested (30 tests, `./run.sh test`) and benchmarked.
2. **The meeting-memory research.** `MEETING_ASSISTANT_SCOPE.md` is the product scope,
   `experiments/decision_trace/` tests whether a local model can trace decisions across
   meetings, and `meeting_memory.py` with `meeting_memory_app.py` is a demo on top of it. This
   is research, not a product, and the results below say how far it got.

`MEETING_ASSISTANT_SCOPE.md` section 12 ("How this repo fits") predates the decision-trace work
and still says there is no decision extraction. Treat that table as out of date.

## What is measured

All of this is in `benchmarks/RESULTS.md`, from LibriSpeech `test-clean` (2,620 utterances,
5.4 hours), through this repo's own pipeline, on an RTX 4060 Laptop GPU at float16.

| Path | Model | WER |
|---|---|---|
| File | small | 3.1% |
| File | large-v3 | 2.4% |
| Real-time (pause-based chunking, greedy) | tiny | 10.5% |
| Real-time | base | 7.3% |

The full table, VRAM, speed and the loudnorm comparison are in that file. Two limits to keep in
mind: LibriSpeech is clean read speech, so real meetings will be worse.

Real-time latency was measured on 1 December 2026 (`benchmarks/latency.py`, results in
`benchmarks/RESULTS.md`). The engine emits text at a pause, or after 6 s of unbroken speech
(`chunker.py`). On the benchmark GPU, text appears about 0.7 to 0.8 s after a phrase ends when
the speaker pauses, and 1.3 s after a chunk ends in continuous speech. The first word of a
chunk waits for the whole chunk, up to about 6.5 s at the cap. Only tiny and base, one speaker.

## What failed, and where it is written up

Everything below is in `experiments/decision_trace/RESULTS.md`, which has the setup, the labels
and the caveats. The labels were written by Claude, not a human, so a human check of a sample is
the strongest missing step.

- **Extracting every decision up front does not work well enough.** On the held-out test
  meetings, precision was 0.37 and recall 0.39 against AMI's gold decisions. Real precision is
  probably nearer 0.5 because the gold list is incomplete, which still means about half of what
  is presented as a decision is not one.
- **Tracing on request works better.** With the r4 reader and a reranker gate, the steps of a
  decision's history are found within 60 s about 0.70 of the time on test, in three repeat runs,
  on both human and our own transcripts. It invents an answer for 2 or 3 of 48 never-discussed
  questions, where without the gate it did so for most of them.
- **MiniCheck as a filter does not work.** AUC 0.68 on 76 hand-labelled events. To drop most
  unsupported events it also drops about 60 percent of the supported ones. It could serve as a
  "low support" flag instead, which has not been built.
- **Overclaimed agreement ("the team agreed" when one person proposed) has three failed fixes.**
  r6 and r7 are in `fd9fdf2`, and r8 (speakers and agreement written by code) is described in
  the results file. None improved the share of statements supported by their cited lines, and
  none went to test. The demo keeps the r4 wording and shows the cited lines under every step.
- **Agreement detection is weak.** Against AMI's own annotations, the old rule names the right
  agreers 40 to 43 percent of the time. A trained detector (`agreement_model.py`) reaches 54
  percent on test, which is still wrong for one name in two, so the demo does not print names.
- **Re-citing events to the exact line gave no gain** (`refine.py`).

## Briefs

`brief/meeting_memory_brief.*` is the design-partner brief written on 30 September, and
`brief/meeting_assistant_scope_summary.*` is a plain-language summary of the scope document.
Each has its HTML source next to the PDF. Nothing is left uncommitted. The 30 September brief
quotes the decision-trace numbers as they stood then, so check it against
`experiments/decision_trace/RESULTS.md` before sending it again.

## Open items

- **Tiny loops on some real audio.** On one AMI headset channel tiny sometimes emits one
  segment of hundreds of repeated words. `realtime_transcriber.py` now drops segments with a
  compression ratio above 2.4, which removed the worst runs in a 12-run check on that slice. It
  does not catch milder loops that stay under the threshold. Base did not loop in 8 slices. See
  `benchmarks/RESULTS.md`. A word-rate limit per chunk is an untried second guard.
- **A real Teams call** is the most useful missing test, and `tools/replay.py` is ready for it.
  Record a few minutes with anything that captures the audio (OBS or Audacity set to the
  Windows output device, or a recording of the call itself) and save it as wav, mp3 or mp4.
  Then run `venv/bin/python tools/replay.py call.wav -m base -l en`. It prints each segment as it
  would appear live, then chunk lengths, decode speed and a loop warning. For WER, type out what
  was said in a short stretch into a text file and add `--reference that.txt`. `--paced` replays
  at real-time pace to measure delay. Keep the audio on this machine if the call is confidential.
  AMI headsets stand in for it until then.
- `--max-chunk` 4 costs 1.5 to 2 points of accuracy against 6 and halves the worst-case first-word
  wait. The default stays at 6.
- Latency for speech other than one speaker reading, for models above base, and on CPU. The
  `--max-chunk` cap sets how long a chunk's first word waits, and a smaller cap has not been
  tried against accuracy.
- The new VRAM thresholds in `hardware_utils.py` add about 2 GB of headroom over the measured
  peak. That is a judgement, and only the 8 GB benchmark card has been checked.
- True WASAPI loopback on Windows (`REVIEW.md` item 2.2). Not tested here.
- `test-other`, `large-v2` and CPU are still unbenchmarked, and `loudnorm` is only settled for
  clean speech.
- Run the decision-trace work on a bigger reader (the tests used a 7B model), and on audio that
  is not scripted AMI meetings. Nothing here has been tried on Indian English, Hindi or real
  Teams calls.
