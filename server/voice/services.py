"""STT/TTS factories. Sample mode gets fakes; live gets Sarvam (+ Deepgram failover).
The engine never knows which one it is talking to."""

import aiohttp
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
            settings=SarvamRealtimeSTTService.Settings(
                model="saaras:v4", mode="codemix", language=LANG[language]
            ),
        )
    if not settings.deepgram_api_key:
        return sarvam
    deepgram = DeepgramSTTService(
        api_key=settings.deepgram_api_key,
        sample_rate=16000,
        settings=DeepgramSTTService.Settings(model="nova-3", language="multi"),
    )
    return ServiceSwitcher(
        services=[sarvam, deepgram], strategy_type=ServiceSwitcherStrategyFailover
    )


def make_tts(
    settings: Settings, language: str, http: aiohttp.ClientSession | None = None
) -> FrameProcessor:
    """`http` is required for the REST path; the caller owns and closes it."""
    if settings.mode == "sample":
        return FakeTTS()
    tts_args = {"model": "bulbul:v4-flash"}
    if settings.sarvam_tts_voice:  # empty = the service's default voice (D14 picks real ones)
        tts_args["voice"] = settings.sarvam_tts_voice
    if settings.voice_transport == "rest":
        if http is None:
            raise ValueError("REST TTS needs an aiohttp.ClientSession")
        return SarvamHttpTTSService(
            api_key=settings.sarvam_api_key,
            aiohttp_session=http,
            sample_rate=24000,
            settings=SarvamHttpTTSService.Settings(**tts_args),
        )
    return SarvamTTSService(
        api_key=settings.sarvam_api_key,
        sample_rate=24000,
        settings=SarvamTTSService.Settings(**tts_args),
    )
