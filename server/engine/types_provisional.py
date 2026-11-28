"""Provisional pack types, until Lane B's contracts/viva_pack lands (D5, D11).
Field names follow the bible plan; when the real contract merges, only imports change.
Verdicts and idea states already come from contracts/verdict (D26, D27)."""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Idea:
    id: str
    text: str
    weight: int  # higher = more important; follow-ups go to the heaviest gap
    terms: tuple[str, ...]  # words that show the idea (Hindi, English, Hinglish)
    followups: tuple[str, ...]
    reteach: str
    check_question: str


@dataclass(frozen=True)
class VivaPack:
    chapter_id: str  # opaque; same format as the data layer (e.g. "ncert:jesc105", "do_...")
    title: str
    ideas: tuple[Idea, ...]

    @property
    def keyterms(self) -> list[str]:
        """STT hints: unique terms, heaviest ideas first (Sarvam caps at 50 x 64 chars)."""
        seen: dict[str, None] = {}
        for idea in sorted(self.ideas, key=lambda i: -i.weight):
            for t in idea.terms:
                if len(t) <= 64:
                    seen.setdefault(t, None)
        return list(seen)[:50]


def load_pack_json(path: Path) -> VivaPack:
    raw = json.loads(path.read_text(encoding="utf-8"))
    ideas = tuple(
        Idea(
            id=i["id"],
            text=i["text"],
            weight=i["weight"],
            terms=tuple(i["terms"]),
            followups=tuple(i["followups"]),
            reteach=i["reteach"],
            check_question=i["check_question"],
        )
        for i in raw["ideas"]
    )
    return VivaPack(chapter_id=raw["chapter_id"], title=raw["title"], ideas=ideas)
