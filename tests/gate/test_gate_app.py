"""G0 checks. Owner: Aryaman."""

import pytest

pytestmark = pytest.mark.gate


def test_health_is_sample_without_keys(client, monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["mode"] == "sample"


def test_home_has_app_marker(client):
    r = client.get("/")
    assert r.status_code == 200
    assert 'data-app="masterji"' in r.text
