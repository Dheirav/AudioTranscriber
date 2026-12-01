# 🎙️ Audio Transcriber

A powerful audio/video transcription tool powered by OpenAI's Whisper AI. Supports file transcription and **real-time live transcription** with both CLI and modern Streamlit web interfaces.

![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![Whisper](https://img.shields.io/badge/Whisper-faster--whisper-green.svg)
![CUDA](https://img.shields.io/badge/CUDA-Supported-brightgreen.svg)
![License](https://img.shields.io/badge/License-MIT-yellow.svg)

## ✨ Features

- 🎬 **Video & Audio Support** - MP4, MKV, MOV, AVI, WebM, WAV, MP3, FLAC, AAC, OGG, M4A
- 🎤 **Real-Time Transcription** - Live transcription that emits text when the speaker pauses, about 0.7 to 0.8 s after the end of a phrase on a laptop GPU, and a chunk is never held longer than the 6 s cap ([measured](benchmarks/RESULTS.md))
- 🧠 **Multiple Whisper Models** - From tiny (fastest) to large-v3 (most accurate)
- 🎮 **GPU Acceleration** - CUDA support for fast transcription
- 🖥️ **Hardware Auto-Detection** - Automatically recommends optimal settings
- 📊 **Timestamped Output** - Get precise timestamps for each segment
- 🌐 **Web UI** - Beautiful Streamlit interface with progress tracking
- ⌨️ **CLI** - Full command-line support for automation

---

## 📋 Table of Contents

1. [Requirements](#-requirements)
2. [Installation](#-installation)
3. [GPU Setup (CUDA)](#-gpu-setup-cuda)
4. [Real-Time Audio Setup](#-real-time-audio-setup-linux)
5. [Usage](#-usage)
6. [Model Comparison](#-model-comparison)
7. [Project Structure](#-project-structure)
8. [Troubleshooting](#-troubleshooting)

---

## 📋 Requirements

### System Requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| **Python** | 3.10+ | 3.11+ |
| **RAM** | 4GB | 8GB+ |
| **GPU VRAM** | 1GB (tiny model) | 4GB+ (small/medium) |
| **Storage** | 2GB | 5GB (for larger models) |

### Software Dependencies

- **FFmpeg** - For audio extraction from video files
- **PortAudio** - For real-time audio capture (Linux)
- **PulseAudio/PipeWire** - For system audio routing (Linux)

---

## 🚀 Installation

### Step 1: Clone the Repository

```bash
git clone https://github.com/Dheirav/AudioTranscriber.git
cd AudioTranscriber
```

### Step 2: Create Virtual Environment

```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or
venv\Scripts\activate     # Windows
```

### Step 3: Install Python Dependencies

```bash
pip install -r requirements.txt
# or, for the exact versions this was last tested with:
pip install -r requirements.lock
```

### Step 4: Install System Dependencies

#### Ubuntu/Debian
```bash
# FFmpeg for audio/video processing
sudo apt install ffmpeg

# PortAudio for real-time audio capture
sudo apt install libportaudio2 portaudio19-dev

# PulseAudio tools for audio routing
sudo apt install pulseaudio-utils pavucontrol
```

#### macOS
```bash
brew install ffmpeg portaudio
```

#### Windows
- Download FFmpeg from https://ffmpeg.org/download.html
- Add to PATH

### Step 5: Verify Installation

```bash
# Check FFmpeg
ffmpeg -version

# Check Python packages
python -c "import faster_whisper; import sounddevice; print('All packages installed!')"
```

---

## 🎮 GPU Setup (CUDA)

GPU acceleration significantly speeds up transcription (5-10x faster than CPU).

### Option A: Install CUDA Libraries via pip (Recommended)

```bash
# Install CUDA/cuDNN libraries
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```

Then use the `run.sh` script which automatically sets up the library path:

```bash
./run.sh live  # or any other command
```

### Option B: Manual Library Path Setup

If not using `run.sh`, set the library path before running:

```bash
export LD_LIBRARY_PATH=$(python -c "import nvidia.cublas.lib, nvidia.cudnn.lib; print(nvidia.cublas.lib.__path__[0] + ':' + nvidia.cudnn.lib.__path__[0])")
```

Add to `~/.bashrc` for persistence:

```bash
echo 'export LD_LIBRARY_PATH=$(python -c "import nvidia.cublas.lib, nvidia.cudnn.lib; print(nvidia.cublas.lib.__path__[0] + '\'':'\'' + nvidia.cudnn.lib.__path__[0])" 2>/dev/null):$LD_LIBRARY_PATH' >> ~/.bashrc
```

### Option C: System-Wide CUDA Installation

For system-wide CUDA (useful for other CUDA applications):

```bash
# Download CUDA 12.4 runfile
wget https://developer.download.nvidia.com/compute/cuda/12.4.0/local_installers/cuda_12.4.0_550.54.14_linux.run

# Install (skip driver if already installed)
sudo sh cuda_12.4.0_550.54.14_linux.run --toolkit --silent

# Add to PATH
echo 'export PATH=/usr/local/cuda-12.4/bin:$PATH' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH=/usr/local/cuda-12.4/lib64:$LD_LIBRARY_PATH' >> ~/.bashrc
source ~/.bashrc
```

### Verify GPU Setup

```bash
# Check NVIDIA driver
nvidia-smi

# Check CUDA
nvcc --version

# Test in Python
python -c "from faster_whisper import WhisperModel; m = WhisperModel('tiny', device='cuda'); print('CUDA working!')"
```

---

## 🎤 Real-Time Audio Setup (Linux)

To capture system audio (from videos, music, etc.) for real-time transcription, you need to set up audio routing.

### Step 1: Create Virtual Audio Sink

```bash
# Create a virtual sink for capturing audio
pactl load-module module-null-sink sink_name=VirtualSink sink_properties=device.description="Virtual_Audio_Sink"
```

### Step 2: Set Up Audio Routing

**Option A: Capture Only (no audio output)**
```bash
pactl set-default-sink VirtualSink
pactl set-default-source VirtualSink.monitor
```

**Option B: Capture AND Hear Audio (Recommended)**
```bash
# Create combined sink that outputs to both speakers and virtual sink
pactl load-module module-combine-sink sink_name=CombinedSink slaves=<YOUR_ACTUAL_SINK>,VirtualSink sink_properties=device.description="Combined_Output"

# Find your actual sink name
pactl list short sinks

# Set combined sink as default
pactl set-default-sink CombinedSink
pactl set-default-source VirtualSink.monitor
```

### Step 3: Make Audio Setup Persistent

Create a script to set up audio on boot:

```bash
# Create setup script
cat > ~/setup_audio_capture.sh << 'EOF'
#!/bin/bash
pactl load-module module-null-sink sink_name=VirtualSink sink_properties=device.description="Virtual_Audio_Sink"
pactl load-module module-combine-sink sink_name=CombinedSink slaves=@DEFAULT_SINK@,VirtualSink sink_properties=device.description="Combined_Output"
pactl set-default-sink CombinedSink
pactl set-default-source VirtualSink.monitor
echo "Audio capture setup complete!"
EOF

chmod +x ~/setup_audio_capture.sh
```

Run before using real-time transcription:
```bash
~/setup_audio_capture.sh
```

### Audio Flow Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                       AUDIO ROUTING                             │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Browser/Video Player                                           │
│         │                                                       │
│         ▼                                                       │
│  ┌─────────────────┐                                            │
│  │  CombinedSink   │                                            │
│  └────────┬────────┘                                            │
│           │                                                     │
│     ┌─────┴─────┐                                               │
│     │           │                                               │
│     ▼           ▼                                               │
│ ┌───────┐  ┌─────────────┐                                      │
│ │Speakers│  │ VirtualSink │                                      │
│ │(hear) │  └──────┬──────┘                                      │
│ └───────┘         │                                             │
│                   ▼                                             │
│          ┌───────────────────┐                                  │
│          │ VirtualSink.monitor│                                  │
│          └─────────┬─────────┘                                  │
│                    │                                            │
│                    ▼                                            │
│          ┌───────────────────┐                                  │
│          │   Transcriber     │──▶ Live Text Output              │
│          └───────────────────┘                                  │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 📖 Usage

### Using the Launcher Script (Recommended)

```bash
# Make executable (first time only)
chmod +x run.sh

# Show help
./run.sh

# File transcription - Web UI
./run.sh ui

# Real-time transcription - Web UI
./run.sh live

# Real-time transcription - CLI
./run.sh realtime -m tiny

# System audio (auto-picks a PulseAudio monitor, saves to output/ on exit)
./run.sh system -l en

# File transcription - CLI
./run.sh cli input/video.mp4

# Tests
./run.sh test
```

### File Transcription

#### Web UI
```bash
./run.sh ui
# or
streamlit run app_ui.py
```

Features:
- Drag & drop file upload
- Select from input/ folder
- Model selection with descriptions
- Hardware auto-detection & recommendations
- Real-time progress tracking
- Download transcript button

#### CLI
```bash
# Interactive mode (with menus)
./run.sh cli

# Auto-detect hardware
./run.sh cli -a

# Specify options
./run.sh cli -m small input/video.mp4

# Fast mode (less accurate but faster)
./run.sh cli -m tiny -f input/audio.mp3

# Force CPU
./run.sh cli --cpu input/file.wav
```

### Real-Time Transcription

#### Web UI
```bash
./run.sh live
# or
streamlit run app_live.py
```

Features:
- Audio device selection
- Model selection (tiny/base recommended for speed)
- Start/Stop controls
- Live transcript display
- Download transcript

#### CLI
```bash
# Default (tiny model, CUDA if it works, otherwise CPU)
./run.sh realtime

# System audio via PulseAudio, English, save transcript
./run.sh realtime --parec --source VirtualSink.monitor -l en -o output/live.txt

# List audio devices
./run.sh realtime --list-devices

# Specific model
./run.sh realtime -m base

# CPU mode
./run.sh realtime -m tiny --cpu

# Specific audio device
./run.sh realtime -m tiny -d 0
```

### CLI Options

| Option | Description |
|--------|-------------|
| `-m, --model` | Model: `tiny`, `base`, `small`, `medium`, `large-v2`, `large-v3` |
| `-f, --fast` | Fast mode (greedy decoding) |
| `--cpu` | Force CPU mode |
| `-a, --auto` | Auto-detect hardware settings |
| `-i, --interactive` | Force interactive menus |
| `-l, --language` | Language code such as `en` (default: auto-detect) |
| `--format` | File output: `txt`, `srt` or `vtt` (file CLI only) |
| `--overwrite` | Replace an existing transcript; by default a taken name is saved as `name-2` (file CLI only) |
| `-d, --device` | Audio device index (real-time only) |
| `--max-chunk` | Longest continuous speech buffered before transcribing, seconds (real-time only, default 6) |
| `--parec`, `--source` | Capture a PulseAudio source such as `VirtualSink.monitor` (real-time only) |
| `-o, --output` | Save the live transcript on exit (real-time only) |
| `--list-devices` | List audio devices (real-time only) |

---

## 🧠 Model Comparison

Measured on LibriSpeech `test-clean` (2,620 utterances, 5.4 hours) through this repo's own
file pipeline, on an RTX 4060 Laptop GPU at float16, beam size 5, language `en`. Full method
and caveats: [`benchmarks/RESULTS.md`](benchmarks/RESULTS.md).

| Model | WER | Speed* | Peak VRAM | Best For |
|-------|-----|--------|-----------|----------|
| `tiny` | 6.6% | 20x real time | ~0.4 to 0.6 GB | Real-time, testing |
| `base` | 4.7% | 17x | ~0.4 to 0.5 GB | Real-time, fast drafts |
| `small` | 3.1% | 15x | ~0.8 to 1.1 GB | **Balanced (default)** |
| `medium` | 2.6% | 10x | ~2.2 to 2.6 GB | Good quality |
| `large-v2` | not measured | | | |
| `large-v3` | 2.4% | 7x | ~5.1 GB | **Best accuracy** |

Real-time path (pause-based chunking, greedy decoding): `tiny` 10.5% WER, `base` 7.3% WER.

*Speed is for 2,620 short clips transcribed one after another, where a fixed cost of about
0.2 s per clip dominates. Long files will run faster than this.

WER uses Whisper's `EnglishTextNormalizer` on both reference and hypothesis, with
faster-whisper 1.2.1 and CTranslate2 4.6.2.

### Recommendations

- **Real-time transcription**: Use `tiny` or `base` for minimal delay. Prefer `base` on noisy or bled audio: on one real meeting channel `tiny` sometimes repeated itself for hundreds of words, which the engine now drops, though milder loops get through ([details](benchmarks/RESULTS.md))
- **File transcription**: Use `small` for balance, `large-v3` for best quality
- **Low VRAM (<4GB)**: Stick to `tiny` or `base`
- **CPU mode**: Use `tiny` with fast mode for acceptable speed

---

## 📁 Project Structure

```
AudioTranscriber/
├── run.sh                  # 🚀 Main launcher script
├── main.py                 # CLI entry point (file transcription)
├── app_ui.py               # Streamlit UI (file transcription)
├── app_live.py             # Streamlit UI (real-time transcription)
├── realtime_transcriber.py # Real-time engine + CLI (shared by every live front end)
├── chunker.py              # Splits a live stream into utterances at pauses
├── audio_sources.py        # Capture backends: sounddevice, PulseAudio parec
├── transcribe_system.py    # Linux system-audio front end
├── windows_transcriber.py  # Windows front end (Stereo Mix style devices)
├── transcriber.py          # Whisper model loading, file transcription, txt/srt/vtt
├── tests/                  # pytest suite (./run.sh test)
├── audio_utils.py          # FFmpeg audio processing
├── hardware_utils.py       # Hardware detection & recommendations
├── requirements.txt        # Python dependencies
├── .gitignore              # Git ignore rules
├── README.md               # This file
├── input/                  # Place input files here
├── output/                 # Transcripts saved here
└── venv/                   # Virtual environment (not in git)
```

---

## 📄 Output Format

Transcripts are saved with timestamps:

```
[0.00 - 2.45] Hello, welcome to the video.
[2.50 - 5.12] Today we're going to talk about machine learning.
[5.20 - 8.34] Let's get started with the basics.
```

---

## 🔧 Troubleshooting

### CUDA/cuDNN Errors

**Error:** `Unable to load any of {libcudnn_ops.so.9.1.0, ...}`

**Solution:**
```bash
# Option 1: Use CPU mode
./run.sh realtime --cpu

# Option 2: Install CUDA libraries and use run.sh
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
./run.sh live  # run.sh sets up library path automatically
```

### No Audio Devices Found

**Error:** `sounddevice not installed` or no devices listed

**Solution:**
```bash
# Install sounddevice and PortAudio
pip install sounddevice
sudo apt install libportaudio2  # Linux
```

### Real-Time Transcription Not Capturing Audio

**Problem:** Transcription runs but no text appears

**Solution:**
1. Check audio routing:
   ```bash
   pactl list short sources
   # Should show VirtualSink.monitor
   ```

2. Verify default source:
   ```bash
   pactl get-default-source
   # Should be VirtualSink.monitor
   ```

3. Play audio and check levels:
   ```bash
   # Install pavucontrol for visual monitoring
   sudo apt install pavucontrol
   pavucontrol
   ```

### FFmpeg Not Found

**Solution:**
```bash
# Ubuntu/Debian
sudo apt install ffmpeg

# Verify
ffmpeg -version
```

### Out of VRAM

**Error:** CUDA out of memory

**Solution:**
```bash
# Use smaller model
./run.sh cli -m tiny -f input/video.mp4

# Or use CPU
./run.sh cli --cpu input/video.mp4
```

### Streamlit Port Already in Use

**Error:** Port 8501 is already in use

**Solution:**
```bash
# Use different port
streamlit run app_ui.py --server.port 8502
```

---

## 📝 License

MIT License - feel free to use and modify.

---

## 🙏 Acknowledgments

- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) - Fast Whisper implementation using CTranslate2
- [OpenAI Whisper](https://github.com/openai/whisper) - Original Whisper model
- [Streamlit](https://streamlit.io/) - Web UI framework
- [sounddevice](https://python-sounddevice.readthedocs.io/) - Audio capture library

---

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.
