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
from server.voice.state import TurnState


class TtsMarks(FrameProcessor):
    """After TTS: reports end of turn -> first examiner audio byte leaving the server, and
    sends audio_end after each utterance's last audio frame."""

    def __init__(self, state: TurnState, **kwargs):
        super().__init__(**kwargs)
        self._s = state

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TTSAudioRawFrame) and self._s.turn_end_at is not None:
            ms = int((time.monotonic() - self._s.turn_end_at) * 1000)
            self._s.turn_end_at = None
            msg = Timing(stage="first_audio", ms=ms).model_dump()
            await self.push_frame(OutputTransportMessageUrgentFrame(message=msg))
        await self.push_frame(frame, direction)
        if isinstance(frame, TTSStoppedFrame):
            # Non-urgent: queued behind the audio, so it reaches the browser after the last chunk.
            end = AudioEnd(generation_id=self._s.generation_id).model_dump()
            await self.push_frame(OutputTransportMessageFrame(message=end))
