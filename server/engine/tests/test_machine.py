"""Machine rules that do not depend on the section loop (control words, D27 checks, D51 cue
detection). The section loop itself is in test_sections.py."""

from pathlib import Path

from contracts.verdict.verdict import FollowUp, JudgeResult, Verdict
from server.engine.lines import LINES
from server.engine.machine import (
    FOLLOWUP_MAX_SECS,
    MAX_QUESTION_CHARS,
    Finish,
    JudgeInput,
    Listen,
    SaveGap,
    Say,
    VivaMachine,
    is_dont_know,
)
from server.engine.types_provisional import load_pack_json

PACK = load_pack_json(Path(__file__).parent / "fixtures" / "sample_pack.json")
S0 = PACK.sections[0]


class Counting:
    def __init__(self, follow_up: FollowUp | None = None):
        self.calls = 0
        self.follow_up = follow_up

    async def __call__(self, inp: JudgeInput) -> JudgeResult:
        self.calls += 1
        v = Verdict(idea_id=inp.section.id, status="not_shown", turn_id=inp.turn_id, confidence=1)
        return JudgeResult(verdicts=[v], follow_up=self.follow_up)


def said(actions):
    return [a.text for a in actions if isinstance(a, Say)]


async def test_warm_up_is_not_judged():
    judge = Counting()
    m = VivaMachine(PACK, judge)
    m.start()
    await m.on_turn("haan taiyaar hoon")
    assert judge.calls == 0 and m.phase == "explain"


async def test_wait_costs_nothing():
    judge = Counting()
    m = VivaMachine(PACK, judge)
    m.start()
    await m.on_turn("haan")
    assert said(await m.on_turn("ek minute")) == [LINES["hi"]["wait"]]
    assert judge.calls == 0 and m.section_followups == 0


async def test_overlong_judge_question_rejected():
    judge = Counting(FollowUp(target_idea_id=S0.id, question="क" * (MAX_QUESTION_CHARS + 1)))
    m = VivaMachine(PACK, judge)
    m.start()
    await m.on_turn("haan")
    assert said(await m.on_turn("galat jawab"))[-1] == S0.followups[0]


def test_dont_know_detection():
    assert is_dont_know("pata nahi")
    assert is_dont_know("मुझे नहीं पता।")
    assert not is_dont_know("pata nahi par shayad paudhe dhoop se khana banate hain")
    assert not is_dont_know("glucose")


async def test_finish_now_goes_straight_to_the_report():
    m = VivaMachine(PACK, Counting())
    m.start()
    await m.on_turn("haan")
    await m.on_turn("galat jawab")  # Counting says not_shown: section 1 is not_shown_yet
    actions = m.finish_now()
    assert m.phase == "done"
    assert any(isinstance(a, Finish) for a in actions)
    assert [a.idea_id for a in actions if isinstance(a, SaveGap)] == [S0.id]
    assert "reteach" not in [a.kind for a in actions if isinstance(a, Say)]  # Q4: no re-teach
    assert await m.on_turn("late answer") == []  # nothing runs after the end


async def test_finish_now_twice_is_a_no_op():
    m = VivaMachine(PACK, Counting())
    m.start()
    m.finish_now()
    assert m.finish_now() == []


async def test_every_listen_has_a_turn_limit():
    """#15: the browser counts down on every turn, so the server must enforce one on every turn."""
    m = VivaMachine(PACK, Counting(), "hi", explain_max_secs=90)
    listens = [a for a in m.start() if isinstance(a, Listen)]
    for text in ("haan", "dobara", "ruko", "kuch galat jawab hai yeh"):
        listens += [a for a in await m.on_turn(text) if isinstance(a, Listen)]
    assert len(listens) == 5 and all(a.max_secs for a in listens)
    assert listens[1].max_secs == 90  # the opener
    assert listens[-1].max_secs == FOLLOWUP_MAX_SECS  # the follow-up after a wrong answer
