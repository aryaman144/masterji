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
