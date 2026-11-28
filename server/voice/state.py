from dataclasses import dataclass


@dataclass
class TurnState:
    """Per-session state shared by the turn processor, engine processor and serializer."""

    listening: bool = False
    generation_id: int = 0
    phase: str = "idle"
    max_turn_secs: float | None = None
    turn_end_at: float | None = None  # monotonic time of tap_finish / auto-finish
