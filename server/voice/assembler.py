"""Merges every STT final inside one tap window into one StudentTurn. Owner: Aryaman.

The tap opens and closes the turn; this only decides what text the turn holds. Without it a
long answer that the STT splits into two finals would become two turns and two judge calls.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Literal

TurnReason = Literal["tap", "silence", "cap", "text"]

# Mid-thought endings: the safety auto-finish waits once more when the text ends in one.
CONNECTORS = frozenset(
    [
        "aur",
        "lekin",
        "par",
        "kyunki",
        "toh",
        "to",
        "ki",
        "jo",
        "matlab",
        "jaise",
        "phir",
        "and",
        "but",
        "so",
        "because",
        "the",
        "a",
        "of",
        "with",
        "which",
        "that",
        "or",
        "is",
        "in",
    ]
)
EXTENDED_GRACE_SECS = 2.5
MIN_REPLAYED_CHARS = 45
MIN_REPLAYED_WORDS = 8


def tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))  # \w keeps Devanagari letters


def jaccard(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _clean(text: str) -> str:
    return " ".join((text or "").split())


def merge(segments: list[str]) -> str:
    """Progressive hypotheses: a longer restatement replaces, a repeated tail is skipped."""
    merged = ""
    for seg in segments:
        s = _clean(seg)
        if not s:
            continue
        if not merged or s.lower().startswith(merged.lower()):
            merged = s
        elif merged.lower().endswith(s.lower()):
            continue
        else:
            merged = f"{merged} {s}"
    return merged


@dataclass
class StudentTurn:
    turn_id: str
    text: str
    segments: list[str]
    reason: TurnReason
    started_at: float
    finalized_at: float
    stt_recovery: list[str] = field(default_factory=list)
    low_confidence: bool = False


def is_low_confidence(text: str, stt_recovery: list[str]) -> bool:
    """Audio buffered during an STT reconnect and never confirmed replayed: lost. Replayed but
    the answer is very short: probably cut. No reconnect during the turn: never low."""
    reasons = set(stt_recovery)
    if not reasons & {"ws_unavailable", "send_failed"}:
        return False
    if "audio_replayed" not in reasons:
        return True
    return len(text) < MIN_REPLAYED_CHARS or len(text.split()) < MIN_REPLAYED_WORDS


class TurnAssembler:
    def __init__(self):
        self.turn_id = ""
        self.segments: list[str] = []
        self.started_at = 0.0
        self.is_open = False
        self.extension_used = False

    def open(self, turn_id: str, now: float | None = None) -> None:
        self.turn_id = turn_id
        self.segments = []
        self.started_at = now if now is not None else time.monotonic()
        self.is_open = True
        self.extension_used = False

    def _duplicate(self, s: str) -> bool:
        low = s.lower()
        for prev in self.segments[-3:]:
            p = prev.lower()
            # A shorter repeat of an earlier segment is a dupe; a longer restatement is not
            # (merge() replaces with it), or its new words would be lost.
            if low == p or (len(low) > 8 and low in p) or jaccard(low, p) >= 0.92:
                return True
        return False

    def add(self, text: str) -> bool:
        """Add one STT final. False when the turn is closed (late segment) or it is a dupe."""
        s = _clean(text)
        if not self.is_open or not s or self._duplicate(s):
            return False
        self.segments.append(s)
        return True

    def text(self) -> str:
        return merge(self.segments)

    def looks_incomplete(self) -> bool:
        words = re.findall(r"\w+", self.text().lower())
        return bool(words) and words[-1] in CONNECTORS

    def use_extension(self) -> bool:
        """One-time 2.5 s wait before a safety auto-finish of a mid-thought answer."""
        if self.extension_used or not self.looks_incomplete():
            return False
        self.extension_used = True
        return True

    def finalize(
        self, reason: TurnReason, stt_recovery: list[str], now: float | None = None
    ) -> StudentTurn | None:
        """Close the turn. Returns None if it was not open; an empty text is still a turn."""
        if not self.is_open:
            return None
        self.is_open = False
        text = self.text()
        return StudentTurn(
            turn_id=self.turn_id,
            text=text,
            segments=list(self.segments),
            reason=reason,
            started_at=self.started_at,
            finalized_at=now if now is not None else time.monotonic(),
            stt_recovery=list(stt_recovery),
            low_confidence=is_low_confidence(text, stt_recovery),
        )
