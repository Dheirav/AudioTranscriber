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
- Real-time latency. This measures accuracy and compute, not how long after speech the text
  appears.

## Reproducing

```bash
venv/bin/pip install -r requirements-dev.txt
./run.sh bench                       # about 5 hours on this machine
./tools/bench_progress.sh --watch    # progress, ETA from measured rates
```

`./run.sh bench --limit 20 --models tiny --realtime-models tiny` is a quick smoke test.
Launch through `run.sh`: running the script with `venv/bin/python` directly aborted on this
machine with a cuDNN load error, because only `run.sh` sets `LD_LIBRARY_PATH`.
