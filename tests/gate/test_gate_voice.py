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
    from server.voice.sample_script import SAMPLE_SCRIPT

    seen = []
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        seen += wait_for(ws, your_turn)
        for i in range(len(SAMPLE_SCRIPT)):
            send(ws, type="tap_start")
            ws.send_bytes(b"\x00\x00" * 3200)
            send(ws, type="tap_finish")
            last = i == len(SAMPLE_SCRIPT) - 1
            seen += wait_for(ws, (lambda e: e["type"] == "report_ready") if last else your_turn)
        seen += wait_for(ws, lambda e: e["type"] == "audio_end")  # closing line finished
    types = [e["type"] for e in seen]
    finals = [e for e in seen if e["type"] == "caption" and e["role"] == "student" and e["final"]]
    assert [e["turn_id"] for e in finals] == [f"s{i + 1}" for i in range(len(SAMPLE_SCRIPT))]
    assert {"session_ready", "idea_status", "timing", "audio_end", "report_ready"} <= set(types)
    stt = [e["ms"] for e in seen if e["type"] == "timing" and e["stage"] == "stt_final"]
    assert stt and max(stt) < 500  # the turn closes on the STT's final, not on the flush timeout
    ids = [i["idea_id"] for i in next(e for e in seen if e["type"] == "session_ready")["ideas"]]
    # every section is visited, in book order, before the re-teach at the end (D30, D32)
    visited = [e["section_index"] for e in seen if e["type"] == "state" and e["section_index"]]
    assert sorted(set(visited)) == [1, 2, 3] and visited == sorted(visited)
    kinds = [e["kind"] for e in seen if e["type"] == "caption" and e["role"] == "examiner"]
    assert kinds.count("explain") == 3 and "cue" in kinds and kinds[-2:] == ["reteach", "closing"]
    statuses = {e["idea_id"]: e["status"] for e in seen if e["type"] == "idea_status"}
    assert statuses == {
        ids[0]: "shown_unaided",
        ids[1]: "shown_after_prompt",
        ids[2]: "shown_after_prompt",  # not shown in its section, fixed by the re-teach check
    }
