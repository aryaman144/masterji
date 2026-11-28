"""Repairs that cost zero follow-ups and never reach the judge (plan Task 3b section 6, D28 B).
Owner: Aryaman. Never turn silence, lost audio or a "can't hear you" into a learning gap.
"""

import re
from typing import Literal

RepairKind = Literal["empty", "audio_lost", "cant_hear"]

LINES: dict[str, dict[str, str]] = {
    "hi": {
        "empty": "Kuch sunai nahi diya. Button dabakar phir se bolo.",
        "audio_lost": "Awaaz beech mein kat gayi. Ek baar phir bolo?",
    },
    "en": {
        "empty": "I didn't catch anything. Tap and try again.",
        "audio_lost": "Your audio cut out. Could you say that again?",
    },
}

CANT_HEAR = (
    "awaaz nahi aa rahi",
    "awaz nahi aa rahi",
    "sunai nahi de raha",
    "sunai nahi de rahi",
    "kuch sunai nahi diya",
    "can't hear",
    "cant hear",
    "cannot hear",
    "no sound",
    "आवाज़ नहीं आ रही",
    "आवाज नहीं आ रही",
    "सुनाई नहीं दे रहा",
)


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[!?.,;:\"()।॥]", " ", text.lower()).split())


def classify(
    text: str,
    low_confidence: bool,
    audio_lost_used: bool,
    last_examiner_had_audio: bool,
) -> RepairKind | None:
    """Checked on the assembled turn before control words and before the judge.
    audio_lost fires at most once per session; after that a short turn is judged as heard."""
    if not text.strip():
        return "empty"
    if low_confidence and not audio_lost_used:
        return "audio_lost"
    norm = _norm(text)
    if not last_examiner_had_audio and len(norm.split()) <= 8 and any(p in norm for p in CANT_HEAR):
        return "cant_hear"
    return None
