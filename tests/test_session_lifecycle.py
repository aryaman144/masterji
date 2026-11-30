"""#1, N1: a viva ends when its browser goes away; a second connection takes the session over."""

import time

from server.voice.live import LIVE
from tests.helpers import WS_URL, send, wait_for


def wait_until(cond, secs: float = 5.0) -> bool:
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def your_turn(ev: dict) -> bool:
    return ev["type"] == "state" and ev.get("your_turn")


def test_closing_the_socket_ends_the_worker(client):
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        sid = wait_for(ws, lambda e: e["type"] == "session_ready")[-1]["session_id"]
        assert sid in LIVE
    assert wait_until(lambda: sid not in LIVE), "worker still live after the socket closed"


def test_second_connection_takes_over_the_session(client):
    with client.websocket_connect(WS_URL) as first:
        send(first, type="session_start")
        sid = wait_for(first, lambda e: e["type"] == "session_ready")[-1]["session_id"]
        wait_for(first, your_turn)  # the greeting ran, so a snapshot exists
        with client.websocket_connect(f"{WS_URL}&session_id={sid}") as second:
            moved = wait_for(first, lambda e: e["type"] == "error")[-1]
            assert moved["code"] == "session_moved"
            send(second, type="session_start")
            again = wait_for(second, lambda e: e["type"] == "session_ready")[-1]
            assert again["session_id"] == sid and again["resumed"] is True
    assert wait_until(lambda: sid not in LIVE)


def test_finish_now_sends_report_ready(client):
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        wait_for(ws, your_turn)
        send(ws, type="text_answer", text="haan")  # warm-up -> section 1 question
        wait_for(ws, your_turn)
        send(ws, type="finish_now")
        done = wait_for(ws, lambda e: e["type"] == "report_ready")[-1]
        assert done["session_id"]
