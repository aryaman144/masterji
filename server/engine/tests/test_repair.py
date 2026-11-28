"""Zero-cost repairs (plan Task 3b section 6, D28 option B)."""

from server.engine.repair import classify


def test_empty_turn_repairs_without_judge():
    assert classify("", False, False, True) == "empty"


def test_audio_lost_repairs_once_then_judges():
    assert classify("glucose", True, False, True) == "audio_lost"
    assert classify("glucose", True, True, True) is None


def test_cant_hear_replays_last_line():
    assert classify("awaaz nahi aa rahi", False, False, False) == "cant_hear"
    assert classify("awaaz nahi aa rahi", False, False, True) is None  # the line did play


def test_normal_answer_needs_no_repair():
    assert classify("plants sunlight se khana banate hain", False, False, True) is None
