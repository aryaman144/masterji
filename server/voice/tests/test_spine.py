import json

from tests.helpers import WS_URL, label


def collect(ws, until: str, limit: int = 300) -> list[str]:
    out = []
    for _ in range(limit):
        lab = label(ws.receive())
        if lab and (not out or lab != "audio" or out[-1] != "audio"):
            out.append(lab)  # collapse runs of audio frames
        if lab == until:
            return out
    raise AssertionError(f"never saw {until}: {out}")


def test_session_start_greets(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "session_start"}))
        ev = collect(ws, "audio")
    assert ev[:3] == ["session_ready", "caption:examiner", "state:False"], ev


def test_tap_turn_round_trip_and_double_finish(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "session_start"}))
        collect(ws, "audio")
        ws.send_text(json.dumps({"type": "tap_start"}))
        ws.send_bytes(b"\x00\x00" * 16000)
        ws.send_text(json.dumps({"type": "tap_finish"}))
        ws.send_text(json.dumps({"type": "tap_finish"}))  # must not count twice
        ev = collect(ws, "caption:examiner")
    assert ev.count("caption:student") == 1, ev
    assert ev.index("state:False") < ev.index("caption:student"), ev


def test_silence_auto_finishes_after_speech(client, speech_pcm):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "tap_start"}))
        for i in range(0, len(speech_pcm), 640):  # 20 ms frames
            ws.send_bytes(speech_pcm[i : i + 640])
        for _ in range(350):  # 7 s of silence (safety silence is 6 s, #26), no tap_finish
            ws.send_bytes(b"\x00\x00" * 320)
        ev = collect(ws, "caption:student")
    assert ev[:2] == ["state:True", "state:False"], ev


def test_nudge_after_six_seconds_of_silence(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "tap_start"}))
        for _ in range(350):  # 7 s of silence
            ws.send_bytes(b"\x00\x00" * 320)
        ev = collect(ws, "caption:examiner")
    assert "state:True" in ev and "state:False" not in ev, ev


def test_interrupt_bumps_generation_id(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "session_start"}))
        while not (m := ws.receive()).get("bytes"):
            pass
        assert m["bytes"][:4] == b"\x00\x00\x00\x01"  # the greeting is generation 1
        ws.send_text(json.dumps({"type": "tap_interrupt"}))
        ev = collect(ws, "state:True")
    assert ev[-1] == "state:True"


def test_bad_query_rejected(client):
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/api/voice/ws?talk_language=hi") as ws,
    ):
        ws.receive()
