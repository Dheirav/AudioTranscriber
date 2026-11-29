"""
Live audio capture backends. Each source pushes 16 kHz mono float32 blocks
into a callback from its own thread, so the transcription engine does not
care where the audio comes from.
"""

import shutil
import subprocess
import threading
from typing import Callable, List, Optional

import numpy as np

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except (ImportError, OSError):  # OSError: PortAudio library missing
    SOUNDDEVICE_AVAILABLE = False

PAREC_AVAILABLE = shutil.which("parec") is not None

TARGET_RATE = 16000
BLOCK_SECONDS = 0.1


def to_mono_16k(block: np.ndarray, rate: int) -> np.ndarray:
    """Downmix and resample a capture block to what Whisper expects.

    Linear interpolation is crude for music but fine for speech at these
    rates, and avoids pulling in a resampling library.
    """
    audio = np.asarray(block, dtype=np.float32)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if rate != TARGET_RATE and len(audio):
        n_out = int(round(len(audio) * TARGET_RATE / rate))
        audio = np.interp(
            np.linspace(0, len(audio) - 1, n_out), np.arange(len(audio)), audio
        ).astype(np.float32)
    return audio


class SoundDeviceSource:
    """Microphone or loopback-style device via PortAudio.

    Tries 16 kHz first and falls back to the device's native rate, because
    many Windows (WASAPI) devices refuse to open at 16 kHz.
    """

    def __init__(self, device: Optional[int] = None):
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError(
                "sounddevice is not available. Install it in the venv and, on Linux, "
                "libportaudio2."
            )
        self.device = device
        self._stream = None

    def start(self, on_audio: Callable[[np.ndarray], None], on_error: Callable[[str], None]):
        info = sd.query_devices(self.device, "input")
        channels = min(2, int(info["max_input_channels"])) or 1

        def callback(indata, frames, time_info, status):
            on_audio(to_mono_16k(indata, self._rate))

        for rate in (TARGET_RATE, int(info["default_samplerate"])):
            try:
                self._rate = rate
                self._stream = sd.InputStream(
                    device=self.device,
                    channels=channels,
                    samplerate=rate,
                    blocksize=int(rate * BLOCK_SECONDS),
                    dtype=np.float32,
                    callback=callback,
                )
                self._stream.start()
                self.description = f"{info['name']} @ {rate} Hz"
                return
            except sd.PortAudioError as e:
                last_error = e
        on_error(f"Could not open {info['name']}: {last_error}")

    def stop(self):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None


class ParecSource:
    """PulseAudio/PipeWire source via parec; the reliable way to capture
    system audio on Linux (e.g. VirtualSink.monitor)."""

    def __init__(self, source: str = "VirtualSink.monitor"):
        if not PAREC_AVAILABLE:
            raise RuntimeError("parec not found. Install PulseAudio: apt install pulseaudio-utils")
        self.source = source
        self.description = f"PulseAudio {source}"
        self._process = None
        self._thread = None
        self._running = False

    def start(self, on_audio: Callable[[np.ndarray], None], on_error: Callable[[str], None]):
        self._process = subprocess.Popen(
            [
                "parec",
                f"--device={self.source}",
                f"--rate={TARGET_RATE}",
                "--channels=1",
                "--format=s16le",
                "--raw",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self._running = True
        block_bytes = int(TARGET_RATE * BLOCK_SECONDS) * 2

        def reader():
            while self._running:
                data = self._process.stdout.read(block_bytes)
                if not data:
                    break
                on_audio(np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0)
            if self._running:
                # parec exited on its own, usually a bad source name. Say so,
                # rather than leaving the caller believing it is recording.
                err = self._process.stderr.read().decode(errors="replace").strip()
                on_error(f"parec stopped: {err or 'no error output'}")

        self._thread = threading.Thread(target=reader, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._process is not None:
            self._process.terminate()
            self._process.wait(timeout=2)
            self._process = None
        if self._thread is not None:
            self._thread.join(timeout=2)


def list_input_devices() -> List[dict]:
    if not SOUNDDEVICE_AVAILABLE:
        return []
    return [
        {"index": i, "name": dev["name"], "channels": dev["max_input_channels"]}
        for i, dev in enumerate(sd.query_devices())
        if dev["max_input_channels"] > 0
    ]


def list_pulseaudio_sources(monitors_only: bool = False) -> List[str]:
    try:
        result = subprocess.run(
            ["pactl", "list", "short", "sources"], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    sources = []
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and (not monitors_only or "monitor" in parts[1].lower()):
            sources.append(parts[1])
    return sources


def pick_monitor_source() -> Optional[str]:
    """Best guess at the monitor that carries system audio."""
    sources = list_pulseaudio_sources(monitors_only=True)
    for preferred in ("CombinedSink.monitor", "VirtualSink.monitor", "RDPSink.monitor"):
        if preferred in sources:
            return preferred
    return sources[0] if sources else None


def find_loopback_device() -> Optional[int]:
    """Find a Windows 'Stereo Mix' style device by name.

    'wasapi' used to be in this list, but that is a host API name and matched
    ordinary microphones.
    """
    keywords = ("loopback", "stereo mix", "what u hear", "wave out")
    for dev in list_input_devices():
        if any(k in dev["name"].lower() for k in keywords):
            return dev["index"]
    return None
