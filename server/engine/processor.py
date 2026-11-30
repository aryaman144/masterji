"""Pipecat wrapper around VivaMachine. Owner: Aryaman.

The only place StudentTurns reach the machine (plan Task 3b). Every STT final inside one tap
window goes through the TurnAssembler, so the judge runs once per turn whatever the STT does.
Turns and examiner lines are written as they happen (D36); the machine is snapshotted after every
step so a reconnect resumes (D18); the session record is written on finish (D6).
"""

import asyncio
import time
from collections.abc import Awaitable, Callable

from loguru import logger
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    InputTransportMessageFrame,
    InterimTranscriptionFrame,
    OutputTransportMessageUrgentFrame,
    TranscriptionFinalizedFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.session_record.session_record import IdeaResult, SessionRecord, TranscriptTurn
from contracts.ws_events.ws_events import (
    Caption,
    ClientTiming,
    Error,
    FinishNow,
    IdeaLabel,
    IdeaStatus,
    PlaybackDone,
    ReportReady,
    SessionParams,
    SessionReady,
    SessionStart,
    TextAnswer,
    Timing,
    parse_client_event,
)
from server.engine import repair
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
from server.voice.assembler import StudentTurn, TurnAssembler
from server.voice.frames import (
    InterruptedFrame,
    NudgeFrame,
    TurnClosedFrame,
    TurnLimitFrame,
    TurnOpenedFrame,
)
from server.voice.state import EXAMINER, SessionState, state_event

# (chapter_title, section, questions asked so far, talk language) -> question or None (D33)
OpenerWriter = Callable[..., Awaitable[str | None]]
# (chapter_title, section, talk language) -> re-teach text or None (D64)
ReteachWriter = Callable[..., Awaitable[str | None]]

STT_FLUSH_SECS = 1.2  # after the tap: wait this long at most for the STT's first final
STT_SETTLE_SECS = 0.15  # after a post-tap final: finalize once the STT is quiet this long


def section_label(section) -> IdeaLabel:
    """Chip data for one section (D46): its title and book number; wire name stays idea (D49)."""
    return IdeaLabel(idea_id=section.id, label=section.title, number=section.number)


class EngineProcessor(FrameProcessor):
    def __init__(
        self,
        state: SessionState,
        assembler: TurnAssembler,
        params: SessionParams,
        pack: VivaPack,
        judge: Judge,
        store: GapStore,
        explain_max_secs: float = 90.0,
        snapshot: tuple[dict, str] | None = None,
        session_cap_secs: float = 3600.0,
        opener_writer: OpenerWriter | None = None,
        reteach_writer: ReteachWriter | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._s = state
        self._asm = assembler
        self._p = params
        self._pack = pack
        self._store = store
        self.session_id = state.session_id
        self.resumed = snapshot is not None
        if snapshot is not None:
            snap, self._last_examiner_text = snapshot
            self.machine = VivaMachine.restore(
                pack, judge, snap["machine"], params.talk_language, explain_max_secs
            )
            state.student_seq = snap.get("student_seq", 0)
            state.examiner_seq = snap.get("examiner_seq", 0)
            self._started_at = snap.get("started_at", time.time())
        else:
            self._last_examiner_text = ""
            self._started_at = time.time()
            self.machine = VivaMachine(pack, judge, params.talk_language, explain_max_secs)
        self._cap_secs = session_cap_secs
        self._opener_writer = opener_writer
        self._reteach_writer = reteach_writer
        self._opener_tasks: dict[str, asyncio.Task] = {}
        self._gap: SaveGap | None = None
        self._gap_ids: list[str] = []
        self._closing_turn_id = ""
        self._closing_reason = "tap"
        self._flush_task: asyncio.Task | None = None

    # ---- output helpers ------------------------------------------------------------
    async def _send(self, model) -> None:
        await self.push_frame(OutputTransportMessageUrgentFrame(message=model.model_dump()))

    async def _send_state(self) -> None:
        await self.push_frame(OutputTransportMessageUrgentFrame(message=state_event(self._s)))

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
                    missing=ev[i].missing,
                )
                for i, st in fin.statuses.items()
            ],
            gap_idea_id=self._gap.idea_id if self._gap else None,
            gap_fixed=self._gap.fixed if self._gap else None,
            followups_used=self.machine.followups_used,
            finished_at=time.time(),
            gap_idea_ids=list(self._gap_ids),
            transcript=[
                TranscriptTurn(**{**t, "partial": bool(t["partial"])})
                for t in self._store.turns(self.session_id)
            ],
        )

    def _snapshot(self) -> None:
        snap = {
            "machine": self.machine.snapshot(),
            "student_seq": self._s.student_seq,
            "examiner_seq": self._s.examiner_seq,
            "started_at": self._started_at,
        }
        self._store.save_snapshot(self.session_id, snap, self._last_examiner_text)

    async def _say(self, text: str, kind: str) -> None:
        gen = self._s.examiner_thinking(text)
        self._last_examiner_text = text
        await self._send(
            Caption(
                role="examiner",
                text=text,
                generation_id=gen,
                turn_id=self._s.examiner_turn_id,
                kind=kind,
            )
        )
        self._store.save_turn(
            self.session_id, self._s.examiner_turn_id, "examiner", text, kind, generation_id=gen
        )
        await self._send_state()
        await self.push_frame(TTSSpeakFrame(text=text))

    async def _run(self, actions: list[Action]) -> None:
        # Decide up front, so a very short line cannot finish before Listen is seen.
        self._s.await_student = any(isinstance(a, Listen) for a in actions)
        for a in actions:
            if isinstance(a, Say):
                await self._say(a.text, a.kind)
            elif isinstance(a, SetIdeaStatus):
                await self._send(
                    IdeaStatus(idea_id=a.idea_id, status=a.state, quote=a.quote, turn_id=a.turn_id)
                )
            elif isinstance(a, Listen):
                await self.push_frame(TurnLimitFrame(max_secs=a.max_secs), FrameDirection.UPSTREAM)
            elif isinstance(a, SaveGap):
                self._gap_ids.append(a.idea_id)
                if a.retaught:
                    self._gap = a
                self._store.save(
                    self._p.student_id, self._p.chapter_id, a.idea_id, a.fixed, self.session_id
                )
            elif isinstance(a, Finish):
                self._store.save_session(self._record(a))
                self._store.finish_session(self.session_id)
                self._s.done()
                await self._send(ReportReady(session_id=self.session_id))
        self._sync()
        if self._s.floor != "done":
            self._snapshot()
            self._prefetch_opener()
            self._prefetch_reteach()

    # ---- AI-written openers, prefetched while the student talks (D33, D39) ----------
    def _prefetch_opener(self) -> None:
        s = self.machine.upcoming_section()
        if self._opener_writer is None or s is None or s.id in self._opener_tasks:
            return
        self._opener_tasks[s.id] = asyncio.create_task(self._write_opener(s))

    async def _write_opener(self, section) -> None:
        m = self.machine
        # The writer returns None on any provider failure; then the pack opener stays.
        text = await self._opener_writer(m.pack.title, section, m.asked_questions, m.language)
        if not m.offer_opener(section.id, text):
            logger.info(f"opener for {section.id} rejected; the pack opener is used")

    # ---- AI-written re-teach, prefetched once the first gap is known (D64) -------------
    def _prefetch_reteach(self) -> None:
        s = self.machine.upcoming_reteach()
        key = f"reteach:{s.id}" if s else ""
        if self._reteach_writer is None or s is None or key in self._opener_tasks:
            return
        self._opener_tasks[key] = asyncio.create_task(self._write_reteach(s))

    async def _write_reteach(self, section) -> None:
        m = self.machine
        text = await self._reteach_writer(m.pack.title, section, m.language)
        if not m.offer_reteach(section.id, text):
            logger.info(f"re-teach for {section.id} not available; pack text or none is used")

    def _sync(self) -> None:
        m = self.machine
        self._s.phase = m.phase
        n = len(self._pack.sections)
        self._s.section_index = m.section_index + 1 if 0 <= m.section_index < n else 0

    # ---- session start / resume ----------------------------------------------------
    async def _session_start(self) -> None:
        ideas = [section_label(s) for s in self._pack.sections]
        await self._send(
            SessionReady(
                session_id=self.session_id,
                chapter_id=self._pack.chapter_id,
                title=self._pack.title,
                ideas=ideas,
                resumed=self.resumed,
            )
        )
        if not self.resumed:
            self._prefetch_opener()  # section 1's opener is written during the greeting
            await self._run(self.machine.start())
            return
        for idea_id, st in self.machine.statuses.items():
            if st != "not_assessed":
                ev = self.machine.evidence[idea_id]
                await self._send(
                    IdeaStatus(idea_id=idea_id, status=st, quote=ev.quote, turn_id=ev.turn_id)
                )
        # Re-show the last question without audio, then hand the floor to the student.
        await self._send(Caption(role="examiner", text=self._last_examiner_text, kind="repeat"))
        self._sync()
        self._s.await_student = True
        if self._s.student_ready():
            await self._send_state()

    # ---- student turns -------------------------------------------------------------
    def _cancel_flush(self) -> None:
        if self._flush_task and not self._flush_task.done():
            self._flush_task.cancel()
        self._flush_task = None

    async def _flush_after_close(self, reason: str, secs: float = STT_FLUSH_SECS) -> None:
        try:
            await asyncio.sleep(secs)
            await self._finalize(reason)
        except asyncio.CancelledError:
            pass

    def _arm_flush(self, secs: float) -> None:
        self._cancel_flush()
        self._flush_task = asyncio.create_task(self._flush_after_close(self._closing_reason, secs))

    async def _finalize(self, reason: str) -> None:
        if self._flush_task is not asyncio.current_task():
            self._cancel_flush()
        self._flush_task = None
        turn = self._asm.finalize(reason, self._s.stt_recovery)  # type: ignore[arg-type]
        self._closing_turn_id = ""
        if turn is not None:
            await self._on_student_turn(turn)

    async def _on_interim(self, frame: InterimTranscriptionFrame) -> None:
        """A guess the STT may still change: live caption only, never part of the turn."""
        if self._asm.is_open and frame.text.strip():
            live = f"{self._asm.text()} {frame.text}".strip()
            await self._send(
                Caption(role="student", text=live, final=False, turn_id=self._asm.turn_id)
            )

    async def _on_transcript(self, frame: TranscriptionFrame) -> None:
        """Every TranscriptionFrame is final text for its segment (Pipecat 1.17); `finalized`
        only marks the end of the utterance. Deepgram sends its segments with finalized=False
        and confirms with a TranscriptionFinalizedFrame, so the flag is never a filter here."""
        if not frame.text.strip():
            return
        if not self._asm.add(frame.text):
            if not self._asm.is_open:
                logger.info(f"late STT segment dropped after turn {self._asm.turn_id}")
            return
        if self._closing_turn_id:
            # After the tap a realtime STT may still send several finals for this turn; close
            # once it has been quiet for STT_SETTLE_SECS so all of them land in one turn.
            self._arm_flush(STT_SETTLE_SECS)
            return
        await self._send(
            Caption(role="student", text=self._asm.text(), final=False, turn_id=self._asm.turn_id)
        )

    async def _on_student_turn(self, turn: StudentTurn) -> None:
        s = self._s
        await self._send(Caption(role="student", text=turn.text, turn_id=turn.turn_id))
        track = s.track
        kind = repair.classify(
            turn.text,
            turn.low_confidence,
            s.audio_lost_used,
            last_examiner_had_audio=bool(track and track.sent_chunks > 0),
        )
        if not self._store.save_turn(
            self.session_id, turn.turn_id, "student", turn.text, turn.reason, kind or ""
        ):
            return  # already stored: a replayed turn never counts twice
        if s.turn_end_at is not None:
            ms = int((time.monotonic() - s.turn_end_at) * 1000)
            await self._send(Timing(stage="stt_final", ms=ms))
        if kind is not None:
            await self._repair(kind)
            return
        if time.time() - self._started_at >= self._cap_secs:
            self.machine.stop_after_section()  # D58: finish this section, then the ending
        epoch = s.interrupts
        t0 = time.monotonic()
        actions = await self.machine.on_turn(turn.text, turn.turn_id)
        await self._send(Timing(stage="engine", ms=int((time.monotonic() - t0) * 1000)))
        if s.interrupts != epoch:  # the student took the floor while we were judging
            actions = [a for a in actions if not isinstance(a, (Say, Listen))]
        await self._run(actions)

    async def _repair(self, kind: str) -> None:
        """Zero follow-ups, no judge, machine untouched (D28 option B)."""
        if kind == "audio_lost":
            self._s.audio_lost_used = True
        if kind == "cant_hear" and self.machine.last_say is not None:
            text, said_kind = self.machine.last_say.text, "repeat"
        else:
            text, said_kind = repair.LINES[self._p.talk_language][kind], "repair"
        await self._run([Say(text, said_kind), Listen()])

    async def _text_answer(self, text: str) -> None:
        s = self._s
        if s.floor == "student_ready":
            s.student_listening()
            self._asm.open(s.student_turn_id)
        if s.floor != "student_listening":
            return
        s.student_finalizing()
        self._asm.open(s.student_turn_id)  # a typed answer replaces any half-heard audio
        self._asm.add(text)
        await self._send_state()
        await self._finalize("text")

    async def _finish_now(self) -> None:
        """#6: the half-said answer is dropped, a judge call still running is ignored."""
        if self._s.floor == "done":
            return
        self._s.interrupts += 1  # _on_student_turn drops Say/Listen from an overtaken reply
        self._cancel_flush()
        self._asm.finalize("tap", [])
        await self._run(self.machine.finish_now())

    # ---- frames --------------------------------------------------------------------
    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, InputTransportMessageFrame):
            try:
                ev = parse_client_event(frame.message)
            except ValueError:
                await self._send(Error(code="bad_event", retryable=False))
                return
            if isinstance(ev, SessionStart):
                await self._session_start()
            elif isinstance(ev, TextAnswer):
                await self._text_answer(ev.text)
            elif isinstance(ev, PlaybackDone):
                if self._s.on_playback_done(ev.generation_id):
                    await self._send_state()
            elif isinstance(ev, FinishNow):
                await self._finish_now()
            elif isinstance(ev, ClientTiming):
                logger.info(f"timing client_first_audio gen={ev.generation_id} ms={ev.ms}")
            return
        if isinstance(frame, TurnOpenedFrame):
            self._cancel_flush()
            self._asm.open(frame.turn_id)
            return
        if isinstance(frame, TurnClosedFrame):
            self._closing_turn_id, self._closing_reason = frame.turn_id, frame.reason
            self._arm_flush(STT_FLUSH_SECS)
            return
        if isinstance(frame, InterruptedFrame):
            self._store.mark_partial(self.session_id, frame.examiner_turn_id)
            return
        if isinstance(frame, TranscriptionFrame):
            await self._on_transcript(frame)
            if frame.finalized and self._closing_turn_id:
                self._arm_flush(STT_SETTLE_SECS)
            return  # never let a transcript reach TTS
        if isinstance(frame, InterimTranscriptionFrame):
            await self._on_interim(frame)
            return
        if isinstance(frame, TranscriptionFinalizedFrame):
            # The STT confirmed the utterance is over (text already sent): close after the
            # settle window, not the 1.2 s flush.
            if self._closing_turn_id:
                self._arm_flush(STT_SETTLE_SECS)
            return
        if isinstance(frame, NudgeFrame):
            # Spoken inside the open student turn: no new generation, the floor stays.
            # On an opener the first nudge is the section's starter cue (D51).
            nudge = self.machine.nudge()[0]
            await self._send(Caption(role="examiner", text=nudge.text, kind=nudge.kind))
            await self.push_frame(TTSSpeakFrame(text=nudge.text))
            self._snapshot()
            return
        if (
            isinstance(frame, ErrorFrame)
            and direction == FrameDirection.UPSTREAM
            and self._s.floor in EXAMINER
        ):
            # TTS failed: the caption already carries the line, so the student can still answer.
            logger.warning(f"tts error, opening the student turn: {frame.error}")
            await self._send(Error(code="tts_unavailable", retryable=True))
            if self._s.student_ready():
                await self._send_state()
            await self.push_frame(frame, direction)
            return
        await self.push_frame(frame, direction)

    async def cleanup(self) -> None:
        self._cancel_flush()
        for t in self._opener_tasks.values():
            if not t.done():
                t.cancel()
        await super().cleanup()
