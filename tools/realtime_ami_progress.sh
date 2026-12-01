#!/bin/bash
# Progress of benchmarks/realtime_ami.py (slices done out of total, then the paced runs).
cd "$(dirname "$0")/.." && exec venv/bin/python tools/bench_progress.py --file benchmarks/results/realtime_ami_progress.json "$@"
