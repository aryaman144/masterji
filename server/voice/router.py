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
from server.engine.machine import Judge
from server.engine.store import GapStore
from server.engine.types_provisional import load_pack_json
from server.voice.pipeline import build_worker

router = APIRouter(prefix="/api/voice", tags=["voice"])

# Until the pack loader (Task 9) and the live judge (Task 8) land: demo pack, recorded verdicts.
SAMPLE_PACK = (
    Path(__file__).resolve().parents[1] / "engine" / "tests" / "fixtures" / "sample_pack.json"
)


_STORES: dict[str, GapStore] = {}


def make_judge(settings: Settings):
    """(judge, opener writer, clients to close). Live judge only with live voice and a Groq
    key (D59); the keyless and sample paths keep the FakeGrader's recorded verdicts (D57)."""
    if settings.mode == "live" and settings.llm_api_key and settings.llm_provider == "groq":
        from server.llm.client import GroqClient
        from server.llm.judge import GroqJudge, OpenerWriter

        judge_llm = GroqClient.from_settings(settings)
        opener_llm = GroqClient(
            settings.llm_api_key,
            settings.llm_model,
            settings.llm_opener_reasoning_effort,
            deadline_secs=8.0,  # off the critical path: the pack opener is used if it is late
        )
        judge: Judge = GroqJudge(judge_llm)
        return judge, OpenerWriter(opener_llm), [judge_llm, opener_llm]
    return FakeGrader(settings.judge_delay_ms), None, []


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
    judge, opener_writer, clients = make_judge(settings)
    try:
        async with aiohttp.ClientSession() as http:
            worker = build_worker(
                ws,
                settings,
                params,
                load_pack_json(SAMPLE_PACK),
                judge,
                store,
                http,
                session_id=session_id,
                snapshot=snapshot,
                opener_writer=opener_writer,
            )
            runner = WorkerRunner(handle_sigint=False)
            await runner.add_workers(worker)
            await runner.run()
    finally:
        for c in clients:
            await c.aclose()
