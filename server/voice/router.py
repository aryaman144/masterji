"""HTTP/WebSocket routes for server.voice. Registered once in server/app.py; add routes here only."""

import asyncio
import itertools
import uuid
from pathlib import Path

import aiohttp
from fastapi import APIRouter, WebSocket
from loguru import logger
from pipecat.workers.runner import WorkerRunner
from pydantic import ValidationError

from contracts.config.config import Settings
from contracts.ws_events.ws_events import Error, SessionParams
from fakes.grader import FakeGrader
from server.data import store as content
from server.engine.machine import Judge
from server.engine.pack import load_pack, with_terms
from server.engine.store import GapStore
from server.engine.types_provisional import VivaPack, load_pack_json
from server.llm.keys import KeyPool
from server.voice.live import LIVE
from server.voice.pipeline import build_worker

router = APIRouter(prefix="/api/voice", tags=["voice"])

# The demo pack: sample mode always plays it (the FakeGrader's verdicts are keyed to it, D57);
# live mode uses it only for its own chapter id when there is no content DB (D65).
SAMPLE_PACK = (
    Path(__file__).resolve().parents[1] / "engine" / "tests" / "fixtures" / "sample_pack.json"
)
SAMPLE_CHAPTER_ID = "ncert:jesc105"
TERMS_TIMEOUT_SECS = 3.0  # D63: only a chapter's first session waits, before the greeting


_STORES: dict[str, GapStore] = {}
_TERMS_TASKS: set[asyncio.Task] = set()  # keeps late terms calls alive until they are cached


_POOLS: dict[tuple[str, ...], KeyPool] = {}


def pool_for(settings: Settings) -> KeyPool:
    """One key pool per process (#25), so every session sees which keys are resting."""
    keys = tuple(settings.llm_keys)
    if keys not in _POOLS:
        _POOLS[keys] = KeyPool(list(keys))
    return _POOLS[keys]


_SARVAM_TURN = itertools.count()


def with_sarvam_key(settings: Settings) -> Settings:
    """Sarvam key cycler: each session takes the next key, used for its STT and TTS alike."""
    keys = settings.sarvam_keys
    if not keys:
        return settings
    i = next(_SARVAM_TURN) % len(keys)
    logger.info(f"sarvam key {i + 1} of {len(keys)}")
    return settings.model_copy(update={"sarvam_api_key": keys[i]})


def make_judge(settings: Settings):
    """(judge, opener writer, re-teach writer, clients to close). Live judge only with live
    voice and a Groq key (D59); the keyless and sample paths keep the FakeGrader (D57)."""
    if settings.mode == "live" and settings.llm_keys and settings.llm_provider == "groq":
        from server.llm.client import GroqClient
        from server.llm.judge import GroqJudge, OpenerWriter, ReteachWriter

        pool = pool_for(settings)
        judge_llm = GroqClient.from_settings(settings, pool)
        opener_llm = GroqClient(
            pool,
            settings.llm_model,
            settings.llm_opener_reasoning_effort,
            deadline_secs=8.0,  # off the critical path: the pack opener is used if it is late
            fallback_model=settings.llm_fallback_model,
        )
        judge: Judge = GroqJudge(judge_llm)
        return judge, OpenerWriter(opener_llm), ReteachWriter(opener_llm), [judge_llm, opener_llm]
    return FakeGrader(settings.judge_delay_ms), None, None, []


async def resolve_pack(
    settings: Settings, params: SessionParams, store: GapStore, llm=None
) -> VivaPack | None:
    """The chapter to play, with its terms (D61, D63, D65). None: refuse the session."""
    if settings.mode == "sample":
        return load_pack_json(SAMPLE_PACK)
    pack = load_pack(params.chapter_id, params.talk_language)
    if pack is None:
        return load_pack_json(SAMPLE_PACK) if params.chapter_id == SAMPLE_CHAPTER_ID else None
    terms = store.get_terms(pack.chapter_id)
    if terms is None and llm is not None:
        from server.llm.judge import TermsWriter

        definitions: dict[str, list[str]] = {}
        for item in content.get_items(pack.chapter_id, kind="definition"):
            if item["section_number"]:
                definitions.setdefault(item["section_number"], []).append(item["text"])
        task = asyncio.create_task(TermsWriter(llm)(pack, definitions))

        def keep(t: asyncio.Task) -> None:  # cached even when it lands after the wait below
            if not t.cancelled() and t.exception() is None and t.result():
                store.save_terms(pack.chapter_id, t.result())

        task.add_done_callback(keep)
        _TERMS_TASKS.add(task)
        task.add_done_callback(_TERMS_TASKS.discard)
        done, _ = await asyncio.wait({task}, timeout=TERMS_TIMEOUT_SECS)
        terms = task.result() if done and task.exception() is None else None
    return with_terms(pack, terms) if terms else pack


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
    settings = with_sarvam_key(Settings())
    store = store_for(settings.database_path)
    judge, opener_writer, reteach_writer, clients = make_judge(settings)
    try:
        # Terms on the judge client (reasoning low): at medium the call took 4.3 s (30 Nov).
        pack = await resolve_pack(settings, params, store, clients[0] if clients else None)
        if pack is None:  # D65: not ready (or unknown); the browser shows "coming soon"
            await ws.send_text(Error(code="chapter_not_ready", retryable=False).model_dump_json())
            await ws.close(code=1008)
            return
        sid = params.session_id
        if sid and store.session_student(sid) == params.student_id:
            await LIVE.evict(sid)  # N1: the newest connection wins
        session_id, snapshot = resolve_session(store, params)
        store.start_session(session_id, params.student_id, params.chapter_id, params.talk_language)
        async with aiohttp.ClientSession() as http:
            worker = build_worker(
                ws,
                settings,
                params,
                pack,
                judge,
                store,
                http,
                session_id=session_id,
                snapshot=snapshot,
                opener_writer=opener_writer,
                reteach_writer=reteach_writer,
            )
            LIVE.add(session_id, worker, ws)
            try:
                runner = WorkerRunner(handle_sigint=False)
                await runner.add_workers(worker)
                await runner.run()
            finally:
                LIVE.release(session_id, worker)
    finally:
        for c in clients:
            await c.aclose()
