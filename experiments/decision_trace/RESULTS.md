# Decision-trace experiment, part A: human transcripts

Run on 28 September 2026. This tests the core bet in `MEETING_ASSISTANT_SCOPE.md`: can a local
model find the decisions in a meeting, cite where they were made, and link them across a
project's meetings? Part A uses AMI's human transcripts, so transcription errors are not yet in
play. Part B (our own transcription of AMI's per-person audio) has not been run.

## Setup

- **Data.** AMI scenario meetings, where a team of four designs a remote control over four
  meetings (a to d). Dev: ES2011, IS1008, TS3004, TS3006 (16 meetings, 63 gold decisions).
  Test: ES2004, IS1009, TS3003, TS3007 (16 meetings, 71 gold decisions). These follow AMI's
  standard full-corpus partition.
- **Gold.** The `<decisions>` section of AMI's abstractive summaries, with each decision tied to
  its supporting dialogue acts by the extractive summary links. Two meetings whose only entry was
  the placeholder "NA." count as having no decisions.
- **Model.** `qwen2.5:7b` through Ollama, 4-bit, entirely on an RTX 4060 laptop GPU with about
  4.7 GB of VRAM, temperature 0, 8K context.
- **Pipeline** (`run.py`). The transcript is read in windows of 280 dialogue acts with 40 of
  overlap, which is roughly how it would work during a live meeting. Each decision must cite line
  ids; a verifier drops any decision whose citations do not exist; duplicates from overlapping
  windows are merged; then each meeting's decisions are linked to the series' earlier ones.
- **Discipline.** Prompts were tuned on dev only. The test split was run once with the chosen
  prompt and not changed afterwards.

## Scoring, and why it is done by hand

The plan was to have the same local model judge its own output against the gold. A hand check
showed that does not work. On dev it disagreed with careful labels on 13 of 58 predictions, and
on test on 18 of 103, almost always by missing a real match (17 of the 18 on test). A 7B judge
roughly halves the apparent score, so tuning against it would have tuned against its mistakes.

So every prediction was labelled against the gold by hand (`hand_labels.dev.json`,
`hand_labels.test.json`). The labeller was Claude, the assistant running this experiment, not a
human, and that should be kept in mind. To limit bias:

- the dev comparison between prompt versions was labelled blind, with both versions' predictions
  shuffled together under anonymous ids;
- 15 already-labelled items were hidden in that pool as a consistency check, and 14 of 15 got the
  same label again;
- the test labels were written after the prompt was fixed and before any test score was
  computed.

A human checking a sample of these labels would be the strongest remaining check.

Matching is many-to-one, because AMI's gold often bundles several choices into one sentence
("the remote will have X, Y and Z") while the model states them separately. Precision is the
share of predictions that state some gold decision; recall is the share of gold decisions found
at least once.

## Results

| | Dev v1 | Dev v2 | **Test v2** |
|---|---|---|---|
| Predictions | 58 | 101 | 103 |
| Precision against AMI gold | 0.38 | 0.31 | **0.37** (95% CI 0.27 to 0.48) |
| Recall | 0.32 | 0.43 | **0.39** (95% CI 0.29 to 0.55) |
| F1 | 0.35 | 0.36 | **0.38** |
| Cites an exact supporting line | 0.27 | 0.42 | **0.32** |
| Cites within 60 s of one | 0.68 | 0.68 | **0.74** |

Confidence intervals come from resampling meetings (5,000 draws). Test is close to dev, so the
dev tuning did not overfit, but the intervals are wide because there are only 71 test decisions.

v2 was chosen over v1 because it finds more decisions and cites the exact line more often, while
F1 is about the same. In the product a person approves every draft, and an approver can delete a
wrong candidate but cannot add one the system missed, so recall and correct citations matter
more than precision.

## Precision against AMI understates real precision

AMI's gold decisions come from a written summary, so they are not a complete list. Some
"false positives" are real decisions the summary left out: "no teletext" is gold for one team
and missing for another where the model also found it. I read the cited transcript lines for 20
unmatched dev predictions. About 6 were real decisions missing from the gold, while 14 were not
decisions: unsettled proposals, marketing findings, status reports, one decision later reversed,
one claim the cited lines do not support, and one empty statement ("the product evaluation was
agreed upon"). That puts real precision at roughly 0.5, which means about half of what the
model presents as a decision is not one. This rests on 20 items, so it is an indication only.

## Linking across meetings

There is no gold for cross-meeting links, so these were read rather than scored. Of the 29 test
links that were not "new", 19 look right and 10 link unrelated decisions ("no teletext" marked the
same as a production-cost limit, "games but not voice recognition" said to reverse "big clear
buttons"). Of the 10 "reverses" links, which are the claims a decision trace most needs to get
right, 6 are correct, including the kinetic-to-battery change in TS3007 that the gold also
records, and 4 are false. Links that should exist but were marked "new" were not checked.

## What this shows

A 7B local model on clean transcripts finds roughly 40 percent of the decisions a human summary
records, about half of what it offers is not a real decision, and it cites the exact supporting
line about a third of the time, though within a minute three quarters of the time. Cross-meeting
links are right about two thirds of the time, and its "reversed" claims are wrong in 4 of 10
cases. The status field (agreed, tentative, proposed) carries no information: the model marks
over 90 percent as agreed.

This means the decision trace does not work as an automatic record at this model size. It could
work as a drafting aid, where the system proposes candidates with a citation that lands near the
right place and a person approves or rejects each one, which is how the product design already
treats it. It also means the evaluation itself is a real piece of work: the automatic judge was
unusable, and the only public gold is incomplete.

What cannot be concluded yet: how much of the gap is the model size (a larger model did not fit
alongside the rest on this 8 GB GPU), how transcription errors change the picture (part B), and
whether the cross-meeting links hold up under a proper gold.

## Worth trying next

- **Part B:** run the same pipeline on our own transcription of AMI's per-person headset audio,
  to measure how much transcription errors cost.
- **A larger model,** on a machine with more GPU memory, to see how much of the gap is model size.
- **A verification pass** that re-reads each candidate's cited lines and asks whether the group
  actually settled it, aimed at the 14-in-20 non-decisions.
- **A small human-labelled set** of decisions and cross-meeting links from a few AMI series, to
  replace the incomplete summary gold and to score the linking properly.

## Files

- `ami.py`, `run.py`, `score.py`: the pipeline and scoring.
- `hand_labels.dev.json`, `hand_labels.test.json`: every label, with notes.
- `results/<split>/extract/*.v2.json`: each meeting's decisions with citations.
- `results/<split>/links.v2.json`, `hand_metrics.v2.json`: links and scores.
- Progress while running: `./tools/bench_progress.sh --file experiments/decision_trace/results/test/progress.json --watch`.

# Query-time tracing: tracing on request

Added on 28 September 2026. The architecture changed (see `ARCHITECTURE.md`): nothing is traced
when a meeting is recorded; full transcripts are stored and a model builds a trace when someone
asks. `query.py` implements that, scored against 54 hand-built gold traces in `traces_gold.py`
(dev: 12 traces and 2 never-discussed questions; test: 21 traces, 11 single-decision lookups and 8
never-discussed questions). Scoring is mechanical, by overlap between cited lines and gold lines,
so no model judges anything.

## What changed on dev

| Dev, qwen2.5:7b | r1 | r2 | r3 | **r4** |
|---|---|---|---|---|
| Passages per meeting | 3 | 15 | 15 | 15 |
| Gold passages reaching the model | 0.35 | 0.79 | 0.79 | 0.79 |
| Steps found, within 60 s | 0.24 | 0.55 | 0.31 | **0.62** |
| Complete traces | 1/12 | 3/12 | 0/12 | **4/12** |
| Never-discussed correctly empty | 2/2 | 1/2 | 2/2 | 1/2 |

- r2: more passages per meeting. Only a third of gold passages reached the model with 3.
- r3: code locates each quote in the transcript instead of trusting the model's line ids, plus a
  7B yes/no relevance check. The quote location worked; the relevance check discarded real events.
- r4: quote location kept, the 7B relevance check replaced by an embedding similarity threshold of
  0.6, chosen on dev. The threshold could not catch the confident invented answers, whose
  similarity (0.77) was higher than many real events.

## Test, run once with the r4 configuration

| Test, qwen2.5:7b | Without grounding check | With grounding check |
|---|---|---|
| Gold passages reaching the model | 0.90 | 0.90 |
| Trace steps found, within 60 s | **0.68** | 0.60 |
| Trace steps found, exact line | 0.46 | 0.42 |
| Complete traces | **10 of 21** | 7 of 21 |
| Single-decision lookups answered | 7 of 11 | 7 of 11 |
| Events on a gold step | 0.38 | 0.38 |
| Never-discussed correctly "not found" | **2 of 8** | 4 of 8 |

The grounding check (a statement's content words must appear near its cited lines) was declared
before the test run and is applied at scoring time, so both variants are reported. The Gemma 3 12B
run was stopped by the system for low memory before its first question and has no results.

## What this shows

Tracing on request is much better than extracting everything up front: the same 7B model finds
68 percent of steps against 39 percent in part A, because a focused question is an easier task.
Retrieval was the largest single lever. The serious failure is inventing answers about things that
were never discussed, 6 times in 8, with a real but unrelated quote attached, which makes a false
answer look cited. `LITERATURE.md` reviews how this is handled elsewhere; the short version is that
it is mostly fixed by pipeline design (an evidence gate, fewer reranked passages, quote-first
generation, a trained claim checker) rather than by model size. Eight never-discussed questions are
too few to measure a difference, so the next dev round needs many more.

## Round 2: more never-discussed questions, quote-first reading, a search-score gate

Added later on 28 September 2026. Eight never-discussed test questions could not measure
abstention, so 80 more were added (10 per team), each with zero keyword matches across all four of
that team's meetings (`results/query/negative_topic_counts.json`). Dev now has 42 and test 48.
Asking one team's questions of another team was rejected as a shortcut, because every AMI team
designs the same remote and discusses the same topics.

Reader r5 (from `LITERATURE.md`): the model returns only line ids, a verbatim quote and a rough
type; code locates the quote; a separate call writes the statement seeing only those lines; status
("agreed" or "stated") and speakers come from code; the best search scores are recorded so an
evidence gate can be set on dev.

### Dev, choosing the configuration

The rule, fixed before looking: maximise steps found while inventing at most 1 answer in 8
never-discussed questions (5 of 42).

| Dev, qwen2.5:7b | Steps found (60 s) | Complete traces | Invented, never-discussed |
|---|---|---|---|
| r4, no filter | 0.62 | 4/12 | 31/42 |
| r5, no filter | 0.45 | 2/12 | 17/42 |
| r5, writer's "addresses the question" flag | 0.07 | 0/12 | 1/42 |
| **r5, search-score gate 0.70** | 0.28 | 1/12 | 1/42 |

The writer's own flag rejected nearly everything, the same 7B self-judging failure seen twice
before. The gate on the best dense-search score was the only setting that met the rule, and it
cost most of the recall, because the best scores of real and never-discussed questions overlap
(medians 0.74 and 0.64, but never-discussed questions reach 0.75).

### Test, run once with configurations recorded in advance

`results/query/test/preregistered.json` was written before these runs.

| Test, qwen2.5:7b | Steps found (60 s) | Exact line | Complete traces | Lookups answered | Invented, never-discussed |
|---|---|---|---|---|---|
| r4, no filter | 0.70 | 0.50 | 10/21 | 11/11 | 42/48 |
| r5, no filter | 0.50 | 0.14 | 5/21 | 10/11 | 34/48 |
| **r5, gate 0.70 (primary)** | 0.36 | 0.10 | 4/21 | 9/11 | 4/48 |

### What this shows

With enough never-discussed questions to measure it, the earlier reader invents an answer for 88
percent of topics that were never discussed, far worse than the 6 of 8 the small sample suggested.
Quote-first reading lowers that to 71 percent but also finds fewer real steps and lands on the
exact line much less often, which suggests the relocated quotes are shorter spans that miss the
gold lines. The search-score gate brings invented answers down to 8 percent, which meets the rule,
but only by also refusing most real questions: about a third of steps are found and 4 of 21 traces
are complete.

So with a 7B model and plain embedding scores there is no setting that is both safe and useful:
the configuration that rarely invents answers misses two thirds of what happened. This is the
trade-off the literature predicts when relevance is judged by embedding similarity, and it is the
case for the next step, a trained cross-encoder reranker as the evidence gate, which is reported
to separate relevant from irrelevant evidence far better. That needs a model download and was not
done in this round. The status field is now computed in code but remains unmeasured, because the
gold has no status labels.

## Round 3: a cross-encoder reranker as the evidence gate

Added later on 28 September 2026. `rerank.py` scores the 40 best fused candidate windows per
meeting for every question with `BAAI/bge-reranker-v2-m3` (568M parameters, about 1.1 GB of GPU
memory in half precision, 120 passages in 1.5 s on the laptop). It was checked against the model
card's own example first (logits -8.19 and 5.27, matching). Raw logits are kept, because a sigmoid
squashes conversational passages to about zero. The gate answers only if the best reranker score
over the project's candidates reaches a threshold; otherwise the answer is "not discussed". Because
the gate only decides whether to answer, it was applied to the existing r4 and r5 answers without
rerunning the language model.

### Separation

| | Dev | Test |
|---|---|---|
| Reranker, real vs never-discussed questions (AUC) | 0.996 | 0.992 |
| Embedding similarity, same (AUC) | 0.935 | not computed |

On dev the best reranker score of every real question fell between -4.71 and -0.31, and of every
never-discussed question between -8.96 and -4.61. As a passage picker the reranker was mixed: gold
passages reached the top 3 more often (0.45 against 0.34) but the top 15 no more often, so the
existing 15-passage selection was kept and the reranker is used only as the gate.

### Choice on dev, then test once

Same rule as round 2. On dev, r4 with the gate anywhere from -5.5 to -4.8 kept every step it had
found (0.62) with 2 to 4 of 42 invented; -5.0 was recorded as the choice in
`results/query/test/preregistered_rerank.json` before test was scored.

| Test, qwen2.5:7b | Steps found (60 s) | Exact line | Complete traces | Lookups answered | Invented, never-discussed |
|---|---|---|---|---|---|
| r4, no gate | 0.70 | 0.50 | 10/21 | 11/11 | 42/48 |
| **r4 + reranker gate -5.0 (primary)** | **0.70** | **0.50** | **10/21** | **11/11** | **2/48** |
| r5 + reranker gate -5.0 | 0.50 | 0.14 | 5/21 | 10/11 | 1/48 |

On test no real question fell below the gate (0 of 32) and 2 of 48 never-discussed questions
passed it.

### What this shows

The trained reranker removes the trade-off round 2 could not escape. The same 7B reader keeps all
of its recall, 70 percent of steps and 10 of 21 complete traces, while invented answers to
never-discussed topics fall from 42 of 48 to 2 of 48. This matches the literature's
recommendation that the absolute relevance score of a cross-encoder, not embedding similarity or
the reader's own judgement, is what should decide whether there is anything to answer from.

What it does not fix: within a real trace the reader still misses about 30 percent of steps and
about two thirds of its events are not on a gold step (some real but absent from AMI's incomplete
gold, some noise). Those are the next targets, through a claim checker, better passage selection
and a larger reader. The gate was chosen on dev and tested once on 80 questions from four teams,
all from the same AMI remote-control scenario, so it should be re-checked on real meetings before
anyone relies on the threshold.

## Run-to-run variation

The reranker gate was then built into `query.py` (`--gate -5.0`): the reranker scores every
question first and is unloaded before the reader runs, because sharing the 8 GB GPU pushed the 7B
reader 19 percent onto the CPU and doubled its time per question. On dev, 40 of 54 questions were
answered "not discussed" without calling the reader, and the 14 that passed took about 30 s each.

Rerunning dev this way exposed something that affects every comparison above: the reader's output
is not reproducible. With temperature 0, a fixed seed and the same passages, only 1 of the 14
passed questions produced identical events to the earlier r4 run; the rest were similar in
substance but worded differently, and occasionally different in content (one run says the team
moved from a battery to the hand dynamo, the other to kinetic energy). GPU arithmetic is not
bit-for-bit repeatable, and a small early difference changes the rest of the generation. Gate
scores differed only in the third decimal, which changed no decision.

The effect on the score is material: the same configuration found 0.62 of dev steps once and 0.69
the second time, with invented answers at 2 of 42 both times. So differences of this size between
reader versions in the tables above are within run-to-run noise. The large effects (15 against 3
passages per meeting, and the gate taking invented answers from 42 to 2 of 48 on test) are far
outside it; the smaller ones, such as r4 against r5 on recall, need several repeated runs per
configuration before they can be trusted. Future comparisons should report the mean and spread of
at least three runs.

## Checking whether events are supported: MiniCheck

To measure a claim checker, 76 dev events from the r4 reader were hand-labelled for support only:
does the statement follow from the cited lines plus three turns either side, which is exactly what
the checker sees (`support_labels.dev.json`, labelled by Claude, not a human). 51 were supported and
25 were not; the unsupported ones were mostly "the team agreed" where one person had only proposed
it, plus wrong speakers and wrong details.

`checker.py` runs MiniCheck-Flan-T5-Large with the input format and scoring taken from MiniCheck's
own inference code. It passed a sanity check (0.946 for a supported claim, 0.005 and 0.007 for two
unsupported ones) and scored the 76 events in 2 s using 1.46 GB of GPU memory. Loading it peaked at
4.0 GB of RAM, more than expected, because its weights ship only in the older PyTorch format. The
smaller HHEM checker could not be tested: its custom model code does not load with transformers 5.

| MiniCheck threshold | Supported events kept | Unsupported events dropped | Balanced accuracy |
|---|---|---|---|
| 0.1 | 0.49 | 0.76 | 0.63 |
| 0.3 | 0.39 | 0.88 | 0.64 |
| 0.5 | 0.35 | 0.88 | 0.62 |

AUC 0.68. That is well below the roughly 77 percent balanced accuracy reported for this checker on
meeting summaries, and it is too strict to use as a filter here: to remove most unsupported events
it also throws away about 60 percent of the supported ones. The likely reasons are that our
evidence is disfluent speech split into short turns ("yeah", "uh", half sentences) rather than
written text, and that agreement is spread across speakers, which the literature on dialogue
consistency (TofuEval) says makes these checkers raise false alarms. The labels are one annotator's
and only 76 events, so the numbers are indicative.

At this accuracy the checker is better used as a flag than a filter: show a "low support" marker on
an event for the person reviewing the trace, rather than deleting it. Ways to make it a usable
filter, not tried yet: giving it more surrounding turns, cleaning disfluencies before checking,
checking the claim against the lines that actually contain agreement, or a larger checker
(Bespoke-MiniCheck-7B, whose licence is non-commercial).

## Part B: our own transcription instead of AMI's human transcripts

Run on the night of 28 to 29 September 2026. `asr.py` downloaded each person's headset channel for
the 32 dev and test meetings from the AMI mirror (which limits each connection to about 0.5 MB/s,
so 8 downloads ran in parallel) and transcribed them with the repo's own pipeline, faster-whisper
`small` with VAD, speakers taken from AMI's channel-to-speaker map. All 16 test meetings were
transcribed. On dev, one file (TS3006c channel 2) returns HTTP 403 from the mirror, so TS3006c and
TS3006d are missing. The job ran with a RAM guard and a 04:30 IST stop because the machine was
shared overnight; neither was triggered.

Scoring is by time instead of by line id, because AMI's gold decisions point at lines of the human
transcript that do not exist in ours: a cited segment that overlaps a gold line in time counts as
exact, and one starting within 60 s counts as near.

### The transcription

| Whisper `small` on AMI test headsets, scored per speaker against the human transcript | |
|---|---|
| Substitutions | 6.5% |
| Deletions | 7.1% |
| Insertions | 122.6% |
| Word error rate | 136% |

On each person's own speech the error is about 14 percent. The insertions are microphone bleed:
each headset also hears the other people at the table, and Whisper transcribes them, so most things
said appear in two to four channels, each attributed to a different speaker. This is the bleed
problem the round-two capture research described as unsolved, measured.

### Tracing on it, test, same configuration (r4 reader, reranker gate at -5.0)

| | Human transcript | Our transcript |
|---|---|---|
| Gold passages retrieved | 0.90 | 0.82 |
| Steps found, within 60 s | 0.70 | 0.66 |
| Steps found, exact line | 0.50 | 0.42 |
| Complete traces | 10/21 | 7/21 |
| Single-decision lookups answered | 11/11 | 11/11 |
| Invented, never-discussed | 2/48 | 4/48 |

The gate blocked only 1 real question on the new transcripts. Average time per question was 14.5 s.

### What this shows

The pipeline degrades much less than the transcript does. Despite the duplicated bled speech, steps
found fell from 70 to 66 percent and invented answers stayed low, which suggests the retrieval and
gate are robust to noisy, repetitive text. Complete traces fell more, from 10 to 7 of 21, and that
is the one difference clearly larger than the run-to-run noise measured earlier (about 0.07 on step
recall); the others are single runs and within it.

What it does not show: who said what. Bled speech is attributed to whichever microphone picked it
up, so any claim about who proposed or agreed to something is unreliable on this transcript, and
that was not measured. The duplication may also flatter time-based scoring slightly, since the same
moment appears in several channels. Removing bleed (keeping, for each moment, only the channel where
the speech is loudest) is the obvious next step and would fix both.

### Removing microphone bleed

`dedup.py` keeps a transcript segment only if its own headset's energy over the segment is within a
margin of the loudest headset, on the reasoning that a person's own microphone hears them loudest.
The margin was chosen on the 14 transcribed dev meetings by the lowest word error rate that keeps at
least 70 percent of speech credited to the right speaker (by time overlap with the human
transcript's speaker), and then applied unchanged to test. It reads audio in short slices and used
about 110 MB of RAM.

| Dev | WER | Deleted | Inserted | Right speaker |
|---|---|---|---|---|
| No cleanup | 125% | 7.5% | 110.5% | 27% |
| 0 dB (own channel must be loudest) | 35% | 30.5% | 1.3% | 80% |
| **3 dB (chosen)** | 31% | 24.6% | 2.0% | 72% |
| 6 dB | 28% | 19.3% | 3.5% | 65% |
| 10 dB | 26% | 14.0% | 6.4% | 55% |

On test, 3 dB gives WER 29.4% (4.0% substituted, 23.5% deleted, 1.9% inserted) and 76% of speech
credited to the right speaker, against 27% without cleanup. So before cleanup, "who said what" on
our transcript was wrong most of the time. The remaining error is mostly deletion: genuine speech is
dropped when someone else is louder at the same moment.

| Test, r4 + reranker gate | Human transcript | Raw ASR | Cleaned ASR |
|---|---|---|---|
| Gold passages retrieved | 0.90 | 0.82 | 0.96 |
| Steps found, within 60 s | 0.70 | 0.66 | 0.70 |
| Steps found, exact line | 0.50 | 0.42 | 0.50 |
| Complete traces | 10/21 | 7/21 | 9/21 |
| Lookups answered | 11/11 | 11/11 | 11/11 |
| Invented, never-discussed | 2/48 | 4/48 | 3/48 |
| Real questions wrongly gated | 0 | 1 | 0 |

With bleed removed, tracing on our own transcription matches tracing on AMI's human transcripts on
every measure, within the run-to-run noise measured earlier, even though a quarter of the words are
missing. Decisions are usually stated more than once and by more than one person, so losing some
lines rarely loses a decision, while removing the duplicated bleed made retrieval cleaner (0.96).
The practical conclusion for the product is that per-person capture needs this kind of cleanup, and
that with it, Whisper `small` is good enough for the decision trace on this kind of meeting. It is
still one run on one corpus of scripted remote-control meetings with close headset microphones;
laptop microphones in a real room will bleed differently.

## Repeat runs: how stable the headline numbers are

Because the reader is not reproducible, the test configuration (r4 reader, reranker gate at -5.0)
was run three times each on human and on bleed-cleaned transcripts (`repeats_summary.json` in
`results/query/test/`). Mean, with the range over three runs in brackets:

| Test | Human transcript | Cleaned ASR transcript |
|---|---|---|
| Steps found, within 60 s | 0.70 (0.70 to 0.70) | 0.71 (0.70 to 0.72) |
| Steps found, exact line | 0.46 (0.44 to 0.50) | 0.51 (0.50 to 0.52) |
| Complete traces, of 21 | 9.3 (9 to 10) | 9.0 (9 to 9) |
| Lookup steps found | 0.62 (all runs) | 0.62 (all runs) |
| Invented answers, of 48 never-discussed | 2 (all runs) | 3 (all runs) |
| Real questions wrongly gated | 0 | 0 |

On test the numbers are much steadier than the two dev runs suggested (0.62 against 0.69): the
wording of events changes from run to run, but which gold steps are found hardly does, and the
gate's decisions are identical every time. These are the figures to quote, with the caveat that
they come from one corpus of scripted meetings and one 7B reader.

## Fixing "the team agreed": three attempts, none kept

About a third of r4's dev events are not supported by the lines they cite (25 of 76, hand
labelled), and the most common reason is overstatement: a proposal from one person written up as
"the team agreed" or "the team decided". `overclaim.py` flags these with a regex for group
agreement wording, checked against `status_from_code`, which only calls something agreed when the
transcript shows a strong cue or two other speakers assenting.

**r6, rules in the reader prompt.** The reader was told to write in reported speech ("C proposed
that...") and to claim agreement only when others assent in the cited lines. On dev the flagged
rate went up, not down (0.21 and 0.22 over two runs, against 0.18 for r4), and only 39 of 85
statements used the reported form. A 7B model does not hold a style rule while also doing the
retrieval reading, so this was dropped.

**r7, a separate rewrite step.** Each r4 statement was rewritten by the same 7B model in a second,
narrow call that sees only the question, the statement and the cited lines, and is asked to say who
said what. Events, times and cited lines are untouched, so recall cannot change. On the 76 dev
events group-agreement claims fell from 27 to 6 and flagged overclaims from 14 to 5 (18.4 to 6.6
percent), in 84 s.

The proxy only counts one kind of error, so the r7 statements were hand labelled for support
(`support_labels_r7.dev.json`), blind: shuffled with 20 already-labelled r4 statements under
anonymous ids. All 20 r4 items got the same label as before, so the labelling is consistent.

| Dev, same 76 events | r4 | r7 |
|---|---|---|
| Supported by the cited lines | 51 | 51 |
| Unsupported statements fixed by the rewrite | | 14 |
| Supported statements broken by the rewrite | | 14 |

Support did not move, because the rewrite swaps one error for others:

- **Wrong speaker.** Most of the 14 breaks keep r4's content but pin it on the wrong person ("C
  proposed that the case be made of plastic" when C was not the one). Naming a speaker is exactly
  what a 7B model gets wrong, and r4's vaguer "the case was agreed to be made of plastic" was at
  least true. Checked in code, 13 of the 76 rewrites open with a speaker who does not appear in
  any of the cited lines.
- **Agreement comes back.** A few rewrites still add "A and D agreed" or "the team decided" that
  the lines do not show.
- **Hollow fixes.** About five of the 14 fixes are supported only because they became trivial or
  drifted off the question ("C said yeah that's true", "D said that now they have to come up with
  a decision"). A true but empty step is not an improvement for a person reading the trace.

So the agreement overclaim is fixed and the overall error rate is not. r7 is not run on test and
the demo keeps r4 wording. The useful lesson is where the fix has to live: the demo already takes
speakers and the agreed or stated badge from the transcript in code, and the next thing to try is
to go further, so that the model writes only the content ("use a radio signal for the locator")
while code prefixes the speaker and the status. That removes both of r7's failure modes by
construction, because the model is never asked who said it.

### r8: speakers and agreement from code, content from the model

The r7 result suggested taking the attribution away from the model altogether. `restate.py` keeps
r4's events and asks the 7B model only for the content of each one, as a short phrase with no
speaker and no agreement. Code then writes the statement as "C: use a radio signal for the locator
(A and D agreed)". The speakers come from the cited lines, and the agreement tail comes from
`agreement_from_code`, the same check behind the agreed badge, extended to return who agreed. The
mechanical overclaim count fell to 2 of 76, against 14 for r4 and 5 for r7. It took 197 s for all
54 dev traces.

Blind hand labels, done the same way as for r7 with 20 fresh r4 items mixed in:

| Dev, same 76 events | r4 | r7 | r8 |
|---|---|---|---|
| Supported by the cited lines | 51 | 51 | 37 |

This labelling pass was stricter than the earlier ones: 4 of the 20 hidden r4 items got 0 this
time after getting 1 before (all four overstate finality, e.g. "the LCD screen design was
rejected"). Scaled for that, r4 would score about 41 under this pass, so r8 is somewhat worse,
not better. Of the 23 statements r8 broke, the reasons are:

- **The agreement tail, about 10.** `agreement_from_code` counts a "yeah" from two people anywhere
  in the next six turns. As a stated or agreed badge that looseness was tolerable, but printed as
  "(A and D agreed)" it becomes a named claim, and it is often wrong: the "yeah" answers a
  different point, or the next speaker says "No".
- **The citation, about 7.** Code credits whoever spoke the cited lines, and r4 often cites the
  line next to the right one, such as a listener's "yeah" or the turn after the proposal. r4's
  vague "the team proposed..." hid that. Naming the speaker exposes it. This is the same weakness
  as the exact-line figure on test (0.46): the reader finds the right moment but not the right
  line.
- **The content, the rest.** The model still wrote "the team agreed" or "was changed" inside the
  content in 6 of the 76, despite the instruction.

### What the three attempts show

The unsupported third of r4's statements does not come mainly from wording that a rewrite can
fix. Each attempt removed the overclaim it targeted and exposed another error that r4's vague
wording had been covering, because a 7B reader's citations are only approximately right. Naming
people more precisely makes the statement more checkable, and on this reader it therefore fails
more often. None of r6, r7 or r8 goes to test. The demo keeps the r4 wording with the agreed
badge, and it shows the cited lines under every step, which is the actual safeguard.

Two things would move this, and neither is a prompt. The first is more precise citations: a
second pass that picks, within the cited window, the line that actually carries the proposal, or a
bigger reader. The second is a stricter agreement check before anyone's name is printed next to
it: the reply has to come right after the proposal and must not be followed by a "no" or a
counter-proposal.

### The agreement check measured against AMI's own annotations

AMI's manual annotations link replies to the utterance they answer and type them as agreement or
objection. On dev, every act AMI tags as Suggest or Offer (1,348 proposals, 478 of them with an
agreeing reply from someone else) was run through `agreement_from_code`:

| | |
|---|---|
| Precision of "agreed" | 0.51 |
| Recall of "agreed" | 0.49 |
| Proposals with a marked objection that code calls agreed | 26 of 60 |
| People named as agreeing who did agree | 292 of 981 (30 percent) |

The annotators may not link every agreeing reply, so precision may be somewhat understated, but
the check is close to a coin flip. That is the direct reason r8's "(A and D agreed)" tails failed,
and it means the demo's agreed badge is not yet reliable either. The same annotations exist for
about 130 meetings outside dev and test, which is enough to train and test a replacement.

## Re-citing events to the exact line: no gain

`refine.py` takes each r4 event (gate at -5.0), scores the lines around its citation against the
statement with the bge cross-encoder, skips backchannels, and moves the citation to the best line.
No language model runs, so which events exist cannot change. `per_event.py` measures, for events
within 60 s of a gold step, whether the cited line is a gold line and whether its speaker spoke one.

| Dev, 30 or 31 events near a gold step | Cites a gold line | Speaker of a gold line | Steps found exactly |
|---|---|---|---|
| Reader's own citation | 0.467 | 0.90 | 0.414 |
| Best line within 3, keep reader's unless 1 logit worse | 0.484 | 0.84 | 0.483 |
| Best line within 1, keep reader's unless 1 logit worse | 0.484 | 0.90 | 0.448 |
| Question plus statement as the query, within 1 | 0.500 | 0.90 | 0.448 |

Every setting is within one event of the reader's own citations, and the wider windows make the
speaker worse. The lines around a citation are all on the topic, so a relevance scorer cannot tell
the proposal from the reply to it. The reader's speaker is also already that of a gold line 90
percent of the time for events near a gold step, which leaves little to gain, and 30 events cannot
show a small gain. Not run on test. Separating a proposal from its replies is a dialogue-act
question, which is where the agreement work below goes.

### Rules and a trained detector for agreement

`agreement_eval.py` now scores at two levels. On a single proposal line, the current check looks
worse than it is, because people make one proposal over several lines and AMI links the reply to
the last of them. The fair unit is the proposal plus the proposer's next lines, which is also what
the pipeline passes (the cited span), so the figures below use that.

**Word rules** (`agreement_rules.py`): an objection veto ("no", "yeah but", a leading "well"),
skipping backchannels, and stopping at the first substantive reply. On dev each rule cut the
objections called agreed (45 of 110 down to 4) but also cut recall (0.42 down to 0.07), with
precision flat at 0.70 to 0.74. The words cannot separate an agreeing "Yeah." from a backchannel
"Yeah.": AMI tags the same word both ways, and most of its agreeing replies are a bare "Okay." or
"Yeah." tagged Assess.

**A trained detector** (`agreement_model.py`): logistic regression over the reply's words plus its
length, distance from the proposal, overlap with the proposer and shared content words, trained on
AMI's reply links in the 107 annotated meetings outside dev and test (32,558 replies, 2,672
agreeing). On dev it separates agreeing replies with AUC 0.84. Its highest-scoring mistakes are
mostly replies AMI tags Backchannel ("Okay.", "Yeah."), the case text and timing cannot settle; a
few look like agreements AMI did not link. The threshold was fixed on dev before test
(`results/agreement_preregistered.json`): match the current rule's recall and maximise the share of
named agreers who agreed, because a name printed next to "agreed" is a claim about a person.

| Proposal level | Dev, current | Dev, detector 0.8 | Test, current | Test, detector 0.8 |
|---|---|---|---|---|
| Proposals (gold agreed) | 1,348 (801) | 1,348 (801) | 1,266 (607) | 1,266 (607) |
| Precision of "agreed" | 0.72 | 0.74 | 0.70 | 0.66 |
| Recall of "agreed" | 0.42 | 0.40 | 0.37 | 0.38 |
| Objections called agreed | 45 of 110 | 41 of 110 | 26 of 62 | 11 of 62 |
| Named agreers who agreed | 40 percent | 56 percent | 43 percent | 54 percent |

On test the detector does what it was chosen for, with less than it promised on dev: names are
right 54 percent of the time against 43, and objections called agreed fall from 26 to 11 of 62,
while the plain agreed or stated call is no better (precision 0.66 against 0.70, recall the same).
So it is better at the part that matters most, and still not good enough to print names: one named
agreer in two is wrong. The demo keeps its agreed or stated badge without names. Separating the
two kinds of "yeah" most likely needs the audio (a backchannel is said quietly and overlaps the
speaker), which the transcript does not keep; with the audio deleted after transcription, that
would have to be measured at transcription time and stored as a feature.
