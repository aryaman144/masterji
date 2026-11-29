"""Judge output for one answer turn, and the idea states the engine derives from it.
Owners: Aryaman + Shubhra (D3). Frozen; add fields only.

JudgeStatus is binary because that is what the bake-off measured (D26). The engine turns it
into an IdeaState using the phase and the follow-up target; the student never sees "wrong".
"""

from typing import Literal

from pydantic import BaseModel, Field

JudgeStatus = Literal["shown", "not_shown"]
IdeaState = Literal["not_assessed", "not_shown_yet", "shown_after_prompt", "shown_unaided"]
IDEA_STATE_RANK: dict[str, int] = {
    "not_assessed": 0,
    "not_shown_yet": 1,
    "shown_after_prompt": 2,
    "shown_unaided": 3,
}
SHOWN: frozenset[str] = frozenset({"shown_after_prompt", "shown_unaided"})


class Verdict(BaseModel):
    idea_id: str
    status: JudgeStatus
    quote: str = ""  # exact snippet of this turn's transcript; "" when not_shown
    turn_id: str
    confidence: float = Field(ge=0.0, le=1.0)
    missing: str = ""  # D47: one-line "revise this" note for not_shown (engine keeps <= 120 chars)


class FollowUp(BaseModel):
    """D27: the judge may propose the next question in the same call."""

    target_idea_id: str
    question: str


class JudgeResult(BaseModel):
    verdicts: list[Verdict]  # one per pack idea the judge assessed (D4 holds inside)
    follow_up: FollowUp | None = None
