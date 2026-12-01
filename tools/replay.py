"""
Run a recording through the real-time path and report how it behaved.

For checking the engine on audio the benchmarks never saw, such as a real
Teams call. It uses the same chunker and worker as the live UI, so what it
prints is what live transcription would have done on that audio.

Usage:
    venv/bin/python tools/replay.py call.mp4 -m base -l en
    venv/bin/python tools/replay.py call.wav -m base --reference what_was_said.txt
    venv/bin/python tools/replay.py call.wav -m base --paced     # real-time pace, for delay

Without --reference there is no WER, because there is nothing to compare with.
The loop warning still works: it flags the same text repeating, which is the
failure tiny showed on one AMI channel (benchmarks/RESULTS.md).

A stereo recording with your microphone on one side and the remote people on
the other is mixed to mono here, as the live path would hear it.
"""

import argparse
import collections
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import transcriber  # noqa: E402,F401  (preloads the pip CUDA libraries)
from chunker import SAMPLE_RATE, SpeechChunker  # noqa: E402
from realtime_transcriber import RealtimeTranscriber  # noqa: E402

LOOP_WARN = 10  # the same three words this many times is not speech


def longest_repeat(words, n=3):
    """Most times any n-word run occurs, and that run."""
    grams = collections.Counter(zip(*(words[i:] for i in range(n))))
    return grams.most_common(1)[0] if grams else (None, 0)


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("recording", type=Path)
    ap.add_argument("-m", "--model", default="base")
    ap.add_argument("-l", "--language", default=None)
    ap.add_argument("--max-chunk", type=float, default=6.0)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--paced", action="store_true", help="feed at real-time pace to measure delay")
    ap.add_argument("--reference", type=Path, help="text file of what was actually said")
    ap.add_argument("-o", "--output", type=Path, help="save the transcript here")
    ap.add_argument("--quiet", action="store_true", help="do not print every segment")
    args = ap.parse_args()

    from faster_whisper.audio import decode_audio

    audio = decode_audio(str(args.recording), sampling_rate=SAMPLE_RATE)
    duration = len(audio) / SAMPLE_RATE
    print(f"{args.recording.name}: {duration / 60:.1f} min, model {args.model}, "
          f"cap {args.max_chunk:g} s, {'paced' if args.paced else 'unpaced'}")

    delays = []
    t0 = [0.0]

    def on_segment(seg):
        if args.paced:
            delays.append(time.monotonic() - t0[0] - seg.end_time)
        if not args.quiet:
            print(f"[{seg.start_time:7.1f}s] {seg.text}", flush=True)

    rt = RealtimeTranscriber(args.model, "cpu" if args.cpu else "auto", language=args.language,
                             max_chunk_duration=args.max_chunk, on_transcription=on_segment)
    model = rt._load_model()
    chunker = SpeechChunker(max_chunk=args.max_chunk)
    lengths, decode = [], []

    def handle(chunk):
        lengths.append(len(chunk.audio) / SAMPLE_RATE)
        t = time.monotonic()
        rt._transcribe_chunk(model, chunk)
        decode.append(time.monotonic() - t)

    step = int(0.1 * SAMPLE_RATE)
    t0[0] = time.monotonic()
    for i in range(0, len(audio), step):
        if args.paced:
            wait = t0[0] + (i + step) / SAMPLE_RATE - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        for chunk in chunker.feed(audio[i:i + step]):
            handle(chunk)
    tail = chunker.flush()
    if tail is not None:
        handle(tail)
    elapsed = time.monotonic() - t0[0]

    text = rt.get_full_transcript()
    words = text.lower().split()
    gram, count = longest_repeat(words)
    print("\n" + "-" * 60)
    print(f"Chunks: {len(lengths)}; length median {statistics.median(lengths):.1f} s, "
          f"95th pct {pct(lengths, 0.95):.1f} s")
    print(f"Decode per chunk: median {statistics.median(decode):.2f} s, "
          f"95th pct {pct(decode, 0.95):.2f} s, worst {max(decode):.2f} s")
    print(f"Speed: {duration / elapsed:.1f}x real time" + (" (paced, so about 1.0)" if args.paced else ""))
    if delays:
        print(f"Delay from segment end to text: median {statistics.median(delays):.2f} s, "
              f"95th pct {pct(delays, 0.95):.2f} s")
    print(f"Words: {len(words)} ({len(words) / (duration / 60):.0f} per minute)")
    if count >= LOOP_WARN:
        print(f"WARNING: {' '.join(gram)!r} occurs {count} times. This looks like a loop, "
              f"not speech; try a larger model.")
    else:
        print(f"Most repeated three-word run: {count} times (no loop)")

    if args.reference:
        import jiwer
        from whisper_normalizer.english import EnglishTextNormalizer
        norm = EnglishTextNormalizer()
        ref = norm(args.reference.read_text())
        m = jiwer.process_words(ref, norm(text))
        n = m.hits + m.substitutions + m.deletions
        print(f"WER {100 * (m.substitutions + m.deletions + m.insertions) / n:.1f}% "
              f"(sub {100 * m.substitutions / n:.1f}, del {100 * m.deletions / n:.1f}, "
              f"ins {100 * m.insertions / n:.1f}) on {n} reference words")

    if args.output:
        args.output.write_text("\n".join(
            f"[{s.start_time:.1f}s - {s.end_time:.1f}s] {s.text}" for s in rt.transcript_history
        ) + "\n")
        print(f"Transcript saved to {args.output}")


if __name__ == "__main__":
    main()
