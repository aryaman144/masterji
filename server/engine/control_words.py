"""Control words (Q10). Matched on the final transcript before any LLM call.

Lane B's reviewed lists in content/control_words.json replace these defaults when present.
"""

import json
import re
from pathlib import Path
from typing import Literal

Control = Literal["repeat", "wait", "skip"]

DEFAULTS: dict[str, list[str]] = {
    "repeat": ["dobara", "phir se", "repeat", "again", "दोबारा", "फिर से"],
    "wait": ["ruko", "ek minute", "wait", "रुको", "एक मिनट"],
    "skip": ["baad mein", "chhodo", "skip", "next", "बाद में", "छोड़ो"],
}
CONTENT_FILE = Path(__file__).resolve().parents[2] / "content" / "control_words.json"
MAX_WORDS = 4  # a control utterance is short; longer turns are answers


def _load() -> dict[str, list[str]]:
    if CONTENT_FILE.exists():
        return json.loads(CONTENT_FILE.read_text(encoding="utf-8"))
    return DEFAULTS


_LISTS = _load()


def match_control(text: str) -> Control | None:
    # Strip punctuation only: \w would also strip Devanagari vowel signs (category Mc/Mn).
    norm = re.sub(r"[!?.,;:\"'()\-\u0964\u0965]", " ", text.lower()).strip()
    if not norm or len(norm.split()) > MAX_WORDS:
        return None
    for control, phrases in _LISTS.items():
        if any(re.search(rf"(^|\s){re.escape(p)}($|\s)", norm) for p in phrases):
            return control  # type: ignore[return-value]
    return None
