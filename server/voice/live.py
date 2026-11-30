"""Live vivas in this process: at most one worker per session (N1). Owner: Aryaman.

A reload or a second tab for the same session takes it over: the older worker is told
`session_moved` and cancelled before the new one loads the snapshot, so two workers never
drive one viva."""

from fastapi import WebSocket
from loguru import logger
from pipecat.pipeline.worker import PipelineWorker

from contracts.ws_events.ws_events import Error


class LiveSessions:
    def __init__(self) -> None:
        self._live: dict[str, tuple[PipelineWorker, WebSocket]] = {}

    def __contains__(self, session_id: str) -> bool:
        return session_id in self._live

    def __len__(self) -> int:
        return len(self._live)

    async def evict(self, session_id: str) -> None:
        """Stop the worker holding this session, if any."""
        old = self._live.pop(session_id, None)
        if old is None:
            return
        worker, ws = old
        logger.info(f"session {session_id} moved to a new connection")
        try:
            await ws.send_text(Error(code="session_moved", retryable=False).model_dump_json())
        except Exception as e:  # noqa: BLE001 - the old socket may already be closed
            logger.debug(f"session {session_id}: old socket already gone ({type(e).__name__})")
        await worker.cancel(reason="session moved")

    def add(self, session_id: str, worker: PipelineWorker, ws: WebSocket) -> None:
        self._live[session_id] = (worker, ws)

    def release(self, session_id: str, worker: PipelineWorker) -> None:
        if self._live.get(session_id, (None, None))[0] is worker:
            del self._live[session_id]


LIVE = LiveSessions()
