from contracts.lane_b import IdeaVerdict, Turn, Verdict
from server.llm.quote_verify import apply_verification, verify_quote

T_HI = "पौधे सूर्य का प्रकाश और कार्बन डाइऑक्साइड से भोजन बनाते हैं"
T_MIX = (
    "Paudhe sunlight aur carbon dioxide se glucose banate hain, chlorophyll light absorb karta hai"
)


def test_exact_devanagari():
    assert verify_quote("कार्बन डाइऑक्साइड से भोजन", T_HI)


def test_exact_with_punct_and_case():
    assert verify_quote("Carbon Dioxide se glucose,", T_MIX)


def test_roman_quote_for_devanagari_transcript():
    assert verify_quote("paudhe surya ka prakash", T_HI)


def test_devanagari_quote_for_roman_transcript():
    assert verify_quote("भोजन बनाते हैं", "paudhe dhoop se bhojan banaate hain")


def test_short_unrelated_words_not_matched():
    assert not verify_quote("pani nahi", "paudhe dhoop se bhojan banate hain")


def test_small_asr_difference():
    assert verify_quote("chlorophyl light absorb karta hai", T_MIX)


def test_fabricated_quote_rejected():
    assert not verify_quote("plants release oxygen through stomata", T_MIX)


def test_empty_quote_rejected():
    assert not verify_quote("", T_MIX)


def _turn(t):
    return Turn(
        turn_id="t1",
        pack_id="p",
        topic_id="t2",
        phase="explain",
        question="q",
        transcript=t,
        language="hinglish",
        idea_ids=["a", "b", "c"],
    )


def test_apply_downgrades_unverifiable():
    v = Verdict(
        turn_id="t1",
        grader="test",
        ideas=[
            IdeaVerdict(
                idea_id="a", status="shown", quote="carbon dioxide se glucose", confidence=0.9
            ),
            IdeaVerdict(idea_id="b", status="shown", quote="oxygen is released", confidence=0.9),
            IdeaVerdict(idea_id="c", status="not_shown", confidence=0.8),
        ],
    )
    out = {i.idea_id: i for i in apply_verification(v, _turn(T_MIX)).ideas}
    assert out["a"].status == "shown" and out["a"].quote_verified is True
    assert (
        out["b"].status == "not_shown"
        and out["b"].quote is None
        and out["b"].quote_verified is False
    )
    assert out["c"].quote_verified is None
