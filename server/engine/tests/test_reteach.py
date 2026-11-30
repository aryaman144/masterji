"""D64: AI re-teach when offered, the pack's when present, else no re-teach (gaps still saved)."""

import dataclasses
from pathlib import Path

from server.engine.machine import Finish, SaveGap, Say, VivaMachine
from server.engine.tests.test_sections import Scripted  # empty queue = every answer not shown
from server.engine.types_provisional import load_pack_json

PACK = load_pack_json(Path(__file__).parent / "fixtures" / "sample_pack.json")
NO_RETEACH = dataclasses.replace(
    PACK, sections=tuple(dataclasses.replace(s, reteach="") for s in PACK.sections)
)


async def started(pack) -> VivaMachine:
    m = VivaMachine(pack, Scripted())
    m.start()
    await m.on_turn("haan")  # warm-up
    return m


async def until_first_gap(m: VivaMachine) -> None:
    first = m.pack.sections[0].id
    for _ in range(10):
        if m.statuses[first] == "not_shown_yet":
            return
        await m.on_turn("galat jawab")
    raise AssertionError("first section never became a gap")


async def run_to_end(m: VivaMachine) -> list:
    out = []
    for _ in range(40):
        actions = await m.on_turn("galat jawab")
        out += actions
        if any(isinstance(a, Finish) for a in actions) or m.phase == "check":
            break
    return out


async def test_offered_reteach_is_spoken():
    m = await started(NO_RETEACH)
    assert m.upcoming_reteach() is None
    await until_first_gap(m)
    first = m.upcoming_reteach()
    assert first is NO_RETEACH.sections[0]
    assert m.offer_reteach(first.id, "पौधे पर्णहरित से सूर्य का प्रकाश लेकर भोजन बनाते हैं।")
    actions = await run_to_end(m)
    reteach = [a for a in actions if isinstance(a, Say) and a.kind == "reteach"]
    assert reteach and "पर्णहरित से सूर्य" in reteach[0].text


async def test_no_text_means_no_reteach_but_gaps_saved():
    m = await started(NO_RETEACH)
    actions = await run_to_end(m)
    assert not [a for a in actions if isinstance(a, Say) and a.kind == "reteach"]
    gaps = [a for a in actions if isinstance(a, SaveGap)]
    assert gaps and not any(g.retaught for g in gaps)
    assert isinstance(actions[-1], Finish)
