"""Viva state machine. Pure Python: no Pipecat, no I/O. Owner: Aryaman.

warm_up -> for every section in book order (D30, D32):
    opener (<= 90 s answer) -> up to 2 follow-ups -> next section (D31, D45)
-> save every not-shown section as a gap -> re-teach the first one in book order -> fresh
check question -> done (D48). The report and parent note are Lane B's.

A section is handled exactly as an idea was (D45): one judge call per answer (D39) gives a binary
verdict for the current section; the machine derives the D26 state from the phase. The judge
may propose the next follow-up in the same call (D27); it is used only if it passes
`_valid_follow_up`, else the section's written follow-up is used. Control words, repairs and
the starter cue (D51) never reach the judge.
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from loguru import logger

from contracts.verdict.verdict import (
    IDEA_STATE_RANK,
    SHOWN,
    FollowUp,
    IdeaState,
    JudgeResult,
)
from server.engine.control_words import match_control
from server.engine.lines import LINES
from server.engine.types_provisional import Section, VivaPack

MAX_FOLLOWUPS = 2  # per section (D31)
FOLLOWUP_MAX_SECS = 60.0  # #15: follow-ups, repeats, the greeting and the check get a limit too
MAX_QUESTION_CHARS = 200
MAX_RETEACH_CHARS = 600  # D64: AI re-teach, asked for at most 350 characters
MAX_MISSING_CHARS = 120  # D47
# Word overlap at which a question counts as a repeat. Tuned on live gpt-oss-120b questions
# (30 Nov): a rewording scored 0.62, distinct questions 0.25 to 0.42.
DUPLICATE_JACCARD = 0.55

# A first answer to an opener that only says "I don't know" gets the starter cue (D51).
DONT_KNOW = (
    "pata nahi",
    "pata nahin",
    "nahi pata",
    "nahin pata",
    "maloom nahi",
    "malum nahi",
    "yaad nahi",
    "nahi aata",
    "don't know",
    "dont know",
    "no idea",
    "पता नहीं",
    "नहीं पता",
    "मालूम नहीं",
    "याद नहीं",
)
DONT_KNOW_MAX_WORDS = 5


@dataclass(frozen=True)
class JudgeInput:
    """What one judge call sees (D55): the current section with its own questions and answers,
    every section's state and a one-line list of earlier questions. Earlier answers are not
    included; the machine keeps them only for the end-of-session re-teach."""

    text: str
    turn_id: str
    section: Section
    phase: str  # explain | followup | check
    qa: tuple[tuple[str, str], ...]  # this section's (question, answer) pairs; this answer last
    states: dict[str, IdeaState]
    earlier_questions: tuple[str, ...]
    language: str = "hi"
    followups_left: int = 0  # for this section; 0 means the judge should not propose one
    chapter_title: str = ""


Judge = Callable[[JudgeInput], Awaitable[JudgeResult]]


@dataclass
class Say:
    text: str
    kind: str


@dataclass
class SetIdeaStatus:
    idea_id: str  # carries the section id (D49)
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
    retaught: bool = False  # the one gap re-taught and checked at the end (D48)


@dataclass
class Finish:
    statuses: dict[str, IdeaState] = field(default_factory=dict)


@dataclass
class Evidence:
    quote: str = ""
    turn_id: str = ""
    phase: str = ""
    missing: str = ""


Action = Say | SetIdeaStatus | Listen | SaveGap | Finish


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))  # \w keeps Devanagari letters


def similar(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_dont_know(text: str) -> bool:
    norm = " ".join(re.sub(r"[!?.,;:\"()।॥]", " ", text.lower()).split())
    return len(norm.split()) <= DONT_KNOW_MAX_WORDS and any(p in norm for p in DONT_KNOW)


class VivaMachine:
    def __init__(
        self, pack: VivaPack, judge: Judge, language: str = "hi", explain_max_secs: float = 90.0
    ):
        self.pack = pack
        self.judge = judge
        self.language = language
        self.lines = LINES[language]
        self.explain_max_secs = explain_max_secs
        self.phase = "idle"
        self.section_index = -1  # 0-based into pack.sections; -1 before the first section
        self.section_followups = 0  # follow-ups asked in the current section
        self.followups_used = 0  # across the session (record)
        self.cue_used = False  # starter cue said in the current section
        self.capped = False  # D58: end after the current section
        self.statuses: dict[str, IdeaState] = {s.id: "not_assessed" for s in pack.sections}
        self.evidence: dict[str, Evidence] = {s.id: Evidence() for s in pack.sections}
        self.gap: Section | None = None  # the section re-taught at the end
        self._sections = {s.id: s for s in pack.sections}
        self._last_say: Say | None = None
        self._turns = 0
        self._asked: dict[str, int] = {}  # pack follow-up index used per section
        self._questions: list[str] = []  # every question asked this session (duplicate check)
        self._qa: dict[str, list[list[str]]] = {}  # per section: [question, answer] pairs
        self._question = ""  # the question the student is answering now
        self._openers: dict[str, str] = {}  # AI-written openers that passed the checks (D33)
        self._reteach: dict[str, str] = {}  # AI-written re-teach in the talk language (D64)

    # ---- helpers -------------------------------------------------------------------
    @property
    def section(self) -> Section | None:
        if 0 <= self.section_index < len(self.pack.sections):
            return self.pack.sections[self.section_index]
        return None

    def _listen(self) -> Listen:
        """Every turn has a limit (#15): the opener's is explain_max_secs, the rest 60 s."""
        secs = self.explain_max_secs if self.phase == "explain" else FOLLOWUP_MAX_SECS
        return Listen(max_secs=secs)

    def _say(self, text: str, kind: str) -> Say:
        self._last_say = Say(text, kind)
        return self._last_say

    def _line(self, key: str, **fmt) -> str:
        return self.lines[key].format(title=self.pack.title, **fmt)

    def _ask_question(self, question: str) -> None:
        self._question = question
        self._questions.append(question)

    def _derive(self, shown: bool) -> IdeaState:
        if not shown:
            return "not_shown_yet"
        prompted = self.phase in ("followup", "check") or self.cue_used
        return "shown_after_prompt" if prompted else "shown_unaided"

    def _set(self, sid: str, new: IdeaState, quote: str, turn_id: str) -> list[Action]:
        if IDEA_STATE_RANK[new] <= IDEA_STATE_RANK[self.statuses[sid]]:
            return []
        self.statuses[sid] = new
        quote = quote if new in SHOWN else ""
        missing = self.evidence[sid].missing
        self.evidence[sid] = Evidence(quote, turn_id, self.phase, missing)
        return [SetIdeaStatus(sid, new, quote, turn_id)]

    def _apply(self, result: JudgeResult, section: Section) -> list[Action]:
        """Only the verdict for the section being asked about counts (D45)."""
        for v in result.verdicts:
            if v.idea_id != section.id:
                continue
            if v.status == "not_shown" and v.missing.strip():
                self.evidence[section.id].missing = v.missing.strip()[:MAX_MISSING_CHARS]
            return self._set(section.id, self._derive(v.status == "shown"), v.quote, v.turn_id)
        return []

    def _is_duplicate(self, question: str) -> bool:
        return any(similar(question, q) >= DUPLICATE_JACCARD for q in self._questions)

    def _valid_follow_up(self, fu: FollowUp | None, section: Section) -> bool:
        if fu is None or self.section_followups >= MAX_FOLLOWUPS:
            return False
        if fu.target_idea_id != section.id:
            return False
        q = fu.question.strip()
        return 0 < len(q) <= MAX_QUESTION_CHARS and not self._is_duplicate(q)

    def _pack_follow_up(self, section: Section) -> str | None:
        n = self._asked.get(section.id, 0)
        while n < len(section.followups):
            q = section.followups[n]
            n += 1
            if not self._is_duplicate(q):
                self._asked[section.id] = n
                return q
        self._asked[section.id] = n
        return None

    # ---- flow ----------------------------------------------------------------------
    def start(self) -> list[Action]:
        self.phase = "warm_up"
        return [self._say(self._line("greeting"), "greeting"), self._listen()]

    def nudge(self) -> list[Action]:
        """Spoken inside an open turn after a silence. On the opener, the first nudge is the
        section's starter cue (D51): 0 follow-ups, a later 'shown' counts as after a prompt."""
        s = self.section
        if self.phase == "explain" and s is not None and not self.cue_used:
            self.cue_used = True
            return [Say(s.starter_cue, "cue")]
        return [Say(self.lines["nudge"], "nudge")]

    def stop_after_section(self) -> None:
        """D58: the session cap was hit; finish the current section, then end."""
        self.capped = True

    def finish_now(self) -> list[Action]:
        """#6 (Q4): end at once. No re-teach; gaps so far are saved; the report follows."""
        if self.phase == "done":
            return []
        self.capped = True
        self.phase = "done"
        self.section_index = len(self.pack.sections)
        out: list[Action] = [SaveGap(s.id, False) for s in self._gaps()]
        return out + [self._say(self._line("closing"), "closing"), Finish(dict(self.statuses))]

    # ---- AI-written openers (D33, D39: prefetched off the critical path) -----------
    def upcoming_section(self) -> Section | None:
        """The next section to open: its opener can be written now."""
        nxt = 0 if self.phase in ("idle", "warm_up") else self.section_index + 1
        return self.pack.sections[nxt] if 0 <= nxt < len(self.pack.sections) else None

    @property
    def asked_questions(self) -> list[str]:
        return list(self._questions)

    def offer_opener(self, section_id: str, text: str | None) -> bool:
        """Keep an AI-written opener if it passes the D27 checks; else the pack's is used."""
        q = (text or "").strip()
        ok = (
            section_id in self._sections
            and 0 < len(q) <= MAX_QUESTION_CHARS
            and not self._is_duplicate(q)
            and (self.language != "hi" or re.search(r"[\u0900-\u097F]", q) is not None)
        )
        if ok:
            self._openers[section_id] = q
        return ok

    # ---- AI-written re-teach (D64, D64a: prefetched once the first gap is known) ----------
    def upcoming_reteach(self) -> Section | None:
        """The section the end-of-session re-teach will cover (the first gap), while it is
        still ahead."""
        if self.phase in ("check", "done"):
            return None
        gaps = self._gaps()
        return gaps[0] if gaps else None

    def offer_reteach(self, section_id: str, text: str | None) -> bool:
        t = (text or "").strip()
        ok = (
            section_id in self._sections
            and 0 < len(t) <= MAX_RETEACH_CHARS
            and (self.language != "hi" or re.search(r"[\u0900-\u097F]", t) is not None)
        )
        if ok:
            self._reteach[section_id] = t
        return ok

    def _open_section(self, index: int, lead: str = "") -> list[Action]:
        self.section_index = index
        self.section_followups = 0
        self.cue_used = False
        self.phase = "explain"
        s = self.pack.sections[index]
        opener = self._openers.get(s.id) or s.opener
        if self._is_duplicate(opener):
            opener = s.opener
        self._ask_question(opener)
        line = self._line("section", number=s.number, section=s.title, opener=opener)
        text = f"{lead} {line}".strip()
        return [self._say(text, "explain"), self._listen()]

    def _end_section(self, shown: bool) -> list[Action]:
        nxt = self.section_index + 1
        if self.capped or nxt >= len(self.pack.sections):
            return self._end_session()
        return self._open_section(nxt, self._line("next_shown" if shown else "next_open"))

    def _gaps(self) -> list[Section]:
        return [s for s in self.pack.sections if self.statuses[s.id] == "not_shown_yet"]

    def _end_session(self) -> list[Action]:
        """D48: every not-shown section is a gap; re-teach the first one in book order."""
        self.section_index = len(self.pack.sections)
        gaps = self._gaps()
        if not gaps:
            self.phase = "done"
            line = self._line("all_covered") if not self.capped else self._line("closing")
            return [self._say(line, "closing"), Finish(dict(self.statuses))]
        body = self._reteach.get(gaps[0].id) or gaps[0].reteach
        if not body:
            # D64: no re-teach in the talk language (AI failed, Hindi book text). The gaps are
            # still saved and shown in the report; nothing is read aloud in the wrong language.
            self.phase = "done"
            out: list[Action] = [SaveGap(s.id, False) for s in gaps]
            return out + [self._say(self._line("closing"), "closing"), Finish(dict(self.statuses))]
        self.gap = gaps[0]
        self.phase = "check"
        self._ask_question(self.gap.check_question)
        intro = self._line("reteach", section=self.gap.title)
        text = f"{intro} {body} {self.gap.check_question}"
        return [self._say(text, "reteach"), self._listen()]

    def _finish_check(self, fixed: bool) -> list[Action]:
        self.phase = "done"
        assert self.gap is not None
        out: list[Action] = [
            SaveGap(s.id, fixed if s is self.gap else False, retaught=s is self.gap)
            for s in self._gaps_with_retaught()
        ]
        return out + [self._say(self._line("closing"), "closing"), Finish(dict(self.statuses))]

    def _gaps_with_retaught(self) -> list[Section]:
        """Gaps in book order; the re-taught one stays a gap row even when the check landed."""
        assert self.gap is not None
        return [
            s for s in self.pack.sections if s is self.gap or self.statuses[s.id] == "not_shown_yet"
        ]

    def _judge_input(self, text: str, turn_id: str, section: Section) -> JudgeInput:
        qa = tuple((q, a) for q, a in self._qa.get(section.id, []))
        earlier = tuple(q for q in self._questions if not self._in_section(q, section))
        return JudgeInput(
            text=text,
            turn_id=turn_id,
            section=section,
            phase=self.phase,
            qa=qa,
            states=dict(self.statuses),
            earlier_questions=earlier,
            language=self.language,
            followups_left=0 if self.phase == "check" else MAX_FOLLOWUPS - self.section_followups,
            chapter_title=self.pack.title,
        )

    def _in_section(self, question: str, section: Section) -> bool:
        return any(q == question for q, _ in self._qa.get(section.id, []))

    async def on_turn(self, text: str, turn_id: str | None = None) -> list[Action]:
        if self.phase == "done":
            return []  # #6: nothing runs after the end
        control = match_control(text)
        if control == "repeat" and self._last_say:
            return [Say(self._last_say.text, "repeat"), self._listen()]
        if control == "wait":
            return [Say(self.lines["wait"], "wait"), self._listen()]
        if self.phase == "warm_up":
            return self._open_section(0)
        section = self.gap if self.phase == "check" else self.section
        if section is None:
            return []
        if control == "skip":
            if self.phase == "check":
                return self._finish_check(fixed=False)
            out = self._set(section.id, "not_shown_yet", "", turn_id or "")
            return out + self._end_section(shown=False)
        first_answer = self.phase == "explain" and not self._qa.get(section.id)
        if first_answer and not self.cue_used and is_dont_know(text):
            self.cue_used = True
            return [self._say(section.starter_cue, "cue"), self._listen()]
        self._turns += 1
        tid = turn_id or f"t{self._turns}"
        self._qa.setdefault(section.id, []).append([self._question, text])
        result = await self.judge(self._judge_input(text, tid, section))
        if self.phase == "done":
            return []  # the student finished while the judge was running
        actions = self._apply(result, section)
        shown = self.statuses[section.id] in SHOWN
        if self.phase == "check":
            return actions + self._finish_check(fixed=shown)
        if shown:
            return actions + self._end_section(shown=True)
        if self._valid_follow_up(result.follow_up, section):
            return actions + self._follow_up(result.follow_up.question.strip())
        if result.follow_up is not None:
            q = result.follow_up.question.strip()
            why = "repeat" if self._is_duplicate(q) else f"{len(q)} chars or wrong target"
            logger.info(f"judge follow-up rejected ({why}); the pack's is used")
        if self.section_followups < MAX_FOLLOWUPS:
            q = self._pack_follow_up(section)
            if q is not None:
                return actions + self._follow_up(q)
        return actions + self._end_section(shown=False)

    def _follow_up(self, question: str) -> list[Action]:
        self.section_followups += 1
        self.followups_used += 1
        self.phase = "followup"
        self._ask_question(question)
        return [self._say(question, "followup"), self._listen()]

    # ---- resume (D18) -----------------------------------------------------------------
    def snapshot(self) -> dict:
        """Everything needed to continue this viva after a reconnect; JSON-serialisable."""
        return {
            "phase": self.phase,
            "section_index": self.section_index,
            "section_followups": self.section_followups,
            "followups_used": self.followups_used,
            "cue_used": self.cue_used,
            "capped": self.capped,
            "statuses": dict(self.statuses),
            "evidence": {
                k: [e.quote, e.turn_id, e.phase, e.missing] for k, e in self.evidence.items()
            },
            "gap": self.gap.id if self.gap else None,
            "last_say": [self._last_say.text, self._last_say.kind] if self._last_say else None,
            "turns": self._turns,
            "asked": dict(self._asked),
            "questions": list(self._questions),
            "qa": {k: [list(p) for p in v] for k, v in self._qa.items()},
            "question": self._question,
            "openers": dict(self._openers),
            "reteach": dict(self._reteach),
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
        m.section_index = snap.get("section_index", -1)
        m.section_followups = snap.get("section_followups", 0)
        m.followups_used = snap["followups_used"]
        m.cue_used = snap.get("cue_used", False)
        m.capped = snap.get("capped", False)
        m.statuses.update({k: v for k, v in snap["statuses"].items() if k in m.statuses})
        for k, ev in snap["evidence"].items():
            if k in m.evidence:
                m.evidence[k] = Evidence(*ev)
        m.gap = m._sections.get(snap["gap"]) if snap["gap"] else None
        m._last_say = Say(*snap["last_say"]) if snap["last_say"] else None
        m._turns = snap["turns"]
        m._asked = dict(snap["asked"])
        m._questions = list(snap["questions"])
        m._qa = {k: [list(p) for p in v] for k, v in snap.get("qa", {}).items()}
        m._question = snap.get("question", "")
        m._openers = dict(snap.get("openers", {}))
        m._reteach = dict(snap.get("reteach", {}))
        return m

    @property
    def last_say(self) -> Say | None:
        return self._last_say
