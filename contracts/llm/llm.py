"""The one LLM interface the app uses (D59). Owner: Aryaman. Frozen; add methods only.

Implementations return a validated pydantic object or raise LLMError; callers decide the
fallback (the judge never invents a verdict, the opener writer falls back to the pack).
"""

from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The provider failed, timed out or returned output that does not fit the schema."""


class LLM(Protocol):
    async def complete_json(self, system: str, user: str, schema: type[T], name: str) -> T:
        """One chat call whose output must validate against `schema` (strict JSON schema)."""
        ...

    async def aclose(self) -> None: ...
