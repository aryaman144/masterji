from pathlib import Path

import pytest

from contracts.verdict.verdict import FollowUp, JudgeResult
from server.engine.machine import Finish, Listen, SaveGap, Say, SetIdeaStatus, VivaMachine
from server.engine.provisional_judge import KeywordJudge
from server.engine.types_provisional import load_pack_json

PACK = load_pack_json(Path(__file__).parent / "fixtures" / "sample_pack.json")


class CountingJudge(KeywordJudge):
    calls = 0

    async def __call__(self, text, turn_id, pack):
        CountingJudge.calls += 1
        return await super().__call__(text, turn_id, pack)


class ScriptedJudge(KeywordJudge):
    """Keyword verdicts plus a follow-up proposal taken from a queue (D27)."""

    def __init__(self, follow_ups: list[FollowUp | None]):
        super().__init__()
        self.follow_ups = list(follow_ups)

    async def __call__(self, text, turn_id, pack):
        r = await super().__call__(text, turn_id, pack)
        fu = self.follow_ups.pop(0) if self.follow_ups else None
        return JudgeResult(verdicts=r.verdicts, follow_up=fu)


@pytest.fixture
def m():
    CountingJudge.calls = 0
    machine = VivaMachine(PACK, CountingJudge())
    machine.start()
    return machine


def kinds(actions):
    return [a.kind for a in actions if isinstance(a, Say)]


def said(actions):
    return [a.text for a in actions if isinstance(a, Say)]


async def started(judge) -> VivaMachine:
    machine = VivaMachine(PACK, judge)
    machine.start()
    await machine.on_turn("haan")
    return machine


async def test_warm_up_then_explain_with_90s_cap(m):
    actions = await m.on_turn("haan taiyaar hoon")
    assert kinds(actions) == ["explain"]
    assert Listen(max_secs=90.0) in actions
    assert CountingJudge.calls == 0


async def test_followups_capped_at_two(m):
    await m.on_turn("haan")
    asked = 0
    for t in ["kuch nahi pata", "pata nahi", "no idea"]:
        asked += kinds(await m.on_turn(t)).count("followup")
    assert asked == 2
    assert m.phase in ("check", "done")


async def test_repeat_costs_no_followup_and_no_judge(m):
    await m.on_turn("haan")
    before = CountingJudge.calls
    actions = await m.on_turn("phir se")
    assert kinds(actions) == ["repeat"]
    assert m.followups_used == 0 and CountingJudge.calls == before


async def test_not_shown_never_downgrades_shown(m):
    await m.on_turn("haan")
    await m.on_turn("photosynthesis chlorophyll sunlight")
    assert m.statuses["photosynthesis"] == "shown_unaided"
    await m.on_turn("kuch nahi pata")
    assert m.statuses["photosynthesis"] == "shown_unaided"


async def test_full_sample_path_saves_fixed_gap(m):
    script = [
        "haan",
        "Photosynthesis mein plants sunlight aur chlorophyll se khana banate hain",
        "Cells kuch todte hain",
        "pata nahi",
        "Glucose todne se energy aati hai",
    ]
    actions = []
    for t in script:
        actions += await m.on_turn(t)
    assert any(isinstance(a, SetIdeaStatus) and a.idea_id == "photosynthesis" for a in actions)
    assert SaveGap("respiration", True) in actions
    assert isinstance(actions[-1], Finish)
    assert m.statuses["photosynthesis"] == "shown_unaided"
    assert m.statuses["respiration"] == "shown_after_prompt"
    assert CountingJudge.calls == 4  # one per answer turn, none for warm-up


async def test_skip_in_followup_goes_to_reteach(m):
    await m.on_turn("haan")
    await m.on_turn("pata nahi")
    actions = await m.on_turn("baad mein")
    assert kinds(actions) == ["reteach"] and m.phase == "check"


async def test_never_repeats_a_followup():
    machine = await started(KeywordJudge())
    out = []
    for t in ["photosynthesis chlorophyll sunlight", "pata nahi", "pata nahi"]:
        out += said(await machine.on_turn(t))
    followups = [s for s in out if s.endswith("?") and "Respiration mein cells" not in s]
    assert len(followups) == len(set(followups))


async def test_explain_shown_is_unaided(m):
    await m.on_turn("haan")
    actions = await m.on_turn("photosynthesis mein chlorophyll")
    st = [a for a in actions if isinstance(a, SetIdeaStatus) and a.idea_id == "photosynthesis"]
    assert st and st[0].state == "shown_unaided" and st[0].quote
    assert m.statuses["respiration"] == "not_shown_yet"


async def test_followup_target_shown_is_after_prompt(m):
    await m.on_turn("haan")
    await m.on_turn("photosynthesis chlorophyll")
    assert m.gap.id == "respiration"
    await m.on_turn("glucose se energy")
    assert m.statuses["respiration"] == "shown_after_prompt"
    assert m.evidence["respiration"].phase == "followup"


async def test_other_idea_in_followup_is_unaided(m):
    await m.on_turn("haan")
    await m.on_turn("photosynthesis chlorophyll")
    assert m.gap.id == "respiration"
    await m.on_turn("xylem paani le jaata hai")
    assert m.statuses["transport"] == "shown_unaided"
    assert m.statuses["respiration"] == "not_shown_yet"


async def test_judge_followup_used_when_valid():
    machine = await started(
        ScriptedJudge([FollowUp(target_idea_id="transport", question="Xylem kya karta hai?")])
    )
    actions = await machine.on_turn("photosynthesis chlorophyll")
    assert said(actions)[-1] == "Xylem kya karta hai?"
    assert machine.gap.id == "transport" and machine.followups_used == 1


async def test_judge_followup_rejected_when_target_shown():
    fu = FollowUp(target_idea_id="photosynthesis", question="Chlorophyll kahan hota hai?")
    machine = await started(ScriptedJudge([fu]))
    actions = await machine.on_turn("photosynthesis chlorophyll")
    assert said(actions)[-1] == "Cells energy kaise nikalte hain?"  # pack fallback
    assert machine.gap.id == "respiration"


async def test_judge_followup_rejected_when_duplicate():
    q = "Cells energy kaise nikalte hain?"
    fus = [FollowUp(target_idea_id="respiration", question=q)] * 2
    machine = await started(ScriptedJudge(fus))
    assert said(await machine.on_turn("photosynthesis chlorophyll"))[-1] == q
    actions = await machine.on_turn("pata nahi")
    # judge repeats itself; the pack's first question is the same, so the second one is used
    assert said(actions)[-1] == "Glucose ka cells ke andar kya hota hai?"


async def test_pack_followup_when_judge_gives_none():
    machine = await started(ScriptedJudge([None]))
    actions = await machine.on_turn("photosynthesis chlorophyll")
    assert said(actions)[-1] == "Cells energy kaise nikalte hain?"


async def test_judge_followup_counts_toward_cap():
    fus = [
        FollowUp(target_idea_id="respiration", question="Saans lene ka energy se kya rishta hai?"),
        FollowUp(target_idea_id="transport", question="Phloem kahan khana le jaata hai?"),
        FollowUp(target_idea_id="transport", question="Jadein paani kaise leti hain?"),
    ]
    machine = await started(ScriptedJudge(fus))
    k = []
    for t in ["photosynthesis chlorophyll", "pata nahi", "pata nahi"]:
        k += kinds(await machine.on_turn(t))
    assert k.count("followup") == 2 and k[-1] == "reteach"
    assert machine.followups_used == 2
