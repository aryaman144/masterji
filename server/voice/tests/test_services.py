from pipecat.pipeline.service_switcher import ServiceSwitcher
from pipecat.services.sarvam.stt import SarvamHttpSTTService, SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamHttpTTSService, SarvamTTSService

from contracts.config.config import Settings
from fakes.stt import FakeSTT
from fakes.tts import FakeTTS
from server.voice.services import make_stt, make_tts


def test_sample_mode_uses_fakes():
    s = Settings()
    assert isinstance(make_stt(s, "hi", []), FakeSTT)
    assert isinstance(make_tts(s, "hi"), FakeTTS)


def test_live_realtime_builds_sarvam_without_network(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    s = Settings()
    assert isinstance(make_stt(s, "hi", ["chlorophyll"] * 80), SarvamRealtimeSTTService)
    assert isinstance(make_tts(s, "hi"), SarvamTTSService)


def test_deepgram_key_adds_failover(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dummy")
    assert isinstance(make_stt(Settings(), "hi", []), ServiceSwitcher)


async def test_rest_flag_swaps_in_http_services(monkeypatch):
    import aiohttp

    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    monkeypatch.setenv("VOICE_TRANSPORT", "rest")
    s = Settings()
    assert isinstance(make_stt(s, "hi", []), SarvamHttpSTTService)
    async with aiohttp.ClientSession() as http:
        assert isinstance(make_tts(s, "en", http), SarvamHttpTTSService)


def test_sarvam_realtime_stt_has_keepalive(monkeypatch):
    """N3: no mic audio reaches the STT while Masterji talks; without keepalive Sarvam closes
    after about 40 s and reconnects at the next tap."""
    from server.voice.services import STT_KEEPALIVE_SECS

    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    stt = make_stt(Settings(), "hi", [])
    assert isinstance(stt, SarvamRealtimeSTTService)
    assert stt._keepalive_timeout == STT_KEEPALIVE_SECS
