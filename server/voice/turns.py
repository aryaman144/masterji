import time

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams, VADState
from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.ws_events.ws_events import MIC_SAMPLE_RATE, State
from server.voice.frames import NudgeFrame, TurnLimitFrame
from server.voice.state import TurnState

BYTES_PER_SEC = MIC_SAMPLE_RATE * 2
TAP_EVENTS = {"tap_start", "tap_finish", "tap_interrupt"}


class TapTurnProcessor(FrameProcessor):
    """Taps own the turn (Q8). Emits the VAD turn frames that every STT path listens to:
    FakeSTT and Sarvam HTTP (segmented), Sarvam realtime (endpointing="manual"), Deepgram.

    Mic audio passes downstream only while listening. A repeated tap_finish is ignored, so a
    turn never counts twice. Silero VAD only arms the safety auto-finish; it never starts a turn.
    """

    def __init__(
        self,
        state: TurnState,
        safety_silence_secs: float = 3.0,
        nudge_secs: float = 6.0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._s = state
        self._nudge_secs = nudge_secs
        self._vad = SileroVADAnalyzer(
            sample_rate=MIC_SAMPLE_RATE, params=VADParams(stop_secs=safety_silence_secs)
        )
        self._vad.set_sample_rate(MIC_SAMPLE_RATE)  # transports normally do this; we own it
        self._heard_speech = False
        self._nudged = False
        self._turn_bytes = 0

    async def _send_state(self) -> None:
        msg = State(phase=self._s.phase, listening=self._s.listening).model_dump()
        await self.push_frame(OutputTransportMessageUrgentFrame(message=msg))

    async def start_turn(self) -> None:
        if self._s.listening:
            return
        self._s.listening = True
        self._heard_speech = self._nudged = False
        self._turn_bytes = 0
        await self.push_frame(VADUserStartedSpeakingFrame())
        await self._send_state()

    async def finish_turn(self) -> None:
        if not self._s.listening:
            return
        self._s.listening = False
        self._s.turn_end_at = time.monotonic()
        await self.push_frame(VADUserStoppedSpeakingFrame())
        await self._send_state()

    async def interrupt(self) -> None:
        self._s.generation_id += 1  # browser drops audio tagged with the old id
        await self.broadcast_interruption()
        await self.start_turn()

    async def _on_audio(self, frame: InputAudioRawFrame) -> None:
        await self.push_frame(frame)
        self._turn_bytes += len(frame.audio)
        secs = self._turn_bytes / BYTES_PER_SEC
        vad = await self._vad.analyze_audio(frame.audio)
        if vad == VADState.SPEAKING:
            self._heard_speech = True
        elif vad == VADState.QUIET and self._heard_speech:
            await self.finish_turn()
            return
        if self._s.max_turn_secs is not None and secs >= self._s.max_turn_secs:
            await self.finish_turn()
        elif not self._heard_speech and not self._nudged and secs >= self._nudge_secs:
            self._nudged = True
            await self.push_frame(NudgeFrame())

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TurnLimitFrame):
            self._s.max_turn_secs = frame.max_secs
            return
        if isinstance(frame, InputTransportMessageFrame):
            kind = frame.message.get("type") if isinstance(frame.message, dict) else None
            if kind == "tap_start":
                await self.start_turn()
            elif kind == "tap_finish":
                await self.finish_turn()
            elif kind == "tap_interrupt":
                await self.interrupt()
            else:
                await self.push_frame(frame, direction)
            return
        if isinstance(frame, InputAudioRawFrame):
            if self._s.listening:
                await self._on_audio(frame)
            return
        await self.push_frame(frame, direction)
