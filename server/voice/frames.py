"""Masterji's own Pipecat frames."""

from dataclasses import dataclass

from pipecat.frames.frames import ControlFrame, DataFrame


@dataclass
class NudgeFrame(DataFrame):
    """No speech for nudge_secs after tap_start. Turn processor -> engine."""


@dataclass
class TurnLimitFrame(ControlFrame):
    """Engine -> turn processor (pushed upstream): cap the next turn's length."""

    max_secs: float | None = None


@dataclass
class TurnOpenedFrame(DataFrame):
    """Turn processor -> engine: a student turn opened (after VADUserStartedSpeakingFrame)."""

    turn_id: str = ""


@dataclass
class TurnClosedFrame(DataFrame):
    """Turn processor -> engine: the turn closed. Pushed *before* VADUserStoppedSpeakingFrame,
    so a segmented STT's final always reaches the engine after it."""

    turn_id: str = ""
    reason: str = "tap"  # tap | silence | cap


@dataclass
class InterruptedFrame(DataFrame):
    """Turn processor -> engine: the examiner line on the floor was cut by a tap."""

    generation_id: int = 0
    examiner_turn_id: str = ""
