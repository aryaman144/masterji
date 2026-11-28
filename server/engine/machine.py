"""Viva state machine. Pure Python: no Pipecat, no I/O. Owner: Aryaman.

warm_up -> explain (<= 90 s) -> up to 2 follow-ups on open ideas -> re-teach the gap
-> fresh check question -> save the gap -> done (report + parent note are Lane B's).
One judge call per answer turn; control words never reach the judge.

D26: the judge says shown / not_shown; this machine derives the idea state from the phase
and the follow-up target. D27: the judge may propose the next follow-up in the same call;
it is used only if it passes `_valid_follow_up`, else the pack's written follow-up is used.
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from contracts.verdict.verdict import (
    IDEA_STATE_RANK,
    SHOWN,
    FollowUp,
    IdeaState,
    JudgeResult,
    Verdict,
)
from server.engine.control_words import match_control
from server.engine.lines import LINES
from server.engine.types_provisional import Idea, VivaPack

Judge = Callable[[str, str, VivaPack], Awaitable[JudgeResult]]
MAX_FOLLOWUPS = 2
MAX_QUESTION_CHARS = 200
DUPLICATE_JACCARD = 0.84


@dataclass
class Say:
    text: str
    kind: str


@dataclass
class SetIdeaStatus:
    idea_id: str
    state: IdeaState
    quote: str
    turn_id: str = ""


@dataclass
class Listen:
    max_secs: float | None = None


@dataclass
class SaveGap:
    idea_id: str
    fixed: bool


@dataclass
class Finish:
    statuses: dict[str, IdeaState] = field(default_factory=dict)


@dataclass
class Evidence:
    quote: str = ""
    turn_id: str = ""
    phase: str = ""


Action = Say | SetIdeaStatus | Listen | SaveGap | Finish


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))  # \w keeps Devanagari letters


def similar(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


class VivaMachine:
    def __init__(
        self, pack: VivaPack, judge: Judge, language: str = "hi", explain_max_secs: float = 90.0
    ):
        self.pack = pack
        self.judge = judge
        self.lines = LINES[language]
        self.explain_max_secs = explain_max_secs
        self.phase = "idle"
        self.followups_used = 0
        self.statuses: dict[str, IdeaState] = {i.id: "not_assessed" for i in pack.ideas}
        self.evidence: dict[str, Evidence] = {i.id: Evidence() for i in pack.ideas}
        self.gap: Idea | None = None
        self._ideas = {i.id: i for i in pack.ideas}
        self._last_say: Say | None = None
        self._turns = 0
        self._asked: dict[str, int] = {}  # pack follow-up index used per idea
        self._questions: list[str] = []  # every follow-up asked this session

    def _say(self, key_or_text: str, kind: str, **fmt) -> Say:
        text = self.lines.get(key_or_text, key_or_text).format(title=self.pack.title, **fmt)
        self._last_say = Say(text, kind)
        return self._last_say

    def start(self) -> list[Action]:
        self.phase = "warm_up"
        return [self._say("greeting", "greeting"), Listen()]

    def nudge(self) -> list[Action]:
        return [Say(self.lines["nudge"], "nudge")]

    def _open_ideas(self) -> list[Idea]:
        return [i for i in self.pack.ideas if self.statuses[i.id] not in SHOWN]

    def _heaviest_gap(self) -> Idea | None:
        return max(self._open_ideas(), key=lambda i: i.weight, default=None)

    def _derive(self, v: Verdict) -> IdeaState:
        if v.status == "not_shown":
            return "not_shown_yet"
        prompted = self.phase in ("followup", "check") and self.gap is not None
        if prompted and v.idea_id == self.gap.id:
            return "shown_after_prompt"
        return "shown_unaided"

    def _apply(self, result: JudgeResult) -> list[Action]:
        out: list[Action] = []
        for v in result.verdicts:
            if v.idea_id not in self.statuses:
                continue
            new = self._derive(v)
            if IDEA_STATE_RANK[new] > IDEA_STATE_RANK[self.statuses[v.idea_id]]:
                self.statuses[v.idea_id] = new
                quote = v.quote if new in SHOWN else ""
                self.evidence[v.idea_id] = Evidence(quote, v.turn_id, self.phase)
                out.append(SetIdeaStatus(v.idea_id, new, quote, v.turn_id))
        return out

    def _is_duplicate(self, question: str) -> bool:
        return any(similar(question, q) >= DUPLICATE_JACCARD for q in self._questions)

    def _valid_follow_up(self, fu: FollowUp | None) -> bool:
        if fu is None or self.followups_used >= MAX_FOLLOWUPS:
            return False
        if fu.target_idea_id not in self._ideas or self.statuses[fu.target_idea_id] in SHOWN:
            return False
        q = fu.question.strip()
        return 0 < len(q) <= MAX_QUESTION_CHARS and not self._is_duplicate(q)

    def _ask(self, idea: Idea, question: str) -> list[Action]:
        self.gap = idea
        self.followups_used += 1
        self._questions.append(question)
        self.phase = "followup"
        return [self._say(question, "followup"), Listen()]

    def _pack_follow_up(self, gap: Idea) -> str | None:
        n = self._asked.get(gap.id, 0)
        while n < len(gap.followups):
            q = gap.followups[n]
            n += 1
            if not self._is_duplicate(q):
                self._asked[gap.id] = n
                return q
        self._asked[gap.id] = n
        return None

    def _next_after_answer(self, result: JudgeResult | None = None) -> list[Action]:
        gap = self._heaviest_gap()
        if gap is None:
            self.phase = "done"
            return [self._say("all_covered", "closing"), Finish(dict(self.statuses))]
        if result is not None and self._valid_follow_up(result.follow_up):
            fu = result.follow_up
            return self._ask(self._ideas[fu.target_idea_id], fu.question.strip())
        if self.followups_used < MAX_FOLLOWUPS:
            q = self._pack_follow_up(gap)
            if q is not None:
                return self._ask(gap, q)
        return self._reteach(gap)

    def _reteach(self, gap: Idea) -> list[Action]:
        self.gap = gap
        self.phase = "check"
        return [self._say(f"{gap.reteach} {gap.check_question}", "reteach"), Listen()]

    async def on_turn(self, text: str, turn_id: str | None = None) -> list[Action]:
        control = match_control(text)
        if control == "repeat" and self._last_say:
            return [Say(self._last_say.text, "repeat"), Listen()]
        if control == "wait":
            return [Say(self.lines["wait"], "wait"), Listen()]
        if self.phase == "warm_up":
            self.phase = "explain"
            return [self._say("explain", "explain"), Listen(max_secs=self.explain_max_secs)]
        if control == "skip":
            if self.phase in ("explain", "followup"):
                gap = self._heaviest_gap()
                if gap is None:
                    return self._next_after_answer()
                return self._reteach(gap)
            if self.phase == "check":
                return self._finish_check(fixed=False)
        self._turns += 1
        result = await self.judge(text, turn_id or f"t{self._turns}", self.pack)
        actions = self._apply(result)
        if self.phase in ("explain", "followup"):
            return actions + self._next_after_answer(result)
        if self.phase == "check":
            fixed = self.gap is not None and self.statuses[self.gap.id] in SHOWN
            return actions + self._finish_check(fixed)
        return actions

    # ---- resume (D18) -----------------------------------------------------------------
    def snapshot(self) -> dict:
        """Everything needed to continue this viva after a reconnect; JSON-serialisable."""
        return {
            "phase": self.phase,
            "followups_used": self.followups_used,
            "statuses": dict(self.statuses),
            "evidence": {k: [e.quote, e.turn_id, e.phase] for k, e in self.evidence.items()},
            "gap": self.gap.id if self.gap else None,
            "last_say": [self._last_say.text, self._last_say.kind] if self._last_say else None,
            "turns": self._turns,
            "asked": dict(self._asked),
            "questions": list(self._questions),
        }

    @classmethod
    def restore(
        cls,
        pack: VivaPack,
        judge: Judge,
        snap: dict,
        language: str = "hi",
        explain_max_secs: float = 90.0,
    ) -> "VivaMachine":
        m = cls(pack, judge, language, explain_max_secs)
        m.phase = snap["phase"]
        m.followups_used = snap["followups_used"]
        m.statuses.update({k: v for k, v in snap["statuses"].items() if k in m.statuses})
        for k, (q, t, ph) in snap["evidence"].items():
            if k in m.evidence:
                m.evidence[k] = Evidence(q, t, ph)
        m.gap = m._ideas.get(snap["gap"]) if snap["gap"] else None
        m._last_say = Say(*snap["last_say"]) if snap["last_say"] else None
        m._turns = snap["turns"]
        m._asked = dict(snap["asked"])
        m._questions = list(snap["questions"])
        return m

    @property
    def last_say(self) -> Say | None:
        return self._last_say

    def _finish_check(self, fixed: bool) -> list[Action]:
        self.phase = "done"
        assert self.gap is not None
        return [
            SaveGap(self.gap.id, fixed),
            self._say("closing", "closing"),
            Finish(dict(self.statuses)),
        ]
