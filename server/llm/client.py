"""Groq client for the judge and the opener writer (D59). Owner: Aryaman.

OpenAI-compatible chat completions with a strict JSON schema (constrained decoding on
gpt-oss-120b). Streaming is not allowed with structured output on Groq, so every call returns
whole. One retry, and only while time is left before the deadline (D60 budget). Never logs
the key, the prompt or the student's words.
"""

import json
import time
from typing import TypeVar

import httpx
from loguru import logger
from pydantic import BaseModel, ValidationError

from contracts.config.config import Settings
from contracts.llm.llm import LLMError

T = TypeVar("T", bound=BaseModel)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}
MIN_RETRY_SECS = 0.8  # don't start a second attempt with less time than this left


def _strict(node: dict, defs: dict) -> dict:
    if "$ref" in node:
        node = defs[node["$ref"].split("/")[-1]]
    node = {k: v for k, v in node.items() if k not in ("title", "default", "$defs")}
    if "anyOf" in node:
        node["type"] = [s.get("type") for s in node.pop("anyOf")]
    if node.get("type") == "object":
        props = {k: _strict(v, defs) for k, v in node["properties"].items()}
        return {
            "type": "object",
            "properties": props,
            "required": list(props),
            "additionalProperties": False,
        }
    if node.get("type") == "array":
        node["items"] = _strict(node["items"], defs)
    return node


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic schema reshaped for strict mode at every level: all properties required, no
    extra properties, nullable fields as ["type", "null"], $refs inlined, no titles or defaults."""
    raw = model.model_json_schema()
    return _strict(raw, raw.get("$defs", {}))


class GroqClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        reasoning_effort: str = "low",
        deadline_secs: float = 4.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.deadline_secs = deadline_secs
        self.calls = 0  # HTTP requests sent (tests check one per judged turn)
        self.last_ms = 0  # wall time of the last complete_json, both attempts
        self._http = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"}, transport=transport
        )

    @classmethod
    def from_settings(cls, s: Settings) -> "GroqClient":
        return cls(s.llm_api_key, s.llm_model, s.llm_reasoning_effort, s.llm_deadline_secs)

    def _body(self, system: str, user: str, schema: type[BaseModel], name: str) -> dict:
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "reasoning_effort": self.reasoning_effort,
            "include_reasoning": False,
            "max_completion_tokens": 1200,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": strict_schema(schema)},
            },
        }

    async def complete_json(self, system: str, user: str, schema: type[T], name: str) -> T:
        body = self._body(system, user, schema, name)
        t0 = time.monotonic()
        deadline = t0 + self.deadline_secs
        error, attempts = "no attempt", 0
        try:
            for attempt in (1, 2):
                left = deadline - time.monotonic()
                if attempt == 2 and left < MIN_RETRY_SECS:
                    break
                self.calls += 1
                attempts += 1
                try:
                    r = await self._http.post(GROQ_URL, json=body, timeout=max(left, 0.1))
                except httpx.TimeoutException:
                    error = "timeout"
                    continue
                except httpx.HTTPError as e:
                    error = f"http error {type(e).__name__}"
                    continue
                if r.status_code != 200:
                    error = f"status {r.status_code}"
                    if r.status_code in RETRY_STATUS:
                        continue
                    break
                try:
                    content = r.json()["choices"][0]["message"]["content"]
                    return schema.model_validate(json.loads(content))
                except (KeyError, IndexError, TypeError, ValueError, ValidationError) as e:
                    error = f"invalid output {type(e).__name__}"
                    continue
            logger.warning(f"llm {name} failed after {attempts} attempts: {error}")
            raise LLMError(error)
        finally:
            self.last_ms = int((time.monotonic() - t0) * 1000)

    async def aclose(self) -> None:
        await self._http.aclose()
