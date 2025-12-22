# 🎙️ Audio Transcriber

A powerful audio/video transcription tool powered by OpenAI's Whisper AI. Supports both CLI and a modern Streamlit web interface.

![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![Whisper](https://img.shields.io/badge/Whisper-faster--whisper-green.svg)
![License](https://img.shields.io/badge/License-MIT-yellow.svg)

## ✨ Features

- 🎬 **Video & Audio Support** - MP4, MKV, MOV, AVI, WebM, WAV, MP3, FLAC, AAC, OGG, M4A
- 🧠 **Multiple Whisper Models** - From tiny (fastest) to large-v3 (most accurate)
- 🎮 **GPU Acceleration** - CUDA support for fast transcription
- 🖥️ **Hardware Auto-Detection** - Automatically recommends optimal settings
- 📊 **Timestamped Output** - Get precise timestamps for each segment
- 🌐 **Web UI** - Beautiful Streamlit interface with progress tracking
- ⌨️ **CLI** - Full command-line support for automation

## 📋 Requirements

- Python 3.10+
- FFmpeg (for audio extraction)
- NVIDIA GPU + CUDA (optional, for acceleration)

## 🚀 Installation

### 1. Clone the repository

```bash
git clone https://github.com/yourusername/AudioTranscriber.git
cd AudioTranscriber
```

### 2. Create virtual environment

```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or
venv\Scripts\activate     # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Install FFmpeg (if not already installed)

```bash
# Ubuntu/Debian
sudo apt install ffmpeg

# macOS
brew install ffmpeg

# Windows - Download from https://ffmpeg.org/download.html
```

### 5. (Optional) GPU Setup for CUDA acceleration

```bash
# Install CUDA libraries via pip
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```

## 📖 Usage

### Web UI (Recommended)

```bash
streamlit run app_ui.py
```

Opens a browser at `http://localhost:8501` with:
- Drag & drop file upload
- Model selection with descriptions
- Hardware auto-detection
- Real-time progress tracking
- Download transcript button

### Command Line

#### Interactive mode (with menus)

```bash
python main.py
```

#### Auto-detect hardware and use optimal settings

```bash
python main.py -a
```

#### Specify options directly

```bash
# Fast transcription with tiny model
python main.py -m tiny -f input/video.mp4

# Best quality with large model
python main.py -m large-v3 input/lecture.mp4

# Force CPU mode
python main.py --cpu input/audio.wav
```

### CLI Options

| Option | Description |
|--------|-------------|
| `-m, --model` | Model size: `tiny`, `base`, `small`, `medium`, `large-v2`, `large-v3` |
| `-f, --fast` | Fast mode (greedy decoding, less accurate) |
| `--cpu` | Force CPU mode |
| `-a, --auto` | Auto-detect hardware and use optimal settings |
| `-i, --interactive` | Force interactive menus |

## 📁 Project Structure

```
AudioTranscriber/
├── main.py              # CLI entry point
├── app_ui.py            # Streamlit web interface
├── transcriber.py       # Whisper model handling
├── audio_utils.py       # FFmpeg audio processing
├── hardware_utils.py    # Hardware detection & recommendations
├── requirements.txt     # Python dependencies
├── input/               # Place input files here
└── output/              # Transcripts saved here
```

## 🧠 Model Comparison

| Model | Speed | Accuracy | VRAM | Best For |
|-------|-------|----------|------|----------|
| `tiny` | ⚡⚡⚡⚡⚡ | ⭐ | ~1GB | Quick drafts, testing |
| `base` | ⚡⚡⚡⚡ | ⭐⭐ | ~1GB | Fast transcription |
| `small` | ⚡⚡⚡ | ⭐⭐⭐ | ~2GB | **Balanced (default)** |
| `medium` | ⚡⚡ | ⭐⭐⭐⭐ | ~5GB | Good quality |
| `large-v2` | ⚡ | ⭐⭐⭐⭐⭐ | ~10GB | High accuracy |
| `large-v3` | ⚡ | ⭐⭐⭐⭐⭐ | ~10GB | **Best accuracy** |

## 📄 Output Format

Transcripts are saved with timestamps:

```
[0.00 - 2.45] Hello, welcome to the video.
[2.50 - 5.12] Today we're going to talk about machine learning.
[5.20 - 8.34] Let's get started with the basics.
```

## 🔧 Troubleshooting

### CUDA/cuDNN errors

If you see errors about `libcudnn_ops.so`:

```bash
# Option 1: Use CPU mode
python main.py --cpu

# Option 2: Install CUDA libraries via pip
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```

### FFmpeg not found

```bash
# Check if installed
ffmpeg -version

# Install if missing
sudo apt install ffmpeg  # Ubuntu/Debian
```

### Out of VRAM

Use a smaller model:

```bash
python main.py -m tiny -f  # Smallest and fastest
```

## 📝 License

MIT License - feel free to use and modify.

## 🙏 Acknowledgments

- [faster-whisper](https://github.com/guillaumekln/faster-whisper) - Fast Whisper implementation
- [OpenAI Whisper](https://github.com/openai/whisper) - Original Whisper model
- [Streamlit](https://streamlit.io/) - Web UI framework
