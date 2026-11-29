"""FakeGrader: recorded judge verdicts for keyless (sample) mode (D57). Owner: Aryaman.

Replaces the keyword judge, which needed term lists and was more lenient than D54. Verdicts are
recorded per answer of the sample session (server/voice/sample_script.py); any other answer is
judged not shown, so a keyless live session still walks every section with its written
follow-ups. delay_ms simulates LLM time for the judge-budget sweep (Task 7).
"""

import asyncio
import re
from dataclasses import dataclass

from contracts.verdict.verdict import FollowUp, JudgeResult, Verdict
from server.engine.machine import JudgeInput


@dataclass(frozen=True)
class Recorded:
    shown: bool
    quote: str = ""
    follow_up: str = ""  # the judge's own next question (D27); "" = let the pack decide
    missing: str = ""  # D47 note when not shown


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[!?.,;:\"()।॥]", " ", text.lower()).split())


SAMPLE_VERDICTS: dict[str, Recorded] = {
    _norm(k): v
    for k, v in {
        "Poshan mein hare paudhe prakash sanshleshan se khana banate hain, sunlight, paani aur "
        "carbon dioxide se glucose, aur chlorophyll light absorb karta hai": Recorded(
            True, "prakash sanshleshan se khana banate hain"
        ),
        "Cells kuch todte hain": Recorded(
            False,
            follow_up="कोशिकाएँ किस चीज़ को तोड़ती हैं, और उससे क्या मिलता है?",
            missing="ग्लूकोज़ टूटकर ऊर्जा देता है, ऑक्सीजन के साथ और बिना",
        ),
        "Glucose oxygen ke saath tootkar energy deta hai, wo ATP mein jama hoti hai": Recorded(
            True, "Glucose oxygen ke saath tootkar energy deta hai"
        ),
        "Paani upar jaata hai": Recorded(False, missing="जाइलम पानी, फ्लोएम भोजन ले जाता है"),
        "Jadon se": Recorded(False, missing="जाइलम और फ्लोएम का काम"),
        "Phloem patti ka bana khana poore paudhe tak le jaata hai": Recorded(
            True, "Phloem patti ka bana khana poore paudhe tak le jaata hai"
        ),
    }.items()
}


class FakeGrader:
    def __init__(self, delay_ms: int = 0, verdicts: dict[str, Recorded] | None = None):
        self.delay_ms = delay_ms
        self.verdicts = SAMPLE_VERDICTS if verdicts is None else verdicts
        self.calls: list[JudgeInput] = []

    async def __call__(self, inp: JudgeInput) -> JudgeResult:
        self.calls.append(inp)
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)
        r = self.verdicts.get(_norm(inp.text), Recorded(False))
        verdict = Verdict(
            idea_id=inp.section.id,
            status="shown" if r.shown else "not_shown",
            quote=r.quote if r.shown else "",
            turn_id=inp.turn_id,
            confidence=0.9,
            missing="" if r.shown else r.missing,
        )
        fu = FollowUp(target_idea_id=inp.section.id, question=r.follow_up) if r.follow_up else None
        return JudgeResult(verdicts=[verdict], follow_up=fu)
