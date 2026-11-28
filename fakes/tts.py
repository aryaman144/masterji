"""FakeTTS: stands in for Bulbul with silent 24 kHz audio. Owner: Aryaman."""

from collections.abc import AsyncGenerator

from pipecat.frames.frames import Frame, TTSAudioRawFrame, TTSStartedFrame, TTSStoppedFrame
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService

CHUNK = b"\x00\x00" * 2400  # 100 ms at 24 kHz


class FakeTTS(TTSService):
    """Emits 100 ms of silence per 10 characters, so timing and playback paths still run."""

    def __init__(self, **kwargs):
        settings = TTSSettings(model=None, voice=None, language=None)
        super().__init__(sample_rate=24000, settings=settings, **kwargs)

    def can_generate_metrics(self) -> bool:
        return False

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        yield TTSStartedFrame(context_id=context_id)
        for _ in range(max(1, len(text) // 10)):
            yield TTSAudioRawFrame(
                audio=CHUNK, sample_rate=24000, num_channels=1, context_id=context_id
            )
        yield TTSStoppedFrame(context_id=context_id)
