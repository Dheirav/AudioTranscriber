#!/bin/bash
# Audio Transcriber Launcher
# Automatically sets up CUDA libraries and runs the app

cd "$(dirname "$0")"
PY=venv/bin/python
if [ ! -x "$PY" ]; then
    echo "venv/ not found. Create it first: python3 -m venv venv && venv/bin/pip install -r requirements.txt"
    exit 1
fi

# Set library path for CUDA/cuDNN from pip packages. Only prepend when the
# lookup worked: an empty entry would put the current directory on the
# library search path.
CUDA_LIBS=$("$PY" -c "import nvidia.cublas.lib, nvidia.cudnn.lib; print(nvidia.cublas.lib.__path__[0] + ':' + nvidia.cudnn.lib.__path__[0])" 2>/dev/null)
if [ -n "$CUDA_LIBS" ]; then
    export LD_LIBRARY_PATH="$CUDA_LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

# Show usage if no args
if [ $# -eq 0 ]; then
    echo ""
    echo "🎙️  Audio Transcriber"
    echo "===================="
    echo ""
    echo "Usage: ./run.sh <command>"
    echo ""
    echo "Commands:"
    echo "  ui        - Launch file transcription UI (Streamlit)"
    echo "  live      - Launch real-time transcription UI (Streamlit)"
    echo "  memory    - Meeting-memory demo: ask how decisions were reached (Streamlit)"
    echo "  realtime  - Real-time transcription CLI"
    echo "  system    - Transcribe system audio (PulseAudio monitor, auto-detected)"
    echo "  cli       - File transcription CLI"
    echo "  test      - Run the test suite"
    echo "  bench     - LibriSpeech WER benchmark (watch: ./tools/bench_progress.sh --watch)"
    echo ""
    echo "Examples:"
    echo "  ./run.sh ui"
    echo "  ./run.sh live"
    echo "  ./run.sh realtime -m tiny -l en"
    echo "  ./run.sh cli -m small --format srt input/video.mp4"
    echo ""
    exit 0
fi

# Run the requested command
case "$1" in
    ui)
        echo "🌐 Starting File Transcription UI..."
        "$PY" -m streamlit run app_ui.py
        ;;
    live)
        echo "🎤 Starting Real-Time Transcription UI..."
        "$PY" -m streamlit run app_live.py
        ;;
    memory)
        echo "Starting Meeting Memory demo..."
        "$PY" -m streamlit run meeting_memory_app.py
        ;;
    realtime)
        shift
        echo "🎤 Starting Real-Time Transcription CLI..."
        "$PY" realtime_transcriber.py "$@"
        ;;
    system)
        shift
        "$PY" transcribe_system.py "$@"
        ;;
    cli)
        shift
        "$PY" main.py "$@"
        ;;
    bench)
        shift
        "$PY" benchmarks/librispeech.py "$@"
        ;;
    test)
        shift
        "$PY" -m pytest -q "$@"
        ;;
    *)
        echo "Unknown command: $1"
        echo "Run ./run.sh for usage"
        exit 1
        ;;
esac
