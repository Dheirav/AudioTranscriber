# Handover: where AudioTranscriber stands

Written on 29 November 2026. This is the live state of the repo. The README is the pitch for
the transcriber and `REVIEW.md` is a dated code review (its status block at the top is current,
the findings below it describe the code as it was on 27 September).

## Branches

`main` and `master` are kept at the same commit. GitHub's default branch is `main`, so a
visitor sees whatever `main` has. Until 29 November `main` was frozen at `3198fc4` (15 August)
while all the September work sat on `master`, which is why the README on GitHub still showed the
old latency claims. Push both together and only as fast-forwards.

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
mind: LibriSpeech is clean read speech, so real meetings will be worse, and real-time latency
has not been measured. The engine emits text at a pause, or after 6 s of unbroken speech
(`chunker.py`), but how long after speech the text appears is unknown.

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

## Left uncommitted

`brief/meeting_memory_brief.html` and `.pdf` are a design-partner brief written on 30 September.
I did not write them and do not know whether they were sent or are still being edited, so they
are not committed. `brief/meeting_assistant_scope_summary.*` is a plain-language summary of the
scope document and is committed.

## Open items

- Measure real-time latency.
- `hardware_utils.recommend_settings` sends 6 to 10 GB cards to `medium`, although large-v3
  peaked at about 5.1 GB in the benchmark.
- The stale note at the end of `benchmarks/RESULTS.md` says running with `venv/bin/python`
  directly aborts on cuDNN. That was fixed on 29 September (`60304c5`), so the note should go.
  The WER figures do not change.
- True WASAPI loopback on Windows, and the silent overwrite of existing transcripts (`REVIEW.md`
  items 2.2 and 1.6).
- Run the decision-trace work on a bigger reader (the tests used a 7B model), and on audio that
  is not scripted AMI meetings. Nothing here has been tried on Indian English, Hindi or real
  Teams calls.
