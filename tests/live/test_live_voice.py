"""Live voice checks (plan Task 5): real Sarvam and Deepgram, laptop only, never CI.

Run with `uv run pytest -m live -q`. Keys are read from the local .env (D52); each test skips
when its key or the recorded clip tests/fixtures/hinglish_16k.wav (kept out of git) is missing.
"""

import time
import wave
from pathlib import Path

import pytest
from pipecat.services.sarvam import stt as sarvam_stt

from tests.helpers import WS_URL, send, wait_for

pytestmark = pytest.mark.live

ROOT = Path(__file__).resolve().parents[2]
CLIP = ROOT / "tests" / "fixtures" / "hinglish_16k.wav"
CHUNK = 640  # 20 ms at 16 kHz


def dotenv() -> dict[str, str]:
    """KEY=value lines of the local .env; spaces and quotes around either side are dropped."""
    path = ROOT / ".env"
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("'\"")
    return out


@pytest.fixture
def live_env(monkeypatch):
    env = dotenv()
    if not env.get("SARVAM_API_KEY") or not CLIP.exists():
        pytest.skip("needs SARVAM_API_KEY in .env and tests/fixtures/hinglish_16k.wav")
    monkeypatch.setenv("SARVAM_API_KEY", env["SARVAM_API_KEY"])
    return env


def clip_pcm() -> bytes:
    with wave.open(str(CLIP)) as w:
        return w.readframes(w.getnframes())


def your_turn(ev: dict) -> bool:
    return ev["type"] == "state" and ev.get("your_turn")


def run_turns(client, turns: int) -> list[dict]:
    """Greeting plus `turns` answers of the clip at real-time pace; returns every event."""
    pcm = clip_pcm()
    seen = []
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        seen += wait_for(ws, your_turn, limit=5000)
        for _ in range(turns):
            send(ws, type="tap_start")
            for i in range(0, len(pcm), CHUNK):
                ws.send_bytes(pcm[i : i + CHUNK])
                time.sleep(0.02)
            send(ws, type="tap_finish")
            seen += wait_for(ws, your_turn, limit=5000)
    return seen


def student_finals(seen: list[dict]) -> list[str]:
    return [
        e["text"] for e in seen if e["type"] == "caption" and e["role"] == "student" and e["final"]
    ]


def stage_ms(seen: list[dict], stage: str) -> list[int]:
    return [e["ms"] for e in seen if e["type"] == "timing" and e["stage"] == stage]


def test_live_realtime_sarvam(client, live_env):
    seen = run_turns(client, 2)
    finals = student_finals(seen)
    assert len(finals) == 2 and all(f.strip() for f in finals)
    assert max(stage_ms(seen, "stt_final")) < 800
    assert any(e["type"] == "audio_end" for e in seen)  # Bulbul spoke


def test_live_rest_path(client, live_env, monkeypatch):
    monkeypatch.setenv("VOICE_TRANSPORT", "rest")
    seen = run_turns(client, 2)
    assert all(f.strip() for f in student_finals(seen))
    assert any(e["type"] == "audio_end" for e in seen)


def test_live_deepgram_failover(client, live_env, monkeypatch):
    if not live_env.get("DEEPGRAM_API_KEY"):
        pytest.skip("needs DEEPGRAM_API_KEY in .env")
    monkeypatch.setenv("DEEPGRAM_API_KEY", live_env["DEEPGRAM_API_KEY"])
    real = sarvam_stt.SarvamRealtimeSTTService.__init__

    def bad_key(self, *a, **k):  # Sarvam STT fails; TTS keeps the real key
        k["api_key"] = "sk_wrong_key_for_failover_test"
        real(self, *a, **k)

    monkeypatch.setattr(sarvam_stt.SarvamRealtimeSTTService, "__init__", bad_key)
    seen = run_turns(client, 2)
    finals = student_finals(seen)
    assert len(finals) == 2 and all(f.strip() for f in finals)  # Deepgram carried the turns
