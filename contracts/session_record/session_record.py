"""What a finished viva leaves for the report (D6). Owner: Aryaman; consumed by server/report.
Frozen; add fields only. The report reads it with `GapStore.load_session(session_id)` and
never touches other engine tables.

Report wording (D26): shown_unaided = "explained on your own", shown_after_prompt =
"explained after a hint", not_shown_yet = "still to practise"; list not_assessed separately.
"""

from pydantic import BaseModel

from contracts.verdict.verdict import IdeaState


class IdeaResult(BaseModel):
    """One evidence row per idea (design kit "Evidence row")."""

    idea_id: str
    state: IdeaState
    quote: str = ""  # the student's exact accepted words that earned the state
    turn_id: str = ""  # which turn the quote came from
    phase: str = ""  # explain | followup | check
    missing: str = ""  # D47: the judge's one-line "revise this" note when not shown


class TranscriptTurn(BaseModel):
    """One saved turn, in order (D36)."""

    turn_id: str
    speaker: str  # student | examiner
    text: str
    reason: str = ""  # examiner: line kind; student: how the turn closed (tap, silence, ...)
    repair: str = ""  # set when the turn was a repair (empty, audio_lost, cant_hear)
    partial: bool = False  # examiner line cut by an interrupt


class SessionRecord(BaseModel):
    session_id: str
    student_id: str
    chapter_id: str
    talk_language: str
    ideas: list[IdeaResult]  # one per section, in book order (D49: wire names stay idea_*)
    gap_idea_id: str | None = None  # the idea that was re-taught, if any
    gap_fixed: bool | None = None  # did the fresh check question land
    followups_used: int = 0
    finished_at: float
    gap_idea_ids: list[str] = []  # D48: every section saved as a gap, in book order
    transcript: list[TranscriptTurn] = []  # D36: every turn of the session, in order
