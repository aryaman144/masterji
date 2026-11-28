"""Turn assembler (plan Task 3b section 5)."""

from server.voice.assembler import TurnAssembler, is_low_confidence


def opened() -> TurnAssembler:
    a = TurnAssembler()
    a.open("s1", now=0.0)
    return a


def test_merges_progressive_hypotheses():
    a = opened()
    a.add("plants")
    a.add("plants make food")
    assert a.text() == "plants make food"
    a.add("from sunlight")
    assert a.text() == "plants make food from sunlight"


def test_dedupes_devanagari():
    a = opened()
    assert a.add("पौधे भोजन बनाते हैं")
    assert not a.add("पौधे भोजन बनाते हैं")
    assert a.segments == ["पौधे भोजन बनाते हैं"]


def test_late_segment_after_finalize_dropped():
    a = opened()
    a.add("glucose")
    turn = a.finalize("tap", [], now=1.0)
    assert turn.text == "glucose" and turn.turn_id == "s1"
    assert not a.add("energy")
    assert a.finalize("tap", []) is None


def test_trailing_connector_extends_silence_once():
    a = opened()
    a.add("chlorophyll light absorb karta hai aur")
    assert a.use_extension()
    assert not a.use_extension()
    b = opened()
    b.add("chlorophyll light absorb karta hai")
    assert not b.use_extension()


def test_low_confidence_after_unconfirmed_replay():
    assert is_low_confidence("glucose", ["send_failed"])
    assert is_low_confidence("glucose energy", ["ws_unavailable", "audio_replayed"])
    long = "cells glucose ko todkar energy banate hain aur ATP milta hai"
    assert not is_low_confidence(long, ["ws_unavailable", "audio_replayed"])
    assert not is_low_confidence("glucose", [])
