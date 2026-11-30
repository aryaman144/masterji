"""Pack loader (Task 9; D61, D62, D64a, D72). Owner: Aryaman.

Reads Rushil's content DB through server.data.store and builds the engine's VivaPack. The book's
own questions are fallbacks only when the book is in the talk language; otherwise the fallbacks
are short templates in the talk language (तुम form). The AI writes the live questions (D33). The
re-teach fallback is the book text only for an English book in an English viva (D64, D64a): Hindi
book text has broken letter order from old fonts and is never read aloud.
"""

import dataclasses
import re
from pathlib import Path

from server.data import store
from server.engine.machine import MAX_QUESTION_CHARS
from server.engine.types_provisional import Section, VivaPack

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
NUMBERING = re.compile(r"^\s*(\(?\d{1,2}[.)]|\(?[a-hivx]{1,4}\))\s+", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")
RETEACH_CHARS = 320
MAX_TERMS_PER_SECTION = 8
MIN_UNIT_CHARS = 150  # shorter units are headings or extraction debris
SPLIT_OVER = 4000  # D72: units longer than this are split
PART_CHARS = 3000  # target part size
MIN_PART_CHARS = 800  # a smaller last part joins the one before it
SPOKEN_TITLE_CHARS = 80  # longer "titles" are PDF split debris; templates say a short form

# Opener for parts after the first (D72), so split parts never repeat a question.
NEXT_PART = {
    "hi": "{title}, भाग {n}: इस भाग में क्या बताया गया है, अपने शब्दों में समझाओ।",
    "en": "{title}, part {n}: explain what this part covers in your own words.",
}
TEMPLATES = {
    "hi": (
        "{title} के बारे में अपने शब्दों में समझाओ।",
        "{title} का एक उदाहरण दो।",
        "{title} में सबसे ज़रूरी बात क्या है? अपने शब्दों में बताओ।",
    ),
    "en": (
        "Explain {title} in your own words.",
        "Give one example of {title}.",
        "What is the most important idea in {title}? Say it in your own words.",
    ),
}


def _language(text: str) -> str:
    return "hi" if DEVANAGARI.search(text) else "en"


def _first_sentences(text: str, limit: int = RETEACH_CHARS) -> str:
    out = ""
    for sentence in SENTENCE_END.split(" ".join(text.split())):
        if len(out) + len(sentence) + 1 > limit:
            break
        out = f"{out} {sentence}".strip()
    return out or text[:limit].strip()


def _pieces(text: str) -> list[str]:
    """Paragraphs, with any paragraph longer than a part cut at sentence ends."""
    out: list[str] = []
    for para in (p.strip() for p in text.split("\n\n")):
        if not para:
            continue
        if len(para) <= PART_CHARS:
            out.append(para)
            continue
        chunk = ""
        for sentence in SENTENCE_END.split(para):
            if chunk and len(chunk) + len(sentence) + 1 > PART_CHARS:
                out.append(chunk)
                chunk = ""
            chunk = f"{chunk} {sentence}".strip()
        if chunk:
            out.append(chunk)
    return out


def split_text(text: str) -> list[str]:
    """D72: one part if short enough, else parts of about PART_CHARS joined from paragraphs."""
    if len(text) <= SPLIT_OVER:
        return [text]
    parts: list[str] = []
    for piece in _pieces(text):
        if parts and len(parts[-1]) + len(piece) + 2 <= PART_CHARS:
            parts[-1] = f"{parts[-1]}\n\n{piece}"
        else:
            parts.append(piece)
    if len(parts) > 1 and len(parts[-1]) < MIN_PART_CHARS:
        tail = parts.pop()
        parts[-1] = f"{parts[-1]}\n\n{tail}"
    return parts


def _title(raw: str) -> str:
    """All-capital headings would be spelled out letter by letter by TTS."""
    raw = " ".join(raw.split())
    return raw.title() if raw.isupper() else raw


def _spoken(title: str) -> str:
    """The title as said inside a question: whole words up to SPOKEN_TITLE_CHARS."""
    if len(title) <= SPOKEN_TITLE_CHARS:
        return title
    cut = title[:SPOKEN_TITLE_CHARS].rsplit(" ", 1)[0]
    return cut.rstrip(",;:-–") or title[:SPOKEN_TITLE_CHARS]


def load_pack(
    chapter_id: str, talk_language: str, path: str | Path | None = None
) -> VivaPack | None:
    ch = store.get_chapter(chapter_id, path)
    if not ch or ch.get("availability") != store.READY:
        return None
    rows = [
        r
        for r in store.get_sections(chapter_id, units_only=True, path=path)
        if len((r.get("text") or "").strip()) >= MIN_UNIT_CHARS
    ]
    if not rows:
        return None
    book_language = "hi" if ch.get("medium") == "Hindi" else "en"
    same = book_language == talk_language
    # D64a: Hindi book text has broken letter order from old fonts; it is never read aloud, so
    # neither its re-teach text nor its own questions are used as spoken fallbacks.
    book_reteach = same and book_language == "en"
    book_questions = same and book_language == "en"
    code = chapter_id.split(":", 1)[-1]
    items = store.get_items(chapter_id, path=path)
    opener_t, example_t, check_t = TEMPLATES[talk_language]
    sections: list[Section] = []
    for r in rows:
        title = _title(r["title"])
        said = _spoken(title)
        own = [
            NUMBERING.sub("", i["text"]).strip()
            for i in items
            if book_questions
            and i["section_number"] == r["number"]
            and i["kind"] in ("in_text_question", "exercise")
            and _language(i["text"]) == talk_language
        ]
        own = [q for q in own if q and len(q) <= MAX_QUESTION_CHARS]
        parts = split_text(r["text"].strip())
        for n, text in enumerate(parts, start=1):
            split = len(parts) > 1
            # Book questions belong to the whole unit: they go with its first part only.
            mine = own if n == 1 else []
            sections.append(
                Section(
                    id=f"{code}-{r['number']}" + (f"-p{n}" if split else ""),
                    order=len(sections),
                    number=f"{r['number']} ({n})" if split else r["number"],
                    title=title,
                    text=text,
                    opener=mine[0]
                    if mine
                    else (NEXT_PART[talk_language] if n > 1 else opener_t).format(title=said, n=n),
                    starter_cue=said,
                    followups=tuple(mine[1:3]) or (example_t.format(title=said),),
                    reteach=_first_sentences(text) if book_reteach else "",
                    check_question=mine[-1] if len(mine) > 1 else check_t.format(title=said),
                )
            )
    title = _title(ch.get("chapter_title") or code)
    return VivaPack(chapter_id=chapter_id, title=title, sections=tuple(sections))


def with_terms(pack: VivaPack, terms: dict[str, list[str]]) -> VivaPack:
    """Attach per-section terms (keyed by the unit's number) from TermsWriter or the cache (D63).
    Split parts ("5.3 (2)") share their unit's terms."""

    def pick(number: str) -> tuple[str, ...]:
        unit = number.split(" (", 1)[0]
        # Sarvam rejects a keyterm with a comma or semicolon (30 Nov live run): one term each.
        flat = [p.strip() for t in terms.get(unit, []) for p in re.split(r"[,;]", t or "")]
        clean = [t for t in flat if 0 < len(t) <= 64]
        return tuple(dict.fromkeys(clean))[:MAX_TERMS_PER_SECTION]

    return dataclasses.replace(
        pack,
        sections=tuple(dataclasses.replace(s, terms=pick(s.number)) for s in pack.sections),
    )
