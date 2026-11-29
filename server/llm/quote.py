"""Quote verifier (plan Task 8 Step 3). Owner: Aryaman.

A `shown` verdict must quote the student's own words from this turn. A quote that is not in
the transcript (case, spacing, punctuation and Unicode form ignored; Devanagari or Latin) is
rejected, and the verdict is downgraded to not_shown. Q12 revisits this strict rule once the
Task 8 check gives false-credit and false-reject numbers.
"""

import re
import unicodedata

_PUNCT = re.compile(r"[!?.,;:\"'()\[\]{}\-–—…।॥]")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    return " ".join(_PUNCT.sub(" ", text).split())


def quote_in_turn(quote: str, turn_text: str) -> bool:
    q = normalize(quote)
    return bool(q) and q in normalize(turn_text)
