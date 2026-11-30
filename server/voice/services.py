"""STT/TTS factories. Sample mode gets fakes; live gets Sarvam (+ Deepgram failover).
The engine never knows which one it is talking to."""

import aiohttp
from loguru import logger
from pipecat.pipeline.service_switcher import ServiceSwitcher, ServiceSwitcherStrategyFailover
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.sarvam.stt import SarvamHttpSTTService, SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamHttpTTSService, SarvamTTSService
from pipecat.transcriptions.language import Language

from contracts.config.config import Settings
from fakes.stt import FakeSTT
from fakes.tts import FakeTTS
from server.voice.sample_script import SAMPLE_SCRIPT

LANG = {"hi": Language.HI_IN, "en": Language.EN_IN}
DEEPGRAM_LANG = {"hi": "hi", "en": "en-IN"}
REST_TTS_TIMEOUT_SECS = 10.0
# N3: Sarvam closes a realtime socket after about 40 s with no audio. The mic reaches the STT
# only on the student's floor, so send silence after 20 s idle instead of reconnecting.
STT_KEEPALIVE_SECS = 20.0
# D14 placeholder until Shubhra picks: one female persona, Sarvam's education style, both languages.
DEFAULT_VOICE = {"hi": "ritu_hi_edtech", "en": "ritu_en_edtech"}


def make_stt(settings: Settings, language: str, keyterms: list[str]) -> FrameProcessor:
    if settings.mode == "sample":
        return FakeSTT(script=SAMPLE_SCRIPT)
    terms = [t for t in keyterms if len(t) <= 64][:50]
    if settings.voice_transport == "rest":
        sarvam = SarvamHttpSTTService(
            api_key=settings.sarvam_api_key,
            mode="codemix",
            keyterms=terms,
            settings=SarvamHttpSTTService.Settings(model="saaras:v4", language=LANG[language]),
        )
    else:
        sarvam = SarvamRealtimeSTTService(
            api_key=settings.sarvam_api_key,
            endpointing=settings.sarvam_stt_endpointing,
            sample_rate=16000,
            keyterms=terms,
            keepalive_timeout=STT_KEEPALIVE_SECS,
            settings=SarvamRealtimeSTTService.Settings(
                model="saaras:v4", mode="codemix", language=LANG[language]
            ),
        )
    if not settings.deepgram_api_key:
        return sarvam
    deepgram = DeepgramSTTService(
        api_key=settings.deepgram_api_key,
        sample_rate=16000,
        # "multi" heard Hindi as Telugu in the 30 Nov live test: pin the talk language.
        settings=DeepgramSTTService.Settings(model="nova-3", language=DEEPGRAM_LANG[language]),
    )
    switcher = ServiceSwitcher(
        services=[sarvam, deepgram], strategy_type=ServiceSwitcherStrategyFailover
    )

    @switcher.strategy.event_handler("on_service_switched")
    async def _switched(strategy, service):
        logger.warning(f"stt failover: now using {service.name}")

    return switcher


def make_tts(
    settings: Settings, language: str, http: aiohttp.ClientSession | None = None
) -> FrameProcessor:
    """`http` is required for the REST path; the caller owns and closes it."""
    if settings.mode == "sample":
        return FakeTTS()
    # Pipecat's Sarvam TTS defaults to English: always pass the talk language.
    tts_args = {
        "model": "bulbul:v4-flash",
        "language": LANG[language],
        "voice": settings.sarvam_tts_voice or DEFAULT_VOICE[language],
    }
    if settings.voice_transport == "rest":
        if http is None:
            raise ValueError("REST TTS needs an aiohttp.ClientSession")
        return SarvamHttpTTSService(
            api_key=settings.sarvam_api_key,
            aiohttp_session=http,
            sample_rate=24000,
            # One HTTP call per line: a 300-character re-teach took > 3 s (Pipecat's default
            # wait before it gives up on a line) in the 30 Nov live test.
            stop_frame_timeout_s=REST_TTS_TIMEOUT_SECS,
            settings=SarvamHttpTTSService.Settings(**tts_args),
        )
    return SarvamTTSService(
        api_key=settings.sarvam_api_key,
        sample_rate=24000,
        settings=SarvamTTSService.Settings(**tts_args),
    )
