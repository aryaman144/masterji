"""Groq key cycler (#25) and error codes (N2), on recorded responses (no network)."""

import json

import httpx
import pytest
from pydantic import BaseModel

from contracts.config.config import Settings
from contracts.llm.llm import LLMError
from server.llm.client import GroqClient
from server.llm.keys import KeyPool


class Out(BaseModel):
    text: str


def ok(text: str = "hi") -> httpx.Response:
    body = {"choices": [{"message": {"content": json.dumps({"text": text})}}]}
    return httpx.Response(200, json=body)


def bad_schema() -> httpx.Response:
    err = {
        "code": "json_validate_failed",
        "type": "invalid_request_error",
        "message": "PROMPT TEXT",
    }
    return httpx.Response(400, json={"error": err})


class Seen:
    """Records which key and model each request used."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.keys: list[str] = []
        self.models: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.keys.append(request.headers["authorization"].removeprefix("Bearer "))
        self.models.append(json.loads(request.content)["model"])
        return self.responses.pop(0)


def client(seen: Seen, keys: list[str], fallback: str | None = None) -> GroqClient:
    return GroqClient(
        KeyPool(keys), "big", transport=httpx.MockTransport(seen), fallback_model=fallback
    )


def test_settings_merge_and_dedupe_keys(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "a")
    monkeypatch.setenv("LLM_API_KEYS", " b, a ,c,, ")
    assert Settings().llm_keys == ["a", "b", "c"]


def test_pool_round_robin_and_rest_per_model():
    t = [0.0]
    pool = KeyPool(["a", "b", "c"], clock=lambda: t[0])
    assert [pool.take("m")[1] for _ in range(4)] == ["a", "b", "c", "a"]
    pool.rest(1, "m", 5)
    assert [pool.take("m")[1] for _ in range(3)] == ["c", "a", "c"]
    pool.rest(0, "m", 5)
    pool.rest(2, "m", 5)
    assert pool.take("m") is None
    assert pool.take("other") is not None  # resting is per model
    t[0] = 6
    assert pool.take("m") is not None
    assert pool.label(1) == "key 2 of 3"


async def test_429_moves_to_the_next_key_and_rests_the_first():
    seen = Seen(httpx.Response(429, headers={"retry-after": "7"}), ok("done"))
    c = client(seen, ["k1", "k2"])
    assert (await c.complete_json("s", "u", Out, "t")).text == "done"
    assert seen.keys == ["k1", "k2"]
    assert c.pool.take("big")[1] == "k2"  # k1 rests for 7 s


async def test_calls_rotate_over_keys():
    seen = Seen(ok(), ok(), ok())
    c = client(seen, ["k1", "k2"])
    for _ in range(3):
        await c.complete_json("s", "u", Out, "t")
    assert seen.keys == ["k1", "k2", "k1"]


async def test_fallback_model_when_every_key_rests():
    seen = Seen(httpx.Response(429), httpx.Response(429), ok("small"))
    c = client(seen, ["k1", "k2"], fallback="small-model")
    assert (await c.complete_json("s", "u", Out, "t")).text == "small"
    assert seen.models == ["big", "big", "small-model"]


async def test_one_key_without_fallback_retries_it_as_before():
    seen = Seen(httpx.Response(429), ok("again"))
    assert (await client(seen, ["k1"]).complete_json("s", "u", Out, "t")).text == "again"
    assert seen.keys == ["k1", "k1"]


async def test_schema_failure_is_retried_and_named_without_content():
    seen = Seen(bad_schema(), ok("fine"))
    assert (await client(seen, ["k"]).complete_json("s", "u", Out, "t")).text == "fine"
    with pytest.raises(LLMError) as e:
        await client(Seen(bad_schema(), bad_schema()), ["k"]).complete_json("s", "u", Out, "t")
    assert "json_validate_failed" in str(e.value) and "PROMPT" not in str(e.value)


def test_bad_retry_after_values_fall_back_to_the_default():
    from server.llm.keys import retry_after

    assert retry_after({"retry-after": "7"}) == 7.0
    for raw in ("nan", "inf", "soon"):
        assert retry_after({"retry-after": raw}) is None


def test_sarvam_keys_merge_both_names_and_split_commas(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "a, b")
    monkeypatch.setenv("SARVAM_API_KEYS", "b,c")
    s = Settings()
    assert s.sarvam_keys == ["a", "b", "c"] and s.mode == "live"


def test_each_session_takes_the_next_sarvam_key(monkeypatch):
    from server.voice.router import with_sarvam_key

    monkeypatch.setenv("SARVAM_API_KEY", "a,b,c")
    picked = [with_sarvam_key(Settings()).sarvam_api_key for _ in range(4)]
    assert picked[3] == picked[0] and sorted(picked[:3]) == ["a", "b", "c"]


def test_one_sarvam_key_is_unchanged(monkeypatch):
    from server.voice.router import with_sarvam_key

    monkeypatch.setenv("SARVAM_API_KEY", "only")
    assert with_sarvam_key(Settings()).sarvam_api_key == "only"
