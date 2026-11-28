"""FakeSTT: replays scripted transcripts as a Pipecat STT service. Owner: Aryaman."""

from collections.abc import AsyncGenerator

from pipecat.frames.frames import Frame, TranscriptionFrame
from pipecat.services.settings import STTSettings
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.utils.time import time_now_iso8601


class FakeSTT(SegmentedSTTService):
    """Returns the next scripted line for each tapped turn, whatever the audio says."""

    def __init__(self, script: list[str], **kwargs):
        super().__init__(settings=STTSettings(model=None, language=None), **kwargs)
        self._script = list(script)

    def can_generate_metrics(self) -> bool:
        return False

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame | None, None]:
        text = self._script.pop(0) if self._script else ""
        yield TranscriptionFrame(
            text=text, user_id="", timestamp=time_now_iso8601(), finalized=True
        )
