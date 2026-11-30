"""Groq key cycler (#25). Owner: Aryaman.

Round-robin over LLM_API_KEYS (plus LLM_API_KEY). A key that gets a 429 rests for that model
for Groq's retry-after (default 10 s) and is skipped meanwhile. One pool per process, shared by
every session. Keys are never logged: label() names a key by position."""

import math
import time
from collections.abc import Callable

DEFAULT_REST_SECS = 10.0
MAX_REST_SECS = 60.0


class KeyPool:
    def __init__(self, keys: list[str], clock: Callable[[], float] = time.monotonic):
        if not keys:
            raise ValueError("KeyPool needs at least one key")
        self._keys = list(keys)
        self._rest_until: dict[tuple[int, str], float] = {}
        self._next = 0
        self._clock = clock

    def __len__(self) -> int:
        return len(self._keys)

    def key(self, index: int) -> str:
        return self._keys[index]

    def take(self, model: str) -> tuple[int, str] | None:
        """The next key not resting for this model, as (index, key); None if all rest."""
        now = self._clock()
        for _ in range(len(self._keys)):
            i = self._next
            self._next = (self._next + 1) % len(self._keys)
            if self._rest_until.get((i, model), 0.0) <= now:
                return i, self._keys[i]
        return None

    def rest(self, index: int, model: str, secs: float | None) -> None:
        secs = DEFAULT_REST_SECS if secs is None else min(max(secs, 0.0), MAX_REST_SECS)
        self._rest_until[(index, model)] = self._clock() + secs

    def label(self, index: int) -> str:
        return f"key {index + 1} of {len(self._keys)}"


def retry_after(headers) -> float | None:
    raw = headers.get("retry-after")
    try:
        secs = float(raw) if raw is not None else None
    except ValueError:
        return None
    # "nan" would rest a key forever (nan <= now is never true): treat it as missing
    return secs if secs is not None and math.isfinite(secs) else None
