"""Tests for the meeting-memory demo's storage, without models or Ollama."""

import pytest

import meeting_memory as mm


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(mm, "STORE", tmp_path / "projects")
    return tmp_path


def seg(i, speaker, start, text):
    return {"id": f"{speaker}.{i}", "speaker": speaker, "start": start, "end": start + 1.0, "text": text}


def test_slug_is_filesystem_safe():
    assert mm.slug("Design Review: Battery / Power!") == "design-review-battery-power"
    assert mm.slug("   ") == "project"


def test_meetings_are_listed_in_date_order(store):
    p = mm.create_project("Alpha")
    mm.save_meeting(p, "Later", "2026-09-20", [seg(0, "A", 0, "hi")], "test")
    mm.save_meeting(p, "Earlier", "2026-09-01", [seg(0, "B", 0, "hello")], "test")
    assert [m["title"] for m in mm.list_meetings(p)] == ["Earlier", "Later"]
    assert mm.list_projects() == ["alpha"]


def test_as_meeting_orders_segments_by_time_and_keeps_speakers(store):
    p = mm.create_project("Beta")
    mid = mm.save_meeting(p, "M", "2026-09-01",
                          [seg(1, "B", 5.0, "second"), seg(0, "A", 1.0, "first")], "test")
    record = next(m for m in mm.list_meetings(p) if m["id"] == mid)
    meeting = mm.as_meeting(record)
    assert [a.text for a in meeting.acts] == ["first", "second"]
    assert [a.speaker for a in meeting.acts] == ["A", "B"]


def test_update_meeting_persists_draft_review(store):
    p = mm.create_project("Gamma")
    mid = mm.save_meeting(p, "M", "2026-09-01", [seg(0, "A", 0, "x")], "test")
    mm.update_meeting(p, mid, draft_decisions=[{"statement": "Use rubber.", "status": "approved"}])
    assert mm.list_meetings(p)[0]["draft_decisions"][0]["status"] == "approved"
