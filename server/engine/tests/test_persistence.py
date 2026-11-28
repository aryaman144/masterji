"""Write-as-you-go turns, snapshots and resume (plan Task 3b section 7, D18)."""

from pathlib import Path

from server.engine.machine import VivaMachine
from server.engine.provisional_judge import KeywordJudge
from server.engine.store import GapStore
from server.engine.types_provisional import load_pack_json
from tests.helpers import WS_URL, send, wait_for

PACK = load_pack_json(Path(__file__).parent / "fixtures" / "sample_pack.json")


def your_turn(ev: dict) -> bool:
    return ev["type"] == "state" and ev.get("your_turn")


def test_turn_saved_and_not_rejudged_on_resend():
    store = GapStore(":memory:")
    store.start_session("x", "s1", "ncert:jesc105", "hi")
    assert store.save_turn("x", "s1", "student", "glucose", "tap")
    assert not store.save_turn("x", "s1", "student", "glucose", "tap")
    assert store.turn_exists("x", "s1")
    assert [t["turn_id"] for t in store.turns("x")] == ["s1"]


async def test_snapshot_restore_round_trip():
    m = VivaMachine(PACK, KeywordJudge())
    m.start()
    await m.on_turn("haan")
    await m.on_turn("photosynthesis chlorophyll")
    r = VivaMachine.restore(PACK, KeywordJudge(), m.snapshot())
    assert (r.phase, r.statuses, r.followups_used) == (m.phase, m.statuses, m.followups_used)
    assert r.last_say == m.last_say and r.gap == m.gap
    assert r.evidence == m.evidence


def test_new_session_abandons_older_active_for_same_student():
    store = GapStore(":memory:")
    store.start_session("old", "s1", "c", "hi")
    store.start_session("sib", "s2", "c", "hi")  # a sibling on the same phone
    store.start_session("new", "s1", "c", "hi")
    assert store.session_status("old") == "abandoned"
    assert store.session_status("sib") == "active"
    assert store.session_status("new") == "active"


def test_session_ready_lists_idea_labels(client):
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        ready = wait_for(ws, lambda e: e["type"] == "session_ready")[-1]
    assert ready["chapter_id"] == "ncert:jesc105" and ready["resumed"] is False
    assert [i["idea_id"] for i in ready["ideas"]] == ["photosynthesis", "respiration", "transport"]
    assert all(1 <= len(i["label"].split()) <= 4 for i in ready["ideas"])


def test_resume_resends_session_ready_and_last_caption(client):
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        sid = wait_for(ws, lambda e: e["type"] == "session_ready")[-1]["session_id"]
        wait_for(ws, your_turn)
        send(ws, type="tap_start")
        ws.send_bytes(b"\x00\x00" * 3200)
        send(ws, type="tap_finish")
        seen = wait_for(ws, your_turn)
    explain = [e for e in seen if e["type"] == "caption" and e["role"] == "examiner"][-1]
    with client.websocket_connect(f"{WS_URL}&session_id={sid}") as ws:
        send(ws, type="session_start")
        seen = wait_for(ws, your_turn)
    ready = next(e for e in seen if e["type"] == "session_ready")
    assert ready["session_id"] == sid and ready["resumed"] is True
    again = [e for e in seen if e["type"] == "caption" and e["role"] == "examiner"]
    assert again[-1]["text"] == explain["text"] and again[-1]["kind"] == "repeat"
    assert not any(e["type"] == "audio_end" for e in seen)  # re-shown, not re-spoken
    turn = next(e for e in seen if your_turn(e))
    assert turn["turn_id"] == "s2"  # turn numbering continues


def test_finish_writes_session_record_then_report_ready(client):
    from server.voice.router import store_for
    from server.voice.sample_script import SAMPLE_SCRIPT

    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        sid = wait_for(ws, lambda e: e["type"] == "session_ready")[-1]["session_id"]
        wait_for(ws, your_turn)
        for i in range(len(SAMPLE_SCRIPT)):
            send(ws, type="tap_start")
            ws.send_bytes(b"\x00\x00" * 3200)
            send(ws, type="tap_finish")
            last = i == len(SAMPLE_SCRIPT) - 1
            wait_for(ws, (lambda e: e["type"] == "report_ready") if last else your_turn)
    rec = store_for(":memory:").load_session(sid)
    assert rec is not None and rec.gap_idea_id == "respiration" and rec.gap_fixed is True
    states = {i.idea_id: i.state for i in rec.ideas}
    assert states["photosynthesis"] == "shown_unaided"
    assert states["respiration"] == "shown_after_prompt"
    assert store_for(":memory:").session_status(sid) == "finished"
