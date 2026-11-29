"""FakeGrader: the keyless implementation of the `llm` contract.

1. Recorded first: if fixtures/verdicts/ holds a verdict for this turn (by turn_id, or by the
   normalised transcript's hash), replay it. This is what drives the labelled sample viva.
2. Otherwise a deterministic term matcher over the pack: an idea is 'shown' when enough of its
   terms (English, Devanagari, Roman Hindi or accepted aliases) appear, 'partial' when some do.
   Likely mishearings (Term.misheard_as) are flagged as suspect_terms for the repeat-back and
   never earn credit. Quotes are always verbatim slices of the transcript.
It never calls a network service and is safe to construct with no keys.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from contracts.lane_b import IdeaVerdict, SuspectTerm, Turn, Verdict, VivaPack

_PUNCT = re.compile(r"[^\w\sऀ-ॿ]", re.UNICODE)


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold()
    text = text.replace("‌", "").replace("‍", "").replace("।", " ")
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", text)).strip()


def transcript_key(text: str) -> str:
    return hashlib.sha1(normalise(text).encode("utf-8")).hexdigest()[:16]


def _find(term: str, text_norm: str) -> re.Match | None:
    t = normalise(term)
    if not t:
        return None
    return re.search(r"(?<![\wऀ-ॿ])" + re.escape(t) + r"(?![\wऀ-ॿ])", text_norm)


def _quote_around(transcript: str, term: str, width: int = 90) -> str | None:
    """Return a verbatim slice of the ORIGINAL transcript around the first case-insensitive hit."""
    m = re.search(re.escape(term), transcript, re.IGNORECASE)
    if not m:
        return None
    start = max(0, m.start() - width // 2)
    end = min(len(transcript), m.end() + width // 2)
    while start > 0 and not transcript[start - 1].isspace():
        start -= 1
    while end < len(transcript) and not transcript[end].isspace():
        end += 1
    return transcript[start:end].strip()


class FakeGrader:
    name = "fake"

    def __init__(self, fixtures_dir: str | Path = "fixtures/verdicts") -> None:
        self.fixtures_dir = Path(fixtures_dir)
        self._recorded: dict[str, dict] = {}
        if self.fixtures_dir.is_dir():
            for f in sorted(self.fixtures_dir.glob("*.json")):
                data = json.loads(f.read_text(encoding="utf-8"))
                for item in data if isinstance(data, list) else [data]:
                    keys = [item.get("turn_id")]
                    if item.get("transcript"):
                        keys.append(transcript_key(item["transcript"]))
                    for k in filter(None, keys):
                        self._recorded[k] = item

    async def complete_json(
        self,
        prompt: str,
        schema: dict,
        *,
        system: str | None = None,
        max_tokens: int = 2048,
        timeout_s: float = 20.0,
    ) -> dict:
        raise RuntimeError(
            "No LLM key set: sample mode cannot generate free text. Use a recorded fixture."
        )

    async def judge(self, turn: Turn, pack: VivaPack) -> Verdict:
        rec = self._recorded.get(turn.turn_id) or self._recorded.get(
            transcript_key(turn.transcript)
        )
        if rec:
            v = Verdict.model_validate({k: v for k, v in rec.items() if k != "transcript"})
            return v.model_copy(update={"turn_id": turn.turn_id, "grader": "fake:recorded"})
        return self._match(turn, pack)

    def _match(self, turn: Turn, pack: VivaPack) -> Verdict:
        text_norm = normalise(turn.transcript)
        ideas = {i.idea_id: i for t in pack.topics for i in t.ideas}
        out: list[IdeaVerdict] = []
        suspects: list[SuspectTerm] = []
        for idea_id in turn.idea_ids:
            idea = ideas.get(idea_id)
            if idea is None:
                continue
            hit_terms: list[str] = []
            for term in idea.terms:
                for bad in term.misheard_as:
                    if _find(bad, text_norm):
                        suspects.append(
                            SuspectTerm(heard=bad, likely_meant=term.en, idea_id=idea_id)
                        )
                forms = [term.en, term.hi_deva or "", term.hi_latn or "", *term.aliases]
                hit = next((f for f in forms if f and _find(f, text_norm)), None)
                if hit:
                    hit_terms.append(hit)
            n = len(idea.terms)
            if n and len(hit_terms) >= max(1, -(-n // 2)) and len(text_norm.split()) >= 4:
                status = "shown"
            elif hit_terms:
                status = "partial"
            else:
                status = "not_shown"
            quote = _quote_around(turn.transcript, hit_terms[0]) if hit_terms else None
            out.append(
                IdeaVerdict(
                    idea_id=idea_id,
                    status=status,
                    quote=quote,
                    confidence=0.35 if status != "not_shown" else 0.5,
                )
            )
        return Verdict(
            turn_id=turn.turn_id,
            ideas=out,
            suspect_terms=suspects,
            off_topic=not any(v.status != "not_shown" for v in out) and len(text_norm.split()) > 6,
            grader="fake:alias",
        )
