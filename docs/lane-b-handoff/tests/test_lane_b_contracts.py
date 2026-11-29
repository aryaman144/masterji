import asyncio
import json
from pathlib import Path

import pytest
from contracts.lane_b import Turn, VivaPack

from fakes.grader import FakeGrader

MINI_PACK = {
    "pack_id": "test-pack",
    "chapter_id": "ncert:test",
    "chapter_title": {"en": "Life Processes", "hi": "जैव प्रक्रम"},
    "class_level": 10,
    "subject": "Science",
    "medium": "English",
    "origin": "hand_written",
    "topics": [
        {
            "topic_id": "t2",
            "title": {"en": "Photosynthesis"},
            "order": 1,
            "warmup": [
                {"q_id": "w1", "text": {"en": "Where do plants make food?"}, "kind": "warmup"}
            ],
            "explain_prompt": {
                "q_id": "e1",
                "text": {"en": "Explain photosynthesis."},
                "kind": "explain",
            },
            "ideas": [
                {
                    "idea_id": "t2.i1",
                    "priority": 1,
                    "statement": {
                        "en": "Plants use carbon dioxide and water with sunlight to make glucose."
                    },
                    "terms": [
                        {
                            "en": "carbon dioxide",
                            "hi_deva": "कार्बन डाइऑक्साइड",
                            "aliases": ["co2"],
                            "misheard_as": ["carbon monoxide"],
                        },
                        {
                            "en": "sunlight",
                            "hi_deva": "सूर्य का प्रकाश",
                            "hi_latn": "dhoop",
                            "aliases": ["light", "roshni"],
                        },
                    ],
                    "shown_if": ["names CO2 and light as needs"],
                    "follow_ups": [
                        {
                            "q_id": "f1",
                            "text": {"en": "No light for three days: what changes?"},
                            "kind": "follow_up",
                        }
                    ],
                    "reteach": {"en": "Leaves take in carbon dioxide..."},
                    "check_question": {
                        "q_id": "c1",
                        "text": {"en": "Name the gas plants take in."},
                        "kind": "check",
                    },
                }
            ],
        }
    ],
}


def run(c):
    return asyncio.run(c)


def turn(text, tid="x1"):
    return Turn(
        turn_id=tid,
        pack_id="test-pack",
        topic_id="t2",
        phase="explain",
        question="Explain photosynthesis.",
        transcript=text,
        language="hinglish",
        idea_ids=["t2.i1"],
    )


def test_pack_validates():
    assert VivaPack.model_validate(MINI_PACK).topics[0].ideas[0].priority == 1


def test_alias_shown_hinglish_and_quote_is_verbatim():
    g, p = FakeGrader("nonexistent"), VivaPack.model_validate(MINI_PACK)
    t = "Paudhe dhoop aur carbon dioxide se khana banate hain"
    v = run(g.judge(turn(t), p))
    assert v.ideas[0].status == "shown" and v.ideas[0].quote in t and v.grader == "fake:alias"


def test_mishearing_flagged_not_credited():
    g, p = FakeGrader("nonexistent"), VivaPack.model_validate(MINI_PACK)
    v = run(g.judge(turn("plants take in carbon monoxide from the air"), p))
    assert v.suspect_terms and v.suspect_terms[0].likely_meant == "carbon dioxide"
    assert v.ideas[0].status == "not_shown"


def test_devanagari_term_matches():
    g, p = FakeGrader("nonexistent"), VivaPack.model_validate(MINI_PACK)
    v = run(g.judge(turn("पौधे सूर्य का प्रकाश और कार्बन डाइऑक्साइड से भोजन बनाते हैं"), p))
    assert v.ideas[0].status == "shown"


def test_recorded_verdict_replayed(tmp_path: Path):
    t = "recorded answer text here"
    (tmp_path / "s.json").write_text(
        json.dumps(
            [
                {
                    "turn_id": "rec-1",
                    "transcript": t,
                    "grader": "x",
                    "ideas": [
                        {
                            "idea_id": "t2.i1",
                            "status": "partial",
                            "quote": "answer",
                            "confidence": 0.9,
                        }
                    ],
                }
            ]
        )
    )
    v = run(FakeGrader(tmp_path).judge(turn(t, tid="live-7"), VivaPack.model_validate(MINI_PACK)))
    assert v.grader == "fake:recorded" and v.turn_id == "live-7" and v.ideas[0].status == "partial"


def test_complete_json_refuses_without_key():
    with pytest.raises(RuntimeError):
        run(FakeGrader("nonexistent").complete_json("x", {}))
