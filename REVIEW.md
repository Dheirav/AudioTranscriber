# AudioTranscriber: code review and improvement plan

Reviewed on 27 September 2026 against commit `c47b563`. Every file in the repo was read. The
two most serious findings were reproduced, not just inferred, and the commands are listed in
the evidence section at the end.

## Status on 29 November 2026

This review was written against `c47b563` and the sections below it are kept as the record
of what was found at the time, so they still describe the old code. Read this block for the
current state. `NEXT.md` has the wider picture.

All of 1.1 to 1.5, 2.1, 2.3 and 2.5 are fixed on `master` and `main`, and the README items
in section 4 are fixed too: the clone URL, the project structure, the faster-whisper link and
the "~2-3 second delay" claim, which was replaced by a measured figure on 1 December 2026
(`benchmarks/latency.py`, written up in `benchmarks/RESULTS.md`). The legacy `transcribe_system.py` and `windows_transcriber.py` are now thin
front ends over the shared engine in `realtime_transcriber.py`, so they use the same
pause-based chunking with a 6 s cap and not fixed 3 s chunks.

Still open:

- **Latency was measured on 1 December 2026** for tiny and base on the GPU: about 0.7 to 0.8 s
  from the end of a phrase to its text when the speaker pauses, 1.3 s when nobody does, and a
  chunk's first word waits for the whole chunk (up to 6.5 s at the cap). Only one speaker
  reading was tested.
- **2.6, recommendation thresholds** were rebased on the measured peak VRAM on 1 December 2026
  (large-v3 from 7 GB, medium from 4.5, small from 2.5). The headroom is a judgement, so a card
  other than the 8 GB benchmark card has not been checked.
- **2.2, true WASAPI loopback** on Windows. The silent overwrite in 1.6 is fixed: a taken
  output name now becomes `name-2`, and `--overwrite` restores the old behaviour.
- **2.4, loudnorm** is only settled for clean, well-levelled speech.

The rest of this block is the log from 27 September 2026, kept for the figures it quotes.

### Log from 27 September 2026

**Done:** 1.1 to 1.5, most of 1.6, 2.1, 2.3, 2.5, the Windows docstring half of 2.2, tests,
language option, SRT/VTT output, `requirements.lock`, `.gitignore`/`.gitkeep`, run.sh and
README fixes. 14 tests pass (`./run.sh test`), and the live UI test fails against the old
`app_live.py` with the original `AttributeError`, so it does guard the bug. On harvard the
real-time engine now gives six segments with no repeats, where the old one gave 14. It was
also checked end to end through parec on a temporary null sink.

**Not done:**

- Step 5 is now done: see `benchmarks/RESULTS.md`. `loudnorm` made no measurable difference on
  LibriSpeech, but that data is already well levelled, so 2.4 is not settled for quiet or
  uneven recordings. Peak VRAM is now measured (large-v3 about 5.1 GB), so the 2.6 thresholds
  can be corrected; that change has not been made yet.
- Fixed on 29 September 2026: running an entry point with `venv/bin/python` directly used to
  abort on cuDNN, because only `run.sh` set `LD_LIBRARY_PATH`, and the CPU fallback in
  `load_model` could not catch it. `transcriber.py` now preloads the pip cuBLAS and cuDNN
  libraries; checked by running GPU transcription with `LD_LIBRARY_PATH` unset, which aborts
  without the preload and works with it.
- True WASAPI loopback (2.2) and the silent overwrite of existing transcripts (1.6).
- Latency of the new real-time engine is unmeasured. Text now arrives when the speaker
  pauses, or after `--max-chunk` (6 s by default) of unbroken speech. That can be later than
  the old fixed 1.5 s cadence, but each phrase is sent only once.
- The old untracked `output/audio*.wav` files were left in place.

## Summary

The file transcription path works and is reasonably clean. The real-time side is where the
problems are. The live Streamlit UI cannot display anything, because its callback breaks on
the worker thread, and the real-time engine transcribes every stretch of audio twice, so its
transcript comes out duplicated. Beyond that, the repo has three separate real-time
implementations that have drifted apart, a model cache that ignores the device, and no tests
or accuracy numbers to catch any of this.

## 1. Bugs, in order of severity

### 1.1 The live UI never shows a transcript (`app_live.py:215`)

`on_transcription` runs on the transcriber's background thread and reads
`st.session_state.segment_queue`. Streamlit only binds session state to the script thread, so
on any other thread `st.session_state` has no attributes and the call raises
`AttributeError`. That exception is caught by the broad `except Exception` in
`realtime_transcriber.py:246`, printed to the terminal, and the segment is lost. The UI keeps
polling an empty queue.

There is a second effect. Because the exception fires before `chunk_count += 1`
(`realtime_transcriber.py:238`), the chunk counter never advances, so every timestamp in
`transcript_history` is computed as if it came from the first chunk.

**Fix:** capture the queue object on the script thread and close over that, not over
`st.session_state`:

```python
q = st.session_state.segment_queue
def on_transcription(segment):
    q.put({...})
```

Also narrow the `except Exception` around the transcribe call, or at least log the traceback,
because this bug was invisible precisely because it was swallowed.

### 1.2 Real-time transcription duplicates most of the text (`realtime_transcriber.py:204`)

The loop takes a 3 second window and then keeps the second half for the next window
(`audio_buffer[chunk_samples // 2:]`). That overlap is meant for continuity, but nothing
removes the words the two windows share, so every phrase is transcribed and emitted twice.
Feeding `input/harvard.wav` through `_transcribe_loop` with the tiny model produced this:

```
[  1.5-  4.5] The Stale smell of old beer lingers.
[  3.0-  6.0] lingers. It takes heat to bring out the up.
[  4.5-  7.5] takes heat to bring out the odor. A cold
[  6.0- 10.0] A cold dip restores health and
[  7.5-  9.9] dip restores health in zest.
```

Six sentences came out as 14 segments with most phrases repeated. The same pattern is in
`windows_transcriber.py:123`.

**Fix, simplest first:**

1. Drop the overlap and cut chunks on silence instead of on a fixed clock. Accumulate audio
   until the VAD sees a pause (or a hard cap of about 10 to 15 seconds), then transcribe that
   span once. Words stop being split at boundaries and nothing needs deduplicating.
2. If the overlap stays, keep only words whose timestamps fall in the new half of the window
   (`word_timestamps=True` gives you per-word times), which is a cheap version of the
   "local agreement" approach used by `whisper_streaming`.
3. Either way, pass the last sentence or so as `initial_prompt`, so the model has context
   across chunks. At the moment each 3 second chunk is decoded cold, which is part of why tiny
   hears "Tacos al pastor" as "Tuckles all past door".

### 1.3 The model cache ignores device and compute type (`transcriber.py:21`)

The cache key is only `model_size`. In the file UI, transcribing with `small` on CUDA and then
switching the device to CPU returns the cached CUDA model, so the device selector silently
does nothing. Key the cache on `(model_size, device, compute_type)`.

### 1.4 CUDA is the default even when it will not work

`main.py:189`, `transcriber.py:9` and the real-time CLI all default to `cuda`/`float16`.
`./run.sh cli file.wav` on a machine without a working CUDA stack crashes at model load
instead of falling back. `hardware_utils.get_gpu_info` makes this worse, because it treats
"`nvidia-smi` exists" as "CUDA works", and the README's own troubleshooting section shows
these are not the same thing (the cuDNN load error). Check with
`ctranslate2.get_cuda_device_count()` instead, and wrap `WhisperModel(...)` so a CUDA failure
retries on CPU with a clear message.

### 1.5 Fresh clones break on the `input/` folder

`input/` and `output/` are not tracked (git does not track empty directories). On a fresh
clone, `main.py` with no file argument calls `Path("input").iterdir()` and dies with
`FileNotFoundError`, and the file UI shows "input/ folder not found". Add
`input/.gitkeep` and `output/.gitkeep`, and have `list_media_files` return an empty list when
the folder is missing.

### 1.6 Smaller bugs

- **Shared temp path.** `extract_and_normalize_audio` always writes `output/audio_processed.wav`.
  Two browser tabs, or the CLI and the UI at once, overwrite each other's audio mid-run. Use a
  `tempfile.TemporaryDirectory()` and delete it afterwards.
- **int16 overflow.** `transcribe_system.py:77` and `windows_transcriber.py:80` scale by
  `32768`, so a full-scale sample of `1.0` becomes `32768`, which wraps to `-32768`. This
  disappears once the WAV round-trip is removed (see 2.1).
- **parec failure is silent.** In `_capture_loop_parec`, a wrong source name makes `parec`
  exit, `read()` returns empty, the loop breaks, but `is_running` stays `True` and stderr is
  never read. The caller thinks it is recording. Set `is_running = False` and surface
  `process.stderr`.
- **`--auto` is not scriptable.** `main.py:157` always asks "Use recommended settings?" via
  `input()`, which blocks in a script even though the README advertises the CLI for
  automation. Treat `-a` as "accept" and only prompt in interactive mode.
- **HTML injection in the live UI.** Transcribed text is pasted into `unsafe_allow_html`
  markup without escaping (`app_live.py:258`). A speaker saying something that decodes to
  `<script>` or a stray `<` breaks the layout. Use `html.escape(seg['text'])`.
- **Unbound `process`.** In `transcribe_system.py:190`, if `Popen` itself fails, the
  `finally` block references a name that was never assigned.
- **Silent overwrite.** Both UIs write `output/<stem>.txt` and replace any earlier transcript
  of a file with the same name without warning.

## 2. Design problems

### 2.1 Three real-time engines that have drifted apart

`realtime_transcriber.py`, `transcribe_system.py` and `windows_transcriber.py` each have their
own capture loop, their own WAV writer, their own silence check and their own copy of the
transcribe call, and they already disagree (scaling constant, overlap, silence threshold,
whether the transcript is saved on exit). `windows_transcriber.py` also bypasses
`transcriber.load_model` entirely.

`faster-whisper` accepts a `numpy.ndarray` directly (`transcribe(audio: str | BinaryIO |
ndarray)`), so writing each chunk to a temp WAV and reading it back is unnecessary disk I/O on
every chunk. The fix is one engine with pluggable capture sources:

```
capture/  sounddevice.py  parec.py  (wasapi loopback later)
engine.py     buffer -> segment on silence -> model.transcribe(np_array)
cli.py, app_live.py   thin front ends over engine.py
```

`transcribe_system.py` then becomes `realtime --parec --source auto`, and the Windows script
becomes a capture backend rather than a whole program.

### 2.2 The Windows script does not do what its docstring says

It claims "WASAPI loopback", but `sounddevice` does not expose WASAPI loopback capture. The
script actually depends on the user having a "Stereo Mix" style device enabled, and the
keyword `'wasapi'` in `find_loopback_device` will match on host API names that include
ordinary microphones. Many Windows devices also refuse a 16 kHz stream, so opening at the
device's native rate and resampling is safer. For real loopback, `soundcard` or
`PyAudioWPatch` support it properly. At minimum, correct the docstring.

### 2.3 File transcription logic is duplicated

`app_ui.transcribe_with_progress` is a copy of `transcriber.transcribe_audio` with a progress
callback added. Give `transcribe_audio` an optional `on_progress(done_s, total_s)` callback and
use it from both the CLI (driving `tqdm` with `total=info.duration`, which gives a real ETA
instead of the current count of segments with no total) and the UI.

### 2.4 The FFmpeg preprocessing step may not be earning its place

`faster-whisper` decodes any container itself through PyAV, so `ffmpeg-python` and the system
FFmpeg are only there to apply `loudnorm`. Whisper normalises its log-mel input anyway, so
whether single-pass `loudnorm` helps, does nothing, or hurts is an open question. This is
exactly what the benchmark in `EXTERNAL_BENCHMARK.md` can answer: run it once with and once
without the FFmpeg step. If it makes no difference, dropping it removes a system dependency
and an unmaintained Python package (`ffmpeg-python` has not been released since 2019).

### 2.5 Streamlit reruns re-probe hardware every time

Every rerun of `app_ui.py` calls `nvidia-smi` twice (once in `display_hardware_info`, once
in `recommend_settings`), and `app_live.py` reruns every 0.5 seconds while recording, calling
`nvidia-smi` and `sd.query_devices()` each time. Wrap the hardware probes in
`@st.cache_resource`, and in the live UI use `st.fragment(run_every=0.5)` on the transcript
panel so only that panel refreshes instead of the whole page.

### 2.6 Recommendation thresholds come from a different library

The VRAM figures in `hardware_utils.recommend_settings`, `main.MODELS` and the README (about
10 GB for large) are the original OpenAI Whisper numbers. CTranslate2 at float16 needs much
less; the faster-whisper benchmark puts large-v2 at around 4.5 GB. So a 6 to 8 GB card is
being steered to `medium` when it could run `large-v3`, and GPUs could also be offered
`int8_float16` to go lower still. Measure peak VRAM per model on your own card and use those
numbers.

## 3. Missing pieces

- **No accuracy number.** `EXTERNAL_BENCHMARK.md` already lays this out well; it is the
  single most useful addition, because right now the model table's star ratings and latency
  figures are unmeasured. It should also cover the real-time path, since the bug in 1.2 would
  show up as a large insertion rate there.
- **No tests.** A small `tests/` folder would have caught 1.1 to 1.3. Worth having: the
  cache key, `segments_to_text`, the real-time buffer logic fed from `harvard.wav` (the probe
  in the evidence section is most of this test already), and `recommend_settings` with mocked
  hardware.
- **Output formats.** Only `[start - end] text` is written. SRT and VTT are the formats people
  actually use for video, and JSON with word timestamps makes the output reusable. These are
  a few lines each on top of the existing segments.
- **Language and task.** There is no way to set the language (auto-detect on 3 second chunks
  is unreliable, which matters for the real-time path) or to use `task="translate"`. The
  detected language from `info.language` is also never shown.
- **Packaging.** Dependencies are all `>=` with no upper bound or lock file, so the benchmark
  result cannot be reproduced later. Pin versions (a `requirements.lock` from `pip freeze` is
  enough), and consider a `pyproject.toml` with a single `transcriber` entry point replacing
  the scattered `__main__` blocks.

## 4. Repo hygiene

- `.gitignore` only ignores `input/*.wav` and `input/*.txt`. Anything else you drop into
  `input/` (mp3, mp4, mkv) will be picked up by `git add .`. Ignore `input/*` and `output/*`
  with `!.gitkeep` exceptions instead.
- `output/` has stale `audio.wav` and `audio_norm.wav` from an older pipeline.
- `audio_utils.extract_audio` and `normalize_audio`, `transcribe_system.test_source`,
  `RealtimeTranscriber.list_audio_devices` and the `elapsed` variable in
  `transcribe_system.py` are unused.
- `run.sh` prepends `:` to `LD_LIBRARY_PATH` when the nvidia packages are missing, which adds
  an empty entry (the current directory) to the library search path. Only prepend when the
  lookup succeeded. It also has no entries for `transcribe_system.py` or the Windows script.
- `hardware_utils.get_gpu_info` catches `(FileNotFoundError, TimeoutExpired, Exception)`,
  where the first two are redundant.

### README

- The clone URL is still `github.com/yourusername/...`.
- The project structure omits `transcribe_system.py` and `windows_transcriber.py`.
- The faster-whisper link points at `guillaumekln/faster-whisper`, which moved to
  `SYSTRAN/faster-whisper`.
- "~2-3 second delay" and the latency column are not measured anywhere, and given 1.2 the
  real-time section overstates what currently works. Replace them with measured numbers once
  the benchmark exists.

## 5. Suggested order of work

1. Fix 1.1 (live UI callback) and 1.3 (cache key). Both are a few lines and unblock the
   headline feature.
2. Fix 1.2 by moving to silence-based chunking without overlap, passing numpy arrays straight
   to the model. Do this in one shared engine (2.1) rather than three times.
3. Add the CUDA fallback (1.4), `.gitkeep` files (1.5) and the `.gitignore` change.
4. Add the harvard.wav regression test for the real-time engine.
5. Run the LibriSpeech benchmark, including a with/without `loudnorm` pair and the real-time
   path, and replace the README's unmeasured tables with it.
6. SRT/VTT output, language selection, pinned dependencies.

## Evidence

**1.1**, run under Streamlit's `AppTest` so a real script-run context exists:

```
thread access under streamlit: AttributeError('st.session_state has no attribute "q". ...')
```

The test app stored a `Queue` in `st.session_state` on the script thread, then read it from a
`threading.Thread`, which is exactly what `app_live.on_transcription` does. (Running the same
check as a bare `python` script prints "ok", because bare mode uses one shared mock state for
all threads, so that version of the test is misleading.)

**1.2**, `input/harvard.wav` resampled to 16 kHz mono with FFmpeg, pushed into
`RealtimeTranscriber.audio_queue` in 0.1 second blocks, then `_transcribe_loop()` run on CPU
with the tiny model at int8. Output is quoted in 1.2. For comparison, the file path on the
same audio (`output/harvard.txt`) gives six clean lines with no repeats.

Environment: faster-whisper 1.2.1, Streamlit 1.52.2, numpy 2.4.0, from the repo's `venv/`.
