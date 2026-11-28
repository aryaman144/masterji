import pytest

from server.engine.control_words import match_control


@pytest.mark.parametrize(
    "text,expected",
    [
        ("ek minute ruko", "wait"),
        ("Ruko!", "wait"),
        ("phir se boliye", "repeat"),
        ("दोबारा", "repeat"),
        ("baad mein", "skip"),
        ("photosynthesis is how plants make food", None),
        ("next step mein plants glucose ko store karte hain", None),  # long answer, not a command
        ("", None),
    ],
)
def test_match_control(text, expected):
    assert match_control(text) == expected
