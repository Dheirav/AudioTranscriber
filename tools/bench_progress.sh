#!/bin/bash
# Progress of benchmarks/librispeech.py. --watch refreshes every 5 s.
cd "$(dirname "$0")/.." && exec venv/bin/python tools/bench_progress.py "$@"
