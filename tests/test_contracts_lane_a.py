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
    judge, writer, reteach, clients = make_judge(Settings())  # no SARVAM_API_KEY: sample mode
    assert isinstance(judge, FakeGrader) and writer is None and reteach is None and clients == []
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    judge, writer, reteach, clients = make_judge(Settings())
    assert type(judge).__name__ == "GroqJudge" and writer is not None and reteach is not None
    assert len(clients) == 2
    assert [c.reasoning_effort for c in clients] == ["low", "medium"]


async def test_resolve_pack_sample_live_and_not_ready(monkeypatch, tmp_path):
    """D65: sample mode plays the demo; live refuses unknown chapters; with no content DB the
    demo stands in for its own id only."""
    from server.data import store as content
    from server.engine.store import GapStore
    from server.voice.router import SAMPLE_CHAPTER_ID, resolve_pack

    engine = GapStore(":memory:")
    params = SessionParams(chapter_id="ncert:nope", student_id="s")
    assert (await resolve_pack(Settings(), params, engine)).chapter_id == SAMPLE_CHAPTER_ID

    monkeypatch.setenv("SARVAM_API_KEY", "x")
    monkeypatch.setattr(content.SETTINGS, "content_db", tmp_path / "absent.sqlite")
    assert await resolve_pack(Settings(), params, engine) is None
    demo = SessionParams(chapter_id=SAMPLE_CHAPTER_ID, student_id="s")
    assert (await resolve_pack(Settings(), demo, engine)).sections  # demo pack, no content DB


async def test_resolve_pack_uses_cached_terms(monkeypatch, tmp_path):
    from server.data import store as content
    from server.engine.store import GapStore
    from server.voice.router import resolve_pack

    db = tmp_path / "content.sqlite"
    conn = content.connect(db)
    with conn:
        content.save_chapter(
            conn,
            {"chapter_id": "ncert:jesc105", "book_code": "jesc1", "chapter_no": 5, "class": 10,
             "subject": "Science", "medium": "English", "chapter_title": "Life Processes",
             "quality_verdict": "good", "script_ok": True, "split_score": 92.0},
            [{"number": "5.1", "ord": 1, "title": "What are Life Processes?", "text": "Living things. " * 20, "flags": []}],
        )  # fmt: skip
    conn.close()
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    monkeypatch.setattr(content.SETTINGS, "content_db", db)
    engine = GapStore(":memory:")
    engine.save_terms("ncert:jesc105", {"5.1": ["life processes", "जैव प्रक्रम"]})
    pack = await resolve_pack(
        Settings(), SessionParams(chapter_id="ncert:jesc105", student_id="s"), engine
    )
    assert pack.sections[0].terms == ("life processes", "जैव प्रक्रम")


async def test_late_terms_are_cached_for_the_next_session(monkeypatch, tmp_path):
    """D63: a terms call slower than the wait still lands in the cache."""
    import asyncio

    from server.data import store as content
    from server.engine.store import GapStore
    from server.llm import judge as llm_judge
    from server.voice import router

    db = tmp_path / "content.sqlite"
    conn = content.connect(db)
    with conn:
        content.save_chapter(
            conn,
            {"chapter_id": "ncert:jesc105", "book_code": "jesc1", "chapter_no": 5, "class": 10,
             "subject": "Science", "medium": "English", "chapter_title": "Life Processes",
             "quality_verdict": "good", "script_ok": True, "split_score": 92.0},
            [{"number": "5.1", "ord": 1, "title": "What are Life Processes?", "text": "Living things. " * 20, "flags": []}],
        )  # fmt: skip
    conn.close()

    class SlowTerms:
        def __init__(self, llm):
            pass

        async def __call__(self, pack, definitions):
            await asyncio.sleep(0.2)
            return {"5.1": ["life processes"]}

    monkeypatch.setenv("SARVAM_API_KEY", "x")
    monkeypatch.setattr(content.SETTINGS, "content_db", db)
    monkeypatch.setattr(router, "TERMS_TIMEOUT_SECS", 0.05)
    monkeypatch.setattr(llm_judge, "TermsWriter", SlowTerms)
    engine = GapStore(":memory:")
    params = SessionParams(chapter_id="ncert:jesc105", student_id="s")
    pack = await router.resolve_pack(Settings(), params, engine, llm=object())
    assert pack.sections[0].terms == ()  # first session: not waited for
    await asyncio.sleep(0.3)
    assert engine.get_terms("ncert:jesc105") == {"5.1": ["life processes"]}


def test_state_carries_the_turn_limit_and_safety_silence_is_6s():
    from contracts.config.config import Settings
    from server.voice.state import SessionState, state_event

    s = SessionState()
    s.max_turn_secs = 60.0
    assert state_event(s)["max_secs"] == 60.0
    assert Settings().safety_silence_secs == 6.0
