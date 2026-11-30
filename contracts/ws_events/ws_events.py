"""Browser <-> server WebSocket events. Owner: Aryaman. Frozen after Stage 0; add fields only.

Text frames carry these JSON events. Binary frames carry PCM:
  client -> server: mic audio, 16 kHz mono s16le
  server -> client: 4-byte big-endian generation_id + examiner audio, 24 kHz mono s16le
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from contracts.verdict.verdict import IdeaState

MIC_SAMPLE_RATE = 16000
EXAMINER_SAMPLE_RATE = 24000


class SessionParams(BaseModel):
    """Query string of the WebSocket URL: /api/voice/ws?chapter_id=..&talk_language=..&student_id=..
    The pipeline needs these at connect time (STT language and chapter keyterms)."""

    chapter_id: str
    talk_language: Literal["hi", "en"] = "hi"
    student_id: str
    session_id: str | None = None  # set on reconnect to resume an active viva (D18)


# client -> server
class SessionStart(BaseModel):
    """Sent once the browser is ready to play audio; the examiner then greets."""

    type: Literal["session_start"]


class TapStart(BaseModel):
    type: Literal["tap_start"]


class TapFinish(BaseModel):
    type: Literal["tap_finish"]


class TapInterrupt(BaseModel):
    type: Literal["tap_interrupt"]


class PlaybackDone(BaseModel):
    type: Literal["playback_done"]
    generation_id: int


class TextAnswer(BaseModel):
    type: Literal["text_answer"]
    text: str


class FinishNow(BaseModel):
    """#6: the student ends the viva early; straight to the report, no re-teach."""

    type: Literal["finish_now"]


class ClientTiming(BaseModel):
    """Measured in the browser: tap_finish -> first examiner sample played (G3 metric)."""

    type: Literal["client_timing"]
    generation_id: int
    ms: int


ClientEvent = Annotated[
    SessionStart
    | TapStart
    | TapFinish
    | TapInterrupt
    | PlaybackDone
    | TextAnswer
    | FinishNow
    | ClientTiming,
    Field(discriminator="type"),
]
_client_adapter = TypeAdapter(ClientEvent)


def parse_client_event(raw: str | dict) -> ClientEvent:
    """Parse one client event; raises ValueError on unknown or malformed events."""
    try:
        if isinstance(raw, str):
            return _client_adapter.validate_json(raw)
        return _client_adapter.validate_python(raw)
    except ValidationError as e:
        raise ValueError(str(e)) from e


# server -> client
class State(BaseModel):
    type: Literal["state"] = "state"
    phase: str
    listening: bool
    your_turn: bool = False
    floor: str = ""  # examiner_thinking | examiner_speaking | student_ready | student_listening
    # | student_finalizing | done (server/voice/state.py)
    turn_id: str = ""  # the student turn that is open or about to open
    section_index: int = 0  # 1-based current section ("Section 3 of 11"); 0 before the first
    max_secs: float | None = None  # #15: this turn's limit; None = no limit shown


class Caption(BaseModel):
    type: Literal["caption"] = "caption"
    role: Literal["student", "examiner"]
    text: str
    final: bool = True
    generation_id: int = 0
    turn_id: str = ""  # "s3" for student captions, "e4" for examiner lines
    kind: str = ""  # greeting | explain (a section's opener) | cue (starter cue, D51) | followup
    # | reteach | repeat | nudge | repair | wait | closing


class IdeaStatus(BaseModel):
    type: Literal["idea_status"] = "idea_status"
    idea_id: str
    status: IdeaState
    quote: str = ""
    turn_id: str = ""  # turn whose quote earned the state


class IdeaLabel(BaseModel):
    idea_id: str
    label: str  # chip text: the section title (D46, D49: carries section ids)
    number: str = ""  # the section number as printed in the book: "5.2"


class SessionReady(BaseModel):
    """Sent right after session_start (D25): what the viva screen needs to draw its chips."""

    type: Literal["session_ready"] = "session_ready"
    session_id: str
    chapter_id: str
    title: str
    ideas: list[IdeaLabel]
    resumed: bool = False


class Interrupted(BaseModel):
    """The examiner was cut by a tap; drop any audio still tagged with generation_id."""

    type: Literal["interrupted"] = "interrupted"
    generation_id: int
    examiner_turn_id: str
    partial_text: str = ""


class AudioEnd(BaseModel):
    """Examiner finished sending audio for this generation; the browser drains, then acks."""

    type: Literal["audio_end"] = "audio_end"
    generation_id: int


class ReportReady(BaseModel):
    type: Literal["report_ready"] = "report_ready"
    session_id: str


class Error(BaseModel):
    type: Literal["error"] = "error"
    code: str
    retryable: bool


class Timing(BaseModel):
    type: Literal["timing"] = "timing"
    stage: str
    ms: int


def export_schema() -> dict:
    """JSON Schema for both directions; written to ws_events.schema.json for TypeScript codegen."""
    server = TypeAdapter(
        State
        | Caption
        | IdeaStatus
        | SessionReady
        | Interrupted
        | AudioEnd
        | ReportReady
        | Error
        | Timing
    )
    return {"client": _client_adapter.json_schema(), "server": server.json_schema()}
