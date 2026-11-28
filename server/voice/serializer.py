import json
import struct

from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
)
from pipecat.serializers.base_serializer import FrameSerializer

from contracts.ws_events.ws_events import MIC_SAMPLE_RATE
from server.voice.state import SessionState


class MasterjiSerializer(FrameSerializer):
    """ws_events JSON on text frames; PCM on binary frames (see contracts/ws_events)."""

    def __init__(self, state: SessionState):
        super().__init__()
        self._state = state

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, OutputAudioRawFrame):
            return struct.pack(">I", self._state.generation_id) + frame.audio
        if isinstance(frame, (OutputTransportMessageFrame, OutputTransportMessageUrgentFrame)):
            return json.dumps(frame.message, ensure_ascii=False)
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, bytes):
            return InputAudioRawFrame(audio=data, sample_rate=MIC_SAMPLE_RATE, num_channels=1)
        try:
            return InputTransportMessageFrame(message=json.loads(data))
        except json.JSONDecodeError:
            return None
