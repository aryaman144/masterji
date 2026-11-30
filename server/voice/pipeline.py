import aiohttp
from fastapi import WebSocket
from loguru import logger
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

from contracts.config.config import Settings
from contracts.ws_events.ws_events import EXAMINER_SAMPLE_RATE, MIC_SAMPLE_RATE, SessionParams
from server.engine.machine import Judge
from server.engine.processor import EngineProcessor
from server.engine.store import GapStore
from server.engine.types_provisional import VivaPack
from server.voice.assembler import TurnAssembler
from server.voice.serializer import MasterjiSerializer
from server.voice.services import make_stt, make_tts
from server.voice.state import SessionState
from server.voice.timing import TtsMarks
from server.voice.turns import TapTurnProcessor


def build_worker(
    ws: WebSocket,
    settings: Settings,
    params: SessionParams,
    pack: VivaPack,
    judge: Judge,
    store: GapStore,
    http: aiohttp.ClientSession | None = None,
    session_id: str = "",
    snapshot: tuple[dict, str] | None = None,
    opener_writer=None,
    reteach_writer=None,
) -> PipelineWorker:
    state = SessionState(
        session_id=session_id,
        student_id=params.student_id,
        chapter_id=params.chapter_id,
        talk_language=params.talk_language,
    )
    assembler = TurnAssembler()
    transport = FastAPIWebsocketTransport(
        websocket=ws,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_in_sample_rate=MIC_SAMPLE_RATE,
            audio_out_sample_rate=EXAMINER_SAMPLE_RATE,
            serializer=MasterjiSerializer(state),
        ),
    )
    pipeline = Pipeline(
        [
            transport.input(),
            TapTurnProcessor(state, assembler, settings.safety_silence_secs, settings.nudge_secs),
            make_stt(settings, params.talk_language, pack.keyterms),
            EngineProcessor(
                state,
                assembler,
                params,
                pack,
                judge,
                store,
                settings.explain_max_secs,
                snapshot=snapshot,
                session_cap_secs=settings.session_cap_secs,
                opener_writer=opener_writer,
                reteach_writer=reteach_writer,
            ),
            make_tts(settings, params.talk_language, http),
            TtsMarks(state),
            transport.output(),
        ]
    )
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=MIC_SAMPLE_RATE, audio_out_sample_rate=EXAMINER_SAMPLE_RATE
        ),
        enable_rtvi=False,
        # Backstop only (#1): the disconnect handler below is the normal way a viva ends.
        idle_timeout_secs=settings.idle_timeout_secs,
    )

    @transport.event_handler("on_client_disconnected")
    async def _client_gone(_transport, _websocket):
        # #1: without this the worker, its Sarvam and Deepgram sockets and its timers outlive
        # the tab, and Sarvam reconnects every 40 s forever.
        logger.info(f"client gone, ending session {session_id}")
        await worker.cancel(reason="client disconnected")

    return worker
