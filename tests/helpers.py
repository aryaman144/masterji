"""WebSocket test helpers shared by voice and gate tests. Owner: Aryaman."""

import json

WS_URL = "/api/voice/ws?chapter_id=ncert:jesc105&talk_language=hi&student_id=s1"


def event(msg: dict) -> dict | None:
    """Decode one received message: JSON event, {'type': 'audio'} for binary, None otherwise."""
    if msg.get("bytes"):
        return {"type": "audio", "generation_id": int.from_bytes(msg["bytes"][:4], "big")}
    if msg.get("text"):
        return json.loads(msg["text"])
    return None


def label(msg: dict) -> str | None:
    """Compact label for order assertions: 'state:True', 'caption:examiner', 'audio'."""
    ev = event(msg)
    if ev is None:
        return None
    if ev["type"] == "state":
        return f"state:{ev['listening']}"
    if ev["type"] == "caption":
        return f"caption:{ev['role']}" if ev.get("final", True) else "caption:live"
    return ev["type"]


def wait_for(ws, pred, limit: int = 500, ack: bool = True) -> list[dict]:
    """Receive until pred(event) is true; return every non-audio event seen, including it.
    Like the browser, answers each audio_end with playback_done (D16) unless ack=False."""
    seen = []
    for _ in range(limit):
        ev = event(ws.receive())
        if ev is None:
            continue
        if ev["type"] != "audio":
            seen.append(ev)
        if ack and ev["type"] == "audio_end":
            send(ws, type="playback_done", generation_id=ev["generation_id"])
        if pred(ev):
            return seen
    raise AssertionError(f"condition never met; saw {[e['type'] for e in seen]}")


def send(ws, **ev) -> None:
    ws.send_text(json.dumps(ev))
