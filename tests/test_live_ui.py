"""
The live UI's transcription callback runs on a worker thread. Reading
st.session_state there raised AttributeError, so the page never showed any
text. This drives the real app with a fake transcriber whose callback fires
from a background thread, the same way the real one does.
"""

import threading
import time

import pytest
from streamlit.testing.v1 import AppTest

import audio_sources
import realtime_transcriber
from conftest import ROOT
from realtime_transcriber import TranscriptionSegment


class FakeTranscriber:
    def __init__(self, on_transcription=None, **kwargs):
        self.on_transcription = on_transcription
        self.is_running = False
        self.error = None

    def start(self, **kwargs):
        self.is_running = True

        def emit():
            self.on_transcription(TranscriptionSegment("hello <b>world</b>", 0.0, 1.0))

        t = threading.Thread(target=emit)
        t.start()
        t.join()

    def stop(self):
        self.is_running = False
        return []


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(realtime_transcriber, "RealtimeTranscriber", FakeTranscriber)
    monkeypatch.setattr(audio_sources, "PAREC_AVAILABLE", False)
    monkeypatch.setattr(audio_sources, "SOUNDDEVICE_AVAILABLE", True)
    monkeypatch.setattr(audio_sources, "list_input_devices",
                        lambda: [{"index": 0, "name": "Fake mic", "channels": 1}])
    at = AppTest.from_file(str(ROOT / "app_live.py"), default_timeout=30)
    return at.run()


def test_segment_from_worker_thread_reaches_the_page(app):
    assert not app.exception
    app.button[0].click().run()  # Start
    assert not app.exception
    html = " ".join(m.value for m in app.markdown)
    assert "hello" in html
    # Model output is escaped, not rendered as markup.
    assert "&lt;b&gt;world&lt;/b&gt;" in html
