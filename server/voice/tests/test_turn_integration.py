"""One tap window, many STT finals, one judge call (plan Task 3b section 5)."""

from pipecat.frames.frames import (
    InputAudioRawFrame,
    InterimTranscriptionFrame,
    TranscriptionFinalizedFrame,
    TranscriptionFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.utils.time import time_now_iso8601

from fakes.grader import FakeGrader
from fakes.stt import FakeSTT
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
    real = FakeGrader.__call__

    async def counting(self, inp):
        calls.append(inp.text)
        return await real(self, inp)

    monkeypatch.setattr(FakeGrader, "__call__", counting)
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


class DeepgramLikeSTT(FrameProcessor):
    """Pipecat 1.17 Deepgram streaming pattern, sent untouched (an STT base class would rewrite
    the flags): an interim guess, final segments with finalized=False (Deepgram's own
    endpointing), then an empty TranscriptionFinalizedFrame answering the Finalize request."""

    def __init__(self, script: list[str]):
        super().__init__()
        self._script = list(script)

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            return
        await self.push_frame(frame, direction)
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            text = self._script.pop(0) if self._script else ""
            words = text.split()
            half = max(1, len(words) // 2)
            ts = time_now_iso8601()
            await self.push_frame(
                InterimTranscriptionFrame(text=" ".join(words[:2]), user_id="", timestamp=ts)
            )
            for part in (" ".join(words[:half]), " ".join(words[half:])):
                if part:
                    await self.push_frame(
                        TranscriptionFrame(text=part, user_id="", timestamp=ts, finalized=False)
                    )
            await self.push_frame(TranscriptionFinalizedFrame(user_id="", timestamp=ts))


def test_unfinalized_segments_still_make_the_turn(client, monkeypatch):
    calls: list[str] = []
    real = FakeGrader.__call__

    async def counting(self, inp):
        calls.append(inp.text)
        return await real(self, inp)

    monkeypatch.setattr(FakeGrader, "__call__", counting)
    script = ["haan ji", "paudhe dhoop paani aur hawa se apna khana banate hain"]
    monkeypatch.setattr(
        "server.voice.pipeline.make_stt", lambda *a, **k: DeepgramLikeSTT(list(script))
    )
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        wait_for(ws, your_turn)
        for _ in range(2):
            send(ws, type="tap_start")
            ws.send_bytes(b"\x00\x00" * 3200)
            send(ws, type="tap_finish")
            seen = wait_for(ws, your_turn)
    captions = [e for e in seen if e["type"] == "caption" and e["role"] == "student"]
    assert [c["text"] for c in captions if c["final"]] == [script[1]]
    assert any(not c["final"] for c in captions)  # interim guesses show as live captions
    assert calls == [script[1]]
    timing = [e["ms"] for e in seen if e["type"] == "timing" and e["stage"] == "stt_final"]
    assert timing and timing[-1] < 1000  # closed on the finalized marker, not the 1.2 s flush
