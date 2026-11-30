"""Legacy-font conversion, symbol-piece mapping and Hindi repairs. Pure Python: no network, no PDFs.

Word pairs are single words or short phrases from NCERT chapter openings, checked by hand; no book
passages are committed (NCERT terms).
"""

import pytest

from server.data import extract as X
from server.data import quality as Q
from server.data.legacy_fonts import convert, is_legacy_font

WORDS = {
    "Hkwfedk": "भूमिका",
    "lkjka'k": "सारांश",
    "iz'ukoyh": "प्रश्नावली",
    "osQ": "के",
    "oqQN": "कुछ",
    "xq.kuiQy": "गुणनफल",
    "jpuk vkSj vfHkO;fDr": "रचना और अभिव्यक्ति",
    "vf}rh;": "अद्वितीय",
    "vè;;u": "अध्ययन",
    "fl¼": "सिद्ध",
    "{ks=k": "क्षेत्र",
    "lokZfèkd": "सर्वाधिक",
    "o`fÙk;ksa": "वृत्तियों",
    "dM+h": "कड़ी",
    "xkWl": "गॉस",
    "vkWDlhtu": "ऑक्सीजन",
    "gSA": "है।",
    "iqu%]": "पुनः,",
    "Ük`axkj": "श्रृंगार",
    "vfHkfØ;k": "अभिक्रिया",
    'Ñ".k': "कृष्ण",
    "le>us": "समझने",
    ":i": "रूप",
    "iz'u&vH;kl": "प्रश्न-अभ्यास",
    "/ukRed": "धनात्मक",
    "vk/kjHkwr": "आधारभूत",
    "vf/drj": "अधिकतर",
    "iw.kk±d": "पूर्णांक",
    "iw.kk±dkas": "पूर्णांकों",
    ";|fi": "यद्यपि",
    "geas": "हमें",
    "esas": "में",
    "xb±": "गईं",
    "¯gnw": "हिंदू",
    "vk£dfeMhT+k": "आर्किमिडीज़",
    "”kathjsa": "ज़ंजीरें",
    "ân;": "हृदय",
    "czã": "ब्रह्म",
    "çpfyr": "प्रचलित",
    "la[;k": "संख्या",
    "Hkzw.k": "भ्रूण",
    "pht+~ksa": "चीज़ों",
    "vuqlkj_": "अनुसार;",
}


@pytest.mark.parametrize(("legacy", "unicode"), list(WORDS.items()))
def test_legacy_word(legacy, unicode):
    assert convert(legacy) == unicode


def test_legacy_sentence_scores_as_clean_hindi():
    text = " ".join(convert(w) for w in WORDS)
    report = Q.score_text(text, "hi-lit")
    assert report["script"] == "devanagari"
    assert report["structure_ok"] == 1.0


@pytest.mark.parametrize(
    ("font", "legacy"),
    [
        ("Walkman-Chanakya905Normal", True),
        ("KrutiDev501,Bold", True),
        ("TimesNewRoman", False),
        ("Symbol", False),
    ],
)
def test_legacy_font_names(font, legacy):
    assert is_legacy_font(font) is legacy


def test_legacy_share_and_convert_layout():
    layout = [
        {"p": 1, "segs": [["Walkman-Chanakya905Normal", "Hkwfedk "], ["TimesNewRoman", "(prime)"]]},
        {"p": 2, "segs": [["Walkman-Chanakya905Bold", "lkjka'k"]]},
    ]
    assert X.legacy_share(layout) > 0.5
    pages = X.convert_layout(layout)
    assert pages == ["भूमिका (prime)", "सारांश"]
    assert layout[0]["text"] == "भूमिका (prime)"  # headings are found on the converted text


def test_symbol_bracket_pieces_become_unicode():
    text, stats = X.clean_text("A =  a b   c d   e f ")
    assert "⎡" in text and "⎦" in text
    assert not any(0xE000 <= ord(ch) <= 0xF8FF for ch in text)
    assert stats["symbol_pieces_mapped"] == 6


def test_doubled_vowel_signs_collapse():
    fixed, counts = Q.repair_indic("होोताा हैै मेंंं", use_lexicon=False)
    assert fixed == "होता है में"
    assert counts["doubled_sign_collapsed"] >= 4


@pytest.mark.parametrize(
    ("record", "hint"),
    [
        ({"medium": "Hindi", "subject": "Science"}, "hi"),
        ({"medium": "Hindi", "subject": "Hindi"}, "hi-lit"),
        ({"medium": "Hindi", "subject": "Sanskrit"}, "sa"),
        ({"medium": "English", "subject": "Mathematics"}, None),
    ],
)
def test_quality_hint(record, hint):
    assert X.quality_hint(record) == hint
