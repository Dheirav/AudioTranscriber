"""
Tests for the decision-trace pipeline's deterministic parts: quote checking, locating quotes in
the transcript, the code-derived "agreed" status, the relevance threshold, gating and scoring.

None of these call Ollama or load a model. Tests that need the AMI corpus skip themselves when
experiments/decision_trace/data/ has not been downloaded.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

DT = Path(__file__).resolve().parent.parent / "experiments" / "decision_trace"
sys.path.insert(0, str(DT))

import query  # noqa: E402

AMI_PRESENT = (DT / "data" / "ami" / "words").is_dir()
needs_ami = pytest.mark.skipif(not AMI_PRESENT, reason="AMI annotations not downloaded")


@dataclass
class Act:
    id: str
    speaker: str
    start: float
    end: float
    text: str


@dataclass
class FakeMeeting:
    id: str
    acts: list


def acts(*rows):
    return [Act(f"a{i}", spk, float(i), float(i) + 0.5, text) for i, (spk, text) in enumerate(rows)]


# quote_ok and locate_quote

def test_quote_ok_accepts_verbatim_and_rejects_paraphrase():
    line = ["Yeah let's go for the hand dynamo then."]
    assert query.quote_ok("let's go for the hand dynamo", line)
    assert not query.quote_ok("we agreed to use a dynamo for power", line)
    assert not query.quote_ok("", line)


def test_locate_quote_finds_the_shortest_span_that_contains_it():
    shown = acts(("A", "Oh."), ("B", "Yeah okay."), ("C", "we have a hand dynamo,"),
                 ("C", "which we Dutch call the kneipgatt."))
    found = query.locate_quote("we have a hand dynamo, which we Dutch call", shown)
    assert [a.id for a in found] == ["a2", "a3"]
    # A quote contained in one line is cited to that line alone, not to its neighbours.
    assert [a.id for a in query.locate_quote("hand dynamo", shown)] == ["a2"]


def test_locate_quote_returns_none_for_text_not_in_the_transcript():
    shown = acts(("A", "You read the newsflash?"), ("B", "No, not yet."))
    assert query.locate_quote("the team deferred the Bluetooth discussion", shown) is None


# status_from_code

def test_agreed_needs_a_strong_cue_from_someone_else():
    m = FakeMeeting("x", acts(("A", "Should we use rubber?"), ("B", "Sounds good, let's go with rubber.")))
    assert query.status_from_code(m, [m.acts[0]]) == "agreed"


def test_a_single_yeah_from_one_person_is_not_agreement():
    m = FakeMeeting("x", acts(("A", "Should we use rubber?"), ("B", "Yeah."), ("A", "Or plastic.")))
    assert query.status_from_code(m, [m.acts[0]]) == "stated"


def test_weak_agreement_from_two_other_people_counts():
    m = FakeMeeting("x", acts(("A", "Should we use rubber?"), ("B", "Yeah."), ("C", "Okay.")))
    assert query.status_from_code(m, [m.acts[0]]) == "agreed"


def test_the_proposer_agreeing_with_themselves_does_not_count():
    m = FakeMeeting("x", acts(("A", "Should we use rubber?"), ("A", "Definitely, let's go with rubber.")))
    assert query.status_from_code(m, [m.acts[0]]) == "stated"


# apply_threshold

def test_relevance_threshold_drops_low_events_and_marks_empty_as_not_found():
    results = {"q": {"events": [{"relevance": 0.4}, {"relevance": 0.7}], "not_found": False},
               "r": {"events": [{"relevance": 0.3}], "not_found": False}}
    out = query.apply_threshold(results, 0.6)
    assert len(out["q"]["events"]) == 1 and not out["q"]["not_found"]
    assert out["r"]["events"] == [] and out["r"]["not_found"]
    assert query.apply_threshold(results, None) is results


# BM25 on a tiny hand-built index (bypasses embeddings and Ollama)

def test_bm25_prefers_the_window_that_mentions_the_query_terms():
    idx = query.SeriesIndex.__new__(query.SeriesIndex)
    idx.windows = [{"tokens": query.tokens(t)} for t in
                   ["we talked about the budget and the colours",
                    "the hand dynamo is fun and saves batteries",
                    "lunch was good"]]
    from collections import Counter
    idx.df = Counter(t for w in idx.windows for t in set(w["tokens"]))
    idx.avg_len = sum(len(w["tokens"]) for w in idx.windows) / len(idx.windows)
    scores = idx.bm25("hand dynamo power")
    assert scores.argmax() == 1 and scores[2] == 0


# AMI parsing and scoring against the gold traces

@needs_ami
def test_na_placeholder_is_not_a_gold_decision():
    from ami import load_meeting
    assert load_meeting("ES2011a").gold == []  # the summary's only "decision" is "NA."
    assert len(load_meeting("ES2011b").gold) == 8


@needs_ami
def test_score_counts_a_step_found_when_an_event_cites_its_gold_lines():
    from ami import series_meetings
    from traces_gold import TRACES
    tid, series, kind, question, steps = next(t for t in TRACES["dev"] if t[0] == "dev10")
    ms = {m.id: m for m in series_meetings(series)}
    perfect = [{"meeting": m, "evidence_acts": sorted(ms[m].gold[i - 1]["acts"])[:1]} for m, i in steps]
    results = {t[0]: {"events": [], "retrieved_acts": [], "not_found": True, "dropped": 0}
               for t in TRACES["dev"]}
    results["dev10"] = {"events": perfect, "retrieved_acts": [], "not_found": False, "dropped": 0}
    summary, rows = query.score("dev", results)
    row = next(r for r in rows["trace"] if r["id"] == "dev10")
    assert row["found_exact"] == row["scorable_steps"] == len(steps)
    # Every never-discussed question answered "not found" scores as correct.
    assert summary["not_found"]["correctly_not_found"] == summary["not_found"]["n"]


@needs_ami
def test_score_counts_an_answer_to_a_never_discussed_question_as_invented():
    from traces_gold import TRACES
    results = {t[0]: {"events": [], "retrieved_acts": [], "not_found": True, "dropped": 0}
               for t in TRACES["dev"]}
    neg = next(t[0] for t in TRACES["dev"] if t[2] == "not_found")
    results[neg] = {"events": [{"meeting": "x", "evidence_acts": []}], "retrieved_acts": [],
                    "not_found": False, "dropped": 0}
    summary, _ = query.score("dev", results)
    assert summary["not_found"]["correctly_not_found"] == summary["not_found"]["n"] - 1
