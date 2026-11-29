"""Live judge and opener writer (plan Task 8; D33, D34, D39, D45, D47, D54, D55, D59).
Owner: Aryaman.

Prompt = three blocks in this order so Groq's prefix cache covers the first two (D34):
the fixed behaviour block (system), the topic block (the section, swapped per section) and
the state block (rebuilt every turn: this section's questions and answers, every section's
state, questions asked in earlier sections; earlier answers are left out, D55).

One call per judged turn (D39). A failed call never invents a verdict: the judge returns an
empty result, so the machine changes no state and asks the pack's next written follow-up.
"""

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from contracts.llm.llm import LLM, LLMError
from contracts.verdict.verdict import FollowUp, JudgeResult, Verdict
from server.engine.machine import MAX_MISSING_CHARS, JudgeInput
from server.engine.types_provisional import Section
from server.llm.quote import quote_in_turn

PROMPTS = Path(__file__).parent / "prompts"
JUDGE_SYSTEM = (PROMPTS / "judge.md").read_text(encoding="utf-8")
OPENER_SYSTEM = (PROMPTS / "opener.md").read_text(encoding="utf-8")


class JudgeOut(BaseModel):
    status: Literal["shown", "not_shown"]
    quote: str
    missing: str
    follow_up_question: str | None
    confidence: float


class OpenerOut(BaseModel):
    question: str


def topic_block(chapter_title: str, s: Section) -> str:
    examples = "\n".join(f"- {q}" for q in (s.opener, *s.followups))
    hindi = ", ".join(t for t in s.terms if re.search(r"[\u0900-\u097F]", t)) or "(none listed)"
    return (
        "TOPIC\n"
        f"Chapter: {chapter_title}\n"
        f"Section {s.number}: {s.title}\n"
        f'Section text (the only source of truth):\n"""\n{s.text}\n"""\n'
        f"Example questions for this section (style reference):\n{examples}\n"
        f"NCERT Hindi terms for this section: {hindi}\n"
    )


def state_block(inp: JudgeInput) -> str:
    qa = (
        "\n".join(f"Q{i}: {q}\nA{i}: {a}" for i, (q, a) in enumerate(inp.qa, start=1))
        or f"Q1: {inp.section.opener}\nA1: {inp.text}"
    )
    earlier = "\n".join(f"- {q}" for q in inp.earlier_questions) or "- (none)"
    states = ", ".join(f"{k}: {v}" for k, v in inp.states.items())
    phase = {"explain": "opener", "followup": "follow-up", "check": "check after a re-teach"}
    return (
        "STATE\n"
        f"Talk language: {inp.language}\n"
        f"Phase: {phase.get(inp.phase, inp.phase)}\n"
        f"Follow-ups left for this section: {inp.followups_left}\n"
        f"This section so far (the last answer is the one just given):\n{qa}\n"
        f"Questions asked in earlier sections (do not ask these again):\n{earlier}\n"
        f"Section states: {states}\n"
    )


class GroqJudge:
    """Callable with the machine's Judge signature."""

    def __init__(self, llm: LLM):
        self.llm = llm
        self.failures = 0

    async def __call__(self, inp: JudgeInput) -> JudgeResult:
        user = topic_block(inp.chapter_title, inp.section) + "\n" + state_block(inp)
        try:
            out = await self.llm.complete_json(JUDGE_SYSTEM, user, JudgeOut, "verdict")
        except LLMError:
            self.failures += 1
            return JudgeResult(verdicts=[])
        return to_result(out, inp)


def to_result(out: JudgeOut, inp: JudgeInput) -> JudgeResult:
    """Map the model's output to the contract, with the quote check (Step 3)."""
    shown = out.status == "shown" and quote_in_turn(out.quote, inp.text)
    verdict = Verdict(
        idea_id=inp.section.id,
        status="shown" if shown else "not_shown",
        quote=out.quote.strip() if shown else "",
        turn_id=inp.turn_id,
        confidence=min(max(out.confidence, 0.0), 1.0),
        missing="" if shown else out.missing.strip()[:MAX_MISSING_CHARS],
    )
    q = (out.follow_up_question or "").strip()
    fu = None
    if not shown and q and inp.followups_left > 0:
        fu = FollowUp(target_idea_id=inp.section.id, question=q)  # the machine checks length
    return JudgeResult(verdicts=[verdict], follow_up=fu)


class OpenerWriter:
    """Writes a section's opening question from its text (D33), off the critical path."""

    def __init__(self, llm: LLM):
        self.llm = llm

    async def __call__(
        self, chapter_title: str, s: Section, asked: list[str], language: str
    ) -> str | None:
        asked_list = "\n".join(f"- {q}" for q in asked) or "- (none)"
        user = (
            topic_block(chapter_title, s)
            + f"\nTalk language: {language}\nQuestions already asked:\n{asked_list}\n"
        )
        try:
            out = await self.llm.complete_json(OPENER_SYSTEM, user, OpenerOut, "opener")
        except LLMError:
            return None
        return out.question.strip() or None
