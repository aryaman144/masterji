import pytest
from pydantic import ValidationError

from contracts.config.config import Settings
from contracts.verdict.verdict import IDEA_STATE_RANK, JudgeResult, Verdict
from contracts.ws_events.ws_events import (
    PlaybackDone,
    SessionParams,
    TapStart,
    export_schema,
    parse_client_event,
)


def test_parses_tap_start():
    assert isinstance(parse_client_event('{"type":"tap_start"}'), TapStart)


def test_playback_done_carries_generation_id():
    ev = parse_client_event({"type": "playback_done", "generation_id": 7})
    assert isinstance(ev, PlaybackDone) and ev.generation_id == 7


def test_unknown_type_rejected():
    with pytest.raises(ValueError):
        parse_client_event('{"type":"nope"}')


def test_session_params_default_hindi():
    p = SessionParams.model_validate({"chapter_id": "c", "student_id": "s"})
    assert p.talk_language == "hi"


def test_mode_sample_without_keys():
    assert Settings().mode == "sample"


def test_mode_live_with_sarvam_key(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    assert Settings().mode == "live"


def test_schema_exports_both_directions():
    s = export_schema()
    assert "client" in s and "server" in s


def test_verdict_rejects_unknown_status():
    with pytest.raises(ValidationError):
        Verdict(idea_id="a", status="covered", turn_id="s1", confidence=0.5)


def test_idea_state_rank_order():
    order = ["not_assessed", "not_shown_yet", "shown_after_prompt", "shown_unaided"]
    assert [IDEA_STATE_RANK[s] for s in order] == sorted(IDEA_STATE_RANK[s] for s in order)
    assert len(set(IDEA_STATE_RANK.values())) == 4


def test_judge_result_follow_up_optional():
    r = JudgeResult(verdicts=[])
    assert r.follow_up is None


def test_live_judge_only_with_live_voice_and_groq_key(monkeypatch):
    from fakes.grader import FakeGrader
    from server.voice.router import make_judge

    monkeypatch.setenv("LLM_API_KEY", "gsk_x")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    judge, writer, clients = make_judge(Settings())  # no SARVAM_API_KEY: sample mode
    assert isinstance(judge, FakeGrader) and writer is None and clients == []
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    judge, writer, clients = make_judge(Settings())
    assert type(judge).__name__ == "GroqJudge" and writer is not None and len(clients) == 2
    assert [c.reasoning_effort for c in clients] == ["low", "medium"]
