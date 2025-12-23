#!/bin/bash
# Audio Transcriber Launcher
# Automatically sets up CUDA libraries and runs the app

cd "$(dirname "$0")"
source venv/bin/activate

# Set library path for CUDA/cuDNN from pip packages
export LD_LIBRARY_PATH=$(python -c "import nvidia.cublas.lib, nvidia.cudnn.lib; print(nvidia.cublas.lib.__path__[0] + ':' + nvidia.cudnn.lib.__path__[0])" 2>/dev/null):$LD_LIBRARY_PATH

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
    echo "  realtime  - Real-time transcription CLI"
    echo "  cli       - File transcription CLI"
    echo ""
    echo "Examples:"
    echo "  ./run.sh ui"
    echo "  ./run.sh live"
    echo "  ./run.sh realtime -m tiny"
    echo "  ./run.sh cli -m small input/video.mp4"
    echo ""
    exit 0
fi

# Run the requested command
case "$1" in
    ui)
        echo "🌐 Starting File Transcription UI..."
        streamlit run app_ui.py
        ;;
    live)
        echo "🎤 Starting Real-Time Transcription UI..."
        streamlit run app_live.py
        ;;
    realtime)
        shift
        echo "🎤 Starting Real-Time Transcription CLI..."
        python realtime_transcriber.py "$@"
        ;;
    cli)
        shift
        python main.py "$@"
        ;;
    *)
        echo "Unknown command: $1"
        echo "Run ./run.sh for usage"
        exit 1
        ;;
esac
