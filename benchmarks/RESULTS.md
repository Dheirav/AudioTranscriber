# LibriSpeech test-clean results

Run on 27 September 2026, finished around 21:00 IST. The plan behind it is in
`EXTERNAL_BENCHMARK.md`, and the raw per-utterance output is in `results/`.

## Setup

- **Data:** LibriSpeech `test-clean`, all 2,620 utterances, 5.4 hours, 40 speakers.
- **Pipeline:** the repo's own code, not a hand-written Whisper call. The file runs go through
  `transcriber.transcribe_audio` with the CLI's defaults (beam size 5, VAD filter on). The
  `loudnorm` runs first go through `audio_utils.prepared_audio`, exactly as `main.py` does.
- **Settings:** language fixed to `en` rather than auto-detected, float16 on an RTX 4060 Laptop
  GPU (8 GB, driver 595.97), under WSL2.
- **Scoring:** corpus-level WER with `jiwer` 4.0.0. Both reference and hypothesis go through
  Whisper's `EnglishTextNormalizer`, using the `whisper-normalizer` 0.1.15 port, so the numbers
  are comparable with published Whisper results.
- **Versions:** faster-whisper 1.2.1, CTranslate2 4.6.2, PyAV 16.0.1, FFmpeg 6.1.1. Checkpoints
  are the Systran faster-whisper conversions from the Hugging Face hub.

## Results

| Run | WER % | Sub % | Del % | Ins % | Speed (x real time) | Peak VRAM MB |
|---|---|---|---|---|---|---|
| file / tiny / loudnorm | 6.59 | 4.95 | 0.57 | 1.07 | 20.3 | 617 |
| file / tiny / raw | 6.61 | 4.96 | 0.58 | 1.07 | 18.6 | 389 |
| file / base / loudnorm | 4.74 | 3.61 | 0.51 | 0.62 | 17.1 | 480 |
| file / base / raw | 4.75 | 3.63 | 0.52 | 0.59 | 19.2 | 363 |
| file / small / loudnorm | 3.13 | 2.39 | 0.40 | 0.34 | 15.1 | 1074 |
| file / small / raw | 3.16 | 2.39 | 0.41 | 0.35 | 16.0 | 842 |
| file / medium / loudnorm | 2.65 | 1.85 | 0.41 | 0.39 | 9.7 | 2597 |
| file / medium / raw | 2.60 | 1.85 | 0.40 | 0.35 | 10.5 | 2155 |
| file / large-v3 / loudnorm | 2.45 | 1.31 | 0.24 | 0.89 | 7.4 | 5101 |
| file / large-v3 / raw | 2.34 | 1.31 | 0.24 | 0.79 | 6.5 | 5106 |
| realtime / tiny | 10.48 | 6.95 | 1.01 | 2.52 | 16.3 | 241 |
| realtime / base | 7.28 | 4.84 | 0.73 | 1.71 | 14.2 | 656 |

Accuracy improves steadily with model size, but the gains shrink quickly. Going from tiny to
small cuts WER by more than half (6.6 to 3.1), while going from small to large-v3 only takes
it from 3.1 to 2.4, at roughly half the speed and five times the memory. This suggests `small`
is the right default for file transcription on this kind of audio, and `large-v3` is only
worth it when the last point of accuracy matters.

## Does the FFmpeg loudnorm step help?

On this data, no. The paired difference (loudnorm minus raw) is tiny for every model, and a
bootstrap over speakers (5,000 resamples, 40 speakers) puts every 95% interval across zero:

| Model | loudnorm minus raw (WER points) | 95% CI |
|---|---|---|
| tiny | -0.01 | -0.08 to +0.05 |
| base | -0.01 | -0.07 to +0.05 |
| small | -0.02 | -0.06 to +0.02 |
| medium | +0.05 | -0.03 to +0.16 |
| large-v3 | +0.11 | -0.19 to +0.42 |

There is an important limit on this. LibriSpeech is audiobook speech that is already recorded
at fairly consistent levels, which is exactly the case where loudness normalisation has
nothing to fix. So the result shows that loudnorm does not help on clean, well-levelled
speech. It does not show that loudnorm is useless on very quiet recordings or recordings with
big level swings, because none are in this set. Before dropping the step, it is worth one more
test on that kind of audio, for example this set re-run with the gain scaled down by 20 to
30 dB.

The step costs one FFmpeg process per file, which averaged 0.33 s per utterance while running
8 in parallel. That matters for thousands of short clips and not for a single long recording.

## Real-time path

Streaming the same audio through the pause-based chunker costs accuracy: tiny goes from 6.6%
to 10.5% and base from 4.7% to 7.3%. Insertions rise the most in relative terms (tiny 1.07 to
2.52), which fits chunk boundaries producing repeated or hallucinated fragments.

This comparison mixes two changes, though. The real-time path decodes greedily (beam size 1)
while the file runs use beam size 5, so part of the gap is greedy decoding and part is the
chunking. Running the file path in fast mode (`-f`) would separate the two, and it is the
obvious next measurement if the real-time accuracy needs improving.

## Real-time latency

Measured on 1 December 2026 with `benchmarks/latency.py`, which feeds a clip to the real
chunker and worker at exactly real-time pace (0.1 s of audio per 0.1 s of clock) and times each
chunk. Same GPU as above, greedy decoding, `language="en"`, 6 s cap. Seconds, median with the
worst chunk in brackets (11 to 17 chunks per run, so the worst chunk is also about the 95th
percentile):

| Stream | Model | Chunks | Audio end to text | Of which pause detection | Of which decoding | First word of the chunk waited |
|---|---|---|---|---|---|---|
| Paused (clip as recorded) | tiny | 15 | 0.72 (0.90) | 0.42 | 0.25 | 3.6 (6.5) |
| Paused | base | 17 | 0.82 (0.94) | 0.43 | 0.36 | 3.7 (6.5) |
| Continuous (pauses cut to 0.15 s) | tiny | 11 | 1.32 (1.43) | 0.97 | 0.33 | 6.4 (6.5) |
| Continuous | base | 11 | 1.32 (1.55) | 0.97 | 0.42 | 6.5 (6.7) |

Queueing behind an earlier chunk never happened (wait was 0.0 s in every run), and the feeder
never fell behind real time.

What this shows. Text for a stretch of speech appears about 0.7 to 0.8 s after it ends when the
speaker pauses, and about 1.3 s after the end of a chunk when nobody pauses. Most of that is
deciding the speaker has stopped (0.4 s of required silence plus the check cadence), not the
model, which decodes a chunk in 0.25 to 0.55 s on this GPU.

The last column matters more for reading a live transcript. A chunk is only sent when it ends,
so its first word has waited for the whole chunk to be spoken: 3 to 4 s in the paused stream and
about 6.5 s in continuous speech, where chunks end at the cap. That is the real ceiling on how
live this feels, and it is set by `--max-chunk` (6 s by default), not by the model. A smaller cap
would cut it at the cost of more mid-phrase cuts, which has not been measured here.

Limits. The input is one speaker reading Harvard sentences, repeated, from `tests/fixtures`, so
it says what the engine costs, not how it behaves on a noisy or overlapping meeting. It is the
engine only: the live UI polls every 0.5 s, which is not included, and the chunk's own audio
ends about 0.1 s after the last spoken sound because of the padding. The "paused" stream is the
only one with the pauses a person actually makes, and its 1 s gaps are longer than most. Chunk
counts differed by one or two between two runs of the same stream, so treat the tenths as noise.
Larger models and CPU were not measured. Per-chunk timings are in `results/latency.json`.

Reproduce: `venv/bin/python benchmarks/latency.py`, about 5 minutes, with
`./tools/latency_progress.sh --watch` for progress.

## Real-time path on real meeting speech, and the cost of a smaller cap

Run on 1 December 2026 with `benchmarks/realtime_ami.py`. Everything above is clean read speech.
Here the real chunker and worker run on AMI headset audio: people designing a remote control, with
overlap, hesitations and bleed from the next seat. Each slice is a 5 minute stretch (from the
1 minute mark) of the busiest speaker's headset channel, scored against that person's own words in
the human transcript. Four meetings from AMI's dev split and four from its test split, 8 slices,
one run per setting. The comparison was run at caps of 3, 4 and 6 s.

Bleed affects how to read the table. A headset also hears its neighbours, so Whisper transcribes
some of their speech, and against one person's own words that counts as insertions. Substitutions
plus deletions are the cleaner measure of how well the wearer's own speech was transcribed, and
every cap sees the same bleed, so differences between caps are comparable.

Test split (4 slices, 1,859 reference words), percent of reference words:

| Model | Cap | Sub + del | Insertions | WER | First word waited, median (95th pct) |
|---|---|---|---|---|---|
| tiny | 3 s | 16.9 | 16.8 | 33.7 | 2.2 s (3.1 s) |
| tiny | 4 s | 17.7 | 17.2 | 34.9 | 2.7 s (4.2 s) |
| tiny | 6 s | 15.5 | 17.0 | 32.5 | 3.4 s (6.0 s) |
| base | 3 s | 13.0 | 14.7 | 27.7 | 2.2 s (3.1 s) |
| base | 4 s | 12.6 | 16.5 | 29.2 | 2.6 s (4.2 s) |
| base | 6 s | 11.0 | 13.2 | 24.2 | 3.4 s (5.9 s) |

What this shows. A smaller cap costs accuracy: about 1.5 to 2 points of substitutions plus
deletions for both models, and 3 to 5 points of full WER for base, because more speech is cut
mid-phrase. In return it bounds the tail of the delay, since the 95th percentile of how long a
chunk's first word waited tracks the cap almost exactly (3.1, 4.2 and 5.9 to 6.0 s). The median
barely moves, because people pause often: median chunk length was only 2.0 to 3.2 s, so the cap
only matters for the longest stretches. So a 4 s cap is a fair choice if a long wait matters more
than 1.5 to 2 points of accuracy, and 6 s stays the default because accuracy is the main thing
this tool is measured on. Each setting is one run, so differences under about a point are noise.

Paced runs on the first dev slice (2 minutes at real-time pace, tiny) put the delay from the end
of a chunk's audio to its text at a median of 0.59 s (cap 3), 0.72 s (cap 4) and 0.84 s (cap 6),
close to the 0.7 to 0.8 s measured on the Harvard clip, so the earlier latency figures hold on
real speech. Only 3 to 5 chunks per run, so this confirms the order of magnitude and not the
decimals.

### Tiny can run away on one channel

The dev table is not shown because one dev slice, IS1008a (speaker D), made tiny loop. It produced
440% and 603% WER in the full run at caps 3 and 6, almost all of it insertions, and in other runs
of the same slice the output ran to 2,180 and 5,273 words ("nd nd nd" repeated thousands of
times) against 298 reference words. Base did not loop (one run per cap, 8 slices), and nothing
like it appeared on the test split.

Two things about this channel are easy to misread. First, headset D hears the whole room, so even
a normal run has about 700 hypothesis words against 298 reference words (130 to 175% insertions).
That is bleed, not a loop, and it is the baseline for this slice. Second, the loop is not a
slow build-up. In a traced run it was one segment in one 4.75 s chunk: about 270 words of "nd we
were nd we were ...", with a compression ratio of 8.3 and an average log-probability of -0.09
(confident), at temperature 1.0. faster-whisper retries a failing window at higher temperatures
but accepts the last attempt whatever it looks like. Stray "nd" fragments from bled speech sat in
the prompt just before it, which fits a prompt-conditioned runaway.

What was tried:

- **Removing the 200 character prompt** made it far worse (1,671, 321 and 691 percent extra
  words, three runs), so the prompt stays.
- **A guard on compression ratio.** `realtime_transcriber.py` now drops any segment whose
  faster-whisper compression ratio is above 2.4, Whisper's own repetition threshold, and counts
  them in `dropped_segments`. A first test of this idea appeared to show it never fired, but the
  three guarded runs in that test happened not to loop, so it showed nothing either way. A
  proper check, 12 runs of this slice with the guard: no run produced more than 753 words, where
  runaway runs without it produced 2,180 to 5,273. It dropped 14 segments in 5 of the runs, every
  one of 111 to 220 words, so none was real speech. This is 12 runs on one slice, so it suggests
  the worst case is gone and does not prove it.
- **What the guard does not catch.** 4 of those 12 runs still repeated one three-word run 11 to
  41 times, in loops spread over segments that stay under the 2.4 limit. The same measure was not
  taken without the guard, so it is not known whether the guard reduced that milder form. A chunk
  whose loop is dropped also loses its real speech.

The cause of the loop is still not known beyond the above. Prefer base on noisy or bled audio,
which has not shown it in 8 slices. That is a small sample, and this is one headset in one
meeting. The loop was also not seen on the paced runs.

Limits. One run per setting, 8 slices, one speaker per slice, scripted-scenario meetings from one
corpus, European speakers, GPU only. This is not a Teams call, which has compressed audio and
laptop microphones. A real call is still the most useful missing test. Per-run numbers are in
`results/realtime_ami.json`. Reproduce with `venv/bin/python benchmarks/realtime_ami.py`, which
took 35 minutes here, and `./tools/realtime_ami_progress.sh --watch` for progress.

## VRAM

Peak memory is sampled from `nvidia-smi` every 0.5 s and taken relative to the level just
before the model loads, so it includes CUDA workspace and not just the weights. It is noisy by
a couple of hundred MB. The first run in the process (tiny, loudnorm) also paid for CUDA
context setup, which is why it reads higher than the raw run.

Even so, the picture is clear. The figures the repo used before came from the original OpenAI
Whisper (about 10 GB for large, 5 GB for medium). At float16, faster-whisper peaked at about
5.1 GB for large-v3 and about 2.2 to 2.6 GB for medium. `hardware_utils.recommend_settings`
only offers large-v3 on cards with 10 GB or more, so an 8 GB card like this one is sent to
`medium`, even though it ran large-v3 here alongside the 1.9 GB that Windows was already using.

## Why the speed column understates long-file speed

Each utterance is a separate `transcribe` call, and each call has a fixed cost of about 0.2 s
that does not depend on the model. Most of that is audio decoding through PyAV, log-mel
features and Silero VAD, all on the CPU and one after another, while the GPU sits mostly idle.
Whisper also pads every input to a 30 s window. With utterances averaging about 7 s, that fixed
cost is around half the total for the small models, which is why tiny (20x) and small (15x)
look so close. A single long file pays these costs once, so it will run faster than these
figures. The column is still fair for comparing models with each other, and for the real-time
path, which has the same short-chunk shape.

## Not covered

- `test-other`, the noisier split, which is the usual companion number.
- `large-v2`, and anything on CPU.
- Fast mode (greedy) on the file path, which is needed to split the real-time gap above.
- Real-time latency on speech other than one speaker reading, on CPU, or for models above
  base. The latency section above covers tiny and base on the GPU only.

## Reproducing

```bash
venv/bin/pip install -r requirements-dev.txt
./run.sh bench                       # about 5 hours on this machine
./tools/bench_progress.sh --watch    # progress, ETA from measured rates
```

`./run.sh bench --limit 20 --models tiny --realtime-models tiny` is a quick smoke test.
Running with `venv/bin/python` directly also works now: `transcriber.py` preloads the pip
cuBLAS and cuDNN libraries (fixed on 29 September 2026). The runs above were made before that
fix, through `run.sh`.
