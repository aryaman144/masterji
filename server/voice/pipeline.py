import aiohttp
from fastapi import WebSocket
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

from contracts.config.config import Settings
from contracts.ws_events.ws_events import EXAMINER_SAMPLE_RATE, MIC_SAMPLE_RATE, SessionParams
from server.engine.machine import Judge
from server.engine.processor import EngineProcessor
from server.engine.store import GapStore
from server.engine.types_provisional import VivaPack
from server.voice.serializer import MasterjiSerializer
from server.voice.services import make_stt, make_tts
from server.voice.state import TurnState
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
) -> PipelineWorker:
    state = TurnState()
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
            TapTurnProcessor(state, settings.safety_silence_secs, settings.nudge_secs),
            make_stt(settings, params.talk_language, pack.keyterms),
            EngineProcessor(state, params, pack, judge, store, settings.explain_max_secs),
            make_tts(settings, params.talk_language, http),
            TtsMarks(state),
            transport.output(),
        ]
    )
    return PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=MIC_SAMPLE_RATE, audio_out_sample_rate=EXAMINER_SAMPLE_RATE
        ),
        enable_rtvi=False,
        idle_timeout_secs=None,
    )
