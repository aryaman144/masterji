"""G1: the whole keyless sample viva over the real WebSocket. Owner: Aryaman."""

import pytest
from pipecat.services.sarvam.stt import SarvamRealtimeSTTService

from tests.helpers import WS_URL, send, wait_for

pytestmark = pytest.mark.gate


def your_turn(ev: dict) -> bool:
    return ev["type"] == "state" and ev.get("your_turn")


def test_sample_viva_end_to_end(client, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("provider client constructed in sample mode")

    monkeypatch.setattr(SarvamRealtimeSTTService, "__init__", boom)
    seen = []
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        seen += wait_for(ws, your_turn)
        for _ in range(4):
            send(ws, type="tap_start")
            ws.send_bytes(b"\x00\x00" * 3200)
            send(ws, type="tap_finish")
            seen += wait_for(ws, your_turn)
        send(ws, type="tap_start")
        ws.send_bytes(b"\x00\x00" * 3200)
        send(ws, type="tap_finish")
        seen += wait_for(ws, lambda e: e["type"] == "report_ready")
        seen += wait_for(ws, lambda e: e["type"] == "audio_end")  # closing line finished
    types = [e["type"] for e in seen]
    finals = [e for e in seen if e["type"] == "caption" and e["role"] == "student" and e["final"]]
    assert len(finals) == 5
    assert [e["turn_id"] for e in finals] == ["s1", "s2", "s3", "s4", "s5"]
    assert {"session_ready", "idea_status", "timing", "audio_end", "report_ready"} <= set(types)
    stt = [e["ms"] for e in seen if e["type"] == "timing" and e["stage"] == "stt_final"]
    assert stt and max(stt) < 500  # the turn closes on the STT's final, not on the flush timeout
    statuses = {e["idea_id"]: e["status"] for e in seen if e["type"] == "idea_status"}
    assert statuses == {
        "photosynthesis": "shown_unaided",
        "respiration": "shown_after_prompt",
        "transport": "not_shown_yet",
    }
