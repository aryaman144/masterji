"""Per-session state shared by the turn processor, engine processor, TTS marks and serializer.
Owner: Aryaman. Pure Python, so every transition is unit-tested without Pipecat (plan Task 3b).

Two layers: the *floor* (who may talk, here) and the *viva phase* (VivaMachine.phase).
Every transition is one method that sets all related fields at once; a call that is not
allowed from the current floor returns False and changes nothing. That is what makes a
double tap, a stale ack or a late transcript harmless.
"""

import time
from dataclasses import dataclass, field
from typing import Literal

Floor = Literal[
    "examiner_thinking",
    "examiner_speaking",
    "student_ready",
    "student_listening",
    "student_finalizing",
    "done",
]
EXAMINER = ("examiner_thinking", "examiner_speaking")
ACK_GRACE_SECS = 2.0
BYTES_PER_SEC_OUT = 24000 * 2  # examiner audio, 24 kHz s16le


@dataclass
class GenerationTrack:
    """One examiner utterance."""

    examiner_turn_id: str
    text: str
    sent_chunks: int = 0
    sent_bytes: int = 0
    closed: bool = False  # TTS stopped for this generation
    audio_end_sent: bool = False  # D16: audio_end goes out exactly once
    first_audio_at: float | None = None
    closed_at: float | None = None

    @property
    def audio_secs(self) -> float:
        return self.sent_bytes / BYTES_PER_SEC_OUT


@dataclass
class SessionState:
    session_id: str = ""
    student_id: str = ""
    chapter_id: str = ""
    talk_language: str = "hi"
    floor: Floor = "examiner_thinking"
    phase: str = "idle"  # mirror of VivaMachine.phase, for State events
    section_index: int = 0  # 1-based current section for State events; 0 before the first
    generation_id: int = 0  # bumps on every examiner utterance
    examiner_turn_id: str = ""  # "e1", "e2", ...
    student_turn_id: str = ""  # "s1", "s2", ... (open or last)
    student_seq: int = 0
    examiner_seq: int = 0
    interrupted: set[int] = field(default_factory=set)
    interrupts: int = 0  # bumps on every interrupt; the engine drops replies it overtook
    generations: dict[int, GenerationTrack] = field(default_factory=dict)
    pending_playback_done: int | None = None  # latched ack
    await_student: bool = False  # the engine's last action list ended with Listen
    stt_recovery: list[str] = field(default_factory=list)  # reasons during the open turn
    max_turn_secs: float | None = None
    turn_end_at: float | None = None
    audio_lost_used: bool = False  # the one audio_lost repair this session is spent

    # ---- examiner side -------------------------------------------------------------
    def examiner_thinking(self, text: str) -> int:
        """A new examiner utterance starts; returns its generation id."""
        self.generation_id += 1
        self.examiner_seq += 1
        self.examiner_turn_id = f"e{self.examiner_seq}"
        self.generations[self.generation_id] = GenerationTrack(self.examiner_turn_id, text)
        self.pending_playback_done = None
        self.floor = "examiner_thinking"
        return self.generation_id

    def examiner_speaking(self) -> bool:
        if self.floor != "examiner_thinking":
            return False
        self.floor = "examiner_speaking"
        return True

    @property
    def track(self) -> GenerationTrack | None:
        return self.generations.get(self.generation_id)

    def on_tts_audio(self, nbytes: int, now: float | None = None) -> bool:
        """Count one audio chunk of the current generation. True on its first chunk."""
        t = self.track
        if t is None or self.generation_id in self.interrupted:
            return False
        t.sent_chunks += 1
        t.sent_bytes += nbytes
        if t.first_audio_at is None:
            t.first_audio_at = now if now is not None else time.monotonic()
            self.examiner_speaking()
            return True
        return False

    def on_tts_stopped(self, now: float | None = None) -> tuple[bool, bool]:
        """TTS finished the current generation. Returns (send_audio_end, open_student_turn).
        No audio at all, or an ack that arrived early (latched), opens the turn right away."""
        t = self.track
        if t is None or t.closed:
            return False, False
        t.closed = True
        t.closed_at = now if now is not None else time.monotonic()
        if self.generation_id in self.interrupted:
            return False, False  # the browser already dropped this line
        send_end = t.sent_chunks > 0 and not t.audio_end_sent
        if send_end:
            t.audio_end_sent = True
        latched = self.pending_playback_done == self.generation_id
        no_audio = t.sent_chunks == 0
        opened = (latched or no_audio) and self.student_ready()
        return send_end, opened

    def on_playback_done(self, generation_id: int) -> bool:
        """Browser finished playing a generation. True when the student turn opened."""
        if generation_id != self.generation_id or self.floor not in EXAMINER:
            return False  # stale or duplicate ack
        t = self.track
        if t is not None and not t.closed:
            self.pending_playback_done = generation_id  # consumed in on_tts_stopped
            return False
        return self.student_ready()

    def ack_deadline(self) -> float | None:
        """Monotonic time after which a missing playback_done no longer blocks the student."""
        t = self.track
        if t is None or not t.closed or t.first_audio_at is None:
            return None
        return t.first_audio_at + t.audio_secs + ACK_GRACE_SECS

    # ---- student side --------------------------------------------------------------
    def student_ready(self) -> bool:
        if self.floor not in EXAMINER or not self.await_student:
            return False
        self.floor = "student_ready"
        self.pending_playback_done = None
        self.stt_recovery.clear()
        return True

    @property
    def next_student_turn_id(self) -> str:
        return f"s{self.student_seq + 1}"

    def student_listening(self) -> bool:
        if self.floor != "student_ready":
            return False
        self.student_seq += 1
        self.student_turn_id = f"s{self.student_seq}"
        self.stt_recovery.clear()
        self.floor = "student_listening"
        return True

    def student_finalizing(self, now: float | None = None) -> bool:
        if self.floor != "student_listening":
            return False
        self.turn_end_at = now if now is not None else time.monotonic()
        self.floor = "student_finalizing"
        return True

    def interrupt(self) -> int | None:
        """Tap while the examiner holds the floor (D7). Returns the cut generation id."""
        if self.floor not in EXAMINER:
            return None
        cut = self.generation_id
        self.interrupted.add(cut)
        self.interrupts += 1
        self.pending_playback_done = None
        self.await_student = True  # the student takes the floor whatever the engine planned
        self.floor = "student_ready"
        self.student_listening()
        return cut

    def open_without_examiner(self) -> bool:
        """A tap before any examiner line (no generation yet): just open the turn."""
        if self.floor not in EXAMINER or self.track is not None:
            return False
        self.await_student = True
        self.floor = "student_ready"
        return self.student_listening()

    def note_stt_recovery(self, reason: str) -> None:
        if self.floor == "student_listening":
            self.stt_recovery.append(reason)

    def done(self) -> None:
        self.floor = "done"
        self.await_student = False


def state_event(s: SessionState) -> dict:
    """The State event for the current floor; your_turn only once the student may talk."""
    from contracts.ws_events.ws_events import State

    ready = s.floor == "student_ready"
    return State(
        phase=s.phase,
        listening=s.floor == "student_listening",
        your_turn=ready,
        floor=s.floor,
        turn_id=s.next_student_turn_id if ready else s.student_turn_id,
        section_index=s.section_index,
        max_secs=s.max_turn_secs,
    ).model_dump()
