"""One tap window, many STT finals, one judge call (plan Task 3b section 5)."""

from pipecat.frames.frames import TranscriptionFrame
from pipecat.utils.time import time_now_iso8601

from fakes.stt import FakeSTT
from server.engine.provisional_judge import KeywordJudge
from tests.helpers import WS_URL, send, wait_for


class TwoFinalsSTT(FakeSTT):
    """Emits each scripted line as two finals, like a realtime STT splitting a long answer."""

    async def run_stt(self, audio: bytes):
        text = self._script.pop(0) if self._script else ""
        words = text.split()
        half = max(1, len(words) // 2)
        for part in (" ".join(words[:half]), " ".join(words[half:])):
            if part:
                yield TranscriptionFrame(
                    text=part, user_id="", timestamp=time_now_iso8601(), finalized=True
                )


def your_turn(ev: dict) -> bool:
    return ev["type"] == "state" and ev.get("your_turn")


def test_two_finals_one_turn_one_judge_call(client, monkeypatch):
    calls: list[str] = []
    real = KeywordJudge.__call__

    async def counting(self, text, turn_id, pack):
        calls.append(text)
        return await real(self, text, turn_id, pack)

    monkeypatch.setattr(KeywordJudge, "__call__", counting)
    script = ["haan ji", "Photosynthesis mein plants sunlight aur chlorophyll se khana banate hain"]
    monkeypatch.setattr(
        "server.voice.pipeline.make_stt", lambda *a, **k: TwoFinalsSTT(list(script))
    )
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        wait_for(ws, your_turn)
        for _ in range(2):
            send(ws, type="tap_start")
            ws.send_bytes(b"\x00\x00" * 3200)
            send(ws, type="tap_finish")
            seen = wait_for(ws, your_turn)
    finals = [e for e in seen if e["type"] == "caption" and e["role"] == "student" and e["final"]]
    assert [f["text"] for f in finals] == [script[1]]  # both halves merged into one turn
    assert calls == [script[1]]  # warm-up is not judged; the answer is judged once
