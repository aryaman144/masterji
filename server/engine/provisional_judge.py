"""Keyword judge for sample mode until FakeGrader lands (Task 8). Not an LLM.

delay_ms simulates LLM latency for the judge-budget sweep (Task 7).
Returns one verdict per idea, like the real judge (D26); never proposes a follow-up.
"""

import asyncio

from contracts.verdict.verdict import JudgeResult, Verdict
from server.engine.types_provisional import VivaPack


class KeywordJudge:
    def __init__(self, delay_ms: int = 0):
        self.delay_ms = delay_ms

    async def __call__(self, turn_text: str, turn_id: str, pack: VivaPack) -> JudgeResult:
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)
        low = turn_text.lower()
        out = []
        for idea in pack.ideas:
            hits = [t for t in idea.terms if t.lower() in low]
            out.append(
                Verdict(
                    idea_id=idea.id,
                    status="shown" if hits else "not_shown",
                    quote=hits[0] if hits else "",
                    turn_id=turn_id,
                    confidence=0.5,
                )
            )
        return JudgeResult(verdicts=out)
