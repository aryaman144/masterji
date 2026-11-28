"""Masterji's own Pipecat frames."""

from dataclasses import dataclass

from pipecat.frames.frames import ControlFrame, DataFrame, SystemFrame


@dataclass
class NudgeFrame(DataFrame):
    """No speech for nudge_secs after tap_start. Turn processor -> engine."""


@dataclass
class TurnLimitFrame(ControlFrame):
    """Engine -> turn processor (pushed upstream): cap the next turn's length."""

    max_secs: float | None = None


@dataclass
class TurnOpenedFrame(SystemFrame):
    """Turn processor -> engine: a student turn opened (after VADUserStartedSpeakingFrame)."""

    turn_id: str = ""


@dataclass
class TurnClosedFrame(SystemFrame):
    """Turn processor -> engine: the turn closed. A SystemFrame pushed *before*
    VADUserStoppedSpeakingFrame (also a SystemFrame), so it cannot be overtaken and a segmented
    STT's final (a data frame) always reaches the engine after it. As a DataFrame it was
    overtaken, and every turn waited the full STT flush timeout."""

    turn_id: str = ""
    reason: str = "tap"  # tap | silence | cap


@dataclass
class InterruptedFrame(SystemFrame):
    """Turn processor -> engine: the examiner line on the floor was cut by a tap."""

    generation_id: int = 0
    examiner_turn_id: str = ""
