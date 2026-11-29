"""Provisional pack types, until Lane B's contracts/viva_pack lands (D5, D11, D43).

The unit of the viva is one NCERT section or subsection (D29, D44), handled exactly as an idea
was (D45). Field names follow Lane B's draft where it has them; when the real contract merges,
only imports change (Task 9). Verdicts and states come from contracts/verdict (D26, D27).
"""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Section:
    id: str
    order: int  # book order (5.1 < 5.2 < 5.2.1 ...); the viva walks sections by this (D30)
    number: str  # as printed in the book: "5.2"
    title: str
    text: str  # the section's checked content: what questions and re-teach come from (D38)
    opener: str  # fallback opening question; also the style reference for AI questions (D33)
    starter_cue: str  # said once when the student stalls on the opener (D51)
    followups: tuple[str, ...]  # fallback follow-ups, in order
    reteach: str  # fallback re-teach (keyless mode uses it as is)
    check_question: str
    terms: tuple[str, ...] = ()  # STT hints; empty until per-section terms are added (S4)


@dataclass(frozen=True)
class VivaPack:
    chapter_id: str  # opaque; same format as the data layer (e.g. "ncert:jesc105", "do_...")
    title: str
    sections: tuple[Section, ...]  # sorted by order

    @property
    def keyterms(self) -> list[str]:
        """STT hints for the whole chapter, set once at connect (Sarvam caps at 50 x 64 chars)."""
        seen: dict[str, None] = {}
        for s in self.sections:
            for t in s.terms:
                if len(t) <= 64:
                    seen.setdefault(t, None)
        return list(seen)[:50]


def load_pack_json(path: Path) -> VivaPack:
    raw = json.loads(path.read_text(encoding="utf-8"))
    sections = sorted(
        (
            Section(
                id=s["id"],
                order=s["order"],
                number=s["number"],
                title=s["title"],
                text=s["text"],
                opener=s["opener"],
                starter_cue=s["starter_cue"],
                followups=tuple(s["followups"]),
                reteach=s["reteach"],
                check_question=s["check_question"],
                terms=tuple(s.get("terms", ())),
            )
            for s in raw["sections"]
        ),
        key=lambda s: s.order,
    )
    return VivaPack(chapter_id=raw["chapter_id"], title=raw["title"], sections=tuple(sections))
