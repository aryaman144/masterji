"""Playback latch and ack timeout (plan Task 3b section 3)."""

from server.voice.state import ACK_GRACE_SECS, SessionState


def speaking(await_student: bool = True) -> SessionState:
    s = SessionState()
    s.examiner_thinking("Photosynthesis samjhao")
    s.await_student = await_student
    s.on_tts_audio(48000, now=100.0)  # 1 s of 24 kHz s16le
    return s


def test_your_turn_only_after_playback_done():
    s = speaking()
    assert s.on_tts_stopped(now=101.0) == (True, False)
    assert s.floor == "examiner_speaking"
    assert s.on_playback_done(s.generation_id) and s.floor == "student_ready"


def test_stale_playback_done_ignored():
    s = speaking()
    s.on_tts_stopped()
    assert not s.on_playback_done(s.generation_id - 1)
    assert s.floor == "examiner_speaking"


def test_playback_done_latched_until_tts_closes():
    s = speaking()
    assert not s.on_playback_done(s.generation_id)  # browser drained before TTS stopped
    assert s.pending_playback_done == s.generation_id
    assert s.on_tts_stopped() == (True, True)
    assert s.floor == "student_ready"


def test_ack_timeout_opens_turn():
    s = speaking()
    assert s.ack_deadline() is None  # TTS still running
    s.on_tts_stopped(now=101.0)
    assert s.ack_deadline() == 100.0 + 1.0 + ACK_GRACE_SECS
    assert s.student_ready()  # what TtsMarks does once the deadline passes


def test_tts_error_opens_turn_with_caption():
    s = SessionState()
    s.examiner_thinking("Kya hota hai?")
    s.await_student = True
    assert s.student_ready()  # EngineProcessor on a TTS ErrorFrame; the caption was already sent
    assert s.floor == "student_ready"


def test_no_audio_opens_turn_at_once():
    s = SessionState()
    s.examiner_thinking("")
    s.await_student = True
    assert s.on_tts_stopped() == (False, True)


def test_audio_end_sent_once():
    s = speaking()
    assert s.on_tts_stopped() == (True, False)
    assert s.on_tts_stopped() == (False, False)


def test_finish_does_not_open_a_turn():
    s = speaking(await_student=False)
    s.on_tts_stopped()
    assert not s.on_playback_done(s.generation_id)
    assert s.floor == "examiner_speaking"
