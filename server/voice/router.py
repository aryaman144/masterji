"""HTTP/WebSocket routes for server.voice. Registered once in server/app.py; add routes here only."""

from pathlib import Path

import aiohttp
from fastapi import APIRouter, WebSocket
from pipecat.workers.runner import WorkerRunner
from pydantic import ValidationError

from contracts.config.config import Settings
from contracts.ws_events.ws_events import SessionParams
from server.engine.provisional_judge import KeywordJudge
from server.engine.store import GapStore
from server.engine.types_provisional import load_pack_json
from server.voice.pipeline import build_worker

router = APIRouter(prefix="/api/voice", tags=["voice"])

# Until the pack loader and real judge land (plan Task 9).
SAMPLE_PACK = (
    Path(__file__).resolve().parents[1] / "engine" / "tests" / "fixtures" / "sample_pack.json"
)


@router.websocket("/ws")
async def voice_ws(ws: WebSocket):
    try:
        params = SessionParams.model_validate(dict(ws.query_params))
    except ValidationError:
        await ws.close(code=1008)
        return
    await ws.accept()
    settings = Settings()
    async with aiohttp.ClientSession() as http:
        worker = build_worker(
            ws,
            settings,
            params,
            load_pack_json(SAMPLE_PACK),
            KeywordJudge(settings.judge_delay_ms),
            GapStore(settings.database_path),
            http,
        )
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(worker)
        await runner.run()
