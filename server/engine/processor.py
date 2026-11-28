"""Pipecat wrapper around VivaMachine. Owner: Aryaman."""

import time
import uuid

from loguru import logger
from pipecat.frames.frames import (
    Frame,
    InputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.session_record.session_record import IdeaResult, SessionRecord
from contracts.ws_events.ws_events import (
    Caption,
    ClientTiming,
    Error,
    IdeaStatus,
    PlaybackDone,
    ReportReady,
    SessionParams,
    SessionStart,
    State,
    TextAnswer,
    Timing,
    parse_client_event,
)
from server.engine.machine import (
    Action,
    Finish,
    Judge,
    Listen,
    SaveGap,
    Say,
    SetIdeaStatus,
    VivaMachine,
)
from server.engine.store import GapStore
from server.engine.types_provisional import VivaPack
from server.voice.frames import NudgeFrame, TurnLimitFrame
from server.voice.state import TurnState


class EngineProcessor(FrameProcessor):
    def __init__(
        self,
        state: TurnState,
        params: SessionParams,
        pack: VivaPack,
        judge: Judge,
        store: GapStore,
        explain_max_secs: float = 90.0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._s = state
        self._p = params
        self._store = store
        self.session_id = uuid.uuid4().hex
        self.machine = VivaMachine(pack, judge, params.talk_language, explain_max_secs)
        self._gap: SaveGap | None = None

    def _record(self, fin: Finish) -> SessionRecord:
        """D6: the only thing the report reads from a finished viva."""
        ev = self.machine.evidence
        return SessionRecord(
            session_id=self.session_id,
            student_id=self._p.student_id,
            chapter_id=self._p.chapter_id,
            talk_language=self._p.talk_language,
            ideas=[
                IdeaResult(
                    idea_id=i,
                    state=st,
                    quote=ev[i].quote,
                    turn_id=ev[i].turn_id,
                    phase=ev[i].phase,
                )
                for i, st in fin.statuses.items()
            ],
            gap_idea_id=self._gap.idea_id if self._gap else None,
            gap_fixed=self._gap.fixed if self._gap else None,
            followups_used=self.machine.followups_used,
            finished_at=time.time(),
        )

    async def _send(self, model) -> None:
        await self.push_frame(OutputTransportMessageUrgentFrame(message=model.model_dump()))

    async def _run(self, actions: list[Action]) -> None:
        for a in actions:
            if isinstance(a, Say):
                await self._send(
                    Caption(role="examiner", text=a.text, generation_id=self._s.generation_id)
                )
                await self.push_frame(TTSSpeakFrame(text=a.text))
            elif isinstance(a, SetIdeaStatus):
                await self._send(IdeaStatus(idea_id=a.idea_id, status=a.state, quote=a.quote))
            elif isinstance(a, Listen):
                self._s.phase = self.machine.phase
                await self.push_frame(TurnLimitFrame(max_secs=a.max_secs), FrameDirection.UPSTREAM)
                await self._send(State(phase=self._s.phase, listening=False, your_turn=True))
            elif isinstance(a, SaveGap):
                self._gap = a
                self._store.save(
                    self._p.student_id, self._p.chapter_id, a.idea_id, a.fixed, self.session_id
                )
            elif isinstance(a, Finish):
                self._store.save_session(self._record(a))
                self._s.phase = "done"
                await self._send(ReportReady(session_id=self.session_id))

    async def _answer(self, text: str) -> None:
        if self._s.turn_end_at is not None:
            ms = int((time.monotonic() - self._s.turn_end_at) * 1000)
            await self._send(Timing(stage="stt_final", ms=ms))
        t0 = time.monotonic()
        actions = await self.machine.on_turn(text)
        await self._send(Timing(stage="engine", ms=int((time.monotonic() - t0) * 1000)))
        await self._run(actions)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, InputTransportMessageFrame):
            try:
                ev = parse_client_event(frame.message)
            except ValueError:
                await self._send(Error(code="bad_event", retryable=False))
                return
            if isinstance(ev, SessionStart):
                await self._run(self.machine.start())
            elif isinstance(ev, TextAnswer):
                await self._send(Caption(role="student", text=ev.text))
                await self._answer(ev.text)
            elif isinstance(ev, PlaybackDone):
                pass  # examiner audio finished playing in the browser; nothing waits on it yet
            elif isinstance(ev, ClientTiming):
                logger.info(f"timing client_first_audio gen={ev.generation_id} ms={ev.ms}")
            return
        if isinstance(frame, TranscriptionFrame):
            if frame.finalized and frame.text.strip():
                await self._send(Caption(role="student", text=frame.text))
                await self._answer(frame.text)
            return  # never let a transcript reach TTS
        if isinstance(frame, NudgeFrame):
            await self._run(self.machine.nudge())
            return
        await self.push_frame(frame, direction)
