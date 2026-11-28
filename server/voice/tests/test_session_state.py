"""Floor transitions (plan Task 3b sections 1, 2 and 4)."""

from server.voice.state import SessionState


def ready_state() -> SessionState:
    s = SessionState()
    s.examiner_thinking("Taiyaar ho?")
    s.await_student = True
    assert s.on_tts_audio(480)
    s.on_tts_stopped()
    assert s.on_playback_done(s.generation_id)
    return s


def test_allowed_transitions():
    s = SessionState()
    gen = s.examiner_thinking("Namaste")
    assert (s.floor, gen, s.examiner_turn_id) == ("examiner_thinking", 1, "e1")
    s.await_student = True
    assert s.on_tts_audio(480) and s.floor == "examiner_speaking"
    assert s.on_tts_stopped() == (True, False)
    assert s.on_playback_done(gen) and s.floor == "student_ready"
    assert s.next_student_turn_id == "s1"
    assert s.student_listening() and (s.floor, s.student_turn_id) == ("student_listening", "s1")
    assert s.student_finalizing() and s.floor == "student_finalizing"
    s.examiner_thinking("Achha, aur?")
    assert (s.floor, s.generation_id, s.examiner_turn_id) == ("examiner_thinking", 2, "e2")
    s.done()
    assert s.floor == "done"


def test_illegal_transition_is_noop():
    s = SessionState()
    assert not s.student_listening()  # examiner holds the floor
    assert not s.student_finalizing()
    assert not s.examiner_speaking() or s.floor == "examiner_speaking"
    s = ready_state()
    assert not s.examiner_speaking()
    assert s.floor == "student_ready"


def test_double_tap_finish_counts_once():
    s = ready_state()
    assert s.student_listening()
    assert s.student_finalizing()
    assert not s.student_finalizing()


def test_tap_start_ignored_while_listening():
    s = ready_state()
    assert s.student_listening()
    assert not s.student_listening()
    assert s.student_seq == 1


def test_interrupt_records_partial_once_and_reopens_turn():
    s = SessionState()
    gen = s.examiner_thinking("Ek lamba sawaal")
    s.on_tts_audio(480)
    assert s.interrupt() == gen
    assert s.floor == "student_listening" and gen in s.interrupted and s.interrupts == 1
    assert s.interrupt() is None  # already the student's floor
    assert s.on_tts_stopped() == (False, False)  # cut line: no audio_end, no second open


def test_tap_before_any_examiner_line_opens_turn_without_interrupt():
    s = SessionState()
    assert s.open_without_examiner()
    assert s.floor == "student_listening" and s.interrupts == 0
