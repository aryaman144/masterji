"""Section-by-section viva over the whole chapter (plan Task 3c; D29 to D32, D44, D45, D48, D51,
D57, D58). One section is handled exactly as an idea was: binary verdict, D26 states, up to 2
follow-ups, then the next section in book order."""

import re
from pathlib import Path

from contracts.verdict.verdict import FollowUp, JudgeResult, Verdict
from fakes.grader import FakeGrader
from server.engine.lines import LINES
from server.engine.machine import (
    Finish,
    JudgeInput,
    Listen,
    SaveGap,
    Say,
    SetIdeaStatus,
    VivaMachine,
)
from server.engine.types_provisional import load_pack_json

PACK = load_pack_json(Path(__file__).parent / "fixtures" / "sample_pack.json")
IDS = [s.id for s in PACK.sections]
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LATIN_WORD = re.compile(r"[A-Za-z]{3,}")


class Scripted:
    """Judge that answers from a queue: 'y' = shown, 'n' = not shown, or a full JudgeResult."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.inputs: list[JudgeInput] = []

    async def __call__(self, inp: JudgeInput) -> JudgeResult:
        self.inputs.append(inp)
        a = self.answers.pop(0) if self.answers else "n"
        if isinstance(a, JudgeResult):
            return a
        status = "shown" if a == "y" else "not_shown"
        quote = inp.text if a == "y" else ""
        v = Verdict(
            idea_id=inp.section.id, status=status, quote=quote, turn_id=inp.turn_id, confidence=1
        )
        return JudgeResult(verdicts=[v])


def fu(section_id: str, q: str, shown: bool = False, sid: str = "") -> JudgeResult:
    status = "shown" if shown else "not_shown"
    v = Verdict(idea_id=sid or section_id, status=status, turn_id="t", confidence=1)
    return JudgeResult(verdicts=[v], follow_up=FollowUp(target_idea_id=section_id, question=q))


async def started(judge) -> VivaMachine:
    m = VivaMachine(PACK, judge)
    m.start()
    await m.on_turn("haan")
    return m


def kinds(actions) -> list[str]:
    return [a.kind for a in actions if isinstance(a, Say)]


def said(actions) -> list[str]:
    return [a.text for a in actions if isinstance(a, Say)]


async def test_sections_in_book_order():
    assert [s.order for s in PACK.sections] == sorted(s.order for s in PACK.sections)
    m = await started(Scripted("y", "y", "y"))
    visited = [m.section.id]
    for _ in range(2):
        await m.on_turn("ek lamba jawab jo section samjhata hai")
        visited.append(m.section.id)
    assert visited == IDS


async def test_all_sections_loaded_at_session_start():
    m = VivaMachine(PACK, Scripted())
    assert list(m.statuses) == IDS
    assert all(st == "not_assessed" for st in m.statuses.values())
    actions = m.start()
    assert kinds(actions) == ["greeting"] and m.section_index == -1


async def test_first_section_opener_after_warm_up():
    m = VivaMachine(PACK, Scripted())
    m.start()
    actions = await m.on_turn("haan")
    assert kinds(actions) == ["explain"] and m.section_index == 0
    assert PACK.sections[0].opener in said(actions)[0]
    assert Listen(max_secs=90.0) in actions


async def test_move_on_when_section_shown():
    judge = Scripted("y")
    m = await started(judge)
    actions = await m.on_turn("poora jawab")
    assert m.section_index == 1 and m.statuses[IDS[0]] == "shown_unaided"
    assert kinds(actions) == ["explain"] and m.section_followups == 0


async def test_move_on_after_two_followups():
    m = await started(Scripted("n", "n", "n"))
    k = []
    for t in ["galat jawab", "phir galat", "aur galat"]:
        k += kinds(await m.on_turn(t))
    assert k == ["followup", "followup", "explain"]
    assert m.statuses[IDS[0]] == "not_shown_yet" and m.section_index == 1
    assert m.followups_used == 2 and m.section_followups == 0


async def test_followup_rejected_when_duplicate_of_any_asked():
    s0, s1 = PACK.sections[0], PACK.sections[1]
    q = "Paudhe apna bhojan kaise banate hain?"
    judge = Scripted(fu(s0.id, q), "n", "y", fu(s1.id, q))
    m = await started(judge)
    assert said(await m.on_turn("galat"))[-1] == q
    await m.on_turn("galat")  # second follow-up for section 1 (pack fallback)
    await m.on_turn("sahi")  # section 1 ends; section 2 opener
    actions = await m.on_turn("galat")
    # the judge reuses a question asked in an earlier section: the pack fallback is used
    assert said(actions)[-1] == s1.followups[0]


async def test_fallback_followup_from_section():
    m = await started(Scripted("n"))
    actions = await m.on_turn("galat")
    assert said(actions)[-1] == PACK.sections[0].followups[0]


async def test_judge_followup_used_when_valid():
    q = "Patti ka hara rang kis kaam aata hai?"
    m = await started(Scripted(fu(IDS[0], q)))
    assert said(await m.on_turn("galat"))[-1] == q


async def test_judge_followup_for_another_section_rejected():
    m = await started(Scripted(fu(IDS[2], "Jaileam kya karta hai?", sid=IDS[0])))
    assert said(await m.on_turn("galat"))[-1] == PACK.sections[0].followups[0]


async def test_skip_ends_section():
    judge = Scripted()
    m = await started(judge)
    actions = await m.on_turn("baad mein")
    assert m.section_index == 1 and m.statuses[IDS[0]] == "not_shown_yet"
    assert kinds(actions) == ["explain"] and judge.inputs == []


async def test_states_unaided_vs_after_prompt():
    m = await started(Scripted("y", "n", "y"))
    await m.on_turn("sahi")
    await m.on_turn("galat")
    await m.on_turn("ab sahi")
    assert m.statuses[IDS[0]] == "shown_unaided"
    assert m.statuses[IDS[1]] == "shown_after_prompt"
    assert m.evidence[IDS[1]].phase == "followup"


async def test_starter_cue_costs_no_followup():
    judge = Scripted("y")
    m = await started(judge)
    actions = await m.on_turn("pata nahi")
    assert kinds(actions) == ["cue"] and said(actions)[0] == PACK.sections[0].starter_cue
    assert judge.inputs == [] and m.section_followups == 0
    await m.on_turn("ab yaad aaya, poora jawab")
    assert m.statuses[IDS[0]] == "shown_after_prompt"  # shown after the cue


async def test_starter_cue_only_once_per_section():
    m = await started(Scripted("n"))
    await m.on_turn("pata nahi")
    actions = await m.on_turn("pata nahi")
    assert kinds(actions) == ["followup"]


async def test_nudge_gives_starter_cue_once():
    m = await started(Scripted())
    first = m.nudge()
    assert said(first) == [PACK.sections[0].starter_cue] and m.cue_used
    assert said(m.nudge()) == [LINES["hi"]["nudge"]]


async def test_judge_sees_section_context_only():
    """D55: the current section's Q&A, every state, earlier questions as a list; no old answers."""
    judge = Scripted("n", "y", "n")
    m = await started(judge)
    await m.on_turn("pehla jawab")
    await m.on_turn("doosra jawab")  # section 1 shown after its follow-up
    await m.on_turn("teesra jawab")
    inp = judge.inputs[-1]
    assert inp.section.id == IDS[1] and inp.phase == "explain"
    assert [a for _, a in inp.qa] == ["teesra jawab"]
    assert PACK.sections[0].followups[0] in inp.earlier_questions
    assert inp.states[IDS[0]] == "shown_after_prompt"
    assert "pehla jawab" not in repr(inp)


async def test_resume_mid_chapter_keeps_section_index():
    m = await started(Scripted("y", "n"))
    await m.on_turn("sahi")
    await m.on_turn("galat")
    r = VivaMachine.restore(PACK, Scripted(), m.snapshot())
    assert (r.section_index, r.section_followups, r.phase) == (1, 1, "followup")
    assert r.statuses == m.statuses and r.evidence == m.evidence
    assert r.last_say == m.last_say and r.cue_used == m.cue_used


async def test_new_session_starts_at_section_one():
    m = await started(Scripted("y"))
    await m.on_turn("sahi")
    fresh = VivaMachine(PACK, Scripted())
    fresh.start()
    await fresh.on_turn("haan")
    assert fresh.section_index == 0


async def run_all(judge, answers) -> list:
    m = await started(judge)
    out = []
    for t in answers:
        out += await m.on_turn(t)
    return m, out


async def test_every_not_shown_section_saved_as_gap():
    # s1 not shown (3 answers), s2 shown, s3 not shown (3 answers), then the check on s1
    m, out = await run_all(
        Scripted("n", "n", "n", "y", "n", "n", "n", "y"),
        ["a", "b", "c", "d", "e", "f", "g", "h"],
    )
    gaps = [a for a in out if isinstance(a, SaveGap)]
    assert [(g.idea_id, g.fixed, g.retaught) for g in gaps] == [
        (IDS[0], True, True),
        (IDS[2], False, False),
    ]
    assert isinstance(out[-1], Finish) and m.phase == "done"


async def test_reteach_first_not_shown_in_book_order():
    m, out = await run_all(
        Scripted("y", "n", "n", "n", "n", "n", "n"), ["a", "b", "c", "d", "e", "f", "g"]
    )
    assert kinds(out)[-1] == "reteach" and m.phase == "check"
    s = PACK.sections[1]
    assert s.reteach in said(out)[-1] and s.check_question in said(out)[-1]


async def test_check_not_shown_leaves_gap_open():
    m, out = await run_all(Scripted("y", "n", "n", "n", "y", "n"), ["a", "b", "c", "d", "e", "f"])
    gaps = [a for a in out if isinstance(a, SaveGap)]
    assert [(g.idea_id, g.fixed) for g in gaps] == [(IDS[1], False)]
    assert m.statuses[IDS[1]] == "not_shown_yet"


async def test_no_reteach_when_all_shown():
    m, out = await run_all(Scripted("y", "y", "y"), ["a", "b", "c"])
    assert "reteach" not in kinds(out) and not any(isinstance(a, SaveGap) for a in out)
    assert kinds(out)[-1] == "closing" and isinstance(out[-1], Finish) and m.phase == "done"


async def test_cap_finishes_section_then_ends():
    """D58: at the cap the current section finishes; the rest stay not_assessed, not gaps."""
    m = await started(Scripted("n", "y"))
    await m.on_turn("galat")
    m.stop_after_section()
    out = await m.on_turn("ab sahi")
    assert m.statuses[IDS[1]] == "not_assessed" and m.statuses[IDS[2]] == "not_assessed"
    assert not any(isinstance(a, SaveGap) for a in out) and isinstance(out[-1], Finish)


async def test_repeat_costs_nothing():
    judge = Scripted()
    m = await started(judge)
    before = m.last_say
    actions = await m.on_turn("phir se")
    assert said(actions) == [before.text] and judge.inputs == []


async def test_never_downgrades():
    m = await started(Scripted("y"))
    await m.on_turn("sahi")
    assert m.statuses[IDS[0]] == "shown_unaided"
    m._apply(
        JudgeResult(
            verdicts=[Verdict(idea_id=IDS[0], status="not_shown", turn_id="x", confidence=1)]
        ),
        PACK.sections[0],
    )
    assert m.statuses[IDS[0]] == "shown_unaided"


async def test_missing_note_kept_for_not_shown():
    v = Verdict(
        idea_id=IDS[0],
        status="not_shown",
        turn_id="t",
        confidence=1,
        missing="Bhojan banane mein sunlight ki bhoomika " * 10,
    )
    m = await started(Scripted(JudgeResult(verdicts=[v]), "n", "n"))
    for t in ["a", "b", "c"]:
        await m.on_turn(t)
    assert 0 < len(m.evidence[IDS[0]].missing) <= 120


def test_hindi_lines_are_devanagari():
    for key, line in LINES["hi"].items():
        plain = re.sub(r"\{\w+\}", "", line)
        assert DEVANAGARI.search(plain), key
        assert not LATIN_WORD.search(plain), (key, line)
    for s in PACK.sections:
        for text in (s.opener, s.starter_cue, s.reteach, s.check_question, *s.followups):
            assert DEVANAGARI.search(text) and not LATIN_WORD.search(text), (s.id, text)


async def test_sample_grader_runs_the_sample_session():
    from server.voice.sample_script import SAMPLE_SCRIPT

    m = VivaMachine(PACK, FakeGrader())
    m.start()
    out = []
    for t in SAMPLE_SCRIPT:
        out += await m.on_turn(t)
    assert m.statuses == {
        IDS[0]: "shown_unaided",
        IDS[1]: "shown_after_prompt",
        IDS[2]: "shown_after_prompt",
    }
    assert [(g.idea_id, g.fixed) for g in out if isinstance(g, SaveGap)] == [(IDS[2], True)]
    assert any(isinstance(a, SetIdeaStatus) for a in out) and isinstance(out[-1], Finish)
    assert "cue" in kinds(out) and kinds(out).count("followup") == 3
