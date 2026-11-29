"""HTTP/WebSocket routes for server.voice. Registered once in server/app.py; add routes here only."""

import uuid
from pathlib import Path

import aiohttp
from fastapi import APIRouter, WebSocket
from pipecat.workers.runner import WorkerRunner
from pydantic import ValidationError

from contracts.config.config import Settings
from contracts.ws_events.ws_events import SessionParams
from fakes.grader import FakeGrader
from server.engine.store import GapStore
from server.engine.types_provisional import load_pack_json
from server.voice.pipeline import build_worker

router = APIRouter(prefix="/api/voice", tags=["voice"])

# Until the pack loader (Task 9) and the live judge (Task 8) land: demo pack, recorded verdicts.
SAMPLE_PACK = (
    Path(__file__).resolve().parents[1] / "engine" / "tests" / "fixtures" / "sample_pack.json"
)


_STORES: dict[str, GapStore] = {}


def store_for(path: str) -> GapStore:
    """One store per database path per process, so a reconnect sees the same rows."""
    if path not in _STORES:
        _STORES[path] = GapStore(path)
    return _STORES[path]


def resolve_session(store: GapStore, params: SessionParams) -> tuple[str, tuple[dict, str] | None]:
    """Resume (D18) only an active session that belongs to this student; else start fresh."""
    sid = params.session_id
    if sid and store.session_student(sid) == params.student_id:
        snap = store.load_snapshot(sid)
        if snap is not None:
            return sid, snap
    return uuid.uuid4().hex, None


@router.websocket("/ws")
async def voice_ws(ws: WebSocket):
    try:
        params = SessionParams.model_validate(dict(ws.query_params))
    except ValidationError:
        await ws.close(code=1008)
        return
    await ws.accept()
    settings = Settings()
    store = store_for(settings.database_path)
    session_id, snapshot = resolve_session(store, params)
    store.start_session(session_id, params.student_id, params.chapter_id, params.talk_language)
    async with aiohttp.ClientSession() as http:
        worker = build_worker(
            ws,
            settings,
            params,
            load_pack_json(SAMPLE_PACK),
            FakeGrader(settings.judge_delay_ms),
            store,
            http,
            session_id=session_id,
            snapshot=snapshot,
        )
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(worker)
        await runner.run()
