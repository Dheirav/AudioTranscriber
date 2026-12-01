from types import SimpleNamespace

import pytest

import transcriber


class FakeModel:
    instances = []

    def __init__(self, size, device, compute_type):
        if device == "cuda" and FakeModel.cuda_broken:
            raise RuntimeError("CUDA driver version is insufficient")
        self.args = (size, device, compute_type)
        FakeModel.instances.append(self)


@pytest.fixture(autouse=True)
def fake_whisper(monkeypatch):
    FakeModel.instances = []
    FakeModel.cuda_broken = False
    monkeypatch.setattr(transcriber, "WhisperModel", FakeModel)
    monkeypatch.setattr(transcriber, "_model_cache", {})


def test_cache_is_keyed_on_device():
    gpu = transcriber.load_model("small", "cuda", "float16")
    cpu = transcriber.load_model("small", "cpu", "int8")
    assert gpu is not cpu
    assert cpu.args == ("small", "cpu", "int8")
    assert transcriber.load_model("small", "cuda", "float16") is gpu
    assert len(FakeModel.instances) == 2


def test_cuda_failure_falls_back_to_cpu():
    FakeModel.cuda_broken = True
    model = transcriber.load_model("tiny", "cuda", "float16")
    assert model.args == ("tiny", "cpu", "int8")


def test_auto_device_follows_cuda_availability(monkeypatch):
    monkeypatch.setattr(transcriber, "cuda_available", lambda: False)
    assert transcriber.resolve_device("auto") == ("cpu", "int8")
    monkeypatch.setattr(transcriber, "cuda_available", lambda: True)
    assert transcriber.resolve_device("auto") == ("cuda", "float16")


SEGS = [
    SimpleNamespace(start=0.0, end=2.5, text=" Hello there."),
    SimpleNamespace(start=3661.25, end=3662.0, text=" Later."),
]


def test_text_format():
    assert transcriber.segments_to_text(SEGS) == (
        "[0.00 - 2.50] Hello there.\n[3661.25 - 3662.00] Later."
    )


def test_srt_format():
    assert transcriber.segments_to_srt(SEGS) == (
        "1\n00:00:00,000 --> 00:00:02,500\nHello there.\n\n"
        "2\n01:01:01,250 --> 01:01:02,000\nLater.\n"
    )


def test_vtt_format():
    out = transcriber.segments_to_vtt(SEGS)
    assert out.startswith("WEBVTT\n\n00:00:00.000 --> 00:00:02.500\nHello there.\n")


def test_unused_path_never_overwrites(tmp_path):
    first = tmp_path / "talk.txt"
    assert transcriber.unused_path(first) == first
    first.write_text("a")
    second = transcriber.unused_path(first)
    assert second == tmp_path / "talk-2.txt"
    second.write_text("b")
    assert transcriber.unused_path(first) == tmp_path / "talk-3.txt"
    assert first.read_text() == "a"
