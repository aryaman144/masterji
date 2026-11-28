"""Shared fixtures. Owner: Aryaman. Lanes add fixtures in their own test folders, not here."""

import pytest
from fastapi.testclient import TestClient

from server.app import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
