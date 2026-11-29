"""Machine rules that do not depend on the section loop (control words, D27 checks, D51 cue
detection). The section loop itself is in test_sections.py."""

from pathlib import Path

from contracts.verdict.verdict import FollowUp, JudgeResult, Verdict
from server.engine.lines import LINES
from server.engine.machine import (
    MAX_QUESTION_CHARS,
    JudgeInput,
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
