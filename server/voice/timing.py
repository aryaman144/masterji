"""After TTS: examiner audio bookkeeping and the playback latch (plan Task 3b section 3).
Owner: Aryaman.

Counts each generation's audio, reports end of turn -> first examiner audio leaving the server,
sends audio_end exactly once, opens the student turn when an early (latched) ack or no audio
at all allows it, and forces it open if the browser's playback_done never comes.
"""

import asyncio
import time

from pipecat.frames.frames import (
    Frame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    TTSAudioRawFrame,
    TTSStoppedFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.ws_events.ws_events import AudioEnd, Timing
from server.voice.state import EXAMINER, SessionState, state_event


class TtsMarks(FrameProcessor):
    def __init__(self, state: SessionState, **kwargs):
        super().__init__(**kwargs)
        self._s = state
        self._ack_task: asyncio.Task | None = None

    async def _urgent(self, msg: dict) -> None:
        await self.push_frame(OutputTransportMessageUrgentFrame(message=msg))

    def _cancel_ack(self) -> None:
        if self._ack_task and not self._ack_task.done():
            self._ack_task.cancel()
        self._ack_task = None

    async def _ack_timeout(self, generation_id: int) -> None:
        """No playback_done by audio length + 2 s: the student must not wait forever."""
        try:
            while True:
                deadline = self._s.ack_deadline()
                if self._s.generation_id != generation_id or self._s.floor not in EXAMINER:
                    return
                if deadline is None:
                    await asyncio.sleep(0.1)
                    continue
                wait = deadline - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                    continue
                if self._s.student_ready():
                    await self._urgent(state_event(self._s))
                return
        except asyncio.CancelledError:
            pass

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TTSAudioRawFrame) and direction == FrameDirection.DOWNSTREAM:
            first = self._s.on_tts_audio(len(frame.audio))
            if first and self._s.turn_end_at is not None:
                ms = int((time.monotonic() - self._s.turn_end_at) * 1000)
                self._s.turn_end_at = None
                await self._urgent(Timing(stage="first_audio", ms=ms).model_dump())
        await self.push_frame(frame, direction)
        if isinstance(frame, TTSStoppedFrame):
            gen = self._s.generation_id
            send_end, opened = self._s.on_tts_stopped()
            if send_end:
                # Non-urgent: queued behind the audio, so it reaches the browser after the last chunk.
                end = AudioEnd(generation_id=gen).model_dump()
                await self.push_frame(OutputTransportMessageFrame(message=end))
                self._cancel_ack()
                self._ack_task = asyncio.create_task(self._ack_timeout(gen))
            if opened:
                await self.push_frame(OutputTransportMessageFrame(message=state_event(self._s)))

    async def cleanup(self) -> None:
        self._cancel_ack()
        await super().cleanup()
