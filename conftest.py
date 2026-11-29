"""Shared pytest fixtures for every lane. Owner: Aryaman. Lanes add fixtures in their own
test folders, not here. Every test runs keyless unless it sets keys itself."""

import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.app import app

FIXTURES = Path(__file__).parent / "tests" / "fixtures"


@pytest.fixture(autouse=True)
def _keyless(monkeypatch):
    for key in ("SARVAM_API_KEY", "DEEPGRAM_API_KEY", "VOICE_TRANSPORT", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATABASE_PATH", ":memory:")


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def speech_pcm() -> bytes:
    with wave.open(str(FIXTURES / "speech_en_16k.wav")) as w:
        return w.readframes(w.getnframes())
