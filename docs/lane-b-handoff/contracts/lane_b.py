"""Lane B contracts: viva_pack, catalogue, verdict and the llm interface.

Source of truth for these four contracts. JSON Schemas in contracts/schemas/ are exported from
these models by `python -m contracts.export_schemas` (TypeScript types are generated from those
JSON Schemas by the shared Stage 0 tooling). Changing a contract: PR tagged `contract`, approved
by both lane owners, additive fields only.
"""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"

Lang = Literal["en", "hi", "hinglish"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- catalogue

Availability = Literal["ready", "auto_prepared", "coming_soon"]


class CatalogueChapter(_Model):
    """One chapter the student can pick. The chapter picker reads these rows."""

    chapter_id: str = Field(description="Stable id, e.g. 'ncert:jesc105' or 'diksha:do_3129...'")
    board: str = Field(
        description="Board the student names, e.g. 'CBSE', 'UP Board', 'State (Karnataka)'"
    )
    source_board: str = Field(description="Whose book it is, e.g. 'NCERT' for CBSE")
    class_level: int = Field(ge=1, le=12)
    medium: str = Field(description="Language of the textbook, e.g. 'English', 'Hindi'")
    subject: str
    book_title: str
    book_code: str | None = Field(default=None, description="NCERT code like 'jesc1'")
    chapter_no: int = Field(ge=0)
    chapter_title: str
    chapter_title_alt: list[str] = Field(
        default_factory=list,
        description="Other spoken names: Hindi title, Roman Hindi, short forms",
    )
    source: Literal["ncert-direct", "diksha", "state-portal"]
    source_url: str
    licence: str | None = None
    quality_score: float | None = Field(
        default=None, ge=0, le=100, description="Extraction quality; below threshold = coming_soon"
    )
    availability: Availability = "coming_soon"
    pack_id: str | None = None


class BoardSource(_Model):
    """Maps a board + class range to whose books it uses (e.g. CBSE 1-12 -> NCERT)."""

    board: str
    classes: list[int]
    source_board: str
    verified: bool = False
    note: str | None = None


# ---------------------------------------------------------------- viva_pack


class Term(_Model):
    en: str
    hi_deva: str | None = None
    hi_latn: str | None = None
    aliases: list[str] = Field(
        default_factory=list, description="Other accepted ways students say or spell it"
    )
    misheard_as: list[str] = Field(
        default_factory=list,
        description="Likely speech-to-text errors (e.g. 'carbon monoxide' for carbon dioxide): trigger the repeat-back, never credit",
    )


class Text2(_Model):
    """A line in English and Hindi (Devanagari). Hinglish is produced at runtime from these."""

    en: str
    hi: str | None = None


class Question(_Model):
    q_id: str
    text: Text2
    kind: Literal["warmup", "explain", "follow_up", "check"]
    style: Literal["board", "practice"] = "practice"
    source: str | None = Field(
        default=None, description="e.g. 'NCERT in-text question p.81' or 'CBSE SQP 2024-25'"
    )


class Misconception(_Model):
    text: Text2
    correction: Text2


class SourceSpan(_Model):
    page: int | None = None
    quote: str = Field(
        max_length=240,
        description="Short supporting excerpt only; never whole passages (NCERT terms)",
    )


class Idea(_Model):
    idea_id: str = Field(description="Unique within the pack, e.g. 't2.i3'")
    priority: int = Field(
        ge=1, description="1 = most important; the engine targets the highest-priority missing idea"
    )
    statement: Text2
    terms: list[Term] = Field(default_factory=list)
    shown_if: list[str] = Field(
        description="What the student must express (in any language/wording) to get credit"
    )
    not_enough: list[str] = Field(
        default_factory=list, description="Answers that sound right but do not show the idea"
    )
    misconceptions: list[Misconception] = Field(default_factory=list)
    follow_ups: list[Question] = Field(
        min_length=1, description="Changed-situation questions that probe this idea"
    )
    reteach: Text2 = Field(description="Checked explanation, speakable in <= 40 s")
    check_question: Question
    source_span: SourceSpan | None = None


class Topic(_Model):
    topic_id: str
    title: Text2
    order: int
    warmup: list[Question] = Field(min_length=1)
    explain_prompt: Question
    ideas: list[Idea] = Field(min_length=1)


class VivaPack(_Model):
    schema_version: str = SCHEMA_VERSION
    pack_id: str
    chapter_id: str
    chapter_title: Text2
    class_level: int
    subject: str
    medium: str
    origin: Literal["hand_written", "auto_generated"]
    reviewed: bool = False
    reviewer: str | None = None
    generator: str | None = Field(
        default=None, description="Model + prompt version for auto_generated packs"
    )
    topics: list[Topic] = Field(min_length=1)


# ---------------------------------------------------------------- verdict

IdeaStatus = Literal["shown", "partial", "not_shown", "misconception"]


class IdeaVerdict(_Model):
    idea_id: str
    status: IdeaStatus
    quote: str | None = Field(
        default=None,
        description="Exact words from THIS turn's transcript; required unless not_shown",
    )
    confidence: float = Field(ge=0, le=1)
    quote_verified: bool | None = Field(
        default=None, description="Set by the server-side quote verifier, never by the LLM"
    )


class SuspectTerm(_Model):
    """A word the transcript probably misheard (e.g. heard 'carbon monoxide', likely meant 'carbon dioxide').
    The engine repeats it back ("Maine ... suna, sahi hai?") before any credit or gap is recorded."""

    heard: str
    likely_meant: str
    idea_id: str | None = None


class Verdict(_Model):
    """The judge's output for one student answer. The engine maps 'shown' on a follow-up turn to
    'shown after a nudge'; the engine (not the LLM) picks the next follow-up from pack priorities."""

    schema_version: str = SCHEMA_VERSION
    turn_id: str
    ideas: list[IdeaVerdict] = Field(description="Only ideas this turn was assessed on")
    suspect_terms: list[SuspectTerm] = Field(default_factory=list)
    off_topic: bool = False
    grader: str = Field(description="e.g. 'fake:recorded', 'fake:alias', or the live model id")


# ---------------------------------------------------------------- llm


class Turn(_Model):
    """One finalised student answer, after any mishearing repair was accepted."""

    turn_id: str
    pack_id: str
    topic_id: str
    phase: Literal["warmup", "explain", "follow_up", "check"]
    question: str
    transcript: str = Field(
        description="Accepted transcript; Hindi in Devanagari, English words in Latin, as spoken"
    )
    language: Lang
    idea_ids: list[str] = Field(
        description="Ideas to assess on this turn (whole topic for explain; target idea for follow-up)"
    )


@runtime_checkable
class LLM(Protocol):
    """The only way the engine and the pack generator talk to a model. One implementation per
    provider; FakeGrader is the keyless one. No student names ever go into prompts (Q11)."""

    name: str

    async def complete_json(
        self,
        prompt: str,
        schema: dict,
        *,
        system: str | None = None,
        max_tokens: int = 2048,
        timeout_s: float = 20.0,
    ) -> dict: ...

    async def judge(self, turn: Turn, pack: VivaPack) -> Verdict: ...
