"""Taps own the turn (Q8, D24). Owner: Aryaman.

Emits the VAD turn frames that every STT path listens to: FakeSTT and Sarvam HTTP (segmented),
Sarvam realtime (endpointing="manual"), Deepgram. Mic audio passes downstream only while the
floor is student_listening. Silero VAD only arms the 3 s safety auto-finish; it never starts a
turn. Every floor change goes through SessionState, so a repeated tap is a no-op.
"""

import asyncio

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams, VADState
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.ws_events.ws_events import MIC_SAMPLE_RATE, Interrupted, State
from server.voice.assembler import EXTENDED_GRACE_SECS, TurnAssembler
from server.voice.frames import (
    InterruptedFrame,
    NudgeFrame,
    TurnClosedFrame,
    TurnLimitFrame,
    TurnOpenedFrame,
)
from server.voice.state import EXAMINER, SessionState

BYTES_PER_SEC = MIC_SAMPLE_RATE * 2


class TapTurnProcessor(FrameProcessor):
    def __init__(
        self,
        state: SessionState,
        assembler: TurnAssembler,
        safety_silence_secs: float = 3.0,
        nudge_secs: float = 6.0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._s = state
        self._asm = assembler
        self._nudge_secs = nudge_secs
        self._vad = SileroVADAnalyzer(
            sample_rate=MIC_SAMPLE_RATE, params=VADParams(stop_secs=safety_silence_secs)
        )
        self._vad.set_sample_rate(MIC_SAMPLE_RATE)  # transports normally do this; we own it
        self._heard_speech = False
        self._nudged = False
        self._turn_bytes = 0
        self._extension: asyncio.Task | None = None

    async def _send(self, model) -> None:
        await self.push_frame(OutputTransportMessageUrgentFrame(message=model.model_dump()))

    async def _send_state(self) -> None:
        s = self._s
        await self._send(
            State(
                phase=s.phase,
                listening=s.floor == "student_listening",
                floor=s.floor,
                turn_id=s.student_turn_id,
                section_index=s.section_index,
            )
        )

    async def _open(self) -> None:
        self._heard_speech = self._nudged = False
        self._turn_bytes = 0
        await self.push_frame(VADUserStartedSpeakingFrame())
        await self.push_frame(TurnOpenedFrame(turn_id=self._s.student_turn_id))
        await self._send_state()

    async def start_turn(self) -> None:
        if self._s.floor in EXAMINER and self._s.track is not None:
            await self.interrupt()
            return
        if self._s.open_without_examiner() or self._s.student_listening():
            await self._open()

    async def finish_turn(self, reason: str = "tap") -> None:
        self._cancel_extension()
        if not self._s.student_finalizing():
            return  # not listening: a second tap_finish never counts twice
        await self.push_frame(TurnClosedFrame(turn_id=self._s.student_turn_id, reason=reason))
        await self.push_frame(VADUserStoppedSpeakingFrame())
        await self._send_state()

    async def interrupt(self) -> None:
        cut = self._s.interrupt()
        if cut is None:
            return
        track = self._s.generations.get(cut)
        examiner_turn_id = track.examiner_turn_id if track else ""
        await self.broadcast_interruption()  # flushes queued examiner audio, cancels TTS
        await self.push_frame(
            InterruptedFrame(generation_id=cut, examiner_turn_id=examiner_turn_id)
        )
        await self._send(
            Interrupted(
                generation_id=cut,
                examiner_turn_id=examiner_turn_id,
                partial_text=track.text if track else "",
            )
        )
        await self._open()

    def _cancel_extension(self) -> None:
        if self._extension and not self._extension.done():
            self._extension.cancel()
        self._extension = None

    async def _finish_after_extension(self) -> None:
        try:
            await asyncio.sleep(EXTENDED_GRACE_SECS)
            await self.finish_turn("silence")
        except asyncio.CancelledError:
            pass

    async def _on_audio(self, frame: InputAudioRawFrame) -> None:
        await self.push_frame(frame)
        self._turn_bytes += len(frame.audio)
        secs = self._turn_bytes / BYTES_PER_SEC
        vad = await self._vad.analyze_audio(frame.audio)
        if vad == VADState.SPEAKING:
            self._heard_speech = True
            self._cancel_extension()  # speech resumed: the mid-thought pause is over
        elif vad == VADState.QUIET and self._heard_speech and self._extension is None:
            if self._asm.use_extension():
                self._extension = asyncio.create_task(self._finish_after_extension())
            else:
                await self.finish_turn("silence")
            return
        if self._s.max_turn_secs is not None and secs >= self._s.max_turn_secs:
            await self.finish_turn("cap")
        elif not self._heard_speech and not self._nudged and secs >= self._nudge_secs:
            self._nudged = True
            await self.push_frame(NudgeFrame())

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TurnLimitFrame):
            self._s.max_turn_secs = frame.max_secs
            return
        if isinstance(frame, ErrorFrame) and direction == FrameDirection.UPSTREAM:
            # STT errors travel upstream. A failure while the student talks may lose audio;
            # which events Pipecat's Sarvam and Deepgram services emit is checked in Task 4.
            self._s.note_stt_recovery("send_failed")
            await self.push_frame(frame, direction)
            return
        if isinstance(frame, InputTransportMessageFrame):
            kind = frame.message.get("type") if isinstance(frame.message, dict) else None
            if kind == "tap_start":
                await self.start_turn()
            elif kind == "tap_finish":
                await self.finish_turn("tap")
            elif kind == "tap_interrupt":
                await self.interrupt()
            else:
                await self.push_frame(frame, direction)
            return
        if isinstance(frame, InputAudioRawFrame):
            if self._s.floor == "student_listening":
                await self._on_audio(frame)
            return
        await self.push_frame(frame, direction)

    async def cleanup(self) -> None:
        self._cancel_extension()
        await super().cleanup()
