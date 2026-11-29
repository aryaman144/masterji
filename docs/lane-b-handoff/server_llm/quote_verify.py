"""Server-side quote verifier for judge verdicts (Lane B).

Every credited idea must quote the student's own words from THIS turn. The LLM may return the quote
in a different script (Roman Hindi for a Devanagari transcript or the reverse), with small ASR-level
differences, or may invent it. We accept a quote only if it really occurs in the turn:
  1. exact match after normalisation (NFC, casefold, punctuation/danda/zero-width removed);
  2. script bridge: both sides transliterated Devanagari -> simple Latin, then exact match;
  3. fuzzy window: a same-length window of transcript tokens matching >= 85% of quote tokens
     (token equal, or one edit apart for tokens of 4+ chars), on the bridged text.
Unverifiable credit is downgraded to not_shown (plan: "credit only with the student's own phrase").
"""

from __future__ import annotations

import re
import unicodedata

from contracts.lane_b import IdeaVerdict, Turn, Verdict

_PUNCT = re.compile(r"[^\w\sऀ-ॿ]", re.UNICODE)

# Minimal Devanagari -> Latin bridge (good enough to compare Roman Hindi with Devanagari).
_VOWELS = {
    "अ": "a",
    "आ": "a",
    "इ": "i",
    "ई": "i",
    "उ": "u",
    "ऊ": "u",
    "ऋ": "ri",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
    "ऑ": "o",
}
_MATRAS = {
    "ा": "a",
    "ि": "i",
    "ी": "i",
    "ु": "u",
    "ू": "u",
    "ृ": "ri",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
    "ॉ": "o",
}
_CONS = {
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "ङ": "n",
    "च": "ch",
    "छ": "chh",
    "ज": "j",
    "झ": "jh",
    "ञ": "n",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "प": "p",
    "फ": "ph",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ल": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
    "ळ": "l",
    "क़": "q",
    "ख़": "kh",
    "ग़": "g",
    "ज़": "z",
    "ड़": "r",
    "ढ़": "rh",
    "फ़": "f",
}
_SIGNS = {"ं": "n", "ँ": "n", "ः": "h", "्": "", "़": ""}


def _translit(text: str) -> str:
    out: list[str] = []
    chars = list(unicodedata.normalize("NFC", text))
    i = 0
    while i < len(chars):
        c = chars[i]
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if c in _CONS:
            out.append(_CONS[c])
            if nxt in _MATRAS:
                out.append(_MATRAS[nxt])
                i += 1
            elif nxt == "्":
                i += 1
            elif nxt and (nxt in _CONS or nxt in _VOWELS or nxt in _SIGNS):
                out.append("a")
            elif i > 0 and chars[i - 1] == "्":
                out.append("a")  # conjunct at word end keeps its schwa: सूर्य -> surya
            # other word-final consonants drop the schwa (Hindi schwa deletion)
        elif c in _VOWELS:
            out.append(_VOWELS[c])
        elif c in _MATRAS:
            out.append(_MATRAS[c])
        elif c in _SIGNS:
            out.append(_SIGNS[c])
        else:
            out.append(c)
        i += 1
    s = "".join(out)
    # collapse doubled vowels so 'paudhe'/'paudhee' and 'khaana'/'khana' compare equal
    return re.sub(r"(a|e|i|o|u)\1+", r"\1", s)


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold()
    text = text.replace("‌", "").replace("‍", "").replace("।", " ").replace("॥", " ")
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", text)).strip()


def _bridge(text: str) -> str:
    s = _translit(normalise(text)).replace("ee", "i").replace("oo", "u")
    return re.sub(r"(a|e|i|o|u)\1+", r"\1", s)


def _close(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 1:
        return False
    # one edit apart (substitution, insertion or deletion)
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    s, l = (a, b) if len(a) < len(b) else (b, a)
    return any(s == l[:k] + l[k + 1 :] for k in range(len(l)))


def verify_quote(quote: str | None, transcript: str, threshold: float = 0.85) -> bool:
    if not quote or not quote.strip():
        return False
    q, t = normalise(quote), normalise(transcript)
    if q and q in t:
        return True
    qb, tb = _bridge(quote), _bridge(transcript)
    if qb and qb in tb:
        return True
    qt, tt = qb.split(), tb.split()
    if not qt or len(qt) > len(tt) + 2:
        return False
    n = len(qt)
    for size in {max(1, n - 1), n, n + 1}:
        for start in range(max(1, len(tt) - size + 1)):
            window = tt[start : start + size]
            used = [False] * len(window)
            hits = 0
            for w in qt:
                for j, x in enumerate(window):
                    if not used[j] and _close(w, x):
                        used[j] = True
                        hits += 1
                        break
            if hits / n >= threshold:
                return True
    return False


def apply_verification(verdict: Verdict, turn: Turn) -> Verdict:
    """Set quote_verified on every idea; downgrade unverifiable credit to not_shown."""
    fixed: list[IdeaVerdict] = []
    for iv in verdict.ideas:
        if iv.status == "not_shown":
            fixed.append(iv.model_copy(update={"quote_verified": None}))
            continue
        ok = verify_quote(iv.quote, turn.transcript)
        if ok:
            fixed.append(iv.model_copy(update={"quote_verified": True}))
        else:
            fixed.append(
                iv.model_copy(
                    update={
                        "status": "not_shown",
                        "quote": None,
                        "quote_verified": False,
                        "confidence": min(iv.confidence, 0.3),
                    }
                )
            )
    return verdict.model_copy(update={"ideas": fixed})
