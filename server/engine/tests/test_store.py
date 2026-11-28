from contracts.session_record.session_record import IdeaResult, SessionRecord
from server.engine.store import GapStore


def test_session_record_round_trip():
    store = GapStore(":memory:")
    rec = SessionRecord(
        session_id="abc",
        student_id="s1",
        chapter_id="ncert:jesc105",
        talk_language="hi",
        ideas=[
            IdeaResult(idea_id="photosynthesis", state="shown_unaided", quote="chlorophyll"),
            IdeaResult(idea_id="transport", state="not_assessed"),
        ],
        gap_idea_id="respiration",
        gap_fixed=True,
        followups_used=2,
        finished_at=1.0,
    )
    store.save_session(rec)
    assert store.load_session("abc") == rec
    assert store.load_session("missing") is None


def test_gaps_saved_per_student():
    store = GapStore(":memory:")
    store.save("s1", "ncert:jesc105", "respiration", True, "abc")
    assert store.gaps_for("s1") == [("ncert:jesc105", "respiration", True)]
    assert store.gaps_for("s2") == []
