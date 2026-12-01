import pytest

import hardware_utils


@pytest.mark.parametrize("vram, model", [
    (24, "large-v3"),
    (8.0, "large-v3"),   # the benchmark card: large-v3 peaked at about 5.1 GB there
    (6.0, "medium"),
    (4.5, "medium"),
    (4.0, "small"),
    (2.0, "base"),
    (1.0, "tiny"),
])
def test_model_follows_measured_vram(monkeypatch, vram, model):
    monkeypatch.setattr(hardware_utils, "get_gpu_info",
                        lambda: {"name": "x", "vram_gb": vram, "available": True})
    monkeypatch.setattr(hardware_utils, "get_cpu_info", lambda: {"cores": 8})
    monkeypatch.setattr(hardware_utils, "get_ram_gb", lambda: 16)
    rec = hardware_utils.recommend_settings()
    assert rec["model"] == model
    assert rec["device"] == "cuda"


def test_no_gpu_falls_back_to_cpu(monkeypatch):
    monkeypatch.setattr(hardware_utils, "get_gpu_info",
                        lambda: {"name": None, "vram_gb": 0, "available": False})
    monkeypatch.setattr(hardware_utils, "get_cpu_info", lambda: {"cores": 2})
    monkeypatch.setattr(hardware_utils, "get_ram_gb", lambda: 4)
    rec = hardware_utils.recommend_settings()
    assert (rec["device"], rec["model"]) == ("cpu", "tiny")
