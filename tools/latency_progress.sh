#!/bin/bash
# Progress of benchmarks/latency.py. The streams run at real-time pace, so the
# rate is about 1 audio-second per second; the ETA still comes from the measured rate.
cd "$(dirname "$0")/.." && exec venv/bin/python tools/bench_progress.py --file benchmarks/results/latency_progress.json "$@"
