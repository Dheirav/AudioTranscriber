# External benchmark: WER on LibriSpeech test-clean

## Why

This project has no accuracy number at all. It transcribes, and whether it transcribes well
is currently unknown and unstated.

LibriSpeech `test-clean` is the standard public test set for English ASR. A word error rate
on it is directly comparable to every published Whisper number, so it costs one evening and
turns "a Whisper-powered transcriber" into "a Whisper-powered transcriber at X% WER".

## Steps

1. Download LibriSpeech `test-clean` (~346 MB, 2620 utterances, freely available from
   openslr.org).
2. Run the existing batch transcription path over it. Use the real pipeline, not a
   hand-written call to Whisper — the point is to measure what this repo actually does,
   including any preprocessing or chunking it applies.
3. Compute WER with `jiwer`.
4. Report per model size actually supported (tiny / base / small / medium), with the
   wall-clock cost of each. The speed/accuracy table is the useful output, not a single
   number.

## Text normalization decides the number

This is the part that makes the result comparable or meaningless. Published Whisper WERs use
OpenAI's `EnglishTextNormalizer` (in `whisper.normalizers`). It handles casing, punctuation,
contractions, spelled-out numbers and British/American spelling. Raw string comparison against
LibriSpeech's uppercase unpunctuated references will produce a WER several points worse than
it should be, and the number will not match anything anyone else reports.

Use the same normalizer on both hypothesis and reference, and say so in the write-up.

## Done when

`README.md` carries a WER table for each supported model size on `test-clean`, with the
normalizer named and the exact Whisper version pinned.

## Worth doing next

`test-other` is the harder split (noisier, accented). Reporting both is the convention and
the gap between them is informative. If real-time microphone capture is a headline feature,
that path deserves its own number too, since streaming and batch decode differently.
