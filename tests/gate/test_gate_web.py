"""Contract drift between contracts/ws_events and the browser's mirror (Task 10 Step 7).
Owner: Aryaman. No TS test runner: the mirror is checked as text, one event per line."""

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.gate

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "contracts" / "ws_events" / "ws_events.schema.json"
EVENTS_TS = ROOT / "web" / "src" / "voice" / "events.ts"


def server_events() -> dict[str, list[str]]:
    defs = json.loads(SCHEMA.read_text())["server"]["$defs"]
    out = {}
    for spec in defs.values():
        props = spec.get("properties", {})
        kind = props.get("type", {}).get("const") or props.get("type", {}).get("default")
        if kind:
            out[kind] = list(props)
    return out


@pytest.mark.skipif(not EVENTS_TS.exists(), reason="web/src/voice/events.ts not present")
def test_browser_mirror_has_every_server_event_and_field():
    lines = EVENTS_TS.read_text().splitlines()
    events = server_events()
    assert events, "no server events found in the schema"
    for kind, fields in events.items():
        line = next((ln for ln in lines if f'type: "{kind}"' in ln), None)
        assert line is not None, f"events.ts is missing the {kind!r} event"
        missing = [f for f in fields if f"{f}:" not in line and f"{f}?:" not in line]
        assert not missing, f"events.ts {kind!r} is missing fields {missing}"
