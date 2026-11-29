# Lane A (voice + engine) Detailed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tap-driven voice viva that runs end to end on fakes (G1), then on live Sarvam STT/TTS with Deepgram STT failover (G2), meeting median ≤ 3.5 s and P95 ≤ 5.0 s from end of turn to first examiner audio (G3).

**Architecture:** One Pipecat pipeline per WebSocket session inside FastAPI: `transport.input → TapTurnProcessor → STT → EngineProcessor → TTS → TtsMarks → transport.output`. A custom `FrameSerializer` maps `ws_events` JSON (text frames) and PCM (binary frames) to Pipecat frames. Taps emit the VAD turn frames that every STT path listens to, so FakeSTT, Sarvam realtime, Sarvam REST and Deepgram all work with the same turn code. The engine is a pure-Python state machine wrapped in one processor; live services replace fakes by config only.

**Tech Stack:** Python 3.12, FastAPI, `pipecat-ai[sarvam,deepgram,websocket,silero]==1.17.0`, pydantic-settings, pytest (+ pytest-asyncio, pytest-timeout), uv, ruff. Browser: AudioWorklet + WebSocket + React hook in `web/src/voice/`.

**Decisions:** all 23 open questions were settled on 29 Nov 2026 with the recommended option (table at the end). D24 and D25 (turn/session state, `session_ready`) were added later that day, then D26 to D28 (idea states, judge follow-ups, transcript repair). D29 to D43 (topic-by-topic viva, whole chapter per session, question source, prompt shape, report, transcript, streaming, re-teach source, live evaluator, SQLite, the demo pack, NCERT Hindi terms) were added on the night of 29 Nov, with Task 3c; D44 and D45 (late 29 Nov) make the section the unit of the viva and treat each section exactly as an idea was treated (same states, binary judge, follow-up targets, chips, gaps, report). Open items are listed at the end. Tasks written before D26 to D28 carry a **Decision delta** box; where a box and the code under it disagree, the box wins. Biggest change: Aryaman now builds the bake-off, LLM client and judge while Rushil is away (D3).

**How the code in this plan was checked (29 Nov 2026):** every Python block below was run in a scratch copy of the repo against Pipecat 1.17.0: 35 tests pass, ruff clean, and the headless client completed a sample viva over a real uvicorn server. Not yet run: the live Sarvam/Deepgram calls (need keys), Docker, the browser code (Task 10; type-check pending), and the snippets added after the decisions (session record, `llm` contract), which are marked "not run".

## Global Constraints

- Pin `pipecat-ai==1.17.0` (current release; the bible plan said 1.16.x).
- Keyless: keys read at run time; no `SARVAM_API_KEY` = sample mode; `/api/health` never calls a provider.
- Mic PCM 16 kHz mono s16le; examiner audio 24 kHz mono s16le (Bulbul v4 Flash default rate).
- Turns: tap to start, tap to finish, 3 s silence auto-finish after speech, tap to interrupt (Q8).
- At most one judge call per answer turn; control words never reach the judge (Q10).
- Tables prefixed `engine_` / `voice_`; each package owns its settings.
- Commits `[aryaman] <summary>`; no em dashes in shipped text; one owner per folder.
- **Keys (D52):** a task that needs keys starts by asking Aryaman for them, at that step and not before. He puts them in his local `.env` himself (git-ignored) and says when they are in; keys are never pasted into chat, logged, or committed. A task waiting on keys does not block keyless tasks.

## Verified Pipecat 1.17.0 facts this plan relies on

| Need | What Pipecat 1.17.0 has |
|---|---|
| Pipeline runner | `PipelineWorker` + `WorkerRunner.add_workers()` then `run()` (`PipelineTask`/`PipelineRunner` are deprecated aliases) |
| Tap-driven STT | `SarvamRealtimeSTTService(endpointing="manual")` sends `speech_start`/`speech_end` on `VADUserStartedSpeakingFrame`/`VADUserStoppedSpeakingFrame` |
| Segmented STT | `SegmentedSTTService` buffers audio between the same two frames (FakeSTT and `SarvamHttpSTTService` use it) |
| Deepgram finalize | `DeepgramSTTService` finalizes on `VADUserStoppedSpeakingFrame` |
| Codemix + hints | `SarvamRealtimeSTTService.Settings(model="saaras:v4", mode="codemix")`, `keyterms` ≤ 50 × 64 chars |
| Reconnect | built into `SarvamRealtimeSTTService` (`reconnect_on_error=True`) |
| Failover | `ServiceSwitcher(services=[...], strategy_type=ServiceSwitcherStrategyFailover)` |
| TTS | `SarvamTTSService(model="bulbul:v4-flash")` (WebSocket); `SarvamHttpTTSService` needs an `aiohttp_session` |
| Output pacing | FastAPI output transport sends audio at real-time speed; non-urgent messages queue behind audio, urgent ones jump the queue |
| VAD | `SileroVADAnalyzer(sample_rate=16000, params=VADParams(stop_secs=3.0))`; call `set_sample_rate()` when you own the analyzer |

## File map

| File | Responsibility | Task |
|---|---|---|
| `pyproject.toml` | deps, pytest config | 1 |
| `contracts/ws_events/ws_events.py` | every WebSocket event | 1 |
| `contracts/config/config.py` | every env var | 1 |
| `server/engine/types_provisional.py` | pack/verdict types until Lane B's contracts | 2 |
| `server/engine/control_words.py` | Q10 matcher | 2 |
| `server/engine/lines.py` | fixed examiner lines | 2 |
| ~~`server/engine/provisional_judge.py`~~ | retired in Task 3c (D57); `fakes/grader.py` is the keyless judge | 2 |
| `server/engine/machine.py` | viva state machine | 2 |
| `server/engine/store.py` | `engine_gaps` table | 2 |
| `server/voice/state.py`, `frames.py` | per-session state, own frames | 3 |
| `server/voice/serializer.py` | ws_events ↔ Pipecat frames | 3 |
| `server/voice/turns.py` | taps, safety finish, nudge, turn cap, interrupt | 3 |
| `fakes/stt.py`, `fakes/tts.py` | FakeSTT, FakeTTS | 3 |
| `server/engine/processor.py` | engine as a Pipecat processor | 3 |
| `server/voice/timing.py` | first-audio timing, `audio_end` | 3 |
| `server/voice/services.py` | STT/TTS factories (fakes, Sarvam, Deepgram, REST) | 3, 5 |
| `server/voice/sample_script.py` | student side of the sample viva | 3 |
| `server/voice/pipeline.py`, `router.py` | pipeline assembly, `/api/voice/ws` | 3 |
| `conftest.py` (root), `tests/helpers.py` | shared fixtures and WS helpers | 3 |
| `server/voice/assembler.py` | merges every STT final inside one tap window into one `StudentTurn` | 3b |
| `server/engine/repair.py` | empty / audio-lost / can't-hear repairs (zero follow-ups) | 3b |
| `server/voice/state.py` (rewrite) | `SessionState`: floor transitions, generations, playback latch | 3b |
| `server/engine/store.py` (extend) | `engine_turns`, `engine_session_state` for resume | 3b |
| `server/engine/types_provisional.py` (extend) | `Section` (order, number, text, opener, starter cue, fallback questions) until Lane B's rows land | 3c |
| `server/engine/machine.py` (rework) | per-section loop: opener, answer, up to 2 follow-ups, move on | 3c |
| `scripts/ws_client.py` | headless client + latency | 4 |
| `contracts/session_record/session_record.py` | what the report reads from a finished viva (D6) | 2 |
| `contracts/verdict/verdict.py` | judge status, idea states, `Verdict`, `FollowUp`, `JudgeResult` (D26, D27) | 1 |
| `contracts/llm/llm.py` | judge interface returning `JudgeResult` (D3, D27) | 8 |
| `server/engine/confirm.py` | near-miss term finder for the targeted confirm (D28, Stage 3) | 12 |
| `server/llm/`, `bakeoff/`, `fakes/grader.py` | bake-off, LLM client, judge, quote verifier, FakeGrader (D3) | 8 |
| `web/public/worklets/*.js`, `web/src/voice/*.ts` | browser audio + `useViva()` | 10 |

## Order

| # | Task | Needs | Stage |
|---|---|---|---|
| 0 | Verify the scaffold, push `main` | your OK to push | 0 |
| 1 | Deps + `ws_events` + `config` contracts | 0 | 0 |
| 2 | Engine core (pure Python) | 1 | 1 |
| 3 | Voice backbone on fakes | 1, 2 | 1 |
| 3b | Turn and session state: tap-bounded turns, playback latch, repairs, resume | 3 | 1 |
| 3c | Section-by-section viva, whole chapter in one session (D29 to D32, D36, D44, D45) | 3b | 1 (keyless) |
| 4 | Headless client + **live Sarvam smoke test** | 3b, keys | 1 (first morning) |
| 5 | Live STT/TTS, Deepgram failover, REST flag | 3, 4 | 2 |
| 6 | G1 gate in Docker, tag `safety-net` | 3, Docker files | 1 |
| 7 | Judge-budget sweep | 4, 5 | 2 |
| 8 | `llm` contract, Groq client, judge, accuracy and timing check (D3, D59) | 7, keys (done) | 2 (done by mid-afternoon) |
| 9 | Pack loader and live judge swap | 8, Lane B `load_pack` | 2 to 3 |
| 10 | Browser audio + `useViva()` | 1, Shubhra's Vite setup | 1 to 2 |
| 11 | Hardening (resume, errors, limits) | G2 numbers | 3 to 4 |
| 12 | Targeted transcript confirm (D28, Stage 3 target) | 3b, 8, G3 headroom, Shubhra's review chip | 3 |

**Build order from 29 Nov 22:30:** 6 → 4 (live part) → 5 → 3c → 8 → 9 → 10 → 11 → 12. Docker first because the keyless `docker compose up` is a pass/fail submission rule (R2 FAQ, 29 Nov). Live voice next because the 29 Nov 6 pm REST cut-off passed with live voice untested, so Task 4 decides realtime vs REST. Task 3c before 8 because the judge prompt's topic and state blocks (D34) are built on the topic loop. If behind at 30 Nov noon: AI-written openers fall back to the pack's (D33 keeps working), and Task 12 is dropped.

Task 4 sits right after the backbone so the 6 pm REST decision is informed on the first morning. Task 7 runs before Task 8 so our measured share of the 3.5 s becomes the judge's hard time limit in the Task 8 check (D59).

---

### Task 0: Verify the scaffold, then push `main`

The scaffold is one local commit on `main` (folders, router stubs, CODEOWNERS, contracts map, this plan). Nothing else goes up with it: only `main` is pushed, never a working branch.

**Files:** none changed, unless Step 4 finds something to fix.

- [ ] **Step 1: Clean tree on `main`.**

```bash
git switch main
git status --short          # expected: no output
git log --oneline           # expected: exactly one commit, "[aryaman] scaffold: ..."
git remote -v               # expected: origin https://github.com/aryaman144/masterji.git
```

- [ ] **Step 2: Gate G0 locally.**

```bash
uv sync
uv run ruff check .                      # expected: All checks passed!
uv run pytest -q                         # expected: 2 passed
uv run uvicorn server.app:app --port 3000 &
curl -s localhost:3000/api/health        # expected: {"status":"ok","mode":"sample"}
curl -s localhost:3000/ | grep -c 'data-app="masterji"'   # expected: 1
kill %1
```

- [ ] **Step 3: Nothing private in the tree or the history.**

```bash
bash "../context dump/scripts/check_secrets.sh"     # the bible's scanner, run from inside masterji; expected: clean
git grep -n -I -F "$(git -C '../context dump' config user.email)"   # the private bible email; expected: no output
git grep -n -I -E '^[A-Z_]*(KEY|TOKEN|SECRET)=.+' -- '.env.example'  # expected: no output
git ls-files | grep -E '(^|/)\.env$|\.pem$|\.sqlite$'               # expected: no output
git log --format='%ae' | sort -u | grep -v -x "$(git config user.email)"   # expected: no output
```

The scanner checks keys, tokens, phone numbers and private IPs. The second line looks for the private email without writing it here. The last line checks every commit carries the one author email chosen for this repo (D1).

- [ ] **Step 4: CODEOWNERS.** If Rushil's handle is known (D2), replace every `@RUSHIL_GITHUB` and amend the commit (`git commit --amend --no-edit`; allowed only because `main` has never been pushed). If not, push as is: GitHub shows the unknown owner as an error on the file but nothing breaks, and the fix is a one-line PR later.
- [ ] **Step 5: Push (needs Aryaman's OK).** `git push -u origin main`. Expected: `* [new branch] main -> main`.
- [ ] **Step 6: On GitHub.** Add Shubhra and Rushil as collaborators (Q3). Turn on branch protection for `main`: require a pull request, one approval and CODEOWNERS review; add "require status checks" once Task 6's CI exists. Never force-push `main`.
- [ ] **Step 7:** Post the repo link in the team chat and add a LOG line in the bible.

### Task 1: Dependencies and the two Lane A contracts

**Files:**
- Modify: `pyproject.toml`, `.env.example`
- Create: `contracts/__init__.py`, `contracts/ws_events/__init__.py`, `contracts/config/__init__.py` (empty), `contracts/ws_events/ws_events.py`, `contracts/config/config.py`
- Test: `tests/test_contracts_lane_a.py`

**Interfaces:**
- Produces: `parse_client_event(raw: str | dict) -> ClientEvent` (raises `ValueError`); server event models `State`, `Caption`, `IdeaStatus`, `AudioEnd`, `ReportReady`, `Error`, `Timing`; `SessionParams` (WebSocket query string); `MIC_SAMPLE_RATE = 16000`, `EXAMINER_SAMPLE_RATE = 24000`; `Settings` with `.mode`.

- [ ] **Step 1: Dependencies (own PR, per merge rules).** In `pyproject.toml` set:

```toml
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.32",
    "pipecat-ai[sarvam,deepgram,websocket,silero]==1.17.0",
    "pydantic-settings>=2.6",
]

[dependency-groups]
dev = ["pytest>=8", "pytest-asyncio>=0.24", "pytest-timeout>=2.3", "httpx>=0.27", "ruff>=0.8"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests", "server"]
asyncio_mode = "auto"
timeout = 30
markers = [
    "gate: keyless smoke tests that scripts/gate.sh runs inside the container",
    "live: needs real keys; laptop only, never CI",
]
```

Run: `uv lock && uv sync`. Expected: lock resolves, `uv run python -c "import pipecat"` exits 0.

- [ ] **Step 2: Write the failing test** `tests/test_contracts_lane_a.py`:

```python
import pytest

from contracts.config.config import Settings
from contracts.ws_events.ws_events import (
    PlaybackDone,
    SessionParams,
    TapStart,
    export_schema,
    parse_client_event,
)


def test_parses_tap_start():
    assert isinstance(parse_client_event('{"type":"tap_start"}'), TapStart)


def test_playback_done_carries_generation_id():
    ev = parse_client_event({"type": "playback_done", "generation_id": 7})
    assert isinstance(ev, PlaybackDone) and ev.generation_id == 7


def test_unknown_type_rejected():
    with pytest.raises(ValueError):
        parse_client_event('{"type":"nope"}')


def test_session_params_default_hindi():
    p = SessionParams.model_validate({"chapter_id": "c", "student_id": "s"})
    assert p.talk_language == "hi"


def test_mode_sample_without_keys():
    assert Settings().mode == "sample"


def test_mode_live_with_sarvam_key(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    assert Settings().mode == "live"


def test_schema_exports_both_directions():
    s = export_schema()
    assert "client" in s and "server" in s
```

- [ ] **Step 3:** `uv run pytest tests/test_contracts_lane_a.py -q` → FAIL (`ModuleNotFoundError: contracts.ws_events`).
- [ ] **Step 4: Implement** `contracts/ws_events/ws_events.py`:

```python
"""Browser <-> server WebSocket events. Owner: Aryaman. Frozen after Stage 0; add fields only.

Text frames carry these JSON events. Binary frames carry PCM:
  client -> server: mic audio, 16 kHz mono s16le
  server -> client: 4-byte big-endian generation_id + examiner audio, 24 kHz mono s16le
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

MIC_SAMPLE_RATE = 16000
EXAMINER_SAMPLE_RATE = 24000


class SessionParams(BaseModel):
    """Query string of the WebSocket URL: /api/voice/ws?chapter_id=..&talk_language=..&student_id=..
    The pipeline needs these at connect time (STT language and chapter keyterms)."""

    chapter_id: str
    talk_language: Literal["hi", "en"] = "hi"
    student_id: str


# client -> server
class SessionStart(BaseModel):
    """Sent once the browser is ready to play audio; the examiner then greets."""

    type: Literal["session_start"]


class TapStart(BaseModel):
    type: Literal["tap_start"]


class TapFinish(BaseModel):
    type: Literal["tap_finish"]


class TapInterrupt(BaseModel):
    type: Literal["tap_interrupt"]


class PlaybackDone(BaseModel):
    type: Literal["playback_done"]
    generation_id: int


class TextAnswer(BaseModel):
    type: Literal["text_answer"]
    text: str


class ClientTiming(BaseModel):
    """Measured in the browser: tap_finish -> first examiner sample played (G3 metric)."""

    type: Literal["client_timing"]
    generation_id: int
    ms: int


ClientEvent = Annotated[
    SessionStart | TapStart | TapFinish | TapInterrupt | PlaybackDone | TextAnswer | ClientTiming,
    Field(discriminator="type"),
]
_client_adapter = TypeAdapter(ClientEvent)


def parse_client_event(raw: str | dict) -> ClientEvent:
    """Parse one client event; raises ValueError on unknown or malformed events."""
    try:
        if isinstance(raw, str):
            return _client_adapter.validate_json(raw)
        return _client_adapter.validate_python(raw)
    except ValidationError as e:
        raise ValueError(str(e)) from e


# server -> client
class State(BaseModel):
    type: Literal["state"] = "state"
    phase: str
    listening: bool
    your_turn: bool = False


class Caption(BaseModel):
    type: Literal["caption"] = "caption"
    role: Literal["student", "examiner"]
    text: str
    final: bool = True
    generation_id: int = 0


class IdeaStatus(BaseModel):
    type: Literal["idea_status"] = "idea_status"
    idea_id: str
    status: str
    quote: str = ""


class AudioEnd(BaseModel):
    """Examiner finished sending audio for this generation; the browser drains, then acks."""

    type: Literal["audio_end"] = "audio_end"
    generation_id: int


class ReportReady(BaseModel):
    type: Literal["report_ready"] = "report_ready"
    session_id: str


class Error(BaseModel):
    type: Literal["error"] = "error"
    code: str
    retryable: bool


class Timing(BaseModel):
    type: Literal["timing"] = "timing"
    stage: str
    ms: int


def export_schema() -> dict:
    """JSON Schema for both directions; written to ws_events.schema.json for TypeScript codegen."""
    server = TypeAdapter(State | Caption | IdeaStatus | AudioEnd | ReportReady | Error | Timing)
    return {"client": _client_adapter.json_schema(), "server": server.json_schema()}
```

and `contracts/config/config.py`:

```python
"""Every environment variable, its default and its effect. Owner: Aryaman. Mirrored in .env.example.

All are optional. With no SARVAM_API_KEY the app runs in sample mode.
"""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    sarvam_api_key: str = ""  # set = live voice
    deepgram_api_key: str = ""  # set = Deepgram STT failover behind Sarvam
    voice_transport: Literal["realtime", "rest"] = "realtime"  # rest = the 6 pm fallback
    sarvam_stt_endpointing: Literal["manual", "vad"] = "manual"  # manual = taps end turns
    sarvam_tts_voice: str = ""  # empty = Bulbul v4 Flash default voice
    safety_silence_secs: float = 3.0  # auto-finish after this much silence following speech
    nudge_secs: float = 6.0  # nudge if no speech this long after tap_start
    explain_max_secs: float = 90.0  # hard cap on the explain turn
    database_path: str = "var/masterji.sqlite"  # SQLite on the mounted volume
    judge_delay_ms: int = 0  # provisional keyword judge only: simulated LLM time (Task 7)

    @property
    def mode(self) -> Literal["live", "sample"]:
        return "live" if self.sarvam_api_key else "sample"
```

Mirror every field in `.env.example` (upper-case names, empty or default values). Change `server/app.py:mode()` to `return Settings().mode`.

- [ ] **Step 5:** `uv run pytest -q` → 7 new tests PASS, gate tests still PASS. Write `contracts/ws_events/ws_events.schema.json` with `uv run python -c "import json; from contracts.ws_events.ws_events import export_schema; print(json.dumps(export_schema(), indent=2))" > contracts/ws_events/ws_events.schema.json`.
- [ ] **Step 5b: `verdict` contract (D26, D27; moved here from Task 8 because the engine and `IdeaStatus` need it now).** Create `contracts/verdict/__init__.py` (empty) and `contracts/verdict/verdict.py`:

```python
"""Judge output for one answer turn, and the idea states the engine derives from it.
Owners: Aryaman + Shubhra (D3). Frozen; add fields only.

JudgeStatus is binary because that is what the bake-off measured (D26). The engine turns it
into an IdeaState using the phase and the follow-up target; the student never sees "wrong".
"""

from typing import Literal

from pydantic import BaseModel, Field

JudgeStatus = Literal["shown", "not_shown"]
IdeaState = Literal["not_assessed", "not_shown_yet", "shown_after_prompt", "shown_unaided"]
IDEA_STATE_RANK: dict[str, int] = {
    "not_assessed": 0, "not_shown_yet": 1, "shown_after_prompt": 2, "shown_unaided": 3,
}
SHOWN: frozenset[str] = frozenset({"shown_after_prompt", "shown_unaided"})


class Verdict(BaseModel):
    idea_id: str
    status: JudgeStatus
    quote: str = ""          # exact snippet of this turn's transcript; "" when not_shown
    turn_id: str
    confidence: float = Field(ge=0.0, le=1.0)


class FollowUp(BaseModel):   # D27: the judge may propose the next question in the same call
    target_idea_id: str
    question: str


class JudgeResult(BaseModel):
    verdicts: list[Verdict]  # one per pack idea the judge assessed (D4 still holds inside)
    follow_up: FollowUp | None = None
```

Add to `tests/test_contracts_lane_a.py`: `test_verdict_rejects_unknown_status` (`status="covered"` raises `ValidationError`), `test_idea_state_rank_order` (`not_assessed < not_shown_yet < shown_after_prompt < shown_unaided`), `test_judge_result_follow_up_optional`. Also type `IdeaStatus.status` as `IdeaState` (import from `contracts.verdict.verdict`). Expected after Step 5: 10 contract tests PASS.
- [ ] **Step 6:** PR tagged `contract`; Shubhra reviews (the screens build against it). Commit `[aryaman] ws_events and config contracts`.

### Task 2: Engine core (pure Python)

**Files:**
- Create: `server/engine/types_provisional.py`, `control_words.py`, `lines.py`, `provisional_judge.py`, `machine.py`, `store.py`, `server/engine/tests/__init__.py`, `server/engine/tests/fixtures/sample_pack.json`
- Test: `server/engine/tests/test_control_words.py`, `server/engine/tests/test_machine.py`

**Interfaces:**
- Consumes: nothing from Pipecat.
- Produces: `VivaMachine(pack, judge, language="hi", explain_max_secs=90.0)` with `start() -> list[Action]`, `async on_turn(text) -> list[Action]`, `nudge() -> list[Action]`, `.phase`, `.statuses`, `.followups_used`; `Action = Say(text, kind) | SetIdeaStatus(idea_id, status, quote) | Listen(max_secs) | SaveGap(idea_id, fixed) | Finish(statuses)`; `Judge = Callable[[str, str, VivaPack], Awaitable[list[Verdict]]]`; `match_control(text) -> "repeat" | "wait" | "skip" | None`; `GapStore(path).save(...)`, `.gaps_for(student_id)`; `KeywordJudge(delay_ms)`.

> **Decision delta (D26 idea states, D27 judge follow-ups). Apply to every Task 2 block below; the box wins where they disagree.**
>
> **Types.** `types_provisional.py` keeps `Idea`, `VivaPack`, `load_pack_json` and drops `Status` and `Verdict`; those come from `contracts.verdict.verdict` (Task 1 Step 5b). `Judge = Callable[[str, str, VivaPack], Awaitable[JudgeResult]]`.
>
> **State derivation (D26), in `VivaMachine`:**
> - Every idea starts `not_assessed`. `statuses: dict[str, IdeaState]`.
> - For each verdict: `shown` in the `explain` phase → `shown_unaided`. `shown` for the idea the current follow-up or re-teach targeted (`self.gap`) → `shown_after_prompt`. `shown` for any other idea during `followup` or `check` → `shown_unaided` (the student brought it up without being asked). `not_shown` → `not_shown_yet`.
> - A state only moves up `IDEA_STATE_RANK`; `not_shown` never downgrades a shown idea.
> - Record the quote and `turn_id` with the state (used by `SetIdeaStatus`, the session record and the report).
> - Open ideas (for the next follow-up or re-teach) are those not in `SHOWN`. The check is `fixed` when the gap's state is in `SHOWN`.
> - `SetIdeaStatus(idea_id, state, quote, turn_id)`; `Finish(statuses)` carries `IdeaState`s.
>
> **Follow-up choice (D27), `_next_after_answer(result: JudgeResult)`:** use `result.follow_up` when all of these hold, otherwise fall back to the pack's written follow-up for the heaviest open idea (the Task 2 code as written):
> 1. `target_idea_id` is in the pack and its state is not in `SHOWN`;
> 2. `question` is non-empty after stripping and at most 200 characters;
> 3. it is not a near-duplicate of a question already asked this session (token Jaccard ≥ 0.84 over `re.findall(r"\w+", text.lower())`, so Devanagari counts);
> 4. `followups_used < MAX_FOLLOWUPS` (still 2).
> A judge question that passes sets `self.gap` to its target and counts as one follow-up, exactly like a pack follow-up. The engine never waits for anything extra: the question arrives in the same judge call.
>
> **`KeywordJudge` (sample mode)** returns a `JudgeResult` with one verdict per idea: `shown` with the first matching term as the quote when at least one term matches, else `not_shown` with `quote=""`, `confidence=0.5`; `follow_up=None` (sample mode always uses pack follow-ups).
>
> **Tests that change.** In `test_machine.py` replace `"covered"` expectations with `"shown_unaided"` (explain turns) or `"shown_after_prompt"` (follow-up target). The "would be 'partial' alone" test becomes `test_not_shown_never_downgrades_shown`. Add: `test_explain_shown_is_unaided`, `test_followup_target_shown_is_after_prompt`, `test_other_idea_in_followup_is_unaided`, `test_judge_followup_used_when_valid`, `test_judge_followup_rejected_when_target_shown` (falls back to the pack question), `test_judge_followup_rejected_when_duplicate`, `test_pack_followup_when_judge_gives_none`, `test_judge_followup_counts_toward_cap`. Step 4 then expects 23 engine tests (15 + 8 new; the renamed test is not new).

- [ ] **Step 1: Write the failing tests.** `server/engine/tests/test_control_words.py`:

```python
import pytest

from server.engine.control_words import match_control


@pytest.mark.parametrize(
    "text,expected",
    [
        ("ek minute ruko", "wait"),
        ("Ruko!", "wait"),
        ("phir se boliye", "repeat"),
        ("दोबारा", "repeat"),
        ("baad mein", "skip"),
        ("photosynthesis is how plants make food", None),
        ("next step mein plants glucose ko store karte hain", None),  # long answer, not a command
        ("", None),
    ],
)
def test_match_control(text, expected):
    assert match_control(text) == expected
```

`server/engine/tests/test_machine.py`:

```python
from pathlib import Path

import pytest

from server.engine.machine import Finish, Listen, SaveGap, Say, SetIdeaStatus, VivaMachine
from server.engine.provisional_judge import KeywordJudge
from server.engine.types_provisional import load_pack_json

PACK = load_pack_json(Path(__file__).parent / "fixtures" / "sample_pack.json")


class CountingJudge(KeywordJudge):
    calls = 0

    async def __call__(self, text, turn_id, pack):
        CountingJudge.calls += 1
        return await super().__call__(text, turn_id, pack)


@pytest.fixture
def m():
    CountingJudge.calls = 0
    machine = VivaMachine(PACK, CountingJudge())
    machine.start()
    return machine


def kinds(actions):
    return [a.kind for a in actions if isinstance(a, Say)]


async def test_warm_up_then_explain_with_90s_cap(m):
    actions = await m.on_turn("haan taiyaar hoon")
    assert kinds(actions) == ["explain"]
    assert Listen(max_secs=90.0) in actions
    assert CountingJudge.calls == 0


async def test_followups_capped_at_two(m):
    await m.on_turn("haan")
    asked = 0
    for t in ["kuch nahi pata", "pata nahi", "no idea"]:
        asked += kinds(await m.on_turn(t)).count("followup")
    assert asked == 2
    assert m.phase in ("check", "done")


async def test_repeat_costs_no_followup_and_no_judge(m):
    await m.on_turn("haan")
    before = CountingJudge.calls
    actions = await m.on_turn("phir se")
    assert kinds(actions) == ["repeat"]
    assert m.followups_used == 0 and CountingJudge.calls == before


async def test_status_never_downgrades(m):
    await m.on_turn("haan")
    await m.on_turn("photosynthesis chlorophyll sunlight")
    assert m.statuses["photosynthesis"] == "covered"
    await m.on_turn("photosynthesis")  # would be 'partial' alone
    assert m.statuses["photosynthesis"] == "covered"


async def test_full_sample_path_saves_fixed_gap(m):
    script = [
        "haan",
        "Photosynthesis mein plants sunlight aur chlorophyll se khana banate hain",
        "Cells glucose todte hain",
        "pata nahi",
        "Glucose todne se energy aati hai",
    ]
    actions = []
    for t in script:
        actions += await m.on_turn(t)
    assert any(isinstance(a, SetIdeaStatus) and a.idea_id == "photosynthesis" for a in actions)
    assert SaveGap("respiration", True) in actions
    assert isinstance(actions[-1], Finish)
    assert CountingJudge.calls == 4  # one per answer turn, none for warm-up


async def test_skip_in_followup_goes_to_reteach(m):
    await m.on_turn("haan")
    await m.on_turn("pata nahi")
    actions = await m.on_turn("baad mein")
    assert kinds(actions) == ["reteach"] and m.phase == "check"


async def test_never_repeats_a_followup():
    machine = VivaMachine(PACK, KeywordJudge())
    machine.start()
    await machine.on_turn("haan")
    said = []
    for t in ["photosynthesis chlorophyll sunlight", "pata nahi", "pata nahi"]:
        said += [a.text for a in await machine.on_turn(t) if isinstance(a, Say)]
    followups = [s for s in said if s.endswith("?") and "Respiration mein cells" not in s]
    assert len(followups) == len(set(followups))
```

Fixture `server/engine/tests/fixtures/sample_pack.json` (provisional; Lane B's reviewed packs replace it):

```json
{
  "chapter_id": "ncert-10-science-en-06",
  "title": "Life Processes",
  "ideas": [
    {
      "id": "photosynthesis",
      "text": "Plants make food from CO2 and water using sunlight and chlorophyll",
      "weight": 3,
      "terms": [
        "photosynthesis",
        "chlorophyll",
        "sunlight",
        "carbon dioxide",
        "प्रकाश संश्लेषण"
      ],
      "followups": [
        "Plants khana kaise banate hain?",
        "Chlorophyll ka kya kaam hai?"
      ],
      "reteach": "Plants sunlight, paani aur carbon dioxide se glucose banate hain; chlorophyll light absorb karta hai.",
      "check_question": "Toh batao, chlorophyll kya karta hai?"
    },
    {
      "id": "respiration",
      "text": "Cells break down glucose to release energy",
      "weight": 2,
      "terms": [
        "respiration",
        "glucose",
        "energy",
        "ATP",
        "श्वसन"
      ],
      "followups": [
        "Cells energy kaise nikalte hain?",
        "Glucose ka cells ke andar kya hota hai?"
      ],
      "reteach": "Respiration mein cells glucose todkar energy (ATP) nikalte hain.",
      "check_question": "Respiration mein energy kahan se aati hai?"
    },
    {
      "id": "transport",
      "text": "Xylem carries water, phloem carries food",
      "weight": 1,
      "terms": [
        "xylem",
        "phloem",
        "transport"
      ],
      "followups": [
        "Paani plant mein upar kaise jaata hai?"
      ],
      "reteach": "Xylem paani le jaata hai aur phloem khana.",
      "check_question": "Phloem kya le jaata hai?"
    }
  ]
}
```

- [ ] **Step 2:** `uv run pytest server/engine -q` → FAIL (modules missing).
- [ ] **Step 3: Implement.** `types_provisional.py`:

```python
"""Provisional pack and verdict types, until Lane B's contracts/viva_pack and contracts/verdict
land. Field names follow the bible plan; when the real contracts merge, only imports change."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Status = Literal["covered", "partial", "missing", "misconception"]


@dataclass(frozen=True)
class Idea:
    id: str
    text: str
    weight: int  # higher = more important; follow-ups go to the heaviest gap
    terms: tuple[str, ...]  # words that show the idea (Hindi, English, Hinglish)
    followups: tuple[str, ...]
    reteach: str
    check_question: str


@dataclass(frozen=True)
class VivaPack:
    chapter_id: str
    title: str
    ideas: tuple[Idea, ...]

    @property
    def keyterms(self) -> list[str]:
        """STT hints: unique terms, heaviest ideas first (Sarvam caps at 50 x 64 chars)."""
        seen: dict[str, None] = {}
        for idea in sorted(self.ideas, key=lambda i: -i.weight):
            for t in idea.terms:
                if len(t) <= 64:
                    seen.setdefault(t, None)
        return list(seen)[:50]


@dataclass(frozen=True)
class Verdict:
    idea_id: str
    status: Status
    quote: str
    turn_id: str
    confidence: float


def load_pack_json(path: Path) -> VivaPack:
    raw = json.loads(path.read_text(encoding="utf-8"))
    ideas = tuple(
        Idea(
            id=i["id"],
            text=i["text"],
            weight=i["weight"],
            terms=tuple(i["terms"]),
            followups=tuple(i["followups"]),
            reteach=i["reteach"],
            check_question=i["check_question"],
        )
        for i in raw["ideas"]
    )
    return VivaPack(chapter_id=raw["chapter_id"], title=raw["title"], ideas=ideas)
```

`control_words.py` (note: strip punctuation only; `\w` would drop Devanagari vowel signs and "दोबारा" would never match):

```python
"""Control words (Q10). Matched on the final transcript before any LLM call.

Lane B's reviewed lists in content/control_words.json replace these defaults when present.
"""

import json
import re
from pathlib import Path
from typing import Literal

Control = Literal["repeat", "wait", "skip"]

DEFAULTS: dict[str, list[str]] = {
    "repeat": ["dobara", "phir se", "repeat", "again", "दोबारा", "फिर से"],
    "wait": ["ruko", "ek minute", "wait", "रुको", "एक मिनट"],
    "skip": ["baad mein", "chhodo", "skip", "next", "बाद में", "छोड़ो"],
}
CONTENT_FILE = Path(__file__).resolve().parents[2] / "content" / "control_words.json"
MAX_WORDS = 4  # a control utterance is short; longer turns are answers


def _load() -> dict[str, list[str]]:
    if CONTENT_FILE.exists():
        return json.loads(CONTENT_FILE.read_text(encoding="utf-8"))
    return DEFAULTS


_LISTS = _load()


def match_control(text: str) -> Control | None:
    # Strip punctuation only: \w would also strip Devanagari vowel signs (category Mc/Mn).
    norm = re.sub(r"[!?.,;:\"'()\-\u0964\u0965]", " ", text.lower()).strip()
    if not norm or len(norm.split()) > MAX_WORDS:
        return None
    for control, phrases in _LISTS.items():
        if any(re.search(rf"(^|\s){re.escape(p)}($|\s)", norm) for p in phrases):
            return control  # type: ignore[return-value]
    return None
```

`lines.py`:

```python
"""Fixed examiner lines. Task 8 pre-renders these to audio; until then they go through TTS."""

LINES = {
    "hi": {
        "greeting": "Namaste! Main Masterji hoon. Aaj hum {title} par baat karenge. Taiyaar ho?",
        "explain": "Achha, ab apne shabdon mein {title} samjhao. Jab ho jaye, button dabana.",
        "wait": "Theek hai, aaram se. Jab taiyaar ho, button dabana.",
        "nudge": "Koi baat nahi, jo yaad hai wahi bolo.",
        "all_covered": "Bahut badhiya! Tumne saare main points cover kar liye.",
        "closing": "Shabaash! Aaj ka report taiyaar hai.",
    },
    "en": {
        "greeting": "Hello! I am Masterji. Today we will talk about {title}. Ready?",
        "explain": "Now explain {title} in your own words. Tap the button when you are done.",
        "wait": "Sure, take your time. Tap the button when you are ready.",
        "nudge": "No problem, just say whatever you remember.",
        "all_covered": "Excellent! You covered all the main points.",
        "closing": "Well done! Your report is ready.",
    },
}
```

`provisional_judge.py`:

```python
"""Keyword judge for sample mode until Lane B's FakeGrader lands. Not an LLM.

delay_ms simulates LLM latency for the judge-budget sweep (Task 10).
"""

import asyncio

from server.engine.types_provisional import Verdict, VivaPack


class KeywordJudge:
    def __init__(self, delay_ms: int = 0):
        self.delay_ms = delay_ms

    async def __call__(self, turn_text: str, turn_id: str, pack: VivaPack) -> list[Verdict]:
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)
        low = turn_text.lower()
        out = []
        for idea in pack.ideas:
            hits = [t for t in idea.terms if t.lower() in low]
            if hits:
                status = "covered" if len(hits) >= 2 else "partial"
                out.append(Verdict(idea.id, status, hits[0], turn_id, 0.5))
        return out
```

`machine.py`:

```python
"""Viva state machine. Pure Python: no Pipecat, no I/O. Owner: Aryaman.

warm_up -> explain (<= 90 s) -> up to 2 follow-ups on the heaviest gap -> re-teach the gap
-> fresh check question -> save the gap -> done (report + parent note are Lane B's).
One judge call per answer turn; control words never reach the judge.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from server.engine.control_words import match_control
from server.engine.lines import LINES
from server.engine.types_provisional import Idea, Status, Verdict, VivaPack

Judge = Callable[[str, str, VivaPack], Awaitable[list[Verdict]]]
MAX_FOLLOWUPS = 2
RANK: dict[Status, int] = {"missing": 0, "misconception": 0, "partial": 1, "covered": 2}


@dataclass
class Say:
    text: str
    kind: str


@dataclass
class SetIdeaStatus:
    idea_id: str
    status: Status
    quote: str


@dataclass
class Listen:
    max_secs: float | None = None


@dataclass
class SaveGap:
    idea_id: str
    fixed: bool


@dataclass
class Finish:
    statuses: dict[str, Status] = field(default_factory=dict)


Action = Say | SetIdeaStatus | Listen | SaveGap | Finish


class VivaMachine:
    def __init__(
        self, pack: VivaPack, judge: Judge, language: str = "hi", explain_max_secs: float = 90.0
    ):
        self.pack = pack
        self.judge = judge
        self.lines = LINES[language]
        self.explain_max_secs = explain_max_secs
        self.phase = "idle"
        self.followups_used = 0
        self.statuses: dict[str, Status] = {i.id: "missing" for i in pack.ideas}
        self.gap: Idea | None = None
        self._last_say: Say | None = None
        self._turns = 0
        self._asked: dict[str, int] = {}

    def _say(self, key_or_text: str, kind: str, **fmt) -> Say:
        text = self.lines.get(key_or_text, key_or_text).format(title=self.pack.title, **fmt)
        self._last_say = Say(text, kind)
        return self._last_say

    def start(self) -> list[Action]:
        self.phase = "warm_up"
        return [self._say("greeting", "greeting"), Listen()]

    def nudge(self) -> list[Action]:
        return [Say(self.lines["nudge"], "nudge")]

    def _heaviest_gap(self) -> Idea | None:
        open_ideas = [i for i in self.pack.ideas if self.statuses[i.id] != "covered"]
        return max(open_ideas, key=lambda i: i.weight, default=None)

    def _apply(self, verdicts: list[Verdict]) -> list[Action]:
        out: list[Action] = []
        for v in verdicts:
            if v.idea_id in self.statuses and RANK[v.status] > RANK[self.statuses[v.idea_id]]:
                self.statuses[v.idea_id] = v.status
                out.append(SetIdeaStatus(v.idea_id, v.status, v.quote))
        return out

    def _next_after_answer(self) -> list[Action]:
        gap = self._heaviest_gap()
        if gap is None:
            self.phase = "done"
            return [self._say("all_covered", "closing"), Finish(dict(self.statuses))]
        n = self._asked.get(gap.id, 0)
        if self.followups_used < MAX_FOLLOWUPS and n < len(gap.followups):
            self.gap = gap
            q = gap.followups[n]
            self._asked[gap.id] = n + 1
            self.followups_used += 1
            self.phase = "followup"
            return [self._say(q, "followup"), Listen()]
        return self._reteach(gap)

    def _reteach(self, gap: Idea) -> list[Action]:
        self.gap = gap
        self.phase = "check"
        return [self._say(f"{gap.reteach} {gap.check_question}", "reteach"), Listen()]

    async def on_turn(self, text: str) -> list[Action]:
        control = match_control(text)
        if control == "repeat" and self._last_say:
            return [Say(self._last_say.text, "repeat"), Listen()]
        if control == "wait":
            return [Say(self.lines["wait"], "wait"), Listen()]
        if self.phase == "warm_up":
            self.phase = "explain"
            return [self._say("explain", "explain"), Listen(max_secs=self.explain_max_secs)]
        if control == "skip":
            if self.phase in ("explain", "followup"):
                gap = self._heaviest_gap()
                if gap is None:
                    return self._next_after_answer()
                return self._reteach(gap)
            if self.phase == "check":
                return self._finish_check(fixed=False)
        self._turns += 1
        verdicts = await self.judge(text, f"t{self._turns}", self.pack)
        actions = self._apply(verdicts)
        if self.phase in ("explain", "followup"):
            return actions + self._next_after_answer()
        if self.phase == "check":
            fixed = self.gap is not None and self.statuses[self.gap.id] == "covered"
            return actions + self._finish_check(fixed)
        return actions

    def _finish_check(self, fixed: bool) -> list[Action]:
        self.phase = "done"
        assert self.gap is not None
        return [
            SaveGap(self.gap.id, fixed),
            self._say("closing", "closing"),
            Finish(dict(self.statuses)),
        ]
```

`store.py`:

```python
"""Gap storage (engine_ tables). Owner: Aryaman."""

import sqlite3
import time
from pathlib import Path


class GapStore:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_gaps (student_id TEXT, chapter_id TEXT,"
            " idea_id TEXT, fixed INTEGER, session_id TEXT, created_at REAL)"
        )

    def save(
        self, student_id: str, chapter_id: str, idea_id: str, fixed: bool, session_id: str
    ) -> None:
        self._db.execute(
            "INSERT INTO engine_gaps VALUES (?, ?, ?, ?, ?, ?)",
            (student_id, chapter_id, idea_id, int(fixed), session_id, time.time()),
        )
        self._db.commit()

    def gaps_for(self, student_id: str) -> list[tuple[str, str, bool]]:
        rows = self._db.execute(
            "SELECT chapter_id, idea_id, fixed FROM engine_gaps WHERE student_id = ?"
            " ORDER BY created_at",
            (student_id,),
        )
        return [(c, i, bool(f)) for c, i, f in rows]
```

- [ ] **Step 4:** `uv run pytest server/engine -q` → 15 PASS.
- [ ] **Step 5: Session record contract (D6, not run).** The report (Lane B) reads only this. `contracts/session_record/session_record.py`:

```python
"""What a finished viva leaves for the report. Owner: Aryaman. Consumed by server/report."""

from pydantic import BaseModel


class IdeaResult(BaseModel):
    idea_id: str
    status: str  # covered | partial | missing | misconception
    quote: str = ""


class SessionRecord(BaseModel):
    session_id: str
    student_id: str
    chapter_id: str
    talk_language: str
    ideas: list[IdeaResult]
    gap_idea_id: str | None = None
    gap_fixed: bool | None = None
    finished_at: float
```

> **Decision delta (D26):** `IdeaResult.status: str` becomes `state: IdeaState`, and `IdeaResult` gains `turn_id: str = ""` and `phase: str = ""` (the design kit's evidence row: which turn, under which circumstances). `SessionRecord` gains `followups_used: int = 0`. The report shows `shown_unaided` as "explained on your own", `shown_after_prompt` as "explained after a hint", `not_shown_yet` as "still to practise", and lists `not_assessed` ideas separately.

Add to `server/engine/store.py`: table `engine_sessions (session_id TEXT PRIMARY KEY, student_id TEXT, chapter_id TEXT, record_json TEXT, finished_at REAL)`, `save_session(record: SessionRecord)` (INSERT OR REPLACE with `record.model_dump_json()`), and `load_session(session_id) -> SessionRecord | None`. Test: save then load returns an equal record. In `server/engine/processor.py`, track quotes from `SetIdeaStatus` and the last `SaveGap`, and on `Finish` build and save the `SessionRecord` before sending `report_ready`.
- [ ] **Step 6:** Commit `[aryaman] viva engine state machine and session record`.

### Task 3: Voice backbone on fakes

**Files:**
- Create: `server/voice/state.py`, `frames.py`, `serializer.py`, `turns.py`, `timing.py`, `services.py`, `sample_script.py`, `pipeline.py`, `server/engine/processor.py`, `server/voice/tests/__init__.py`, root `conftest.py`, `tests/helpers.py`, `tests/fixtures/speech_en_16k.wav`
- Modify: `fakes/stt.py`, `fakes/tts.py`, `server/voice/router.py`, `.github/CODEOWNERS` (add `/conftest.py @aryaman144`)
- Delete: `tests/conftest.py` (its fixture moves to root `conftest.py`, because fixtures in `tests/` are invisible to tests under `server/`)
- Test: `server/voice/tests/test_spine.py`, `server/voice/tests/test_services.py`, `tests/gate/test_gate_voice.py`

**Interfaces:**
- Consumes: Task 1 contracts, Task 2 engine.
- Produces: WebSocket `GET /api/voice/ws?chapter_id=&talk_language=&student_id=`; `build_worker(ws, settings, params, pack, judge, store, http=None) -> PipelineWorker`; `make_stt(settings, language, keyterms) -> FrameProcessor`; `make_tts(settings, language, http=None) -> FrameProcessor`; `TurnState`; `NudgeFrame`, `TurnLimitFrame`.

- [ ] **Step 1: Test fixture audio.** `say -o tests/fixtures/speech_en_16k.wav --data-format=LEI16@16000 "Photosynthesis is how plants make food using sunlight, water and carbon dioxide."` (macOS; any 16 kHz mono 16-bit speech clip of about 5 s works).
- [ ] **Step 2: Shared fixtures.** Root `conftest.py`:

```python
"""Shared pytest fixtures for every lane. Owner: Aryaman. Lanes add fixtures in their own
test folders, not here. Every test runs keyless unless it sets keys itself."""

import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.app import app

FIXTURES = Path(__file__).parent / "tests" / "fixtures"


@pytest.fixture(autouse=True)
def _keyless(monkeypatch):
    for key in ("SARVAM_API_KEY", "DEEPGRAM_API_KEY", "VOICE_TRANSPORT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATABASE_PATH", ":memory:")


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def speech_pcm() -> bytes:
    with wave.open(str(FIXTURES / "speech_en_16k.wav")) as w:
        return w.readframes(w.getnframes())
```

`tests/helpers.py`:

```python
"""WebSocket test helpers shared by voice and gate tests. Owner: Aryaman."""

import json

WS_URL = "/api/voice/ws?chapter_id=ncert-10-science-en-06&talk_language=hi&student_id=s1"


def event(msg: dict) -> dict | None:
    """Decode one received message: JSON event, {'type': 'audio'} for binary, None otherwise."""
    if msg.get("bytes"):
        return {"type": "audio", "generation_id": int.from_bytes(msg["bytes"][:4], "big")}
    if msg.get("text"):
        return json.loads(msg["text"])
    return None


def label(msg: dict) -> str | None:
    """Compact label for order assertions: 'state:True', 'caption:examiner', 'audio'."""
    ev = event(msg)
    if ev is None:
        return None
    if ev["type"] == "state":
        return f"state:{ev['listening']}"
    if ev["type"] == "caption":
        return f"caption:{ev['role']}"
    return ev["type"]


def wait_for(ws, pred, limit: int = 500) -> list[dict]:
    """Receive until pred(event) is true; return every non-audio event seen, including it."""
    seen = []
    for _ in range(limit):
        ev = event(ws.receive())
        if ev is None:
            continue
        if ev["type"] != "audio":
            seen.append(ev)
        if pred(ev):
            return seen
    raise AssertionError(f"condition never met; saw {[e['type'] for e in seen]}")


def send(ws, **ev) -> None:
    ws.send_text(json.dumps(ev))
```

- [ ] **Step 3: Write the failing tests.** `server/voice/tests/test_spine.py`:

```python
import json

from tests.helpers import WS_URL, label


def collect(ws, until: str, limit: int = 300) -> list[str]:
    out = []
    for _ in range(limit):
        lab = label(ws.receive())
        if lab and (not out or lab != "audio" or out[-1] != "audio"):
            out.append(lab)  # collapse runs of audio frames
        if lab == until:
            return out
    raise AssertionError(f"never saw {until}: {out}")


def test_session_start_greets(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "session_start"}))
        ev = collect(ws, "audio")
    assert ev[:2] == ["caption:examiner", "state:False"], ev


def test_tap_turn_round_trip_and_double_finish(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "session_start"}))
        collect(ws, "audio")
        ws.send_text(json.dumps({"type": "tap_start"}))
        ws.send_bytes(b"\x00\x00" * 16000)
        ws.send_text(json.dumps({"type": "tap_finish"}))
        ws.send_text(json.dumps({"type": "tap_finish"}))  # must not count twice
        ev = collect(ws, "caption:examiner")
    assert ev.count("caption:student") == 1, ev
    assert ev.index("state:False") < ev.index("caption:student"), ev


def test_silence_auto_finishes_after_speech(client, speech_pcm):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "tap_start"}))
        for i in range(0, len(speech_pcm), 640):  # 20 ms frames
            ws.send_bytes(speech_pcm[i : i + 640])
        for _ in range(200):  # 4 s of silence, no tap_finish
            ws.send_bytes(b"\x00\x00" * 320)
        ev = collect(ws, "caption:student")
    assert ev[:2] == ["state:True", "state:False"], ev


def test_nudge_after_six_seconds_of_silence(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "tap_start"}))
        for _ in range(350):  # 7 s of silence
            ws.send_bytes(b"\x00\x00" * 320)
        ev = collect(ws, "caption:examiner")
    assert "state:True" in ev and "state:False" not in ev, ev


def test_interrupt_bumps_generation_id(client):
    with client.websocket_connect(WS_URL) as ws:
        ws.send_text(json.dumps({"type": "session_start"}))
        while not (m := ws.receive()).get("bytes"):
            pass
        assert m["bytes"][:4] == b"\x00\x00\x00\x00"
        ws.send_text(json.dumps({"type": "tap_interrupt"}))
        ev = collect(ws, "state:True")
    assert ev[-1] == "state:True"


def test_bad_query_rejected(client):
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/voice/ws?talk_language=hi") as ws:
            ws.receive()
```

`server/voice/tests/test_services.py`:

```python
from pipecat.pipeline.service_switcher import ServiceSwitcher
from pipecat.services.sarvam.stt import SarvamHttpSTTService, SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamHttpTTSService, SarvamTTSService

from contracts.config.config import Settings
from fakes.stt import FakeSTT
from fakes.tts import FakeTTS
from server.voice.services import make_stt, make_tts


def test_sample_mode_uses_fakes():
    s = Settings()
    assert isinstance(make_stt(s, "hi", []), FakeSTT)
    assert isinstance(make_tts(s, "hi"), FakeTTS)


def test_live_realtime_builds_sarvam_without_network(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    s = Settings()
    assert isinstance(make_stt(s, "hi", ["chlorophyll"] * 80), SarvamRealtimeSTTService)
    assert isinstance(make_tts(s, "hi"), SarvamTTSService)


def test_deepgram_key_adds_failover(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dummy")
    assert isinstance(make_stt(Settings(), "hi", []), ServiceSwitcher)


async def test_rest_flag_swaps_in_http_services(monkeypatch):
    import aiohttp

    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    monkeypatch.setenv("VOICE_TRANSPORT", "rest")
    s = Settings()
    assert isinstance(make_stt(s, "hi", []), SarvamHttpSTTService)
    async with aiohttp.ClientSession() as http:
        assert isinstance(make_tts(s, "en", http), SarvamHttpTTSService)
```

`tests/gate/test_gate_voice.py`:

```python
"""G1: the whole keyless sample viva over the real WebSocket. Owner: Aryaman."""

import pytest
from pipecat.services.sarvam.stt import SarvamRealtimeSTTService

from tests.helpers import WS_URL, send, wait_for

pytestmark = pytest.mark.gate


def your_turn(ev: dict) -> bool:
    return ev["type"] == "state" and ev.get("your_turn")


def test_sample_viva_end_to_end(client, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("provider client constructed in sample mode")

    monkeypatch.setattr(SarvamRealtimeSTTService, "__init__", boom)
    seen = []
    with client.websocket_connect(WS_URL) as ws:
        send(ws, type="session_start")
        seen += wait_for(ws, your_turn)
        for _ in range(4):
            send(ws, type="tap_start")
            ws.send_bytes(b"\x00\x00" * 3200)
            send(ws, type="tap_finish")
            seen += wait_for(ws, your_turn)
        send(ws, type="tap_start")
        ws.send_bytes(b"\x00\x00" * 3200)
        send(ws, type="tap_finish")
        seen += wait_for(ws, lambda e: e["type"] == "report_ready")
        seen += wait_for(ws, lambda e: e["type"] == "audio_end")  # closing line finished
    types = [e["type"] for e in seen]
    assert sum(1 for e in seen if e["type"] == "caption" and e["role"] == "student") == 5
    assert {"idea_status", "timing", "audio_end", "report_ready"} <= set(types)
    statuses = {e["idea_id"]: e["status"] for e in seen if e["type"] == "idea_status"}
    assert statuses == {"photosynthesis": "covered", "respiration": "covered"}
```

- [ ] **Step 4:** `uv run pytest -q` → FAIL (`/api/voice/ws` missing).
- [ ] **Step 5: Implement.** `server/voice/state.py`:

```python
from dataclasses import dataclass


@dataclass
class TurnState:
    """Per-session state shared by the turn processor, engine processor and serializer."""

    listening: bool = False
    generation_id: int = 0
    phase: str = "idle"
    max_turn_secs: float | None = None
    turn_end_at: float | None = None  # monotonic time of tap_finish / auto-finish
```

`server/voice/frames.py`:

```python
"""Masterji's own Pipecat frames."""

from dataclasses import dataclass

from pipecat.frames.frames import ControlFrame, DataFrame


@dataclass
class NudgeFrame(DataFrame):
    """No speech for nudge_secs after tap_start. Turn processor -> engine."""


@dataclass
class TurnLimitFrame(ControlFrame):
    """Engine -> turn processor (pushed upstream): cap the next turn's length."""

    max_secs: float | None = None
```

`server/voice/serializer.py`:

```python
import json
import struct

from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
)
from pipecat.serializers.base_serializer import FrameSerializer

from contracts.ws_events.ws_events import MIC_SAMPLE_RATE
from server.voice.state import TurnState


class MasterjiSerializer(FrameSerializer):
    """ws_events JSON on text frames; PCM on binary frames (see contracts/ws_events)."""

    def __init__(self, state: TurnState):
        super().__init__()
        self._state = state

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, OutputAudioRawFrame):
            return struct.pack(">I", self._state.generation_id) + frame.audio
        if isinstance(frame, (OutputTransportMessageFrame, OutputTransportMessageUrgentFrame)):
            return json.dumps(frame.message, ensure_ascii=False)
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, bytes):
            return InputAudioRawFrame(audio=data, sample_rate=MIC_SAMPLE_RATE, num_channels=1)
        try:
            return InputTransportMessageFrame(message=json.loads(data))
        except json.JSONDecodeError:
            return None
```

`server/voice/turns.py`:

```python
import time

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams, VADState
from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.ws_events.ws_events import MIC_SAMPLE_RATE, State
from server.voice.frames import NudgeFrame, TurnLimitFrame
from server.voice.state import TurnState

BYTES_PER_SEC = MIC_SAMPLE_RATE * 2
TAP_EVENTS = {"tap_start", "tap_finish", "tap_interrupt"}


class TapTurnProcessor(FrameProcessor):
    """Taps own the turn (Q8). Emits the VAD turn frames that every STT path listens to:
    FakeSTT and Sarvam HTTP (segmented), Sarvam realtime (endpointing="manual"), Deepgram.

    Mic audio passes downstream only while listening. A repeated tap_finish is ignored, so a
    turn never counts twice. Silero VAD only arms the safety auto-finish; it never starts a turn.
    """

    def __init__(
        self,
        state: TurnState,
        safety_silence_secs: float = 3.0,
        nudge_secs: float = 6.0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._s = state
        self._nudge_secs = nudge_secs
        self._vad = SileroVADAnalyzer(
            sample_rate=MIC_SAMPLE_RATE, params=VADParams(stop_secs=safety_silence_secs)
        )
        self._vad.set_sample_rate(MIC_SAMPLE_RATE)  # transports normally do this; we own it
        self._heard_speech = False
        self._nudged = False
        self._turn_bytes = 0

    async def _send_state(self) -> None:
        msg = State(phase=self._s.phase, listening=self._s.listening).model_dump()
        await self.push_frame(OutputTransportMessageUrgentFrame(message=msg))

    async def start_turn(self) -> None:
        if self._s.listening:
            return
        self._s.listening = True
        self._heard_speech = self._nudged = False
        self._turn_bytes = 0
        await self.push_frame(VADUserStartedSpeakingFrame())
        await self._send_state()

    async def finish_turn(self) -> None:
        if not self._s.listening:
            return
        self._s.listening = False
        self._s.turn_end_at = time.monotonic()
        await self.push_frame(VADUserStoppedSpeakingFrame())
        await self._send_state()

    async def interrupt(self) -> None:
        self._s.generation_id += 1  # browser drops audio tagged with the old id
        await self.broadcast_interruption()
        await self.start_turn()

    async def _on_audio(self, frame: InputAudioRawFrame) -> None:
        await self.push_frame(frame)
        self._turn_bytes += len(frame.audio)
        secs = self._turn_bytes / BYTES_PER_SEC
        vad = await self._vad.analyze_audio(frame.audio)
        if vad == VADState.SPEAKING:
            self._heard_speech = True
        elif vad == VADState.QUIET and self._heard_speech:
            await self.finish_turn()
            return
        if self._s.max_turn_secs is not None and secs >= self._s.max_turn_secs:
            await self.finish_turn()
        elif not self._heard_speech and not self._nudged and secs >= self._nudge_secs:
            self._nudged = True
            await self.push_frame(NudgeFrame())

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TurnLimitFrame):
            self._s.max_turn_secs = frame.max_secs
            return
        if isinstance(frame, InputTransportMessageFrame):
            kind = frame.message.get("type") if isinstance(frame.message, dict) else None
            if kind == "tap_start":
                await self.start_turn()
            elif kind == "tap_finish":
                await self.finish_turn()
            elif kind == "tap_interrupt":
                await self.interrupt()
            else:
                await self.push_frame(frame, direction)
            return
        if isinstance(frame, InputAudioRawFrame):
            if self._s.listening:
                await self._on_audio(frame)
            return
        await self.push_frame(frame, direction)
```

`fakes/stt.py` (settings must name every field or Pipecat logs an error):

```python
"""FakeSTT: replays scripted transcripts as a Pipecat STT service. Owner: Aryaman."""

from collections.abc import AsyncGenerator

from pipecat.frames.frames import Frame, TranscriptionFrame
from pipecat.services.settings import STTSettings
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.utils.time import time_now_iso8601


class FakeSTT(SegmentedSTTService):
    """Returns the next scripted line for each tapped turn, whatever the audio says."""

    def __init__(self, script: list[str], **kwargs):
        super().__init__(settings=STTSettings(model=None, language=None), **kwargs)
        self._script = list(script)

    def can_generate_metrics(self) -> bool:
        return False

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame | None, None]:
        text = self._script.pop(0) if self._script else ""
        yield TranscriptionFrame(
            text=text, user_id="", timestamp=time_now_iso8601(), finalized=True
        )
```

`fakes/tts.py`:

```python
"""FakeTTS: stands in for Bulbul with silent 24 kHz audio. Owner: Aryaman."""

from collections.abc import AsyncGenerator

from pipecat.frames.frames import Frame, TTSAudioRawFrame, TTSStartedFrame, TTSStoppedFrame
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService

CHUNK = b"\x00\x00" * 2400  # 100 ms at 24 kHz


class FakeTTS(TTSService):
    """Emits 100 ms of silence per 10 characters, so timing and playback paths still run."""

    def __init__(self, **kwargs):
        settings = TTSSettings(model=None, voice=None, language=None)
        super().__init__(sample_rate=24000, settings=settings, **kwargs)

    def can_generate_metrics(self) -> bool:
        return False

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        yield TTSStartedFrame(context_id=context_id)
        for _ in range(max(1, len(text) // 10)):
            yield TTSAudioRawFrame(
                audio=CHUNK, sample_rate=24000, num_channels=1, context_id=context_id
            )
        yield TTSStoppedFrame(context_id=context_id)
```

`server/engine/processor.py`:

```python
"""Pipecat wrapper around VivaMachine. Owner: Aryaman."""

import time
import uuid

from loguru import logger

from pipecat.frames.frames import (
    Frame,
    InputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.ws_events.ws_events import (
    Caption,
    ClientTiming,
    Error,
    IdeaStatus,
    PlaybackDone,
    ReportReady,
    SessionParams,
    SessionStart,
    State,
    TextAnswer,
    Timing,
    parse_client_event,
)
from server.engine.machine import Action, Finish, Judge, Listen, SaveGap, Say, SetIdeaStatus
from server.engine.machine import VivaMachine
from server.engine.store import GapStore
from server.engine.types_provisional import VivaPack
from server.voice.frames import NudgeFrame, TurnLimitFrame
from server.voice.state import TurnState


class EngineProcessor(FrameProcessor):
    def __init__(
        self,
        state: TurnState,
        params: SessionParams,
        pack: VivaPack,
        judge: Judge,
        store: GapStore,
        explain_max_secs: float = 90.0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._s = state
        self._p = params
        self._store = store
        self.session_id = uuid.uuid4().hex
        self.machine = VivaMachine(pack, judge, params.talk_language, explain_max_secs)

    async def _send(self, model) -> None:
        await self.push_frame(OutputTransportMessageUrgentFrame(message=model.model_dump()))

    async def _run(self, actions: list[Action]) -> None:
        for a in actions:
            if isinstance(a, Say):
                await self._send(
                    Caption(role="examiner", text=a.text, generation_id=self._s.generation_id)
                )
                await self.push_frame(TTSSpeakFrame(text=a.text))
            elif isinstance(a, SetIdeaStatus):
                await self._send(IdeaStatus(idea_id=a.idea_id, status=a.status, quote=a.quote))
            elif isinstance(a, Listen):
                self._s.phase = self.machine.phase
                await self.push_frame(TurnLimitFrame(max_secs=a.max_secs), FrameDirection.UPSTREAM)
                await self._send(State(phase=self._s.phase, listening=False, your_turn=True))
            elif isinstance(a, SaveGap):
                self._store.save(
                    self._p.student_id, self._p.chapter_id, a.idea_id, a.fixed, self.session_id
                )
            elif isinstance(a, Finish):
                self._s.phase = "done"
                await self._send(ReportReady(session_id=self.session_id))

    async def _answer(self, text: str) -> None:
        if self._s.turn_end_at is not None:
            ms = int((time.monotonic() - self._s.turn_end_at) * 1000)
            await self._send(Timing(stage="stt_final", ms=ms))
        t0 = time.monotonic()
        actions = await self.machine.on_turn(text)
        await self._send(Timing(stage="engine", ms=int((time.monotonic() - t0) * 1000)))
        await self._run(actions)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, InputTransportMessageFrame):
            try:
                ev = parse_client_event(frame.message)
            except ValueError:
                await self._send(Error(code="bad_event", retryable=False))
                return
            if isinstance(ev, SessionStart):
                await self._run(self.machine.start())
            elif isinstance(ev, TextAnswer):
                await self._send(Caption(role="student", text=ev.text))
                await self._answer(ev.text)
            elif isinstance(ev, PlaybackDone):
                pass  # examiner audio finished playing in the browser; nothing waits on it yet
            elif isinstance(ev, ClientTiming):
                logger.info(f"timing client_first_audio gen={ev.generation_id} ms={ev.ms}")
            return
        if isinstance(frame, TranscriptionFrame):
            if frame.finalized and frame.text.strip():
                await self._send(Caption(role="student", text=frame.text))
                await self._answer(frame.text)
            return  # never let a transcript reach TTS
        if isinstance(frame, NudgeFrame):
            await self._run(self.machine.nudge())
            return
        await self.push_frame(frame, direction)
```

`server/voice/timing.py`:

```python
import time

from pipecat.frames.frames import (
    Frame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    TTSAudioRawFrame,
    TTSStoppedFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from contracts.ws_events.ws_events import AudioEnd, Timing
from server.voice.state import TurnState


class TtsMarks(FrameProcessor):
    """After TTS: reports end of turn -> first examiner audio byte leaving the server, and
    sends audio_end after each utterance's last audio frame."""

    def __init__(self, state: TurnState, **kwargs):
        super().__init__(**kwargs)
        self._s = state

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TTSAudioRawFrame) and self._s.turn_end_at is not None:
            ms = int((time.monotonic() - self._s.turn_end_at) * 1000)
            self._s.turn_end_at = None
            msg = Timing(stage="first_audio", ms=ms).model_dump()
            await self.push_frame(OutputTransportMessageUrgentFrame(message=msg))
        await self.push_frame(frame, direction)
        if isinstance(frame, TTSStoppedFrame):
            # Non-urgent: queued behind the audio, so it reaches the browser after the last chunk.
            end = AudioEnd(generation_id=self._s.generation_id).model_dump()
            await self.push_frame(OutputTransportMessageFrame(message=end))
```

`server/voice/sample_script.py`:

```python
"""Student side of the keyless sample viva, matched to the sample pack.
Replaced by Lane B's recorded session in fixtures/ when it lands (Q9)."""

SAMPLE_SCRIPT = [
    "Haan, main taiyaar hoon",
    "Photosynthesis mein plants sunlight aur chlorophyll se khana banate hain",
    "Cells glucose todte hain",
    "pata nahi",
    "Glucose todne se energy aati hai",
]
```

`server/voice/services.py`:

```python
"""STT/TTS factories. Sample mode gets fakes; live gets Sarvam (+ Deepgram failover).
The engine never knows which one it is talking to."""

import aiohttp
from pipecat.pipeline.service_switcher import ServiceSwitcher, ServiceSwitcherStrategyFailover
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.sarvam.stt import SarvamHttpSTTService, SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamHttpTTSService, SarvamTTSService
from pipecat.transcriptions.language import Language

from contracts.config.config import Settings
from fakes.stt import FakeSTT
from fakes.tts import FakeTTS
from server.voice.sample_script import SAMPLE_SCRIPT

LANG = {"hi": Language.HI_IN, "en": Language.EN_IN}


def make_stt(settings: Settings, language: str, keyterms: list[str]) -> FrameProcessor:
    if settings.mode == "sample":
        return FakeSTT(script=SAMPLE_SCRIPT)
    terms = [t for t in keyterms if len(t) <= 64][:50]
    if settings.voice_transport == "rest":
        sarvam = SarvamHttpSTTService(
            api_key=settings.sarvam_api_key,
            mode="codemix",
            keyterms=terms,
            settings=SarvamHttpSTTService.Settings(model="saaras:v4", language=LANG[language]),
        )
    else:
        sarvam = SarvamRealtimeSTTService(
            api_key=settings.sarvam_api_key,
            endpointing=settings.sarvam_stt_endpointing,
            sample_rate=16000,
            keyterms=terms,
            settings=SarvamRealtimeSTTService.Settings(
                model="saaras:v4", mode="codemix", language=LANG[language]
            ),
        )
    if not settings.deepgram_api_key:
        return sarvam
    deepgram = DeepgramSTTService(
        api_key=settings.deepgram_api_key,
        sample_rate=16000,
        settings=DeepgramSTTService.Settings(model="nova-3", language="multi"),
    )
    return ServiceSwitcher(
        services=[sarvam, deepgram], strategy_type=ServiceSwitcherStrategyFailover
    )


def make_tts(
    settings: Settings, language: str, http: aiohttp.ClientSession | None = None
) -> FrameProcessor:
    """`http` is required for the REST path; the caller owns and closes it."""
    if settings.mode == "sample":
        return FakeTTS()
    common = dict(
        api_key=settings.sarvam_api_key,
        model="bulbul:v4-flash",
        voice_id=settings.sarvam_tts_voice or None,
        sample_rate=24000,
    )
    if settings.voice_transport == "rest":
        if http is None:
            raise ValueError("REST TTS needs an aiohttp.ClientSession")
        return SarvamHttpTTSService(aiohttp_session=http, **common)
    return SarvamTTSService(**common)
```

`server/voice/pipeline.py`:

```python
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
```

`server/voice/router.py`:

```python
"""HTTP/WebSocket routes for server.voice. Registered once in server/app.py; add routes here only."""

from pathlib import Path

import aiohttp

from fastapi import APIRouter, WebSocket
from pydantic import ValidationError
from pipecat.workers.runner import WorkerRunner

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
```

> **Decision delta (D26):** in `tests/gate/test_gate_voice.py` the expected statuses become `{"photosynthesis": "shown_unaided", "respiration": "shown_unaided"}`; with D26 the sample run also reports `not_shown_yet` for ideas the script never covers, so compare only those two keys. Counts in Step 6 move to 10 contract and 23 engine tests.

- [ ] **Step 6:** `uv run pytest -q` → 35 PASS (7 contracts, 15 engine, 6 spine, 4 services, 3 gate; 46 after the D26 and D27 deltas). `uv run ruff check . && uv run ruff format --check .` → clean.
- [ ] **Step 7:** Commit `[aryaman] voice backbone on fakes`.

### Task 3b: Turn and session state (button-bounded turns, playback latch, persistence, resume)

Task 3 gets audio flowing; this task makes turns and sessions exact. It replaces Task 3's loose `TurnState` with one session state object whose transitions are explicit methods, and fixes one real gap in Task 3: `EngineProcessor` answers on **every** finalized `TranscriptionFrame`. Sarvam realtime and Deepgram can emit several finals for one long answer, which would become several turns and several judge calls, breaking "at most one judge call per answer turn". Here the tap opens and closes the turn, the assembler merges every STT final inside it, and the engine sees exactly one `StudentTurn`.

The design is a proven voice-interview turn model adapted to taps: the button press, not a silence timer, is what identifies a turn. Silence only matters for the 3 s safety auto-finish.

**Files:**
- Modify: `server/voice/state.py` (replace `TurnState` with `SessionState`), `server/voice/turns.py`, `server/voice/timing.py`, `server/engine/processor.py`, `server/engine/machine.py` (turn ids from the turn, snapshot/restore), `server/engine/store.py` (two tables), `server/voice/router.py` (resume), `contracts/ws_events/ws_events.py` (additive fields only)
- Create: `server/voice/assembler.py`, `server/engine/repair.py`
- Test: `server/voice/tests/test_session_state.py`, `server/voice/tests/test_assembler.py`, `server/voice/tests/test_playback_latch.py`, `server/engine/tests/test_persistence.py`, `server/engine/tests/test_repair.py`

**Interfaces:**
- Consumes: Task 2 `VivaMachine`, `GapStore`; Task 3 `TapTurnProcessor`, `EngineProcessor`, `TtsMarks`.
- Produces: `SessionState`, `Floor`, `GenerationTrack`, `StudentTurn`, `TurnAssembler`, `RepairKind`, `GapStore.save_turn / turn_exists / save_snapshot / load_snapshot / start_session` (the existing store class, extended), `VivaMachine.snapshot() -> dict` and `VivaMachine.restore(pack, judge, snap) -> VivaMachine`; ws events `SessionReady`, `IdeaLabel`, `Interrupted`; new fields `State.floor`, `State.turn_id`, `Caption.turn_id`, `Caption.kind`, `SessionParams.session_id`.

#### 1. Two layers of state

| Layer | Owner | Values | Changes when |
|---|---|---|---|
| **Floor** (who may talk) | `SessionState.floor` in `server/voice/state.py` | `examiner_thinking`, `examiner_speaking`, `student_ready`, `student_listening`, `student_finalizing`, `done` | taps, TTS start/stop, `playback_done`, timeouts |
| **Viva phase** (where we are in the viva) | `VivaMachine.phase` | `warm_up`, `explain`, `followup`, `check`, `done` | each `StudentTurn` |

The browser shows the floor (mic button state) and the phase (progress rail). Neither layer reads the other's internals; the engine processor is the only place they meet.

```python
# server/voice/state.py  (spec)
Floor = Literal["examiner_thinking", "examiner_speaking", "student_ready",
                "student_listening", "student_finalizing", "done"]

@dataclass
class GenerationTrack:              # one examiner utterance
    examiner_turn_id: str
    text: str
    sent_chunks: int = 0
    closed: bool = False            # TTS stopped for this generation
    audio_end_sent: bool = False    # D16: audio_end goes out exactly once
    first_audio_at: float | None = None

@dataclass
class SessionState:
    session_id: str
    student_id: str
    chapter_id: str
    talk_language: str
    floor: Floor = "examiner_thinking"
    generation_id: int = 0                      # bumps on every examiner utterance
    examiner_turn_id: str = ""                  # "e1", "e2", ...
    student_turn_id: str = ""                   # "s1", "s2", ... (open or last)
    student_seq: int = 0
    examiner_seq: int = 0
    interrupted: set[int] = field(default_factory=set)
    generations: dict[int, GenerationTrack] = field(default_factory=dict)
    pending_playback_done: int | None = None    # latched ack (section 3)
    stt_recovery: list[str] = field(default_factory=list)  # reasons during the open student turn
    max_turn_secs: float | None = None
    turn_end_at: float | None = None
    repair_used_for: str = ""                   # student_turn_id that already got a repair prompt

    # Every transition sets all related fields at once. Illegal calls return False and change nothing.
    def examiner_thinking(self, text: str) -> int: ...   # gen += 1, examiner_seq += 1, new GenerationTrack, floor
    def examiner_speaking(self) -> bool: ...              # only from examiner_thinking
    def student_ready(self) -> bool: ...                  # from examiner_*; clears stt_recovery
    def student_listening(self) -> bool: ...              # from student_ready; student_seq += 1, new student_turn_id
    def student_finalizing(self) -> bool: ...             # only from student_listening; sets turn_end_at
    def interrupt(self) -> int | None: ...                # from examiner_*: adds generation_id to interrupted,
                                                          # then student_listening(); returns the cut generation
    def done(self) -> None: ...
```

Allowed transitions (anything else is ignored and logged, which is what makes a double tap harmless):

| From | Event | To |
|---|---|---|
| `examiner_thinking` | first TTS audio of the current generation | `examiner_speaking` |
| `examiner_thinking` / `examiner_speaking` | `playback_done` (current gen, TTS done), ack timeout, TTS error | `student_ready` |
| `examiner_thinking` / `examiner_speaking` | `tap_start` or `tap_interrupt` | `student_listening` via `interrupt()` |
| `student_ready` | `tap_start`, or a `text_answer` | `student_listening` |
| `student_listening` | `tap_finish`, safety silence, turn cap | `student_finalizing` |
| `student_finalizing` | assembler emits the `StudentTurn` | `examiner_thinking` (engine replies) |
| any | engine `Finish`, session cap | `done` |

**Change from Task 3:** `your_turn=true` is sent when the floor reaches `student_ready` (after the examiner's audio has played), not when the engine emits `Listen`. `Listen` now only records `max_turn_secs` for the next student turn.

#### 2. Tap rules (the button identifies the turn)

| Client event | Floor | Effect |
|---|---|---|
| `tap_start` | `student_ready` | `student_listening()`, push `VADUserStartedSpeakingFrame`, start passing mic audio |
| `tap_start` / `tap_interrupt` | `examiner_*` | section 4 (interrupt), then as above |
| `tap_start` | `student_listening` / `student_finalizing` | ignored |
| `tap_finish` | `student_listening` | `student_finalizing()`, push `VADUserStoppedSpeakingFrame`, stop passing mic audio; reason `tap` |
| `tap_finish` | anything else | ignored (a turn never counts twice) |
| (no event) 3 s silence after speech | `student_listening` | as `tap_finish`, reason `silence`, with the one-time trailing-word extension below |
| (no event) `max_turn_secs` reached (explain 90 s) | `student_listening` | as `tap_finish`, reason `cap` |
| (no event) 6 s with no speech after `tap_start` | `student_listening` | nudge line; the turn stays open |
| `text_answer` | `student_ready` / `student_listening` | builds a `StudentTurn` directly, reason `text` (typing fallback uses the same path) |

**Trailing-word extension (safety auto-finish only).** If the assembled text so far ends in a connector, the student is mid-thought: wait one extra 2.5 s, once per turn, before auto-finishing. A tap always finishes at once. Connectors: `aur, lekin, par, kyunki, toh, to, ki, jo, matlab, jaise, phir, and, but, so, because, the, a, to, of, with, which, that, or, is, in`.

#### 3. Playback latch (when the student's turn really opens)

1. `examiner_thinking(text)` creates a `GenerationTrack`. Each TTS audio chunk sent for that generation bumps `sent_chunks`; the first one moves the floor to `examiner_speaking` and records `first_audio_at`.
2. When TTS stops for the generation: `closed = True`; if `sent_chunks > 0` and not `audio_end_sent`, send `audio_end(generation_id)` once.
3. Browser `playback_done(generation_id)`:
   - `generation_id != state.generation_id` → stale, ignore.
   - Track not yet closed (the browser can drain a short line before the server sees TTS stop) → latch: `pending_playback_done = generation_id`; consume it the moment the track closes.
   - Otherwise → `student_ready()` and send `State(floor="student_ready", your_turn=True, turn_id=next student id)`.
4. **Ack timeout:** after `audio_end`, if no `playback_done` arrives within (audio seconds sent − seconds already elapsed since first audio) + 2.0 s, force `student_ready()` with reason `ack_timeout`. While the track is still open, re-arm instead of firing.
5. **TTS error:** the caption already carries the line, so send `Error(code="tts_unavailable", retryable=True)`, cancel the TTS generation and go to `student_ready()` with reason `tts_error`. The student can read and answer.

#### 4. Interrupt (tap while the examiner talks, D7)

1. `cut = state.interrupt()`: adds the generation to `interrupted`, and the browser drops any later audio tagged with it.
2. `broadcast_interruption()` and cancel the TTS generation.
3. Record the examiner line **once** per `examiner_turn_id` with `partial=True`, so the transcript shows what was actually said.
4. Send `Interrupted(generation_id=cut, examiner_turn_id=..., partial_text=...)`.
5. Open the student turn exactly as `tap_start` from `student_ready` does.
6. The engine's `_last_say` keeps the **full** line, so "dobara" after an interrupt repeats the whole question.

Target (G3, D7): `tap_interrupt` → `State(floor="student_listening")` in ≤ 1.5 s.

#### 5. Turn assembler (merge every STT final inside one tap window)

```python
# server/voice/assembler.py  (spec)
@dataclass
class StudentTurn:
    turn_id: str                    # "s3"
    text: str                       # merged, single-spaced
    segments: list[str]
    reason: Literal["tap", "silence", "cap", "text"]
    started_at: float
    finalized_at: float
    stt_recovery: list[str]         # copied from SessionState at finalize
    low_confidence: bool

class TurnAssembler:
    def open(self, turn_id: str, now: float) -> None: ...
    def add(self, text: str) -> None: ...          # ignored unless open
    def text(self) -> str: ...                     # merged so far (drives the live caption)
    def looks_incomplete(self) -> bool: ...        # trailing connector (section 2)
    def finalize(self, reason, now, stt_recovery) -> StudentTurn | None: ...  # None if no text; closes
```

- **Dedupe** a new segment against the last 3: equal after lowercasing; or one contains the other and it is longer than 8 characters; or token overlap (Jaccard) ≥ 0.92. Tokenize with `re.findall(r"\w+", text.lower())`, which keeps Devanagari; an ASCII-only tokenizer would score every Hindi pair as 0 and never dedupe.
- **Merge progressive hypotheses:** if the new segment starts with the merged text, replace; if the merged text ends with it, skip; otherwise append with one space.
- **Flush after the tap:** on `student_finalizing`, wait until the STT's final for this turn arrives (segmented STT: its single `TranscriptionFrame`; Sarvam `manual`: the final after `speech_end`; Deepgram: the final after finalize) or `stt_flush_ms` passes (new setting, default 1200 ms), then finalize. Segments arriving after finalize are dropped and logged with the turn id; they never start a second turn.
- **Live caption:** while listening, send `Caption(role="student", final=False, turn_id=...)` with `assembler.text()`; at finalize send one `final=True` caption.
- **Low confidence:** `low_confidence = True` when audio was buffered during an STT reconnect and replay was not confirmed; or replay was confirmed but the text is under 45 characters or under 8 words. With no reconnect during the turn, it is always False. Reconnect reasons (`ws_unavailable`, `send_failed`, `audio_replayed`) come from the STT service's error and connection events; Task 4 confirms which events Pipecat's Sarvam and Deepgram services actually emit.

#### 6. Repairs that cost zero follow-ups (`server/engine/repair.py`)

Checked on the `StudentTurn` before control words and before the judge:

| Kind | Trigger | Examiner says (hi / en) | Judge? | Counts as follow-up? |
|---|---|---|---|---|
| `empty` | no text after flush | "Kuch sunai nahi diya. Button dabakar phir se bolo." / "I didn't catch anything. Tap and try again." | no | no |
| `audio_lost` | `low_confidence` and `repair_used_for != turn_id` | "Awaaz beech mein kat gayi. Ek baar phir bolo?" / "Your audio cut out. Could you say that again?" | no | no |
| `cant_hear` | text matches "awaaz nahi aa rahi", "sunai nahi de raha", "kuch sunai nahi diya", "can't hear", "cannot hear", "no sound" and the examiner's last generation never produced audio | replays the last examiner line | no | no |

A repaired turn is stored (reason and kind) but never judged. At most one `audio_lost` repair per student turn sequence; after that the turn is judged as heard. Never turn silence, denied mic or network loss into a learning gap (design kit). These repairs are the Stage 1 answer to transcript repair (D28, option B). The targeted confirm for confident mishearings is Task 12 in Stage 3.

#### 7. Session persistence and resume (D18)

```sql
-- server/engine/store.py  (engine_ prefix)
CREATE TABLE IF NOT EXISTS engine_session_state (
  session_id TEXT PRIMARY KEY, student_id TEXT, chapter_id TEXT, talk_language TEXT,
  status TEXT,            -- active | finished | abandoned
  machine_json TEXT,      -- VivaMachine.snapshot()
  last_examiner_text TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS engine_turns (
  session_id TEXT, seq INTEGER, turn_id TEXT, speaker TEXT,   -- student | examiner
  text TEXT, reason TEXT, repair TEXT, generation_id INTEGER,
  partial INTEGER, created_at REAL, PRIMARY KEY (session_id, turn_id));
```

- **Write as you go:** every `StudentTurn` is written when it finalizes; every examiner line once per `examiner_turn_id` (partial if interrupted). After each engine step, `save_snapshot` writes `machine_json` (phase, statuses, quotes, followups used, asked counts, gap, last say, turn counter).
- **Never counted twice:** `turn_exists(session_id, turn_id)` is checked before judging; a re-sent or replayed turn is dropped.
- **One active session per student:** `start_session` marks any older `active` row for the same `student_id` as `abandoned`. Siblings on one phone have different `student_id`s and never collide.
- **Resume:** the browser keeps `session_id` from `session_ready`. On reconnect it opens `/api/voice/ws?...&session_id=<id>`. If the row is `active`, the router restores `VivaMachine.restore(pack, judge, snapshot)`, sends `SessionReady(resumed=True)`, re-sends the last examiner caption without audio, and sets the floor to `student_ready`. If the row is `finished` or missing, it starts fresh.
- **Finish:** write the `SessionRecord` (D6) and set `status=finished`, then send `report_ready`. If the write fails, send `Error(code="save_failed", retryable=True)` and keep the snapshot so a retry can finish.
- **Session cap (live mode, Stage 4):** a session timer finishes with reason `time_cap` at 5 minutes.

#### 8. Contract additions (all additive; `ws_events` owners Aryaman + Shubhra)

```python
class IdeaLabel(BaseModel):
    idea_id: str
    label: str                       # short chip text; pack idea `label`, else first 4 words of `text`

class SessionReady(BaseModel):       # server -> client, right after session_start (Q4)
    type: Literal["session_ready"] = "session_ready"
    session_id: str
    chapter_id: str
    title: str
    ideas: list[IdeaLabel]
    resumed: bool = False

class Interrupted(BaseModel):        # server -> client
    type: Literal["interrupted"] = "interrupted"
    generation_id: int
    examiner_turn_id: str
    partial_text: str = ""

# new fields on existing models
State.floor: str = ""                # SessionState.floor
State.turn_id: str = ""              # student turn that is open or about to open
Caption.turn_id: str = ""            # "s3" for student captions, "e4" for examiner lines
Caption.kind: str = ""               # greeting | explain | followup | reteach | repeat | nudge | repair | closing
SessionParams.session_id: str | None = None   # resume
IdeaStatus.status: IdeaState                  # D26, typed from contracts.verdict
IdeaStatus.turn_id: str = ""                 # turn whose quote earned the state
```

`label` is a new optional field per idea in `viva_pack` (Lane B); until it lands the label falls back to the first four words of the idea text.

#### Steps

- [ ] **Step 1: Failing tests** (names and assertions):
  - `test_session_state.py`: `test_allowed_transitions` (walks the table above); `test_illegal_transition_is_noop`; `test_double_tap_finish_counts_once` (two `tap_finish` → one `VADUserStoppedSpeakingFrame`, one `StudentTurn`); `test_tap_start_ignored_while_listening`.
  - `test_playback_latch.py`: `test_your_turn_only_after_playback_done`; `test_stale_playback_done_ignored`; `test_playback_done_latched_until_tts_closes`; `test_ack_timeout_opens_turn` (no ack → `student_ready` within audio + 2 s); `test_tts_error_opens_turn_with_caption`; `test_audio_end_sent_once`.
  - `test_assembler.py`: `test_merges_progressive_hypotheses` (`"plants"`, `"plants make food"` → `"plants make food"`); `test_dedupes_devanagari` (`"पौधे भोजन बनाते हैं"` twice → one segment); `test_two_finals_one_turn_one_judge_call` (FakeSTT emits two finals in one tap window → judge called once with the merged text); `test_late_segment_after_finalize_dropped`; `test_trailing_connector_extends_silence_once`; `test_low_confidence_after_unconfirmed_replay`.
  - `test_repair.py`: `test_empty_turn_repairs_without_judge`; `test_audio_lost_repairs_once_then_judges`; `test_cant_hear_replays_last_line`; `test_repairs_cost_zero_followups`.
  - `test_persistence.py`: `test_turn_saved_and_not_rejudged_on_resend`; `test_snapshot_restore_round_trip` (restore gives the same phase, statuses, followups used and last say); `test_resume_resends_session_ready_and_last_caption`; `test_new_session_abandons_older_active_for_same_student`; `test_finish_writes_session_record_then_report_ready`; `test_session_ready_lists_idea_labels`.
  - Interrupt: `test_interrupt_records_partial_once_and_reopens_turn` and `test_repeat_after_interrupt_replays_full_line` in `test_session_state.py`.
- [ ] **Step 2:** `uv run pytest server/voice server/engine -q` → the new tests FAIL (missing modules and fields).
- [ ] **Step 3:** Implement sections 1 to 8 in the files listed. Keep `TapTurnProcessor` as the only place taps are read and `EngineProcessor` as the only place `StudentTurn`s reach the machine.
- [ ] **Step 4:** `uv run pytest -q` → all pass, including Task 3's spine and gate tests updated for `session_ready` and `floor`. `uv run ruff check . && uv run ruff format --check .` → clean.
- [ ] **Step 5:** Headless check: `uv run python scripts/ws_client.py --fast` still completes the sample viva. Task 4's client needs no change: it waits for `your_turn` and `audio_end`, and `your_turn` now arrives at `student_ready`.
- [ ] **Step 6:** Commit `[aryaman] turn and session state: tap-bounded turns, playback latch, repairs, resume`.

### Task 3c: Section-by-section viva, the whole chapter in one session (D29 to D32, D34, D36, D44, D45)

**Why:** a student can't explain a whole chapter cold. The viva walks every NCERT section of the chapter in book order, one at a time, in a single session.

**The key simplification (D45):** a section is treated exactly as an idea is treated today. The engine's idea machinery (D26 states, binary judge, D27 follow-ups and their validation, chips, gaps, the record) keeps working with one unit per section; what changes is that the units are walked in book order, each with its own opener and up to 2 follow-ups.

**Feasibility and effort (rechecked after D44/D45):** feasible with what exists; no new service, container or table. About 3 to 4 h with tests: provisional `Section` type and demo pack 0.5 h; machine section loop 1.5 to 2 h (most of the 15 machine tests change); processor and `session_ready` wiring 0.5 to 1 h; Devanagari fixed lines, sample script and gate 0.5 to 1 h. Risk: Lane B's sections are not in `viva_pack` yet, so this runs on the provisional type and switches imports in Task 9.

**What a whole-chapter session means:** each section takes roughly 1.5 to 2.5 minutes (opener, answer, up to 2 follow-ups), so a session is several times the 10 minutes A3 describes. A dropped connection or a closed tab reconnects with its `session_id` and resumes at the current section (D18). A new session for the chapter starts at section 1.

**Files:**
- Modify: `server/engine/types_provisional.py`, `server/engine/tests/fixtures/sample_pack.json`, `server/engine/machine.py`, `server/engine/lines.py`, `server/engine/processor.py`, `server/voice/sample_script.py`, `contracts/ws_events/ws_events.py` (additive), `contracts/session_record/session_record.py` (additive)
- Test: `server/engine/tests/test_sections.py`, updates to `test_machine.py`, `test_persistence.py`, `tests/gate/test_gate_voice.py`

**Interfaces:**
- Produces:
  - Demo pack (D41, D43, D45), names aligned with Lane B's draft where they exist: `Section(id: str, order: int, number: str, title: str, text: str, opener: str, starter_cue: str, followups: tuple[str, ...], reteach: str, check_question: str, terms: tuple[str, ...] = ())` replaces the provisional `Idea`; `VivaPack(chapter_id, title, sections: tuple[Section, ...])` sorted by `order`; `keyterms` stays and is empty until per-section terms are added (S4, later). `reteach` and `check_question` are the fallbacks for the AI-written ones (D38) and what keyless mode uses.
  - `VivaMachine` loads all sections at session start and tracks `section_index`; `snapshot()` / `restore()` carry it (D18).
  - Wire names stay as they are (`idea_id`, `IdeaStatus`, `IdeaLabel`) and carry section ids until after the submission (D49), so Shubhra's and Lane B's code needs no rename. `engine_gaps` keeps its `idea_id` column, holding section ids.
  - Chips (D46): the screen shows the current section's number and title plus one dot per section coloured by its state; `session_ready` and `idea_status` already carry everything it needs. `session_ready.ideas` lists every section with its number and title; `State.section_index` ("Section 3 of 11"); `SessionRecord.transcript` (D36).

**Rules:**
1. **Section = one NCERT section or subsection = one database row (D29), treated as an idea (D45).** `order` follows the book's numbering (5.1, 5.2.1 ...). Lane B owns the rows; the engine only reads them.
2. **Order is strictly by `order` (D30).** No gap-first ordering in R2.
3. **Per section:** opener (AI-written from the section text in the style of the pack's fallback questions, pack fallback, D33) → the student answers (cap `explain_max_secs`) → one judge call (D39) returning a binary verdict for this section and an optional follow-up → **move on when the judge says the section is shown or when its 2 follow-ups are used (D31, D45)**, else the follow-up. "Skip" ends the section.
4. **Rewording guard (D45, D55):** every judge call carries the current section's questions and answers plus a one-line list of every question asked in earlier sections, and the prompt forbids asking again for something already asked; code keeps the D27 check (length, duplicate against every asked question, at most 2 per section). Tune the duplicate threshold in Task 8 on real questions; 0.84 word overlap only catches near-identical wording.
5. **States are today's (D26) per section:** `not_assessed` → `not_shown_yet` → `shown_after_prompt` (shown during one of its follow-ups) → `shown_unaided` (shown answering its opener).
6. **Starter cue (D51):** when the first answer to an opener is empty, a "pata nahi", or a nudge fires, Masterji says the section's `starter_cue` once. It costs 0 follow-ups; showing it afterwards counts as `shown_after_prompt`.
7. **Every section of the chapter in one session (D32).** No progress marker.
8. **Cap (D58):** at the 60-minute live cap, finish the current section, mark sections not reached `not_assessed` (not gaps), then the normal ending.
9. **Session end and gaps (D48):** after the last section, save every not-shown section as a gap; re-teach the first not-shown section in book order, ask its check question, mark that gap fixed or not; write the record. With no not-shown section, close without a re-teach.
10. **Hindi in Devanagari with NCERT Hindi terms (D34, D42):** with `talk_language="hi"`, every examiner line is written in Devanagari and uses NCERT Hindi terms. Today's Hindi fixed lines are Roman Hinglish and are rewritten here.
11. **Transcript (D36):** every turn is saved as it happens; on finish the record also carries the ordered transcript for the report.

- [x] **Step 1: Failing tests** in `test_sections.py`: `test_sections_in_book_order`; `test_all_sections_loaded_at_session_start`; `test_move_on_when_section_shown`; `test_move_on_after_two_followups`; `test_followup_rejected_when_duplicate_of_any_asked`; `test_fallback_followup_from_section`; `test_skip_ends_section`; `test_states_unaided_vs_after_prompt`; `test_starter_cue_costs_no_followup`; `test_resume_mid_chapter_keeps_section_index`; `test_new_session_starts_at_section_one`; `test_session_ready_lists_sections`; `test_every_not_shown_section_saved_as_gap`; `test_reteach_first_not_shown_in_book_order`; `test_no_reteach_when_all_shown`; `test_hindi_lines_are_devanagari`.
- [x] **Step 2:** `uv run pytest server/engine/tests/test_sections.py -q` → FAIL (no `Section`).
- [x] **Step 3:** `fakes/grader.py` (D57): recorded `JudgeResult`s per sample turn (one with a follow-up, one with a `missing` note), `judge_delay_ms` kept for Task 7; retire `KeywordJudge`. Provisional `Section`; a demo pack with 3 sections of Life Processes (nutrition, respiration, transport), each with its text, opener, starter cue, 2 to 3 fallback follow-ups, fallback re-teach and check question; Hindi fixed lines rewritten in Devanagari.
- [x] **Step 4:** Machine section loop; snapshot and restore carry `section_index`.
- [x] **Step 5:** Processor: `session_ready` lists the sections, `section_index` in the state event; the record gets the transcript. Open the database in WAL mode with `synchronous=NORMAL` (D40).
- [x] **Step 6:** Sample script and gate follow the section loop; the gate checks every section is visited in order.
- [x] **Step 7:** `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → all pass. Contract changes are additive; tag the PR `contract` (Shubhra approves `ws_events`). Commit `[aryaman] section-by-section viva over the whole chapter (D29 to D32, D44, D45)`.

> **Built 30 Nov (commit below):** the machine keeps each section's own questions and answers in its snapshot (stored in `engine_session_state`), so the end-of-session re-teach and check get the gap section's context from there rather than re-reading `engine_turns`; the judge still sees only D55's context (`JudgeInput`). The starter cue goes out with caption kind `cue`. `State.section_index` is 1-based (0 before the first section and during the re-teach). `SessionRecord` gains `gap_idea_ids` and `transcript`; `Verdict` and `IdeaResult` gain `missing`. All additive.

### Task 4: Headless client and live Sarvam smoke test (about 30 min, uses your keys)

> **Ask Aryaman first (D52):** `SARVAM_API_KEY` in `.env`, and a 5 s Hinglish recording at `tests/fixtures/hinglish_16k.wav` (16 kHz mono WAV).

**Files:**
- Create: `scripts/ws_client.py`

- [x] **Step 1:** Write `scripts/ws_client.py`:

```python
"""Headless Masterji client: plays WAV turns over /api/voice/ws, prints events and latency.

  uv run python scripts/ws_client.py --wav tests/fixtures/speech_en_16k.wav --turns 5
  uv run python scripts/ws_client.py --url ws://localhost:3000 --fast   # no real-time pacing

The WAV must be 16 kHz mono 16-bit. Latency = tap_finish sent -> first examiner audio frame
received (no browser jitter buffer; the browser adds ~240 ms).
"""

import argparse
import asyncio
import json
import statistics
import time
import wave

import websockets

CHUNK = 640  # 20 ms at 16 kHz s16le


def read_pcm(path: str) -> bytes:
    with wave.open(path) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise SystemExit("WAV must be 16 kHz mono 16-bit")
        return w.readframes(w.getnframes())


async def play_turn(ws, pcm: bytes, fast: bool) -> None:
    await ws.send(json.dumps({"type": "tap_start"}))
    for i in range(0, len(pcm), CHUNK):
        await ws.send(pcm[i : i + CHUNK])
        if not fast:
            await asyncio.sleep(0.02)
    await ws.send(json.dumps({"type": "tap_finish"}))


async def until_turn(ws, t_end: float | None) -> tuple[float | None, bool]:
    """Read until it's the student's turn and the examiner's line has finished streaming,
    as a real student would wait. Returns (first-audio ms, finished)."""
    first, my_turn = None, False
    while True:
        msg = await ws.recv()
        if isinstance(msg, bytes):
            if first is None and t_end is not None:
                first = (time.monotonic() - t_end) * 1000
            continue
        ev = json.loads(msg)
        if ev["type"] == "caption":
            print(f"  {ev['role']:>8}: {ev['text']}")
        elif ev["type"] in ("idea_status", "timing", "error"):
            print(f"  {ev}")
        if ev["type"] == "report_ready":
            return first, True
        if ev["type"] == "state" and ev.get("your_turn"):
            my_turn = True
        if ev["type"] == "audio_end" and my_turn:
            return first, False


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://localhost:3000")
    ap.add_argument("--wav", default="tests/fixtures/speech_en_16k.wav")
    ap.add_argument("--turns", type=int, default=5)
    ap.add_argument("--chapter", default="ncert-10-science-en-06")
    ap.add_argument("--lang", default="hi")
    ap.add_argument("--fast", action="store_true")
    a = ap.parse_args()
    pcm = read_pcm(a.wav)
    uri = f"{a.url}/api/voice/ws?chapter_id={a.chapter}&talk_language={a.lang}&student_id=cli"
    lat: list[float] = []
    async with websockets.connect(uri, max_size=None) as ws:
        await ws.send(json.dumps({"type": "session_start"}))
        await until_turn(ws, None)
        for n in range(a.turns):
            print(f"turn {n + 1}")
            await play_turn(ws, pcm, a.fast)
            first, done = await until_turn(ws, time.monotonic())
            if first is not None:
                lat.append(first)
            if done:
                break
    if lat:
        p95 = sorted(lat)[max(0, round(0.95 * len(lat)) - 1)]
        print(f"first audio ms: median {statistics.median(lat):.0f}, p95 {p95:.0f}, n={len(lat)}")


if __name__ == "__main__":
    asyncio.run(main())
```

- [x] **Step 2: Sample mode check.** `uv run uvicorn server.app:app --port 3000` in one terminal; `uv run python scripts/ws_client.py --fast` in another. Expected: 5 turns of captions, 4 idea statuses, a `first audio ms` line. With `JUDGE_DELAY_MS=1000` on the server, median ≈ 1050 ms (checked on 29 Nov).
- [x] **Step 3: Record a Hinglish clip.** 5 s, 16 kHz mono: "photosynthesis mein chlorophyll light absorb karta hai" → `tests/fixtures/hinglish_16k.wav`.
- [x] **Step 4: Live run.** Local `.env` with `SARVAM_API_KEY`; restart the server; `uv run python scripts/ws_client.py --wav tests/fixtures/hinglish_16k.wav --turns 5` (real-time pacing). Expected: student captions contain "chlorophyll"; `stt_final` and `first_audio` timings print.
- [x] **Step 5: If no final transcript arrives,** set `SARVAM_STT_ENDPOINTING=vad` and repeat; record which mode works.
- [x] **Step 6:** Put the numbers (STT final ms, first audio ms, mode used) in the PR description and the team chat. The headless client has no jitter buffer; the G3 number is the browser's `client_timing` (D17), which adds about 240 ms. Commit `[aryaman] headless client and live smoke numbers`.

> **Live smoke, 30 Nov 01:50 (Sarvam realtime STT, `endpointing=manual`, Bulbul TTS, headless client, real-time pacing, 5 turns of a 6.1 s Hinglish clip):** `stt_final` 275 to 309 ms after the tap; first examiner audio median 523 ms, p95 589 ms (browser adds about 240 ms, so about 760 ms at G3). Manual endpointing works; the VAD fallback (Step 5) was not needed. Sarvam returns code-mixed text: Hindi words in Devanagari, English words in Latin ("भाई मैं तेरे को script भेज देता हूँ"), so the judge prompt, control words and the don't-know list must accept both scripts. The clip stays out of git (`.gitignore`); it is not the planned chlorophyll sentence, so the STT-hint check moves to Task 5.

### Task 5: Live STT/TTS, Deepgram failover, REST flag

> **Ask Aryaman first (D52):** `DEEPGRAM_API_KEY` in `.env` (Step 2); the Hindi and English voice names from Shubhra for `SARVAM_TTS_VOICE` (Step 3b, D14).

`server/voice/services.py` from Task 3 already builds these; this task proves them live.

- [x] **Step 1:** Live run with Sarvam only (Task 4 command, 10 turns); measure Bulbul first audio over 18 samples (`first_audio` timings).
- [x] **Step 2:** Add `DEEPGRAM_API_KEY`; run 10 turns; then force failover by setting a wrong `SARVAM_API_KEY`. Expected: log line from `on_service_switched`, transcripts continue from Deepgram.
- [x] **Step 3:** `VOICE_TRANSPORT=rest`; run 10 turns. Expected: same captions; note latency difference.
- [x] **Step 3b:** Set `SARVAM_TTS_VOICE` to the Hindi and English voices Shubhra picks from Sarvam's catalogue (D14).
- [ ] **Step 3c:** Fixed lines from `server/engine/lines.py` are pre-rendered offline to 24 kHz mono WAV (D21) and played instead of live TTS; renderer per Q9.
- [ ] **Step 3d (STT hints, checked in Pipecat 1.17.0 source):** realtime `SarvamRealtimeSTTService` takes `keyterms` only when its WebSocket connects (a constructor argument, at most 50 terms of 64 characters; not a runtime setting: `config.update` accepts only language, stream type, mode, prompt and VAD tuning), so hints can't be swapped per section without reconnecting. The REST service sends `keyterms` with every request. Deepgram's `keyterm` is a setting, applied by reconnecting. Plan: one chapter-wide hint list at connect, when per-section terms are added (S4, later). Test here whether the runtime-updatable `prompt` biases recognition toward the current section's terms (Sarvam documents it only as a decoding prompt; unverified).
- [x] **Step 4:** Add `pytest.mark.live` tests that wrap Steps 1 to 3 with the client (skip when keys are absent).
- [x] **Step 5:** Commit `[aryaman] live Sarvam, Deepgram failover, REST path`.

> **Live results, 30 Nov 02:00 to 02:40 (headless client, real-time pacing, the 6.1 s Hinglish clip):**
> - **Sarvam realtime (Steps 1, 2):** 20 Bulbul samples, first audio median 510 ms, p95 585 ms; `stt_final` 275 to 362 ms. With Deepgram on standby the numbers are the same.
> - **Failover (Step 2):** a wrong key on Sarvam STT only (a wrong shared key also kills Sarvam TTS, so it proves nothing). The switcher logs `stt failover: now using DeepgramSTTService#0` and turns continue. Two bugs found and fixed: (1) the processor dropped every `TranscriptionFrame` with `finalized=False`, which is how Deepgram sends its segments in Pipecat 1.17 (finals carry text; `finalized` only marks the end of the utterance; interim guesses are `InterimTranscriptionFrame`), so every turn came back empty; interim guesses now become live captions and `TranscriptionFinalizedFrame` closes the turn; (2) Deepgram `language="multi"` heard Hindi as Telugu in 5 of 6 turns; pinned to `hi` / `en-IN`, the transcript matches Sarvam's. On Deepgram `stt_final` is 466 to 493 ms and first audio median 670 ms.
> - **REST (Step 3):** works; `stt_final` 600 to 940 ms, first audio median 2060 ms, p95 5220 ms (the 300-character re-teach takes 4.7 s). The re-teach first timed out at Pipecat's 3 s default; REST TTS now waits 10 s. REST stays the last-resort path only.
> - **TTS language bug (fixed):** Pipecat's Sarvam TTS defaults to English; the factory now always passes the talk language. Task 4's numbers were taken before this fix.
> - **Voices (Step 3b):** placeholders `ritu_hi_edtech` / `ritu_en_edtech` (one female persona, Sarvam's education style) until Shubhra picks (D14); `SARVAM_TTS_VOICE` overrides both.
> - **Step 4:** `tests/live/test_live_voice.py` (realtime, REST, failover; 3 pass in about 2 min). `live` is opt-in (`uv run pytest -m live`) so a plain run never spends API credit.
> - **Not done:** Step 3c (pre-rendered fixed lines) needs Aryaman's go-ahead (over 20 minutes); Step 3d (does the `prompt` bias recognition toward section terms) needs a clip that says the section's science terms.

### Task 6: G1 in Docker, tag `safety-net`

- [ ] **Step 1:** Dockerfile (Node 22 builds `web/` when `web/package.json` exists; Python 3.12-slim runs `uvicorn server.app:app --host 0.0.0.0 --port 3000`), `docker-compose.yml` with `${VAR:-}` keys only, `scripts/gate.sh` as in the overall plan. These are Stage 0 infra and get their own short plan; not written out here.
- [ ] **Step 2:** `bash scripts/gate.sh` → build ≤ 10 min, health 200 `sample`, marker present, `pytest -m gate` 3 PASS.
- [ ] **Step 3:** `git tag safety-net && git push origin safety-net` (after push approval).

### Task 7: Judge-budget sweep

> **Ask Aryaman first (D52):** confirm `SARVAM_API_KEY` is still in `.env` (live STT and TTS run for every delay step, about 50 turns of speech credit).

- [x] **Step 1:** Live keys on; for `JUDGE_DELAY_MS` in 500, 1000, 1500, 2000, 2500: restart the server, run `uv run python scripts/ws_client.py --wav tests/fixtures/hinglish_16k.wav --turns 10`, record median and P95.
- [x] **Step 2:** Judge budget = largest delay where median ≤ 3.5 s and P95 ≤ 5.0 s, minus the browser jitter buffer (240 ms). Post it as the bake-off's hard limit on judge time. Add a row to the decision log.
- [x] **Step 3 (D27):** the budget covers the whole judge call **including** the optional follow-up question (about 20 to 30 extra output tokens). Task 8 times candidates with the follow-up fields in the output, not verdicts alone.

> **Result, 30 Nov 03:40 (live Sarvam STT and TTS, FakeGrader with `JUDGE_DELAY_MS`, the 6.1 s clip, 10 turns per step; the warm-up turn is not judged, so 9 samples each; first examiner audio after the tap, server-side, plus 240 ms for the browser):**
>
> | Judge delay | Median | P95 | Within 3.5 s / 5.0 s |
> |---|---|---|---|
> | 500 ms | 1240 ms | 1737 ms | yes |
> | 1000 ms | 1729 ms | 1743 ms | yes |
> | 1500 ms | 2234 ms | 2622 ms | yes |
> | 2000 ms | 2729 ms | 2801 ms | yes |
> | 2500 ms | 3243 ms | 3579 ms | yes |
>
> Everything except the judge costs about 740 ms at the median (STT final about 290 ms, Bulbul first audio about 210 ms, browser 240 ms), so the median limit binds first, at about 2.75 s of judge time. **Judge budget (D60): 2.5 s per call, the largest tested step**, including the follow-up question in the same output (Step 3). The 240 ms is already added above, so it is not subtracted again. Groq `gpt-oss-120b` took 0.5 to 1.0 s at `low` and 1.25 to 1.45 s at `medium` in the short-prompt probe, so both fit; Task 8 Step 5b re-times it with the real prompt.

### Task 8: `llm` contract, Groq client, judge, accuracy and timing check (moved to Aryaman, D3; D59)

> **Keys (D52): done.** `LLM_PROVIDER=groq`, `LLM_MODEL=openai/gpt-oss-120b`, `LLM_API_KEY` are in the app's `.env` (30 Nov).
>
> **D59 replaces the bake-off (30 Nov, Aryaman):** no model comparison. The judge is Groq `openai/gpt-oss-120b`; the only measurement is the D53 accuracy check on 8 items plus timing, run through the real judge code with the real three-block prompt. Superseded below: the bake-off keys, the harness port, the candidate list, the ranking and the STT clip comparison (Deepgram is proven live as failover in Task 5). Kept: the `llm` contract, quote verifier, three-block prompt, D54 shown rule, D47 `missing`, D55 context, streaming (D37), re-teach from checked content (D38).
>
> **Groq facts (docs and a probe, 30 Nov):**
> - Endpoint `https://api.groq.com/openai/v1/chat/completions` (OpenAI-compatible; the installed `openai` or `httpx` client works), `Authorization: Bearer $LLM_API_KEY`.
> - `response_format: {"type": "json_schema", "json_schema": {"name", "strict": true, "schema"}}`: constrained decoding on gpt-oss-120b. Strict mode needs every property in `required` and `additionalProperties: false` on every object; optional fields are `["string", "null"]`. No streaming and no tools with structured output, so the judge reply is whole (fine: it is validated whole).
> - `reasoning_effort` `low` / `medium` / `high`; `include_reasoning: false` drops the reasoning text. Start with `low`.
> - Prompt caching on gpt-oss-120b: exact-prefix match, cached tokens do not count toward the per-minute limit and cost half. The D34 block order (behaviour, topic, state) is what makes it hit.
> - Probe (one section, 3 answers, short prompt): `low` 530 to 980 ms, about 280 tokens in and 170 to 200 out; `medium` 1250 to 1440 ms, about 500 out. Valid strict JSON every time. All 3 answers came back `not_shown` (the full answer left out oxygen): the D54 rule is strict, as accepted. The Hindi follow-ups used `आप` and `क्लोरोफिल`; the behaviour block must ask for `तुम` and NCERT Hindi terms (`पर्णहरित`).
> - **Limits on this account:** 1,000 requests a day, 8,000 tokens a minute (response headers). At about 1.5K to 2.5K tokens per judge call that is roughly 3 to 5 calls a minute before caching and about 100 to 130 calls a day: a few concurrent students and about 10 full sessions a day. Upgrade to Groq's Developer plan (Settings › Billing › Plans) before the demo and judging; on HTTP 429, a timeout or invalid JSON the call is retried once; if that fails too, the turn gets the pack's next written follow-up with no state change (a verdict is never invented) and the failure is logged.

**Files:**
- Create: `contracts/llm/llm.py`, `contracts/verdict/verdict.py`, `server/llm/client.py`, `server/llm/judge.py`, `server/llm/quote.py`, `server/llm/prompts/judge.md`, `fakes/grader.py`, `server/llm/tests/test_quote.py`, `server/llm/tests/test_judge.py`
- ~~Port: the bible's `bakeoff/`~~ (D59). Create instead: `server/llm/tests/fixtures/judge_check.jsonl` (items j01 to j08 relabelled per section by the D54 rule) and `scripts/judge_check.py` (runs them through the real judge, prints verdict agreement, false credit and timing)

**Interfaces:**
- Produces (contract, not run):

```python
# contracts/verdict/verdict.py  (owners: Aryaman + Lane B)
from typing import Literal
from pydantic import BaseModel

class Verdict(BaseModel):
    idea_id: str
    status: Literal["covered", "partial", "missing", "misconception"]
    quote: str
    turn_id: str
    confidence: float


# contracts/llm/llm.py  (owner: Aryaman)
from typing import Protocol
from pydantic import BaseModel
from contracts.verdict.verdict import Verdict

class LLM(Protocol):
    async def complete_json(self, prompt: str, schema: type[BaseModel]) -> BaseModel: ...
    async def judge(self, turn_text: str, turn_id: str, pack: "VivaPack") -> list[Verdict]: ...
```

`judge` returns a list (D4): one explain answer can cover several ideas, still one LLM call per turn.

> **Decision delta (D26, D27). The box wins over the block above.**
> - `contracts/verdict/verdict.py` is already created in Task 1 Step 5b (binary `JudgeStatus`, `FollowUp`, `JudgeResult`). Task 8 creates only `contracts/llm/llm.py`, with `async def judge(self, turn_text: str, turn_id: str, pack: "VivaPack") -> JudgeResult`.
> - **Prompt:** keep the bible bake-off's judge prompt and output shape (`{"ideas":[{"idea_id","status","quote","confidence"}],"follow_up_target","follow_up_question"}`) so its measured numbers apply. The client maps `shown_unaided` → `shown`, and `follow_up_target` + `follow_up_question` → `FollowUp` (or `None` when the target is null or the question is empty).
> - **Quote verifier (Step 3):** a `shown` verdict whose quote is not in this turn's transcript is downgraded to `not_shown` (not `missing`), with `quote=""`.
> - ~~**Bake-off ranking (Step 2):**~~ (D59: no ranking) lowest false credit among models with ≥ 95% valid JSON; then time to first token; follow-up target accuracy (`fu_best` / `fu_acc`) only breaks ties, since under D45 the target is always the current section; drop any model over the Task 7 budget measured with follow-up fields included.
> - **Accuracy and timing check (D53 as changed by D59):** relabel 8 items per section and run `openai/gpt-oss-120b` on them with the real three-block prompt (D34, D41, D55). Default items: j01 to j08 (Life Processes, the demo and showcase chapter; 6 of the 7 kinds, all but off-topic), section text fetched locally (books stay out of the public repo), one expected verdict each by the D54 rule, and "follow-up needed" instead of a target. The same run times the judge with the real prompt against the Task 7 budget, because the harness prompt is shorter. Pass bar and the runner-up rule: open item S12.
> - **Judge tests (Step 5):** `test_maps_bakeoff_shape_to_judge_result`, `test_null_target_gives_no_follow_up`, `test_bad_quote_downgrades_to_not_shown`, `test_one_llm_call_per_turn`.
> - **FakeGrader (Step 6):** returns recorded `JudgeResult`s, including one with a follow-up, so sample mode exercises the D27 path.

> **Decision delta (D33, D34, D37, D38, D39; Q12 deferred). The box wins over the steps.** D44/D45 replace the "Identifying ideas" bullet: there are no ideas; each section is graded as an idea was (binary), and questions are generated from the section text.
> - **Calls per section:** one opener call, off the critical path: section 1's opener is generated during the greeting and warm-up, section k+1's when section k opens. It is validated (at most 200 characters, not a duplicate of an asked question) and replaced by the pack's `opener` when it is invalid or not ready when needed (D33). One judge call per answer turn, on the critical path, returns one binary verdict for the current section, its quote, and the optional follow-up (D27, D45). Moving to the next section therefore costs only the judge call.
> - **Live evaluator (D39):** option A. The judge call blocks the reply; code decides follow-up or next topic from its verdicts, and the verified verdicts feed the code-built report (D35). No second evaluator call.
> - **Prompt = three blocks (D34), in this order so provider prefix caching covers the first two:** a fixed behaviour block, a topic block swapped per topic, and a small state block rebuilt every turn. Behaviour block (decided): Masterji is a strict but kind teacher; replies in the student's talk language, Hindi always in Devanagari; one question at a time, at most 200 characters; never gives the answer away inside a question, never praises a wrong answer, never uses the student's name, stays inside the chapter; JSON only, in the judge schema. Topic block (decided, D41, D44): chapter title, section number and title, the section's checked text, and the pack's fallback opener, starter cue and follow-ups as the style reference. State block (D45, D55): the current section's questions and answers, every section's state, a one-line list of the questions asked in earlier sections (earlier answers are dropped), follow-ups used on the current section, and this call's instruction. The re-teach and check question at the end rebuild the gap section's topic block and its own questions and answers from the store (`engine_turns`). Write `server/llm/prompts/` to that split. **Size (D55):** with earlier sections trimmed, each call stays about the same size all chapter, apart from the short list of earlier questions; Task 7 still times the judge late in a long session to confirm it.
> - **Shown rule (D54, tunable):** the prompt says a section is shown when the student explains its main points in their own words with no wrong concept; one missing main point means not shown, and the follow-up asks for it.
> - **Report note (D47):** a `not_shown` verdict carries `missing`, at most 120 characters, saying in plain words what the section still needs; the code-built report (D35) shows state, checked quote and this note per section.
> - **Judge items (S6, open):** the bible bake-off's 24 judge items are graded per idea; see the open items for the options.
> - **Streaming (D37):** AI text longer than one sentence (the re-teach) goes to TTS in chunks: first chunk at 24 characters, at most 550 ms of waiting. A follow-up question (at most 200 characters) is validated whole before it is spoken, because the duplicate check needs the full text.
> - **Re-teach (D38)** is written only from the topic block's checked content.
> - **Quote check:** build the strict check as written above. Q12 is reopened once this task's bake-off gives false-credit and false-reject numbers.

- [ ] ~~**Step 1:** Port the bible harness; add candidates~~ (D59: no comparison).
- [ ] ~~**Step 2:** Run the bake-off~~ (D59). Replaced by Step 5b. Note for Lane B: this key's daily limit cannot cover about 7k pack builds; pack building must not depend on it.
- [x] **Step 3: Quote verifier test first.** `server/llm/tests/test_quote.py`: a quote that appears in the turn (Devanagari or Latin, case and spacing ignored) passes; a quote not in the turn is rejected and its verdict downgraded to `missing`.
- [x] **Step 4:** `server/llm/client.py`: one Groq client (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` added to `contracts/config`; strict `json_schema`, `reasoning_effort=low`, `include_reasoning=false`, temperature 0, one retry on 429 or invalid JSON); `complete_json` validates against the schema and retries once with the validation error appended; no student names in prompts (Q11).
- [x] **Step 5:** `server/llm/judge.py`: builds the prompt from the turn and the pack's ideas, calls `complete_json` once, runs the quote verifier, returns `list[Verdict]`. Test with a recorded model response (no network).
- [x] **Step 5b (D53, D56, D59): accuracy and timing check.** Relabel j01 to j08 per section (expected verdict by the D54 rule; "follow-up needed" instead of a target); run `uv run python scripts/judge_check.py` against the live model with the real three-block prompt, 3 passes. Pass bar (D56): no false credit, at least 7 of 8 matching, and judge time median and p95 within the Task 7 budget. If accuracy fails: fix the prompt once, then try `reasoning_effort=medium` if the budget allows. If time fails: `openai/gpt-oss-20b` with the same prompt. If neither passes, ship gpt-oss-120b and log the numbers. About 15 minutes of runs.
- [x] **Step 6:** ~~`fakes/grader.py`~~ moved to Task 3c (D57); here, only add the live judge's recorded responses for its tests.
- [x] **Step 7:** Commit `[aryaman] Groq judge, llm contract, accuracy and timing check`.

> **Built 30 Nov (commit below).**
> - **Files:** `contracts/llm/llm.py` (`LLM.complete_json(system, user, schema, name)`, `LLMError`), `server/llm/client.py` (Groq, strict schema, one retry within `LLM_DEADLINE_SECS`=4 s), `server/llm/quote.py`, `server/llm/judge.py` (`GroqJudge`, `OpenerWriter`, three-block prompt), `server/llm/prompts/judge.md` and `opener.md`, `scripts/judge_check.py`, `server/llm/tests/fixtures/judge_check.jsonl`; 18 judge tests on recorded responses (no network). The live judge runs only with live voice and `LLM_PROVIDER=groq` plus a key; sample mode keeps the FakeGrader.
> - **Accuracy and timing (Step 5b, D56 bar met):** 5 passes over the 8 items (40 calls): 40 of 40 matching, false credit 0, false reject 0, every not-shown verdict with a follow-up, no failed call. Judge time with the real prompt: median 743 to 850 ms, p95 984 to 1041 ms, max 1384 ms, against the 2.5 s budget (D60). Q12: the strict quote check rejected nothing that was right in these runs; it stays strict.
> - **Live (Sarvam voice + Groq):** judge 455 to 1048 ms per turn; first examiner audio median 982 to 1014 ms.
> - **Tuned on live output:** the duplicate threshold is now 0.55 word overlap (a rewording scored 0.62, distinct questions 0.25 to 0.42; 0.84 caught nothing); the prompts say "ask, do not tell" and list the section's NCERT Hindi terms (the model wrote क्लोरोफिल and ऑटोट्रॉफिक before, पर्णहरित and स्वपोषी after). Openers use `reasoning_effort=medium` (0.9 to 1.8 s, prefetched, off the critical path) because at `low` they stated the answer; the judge stays at `low`.
> - **Demo pack:** its first and last units are now the NCERT subsections they actually cover, 5.2.1 Autotrophic Nutrition and 5.4.2 Transportation in Plants (a section-level judge would otherwise expect heterotrophs and human transport).
> - **Not built (deferred):** AI-written re-teach and its streaming to TTS (D37): the end-of-session re-teach uses the pack's checked `reteach` text (D38 holds). The `missing` note sometimes comes back in Hindi although the prompt asks for English; the report shows it as is.
> - **Rate limits:** each judged turn is about 1.3K to 1.6K tokens; the account's 8K tokens a minute still means only a few students at once. Upgrade before the demo (D59).

### Task 9: Pack loader and the live judge swap

- [ ] **Step 1:** When Lane B's `contracts/viva_pack` lands with `load_pack(chapter_id) -> VivaPack` (D5) and a `terms` list per idea (D11), replace imports of `server.engine.types_provisional` and `contracts/verdict` stand-ins; delete the provisional module once tests pass.
- [ ] **Step 2:** In `server/voice/router.py`, replace `load_pack_json(SAMPLE_PACK)` with `load_pack(params.chapter_id)` and `KeywordJudge(...)` with the Task 8 judge (FakeGrader in sample mode).
- [ ] **Step 3:** Re-run Task 7 with the real judge: this is the G3 latency check.

### Task 10: Browser audio and `useViva()` (once Shubhra's Vite setup exists)

Not run yet; type-check with `npx tsc --noEmit` inside `web/` once `react` types are installed there.

- [ ] **Step 1:** `web/public/worklets/capture-worklet.js`:

```js
// Mic -> 16 kHz s16le, posted in 20 ms chunks. Runs in an AudioContext created at 16 kHz,
// so the browser resamples the mic for us. Owner: Aryaman.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buf = new Int16Array(320);
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]));
      this.buf[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.n === this.buf.length) {
        this.port.postMessage(this.buf.buffer.slice(0));
        this.n = 0;
      }
    }
    return true;
  }
}
registerProcessor("masterji-capture", Capture);
```

- [ ] **Step 2:** `web/public/worklets/playback-worklet.js`:

```js
// Examiner audio: 24 kHz s16le ring buffer with a jitter buffer. Owner: Aryaman.
// Starts after 240 ms is buffered; after an underrun the target rises to 320 ms.
// Audio from an older generation_id (before a tap_interrupt) is dropped.
class Playback extends AudioWorkletProcessor {
  constructor() {
    super();
    this.gen = 0;
    this.jitter = Math.round(0.24 * sampleRate);
    this.reset();
    this.port.onmessage = (e) => {
      const m = e.data;
      if (m.type === "push") {
        if (m.gen < this.gen) return;
        if (m.gen > this.gen) {
          this.reset();
          this.gen = m.gen;
        }
        const i16 = new Int16Array(m.pcm);
        const f = new Float32Array(i16.length);
        for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 0x8000;
        this.q.push(f);
        this.buffered += f.length;
      } else if (m.type === "end") {
        if (m.gen === this.gen) this.ended = true;
      } else if (m.type === "flush") {
        this.reset();
        this.gen = m.gen;
      }
    };
  }
  reset() {
    this.q = [];
    this.off = 0;
    this.buffered = 0;
    this.playing = false;
    this.ended = false;
  }
  process(_inputs, outputs) {
    const out = outputs[0][0];
    if (!this.playing && this.buffered > 0 && (this.buffered >= this.jitter || this.ended)) {
      this.playing = true;
      this.port.postMessage({ type: "started", gen: this.gen });
    }
    let i = 0;
    while (this.playing && i < out.length && this.q.length) {
      const head = this.q[0];
      const n = Math.min(out.length - i, head.length - this.off);
      out.set(head.subarray(this.off, this.off + n), i);
      i += n;
      this.off += n;
      this.buffered -= n;
      if (this.off === head.length) {
        this.q.shift();
        this.off = 0;
      }
    }
    if (this.playing && this.q.length === 0) {
      this.playing = false;
      if (this.ended) {
        this.ended = false;
        this.port.postMessage({ type: "drained", gen: this.gen });
      } else {
        this.jitter = Math.round(0.32 * sampleRate);
        this.port.postMessage({ type: "underrun", gen: this.gen });
      }
    }
    for (; i < out.length; i++) out[i] = 0;
    return true;
  }
}
registerProcessor("masterji-playback", Playback);
```

- [ ] **Step 3:** `web/src/voice/events.ts`:

```ts
// Mirror of contracts/ws_events (server -> client). Regenerate from ws_events.schema.json
// once the codegen step exists; keep field names identical. Owner: Aryaman.
export type ServerEvent =
  | { type: "state"; phase: string; listening: boolean; your_turn: boolean }
  | { type: "caption"; role: "student" | "examiner"; text: string; final: boolean; generation_id: number }
  | { type: "idea_status"; idea_id: string; status: string; quote: string }
  | { type: "audio_end"; generation_id: number }
  | { type: "report_ready"; session_id: string }
  | { type: "error"; code: string; retryable: boolean }
  | { type: "timing"; stage: string; ms: number };
```

- [ ] **Step 4:** `web/src/voice/useViva.ts`:

```ts
// The one hook Shubhra's screens use. Owns mic, playback and the WebSocket. Owner: Aryaman.
import { useCallback, useEffect, useRef, useState } from "react";
import type { ServerEvent } from "./events";

export type SessionParams = { chapterId: string; talkLanguage: "hi" | "en"; studentId: string };
export type Caption = { role: "student" | "examiner"; text: string };
export type Viva = {
  connected: boolean;
  phase: string;
  listening: boolean;
  yourTurn: boolean;
  examinerSpeaking: boolean;
  captions: Caption[];
  ideaStatuses: Record<string, { status: string; quote: string }>;
  micLevel: number; // 0..1, for the level meter
  reportSessionId: string | null;
  error: string | null;
  start: () => Promise<void>; // call from a tap: browsers need a gesture for audio
  tap: () => void; // start, finish or interrupt, depending on state
  sendText: (text: string) => void; // typing fallback when the mic is denied
  stop: () => void;
};

function wsUrl(p: SessionParams): string {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const q = new URLSearchParams({
    chapter_id: p.chapterId,
    talk_language: p.talkLanguage,
    student_id: p.studentId,
  });
  return `${proto}://${location.host}/api/voice/ws?${q}`;
}

export function useViva(params: SessionParams): Viva {
  const [connected, setConnected] = useState(false);
  const [phase, setPhase] = useState("idle");
  const [listening, setListening] = useState(false);
  const [yourTurn, setYourTurn] = useState(false);
  const [examinerSpeaking, setExaminerSpeaking] = useState(false);
  const [captions, setCaptions] = useState<Caption[]>([]);
  const [ideaStatuses, setIdeaStatuses] = useState<Viva["ideaStatuses"]>({});
  const [micLevel, setMicLevel] = useState(0);
  const [reportSessionId, setReportSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const ws = useRef<WebSocket | null>(null);
  const capCtx = useRef<AudioContext | null>(null);
  const playCtx = useRef<AudioContext | null>(null);
  const player = useRef<AudioWorkletNode | null>(null);
  const mic = useRef<MediaStream | null>(null);
  const gen = useRef(0);
  const listeningRef = useRef(false);
  const speakingRef = useRef(false);
  const tapFinishAt = useRef<number | null>(null);

  const send = (ev: object) => ws.current?.readyState === 1 && ws.current.send(JSON.stringify(ev));

  const onEvent = useCallback((ev: ServerEvent) => {
    switch (ev.type) {
      case "state":
        listeningRef.current = ev.listening;
        setListening(ev.listening);
        setYourTurn(ev.your_turn);
        setPhase(ev.phase);
        break;
      case "caption":
        setCaptions((c) => [...c, { role: ev.role, text: ev.text }]);
        break;
      case "idea_status":
        setIdeaStatuses((s) => ({ ...s, [ev.idea_id]: { status: ev.status, quote: ev.quote } }));
        break;
      case "audio_end":
        player.current?.port.postMessage({ type: "end", gen: ev.generation_id });
        break;
      case "report_ready":
        setReportSessionId(ev.session_id);
        break;
      case "error":
        setError(ev.code);
        break;
    }
  }, []);

  const start = useCallback(async () => {
    setError(null);
    playCtx.current = new AudioContext({ sampleRate: 24000 });
    await playCtx.current.audioWorklet.addModule("/worklets/playback-worklet.js");
    player.current = new AudioWorkletNode(playCtx.current, "masterji-playback");
    player.current.connect(playCtx.current.destination);
    player.current.port.onmessage = (e) => {
      const m = e.data as { type: string; gen: number };
      if (m.type === "started") {
        speakingRef.current = true;
        setExaminerSpeaking(true);
        if (tapFinishAt.current !== null) {
          send({ type: "client_timing", generation_id: m.gen, ms: Math.round(performance.now() - tapFinishAt.current) });
          tapFinishAt.current = null;
        }
      } else if (m.type === "drained") {
        speakingRef.current = false;
        setExaminerSpeaking(false);
        send({ type: "playback_done", generation_id: m.gen });
      }
    };

    try {
      mic.current = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      capCtx.current = new AudioContext({ sampleRate: 16000 });
      await capCtx.current.audioWorklet.addModule("/worklets/capture-worklet.js");
      const src = capCtx.current.createMediaStreamSource(mic.current);
      const cap = new AudioWorkletNode(capCtx.current, "masterji-capture");
      cap.port.onmessage = (e) => {
        const buf = e.data as ArrayBuffer;
        const s = new Int16Array(buf);
        let sum = 0;
        for (let i = 0; i < s.length; i++) sum += (s[i] / 0x8000) ** 2;
        setMicLevel(Math.min(1, Math.sqrt(sum / s.length) * 4));
        if (listeningRef.current && ws.current?.readyState === 1) ws.current.send(buf);
      };
      src.connect(cap);
    } catch {
      setError("mic_denied"); // screens switch to the typing fallback
    }

    const sock = new WebSocket(wsUrl(params));
    sock.binaryType = "arraybuffer";
    sock.onopen = () => {
      setConnected(true);
      sock.send(JSON.stringify({ type: "session_start" }));
    };
    sock.onclose = () => setConnected(false);
    sock.onmessage = (e) => {
      if (typeof e.data === "string") return onEvent(JSON.parse(e.data) as ServerEvent);
      const g = new DataView(e.data as ArrayBuffer).getUint32(0);
      const pcm = (e.data as ArrayBuffer).slice(4);
      player.current?.port.postMessage({ type: "push", gen: g, pcm }, [pcm]);
    };
    ws.current = sock;
  }, [params, onEvent]);

  const tap = useCallback(() => {
    if (speakingRef.current) {
      gen.current += 1;
      player.current?.port.postMessage({ type: "flush", gen: gen.current });
      speakingRef.current = false;
      setExaminerSpeaking(false);
      send({ type: "tap_interrupt" });
    } else if (listeningRef.current) {
      tapFinishAt.current = performance.now();
      send({ type: "tap_finish" });
    } else {
      send({ type: "tap_start" });
    }
  }, []);

  const sendText = useCallback((text: string) => {
    tapFinishAt.current = performance.now();
    send({ type: "text_answer", text });
  }, []);

  const stop = useCallback(() => {
    ws.current?.close();
    mic.current?.getTracks().forEach((t) => t.stop());
    void capCtx.current?.close();
    void playCtx.current?.close();
  }, []);

  useEffect(() => stop, [stop]);

  return {
    connected, phase, listening, yourTurn, examinerSpeaking, captions, ideaStatuses, micLevel,
    reportSessionId, error, start, tap, sendText, stop,
  };
}
```

- [ ] **Step 5:** Manual check in Chrome and Safari on a phone: greeting plays, tap → speak → tap gives a student caption and an examiner reply; tap during examiner audio stops it at once; mic denied shows `error = "mic_denied"`.
- [ ] **Step 6:** Commit `[aryaman] browser audio and useViva`.

### Task 11: Hardening (detail after G2 numbers)

Items from the overall plan, each to get its own steps once G2 is measured:
- Resume after a network drop (D18): persist `VivaMachine` state per `session_id` after each completed turn; the browser reconnects with `session_id` in the query string and the engine resumes at the last completed turn, so a turn is never counted twice.
- Service timeouts offer retry or save.
- Per-IP rate limit and a session cap in live mode (D51): sessions cap at 60 minutes, and live sessions are limited per IP per day so one visitor can't spend the speech credit.
- G3 check restated (D7): tap to interrupt brings back `listening` in ≤ 1.5 s. Control words ("ruko") count only inside a student turn; there is no open mic while the examiner speaks.
- Recovery after 60 s idle (Sarvam closes idle sockets with 1008).

### Task 12: Targeted transcript confirm (D28 option D, Stage 3 target)

Goal: catch confident mishearings of science terms ("stomata" heard as "tomato") before the judge sees them, without a confirm step on every turn. Task 3b's repairs (option B) stay; this adds one more check.

**Go / no-go at the start of Stage 3:** build only if G3 measured median ≤ 3.0 s (≥ 500 ms headroom), because a confirm adds a round-trip on flagged turns, and only once Shubhra's lavender review chip exists in the viva screen. If not, D28 stays at option B for the submission.

**Files:**
- Create: `server/engine/confirm.py`, `server/engine/tests/test_confirm.py`
- Modify: `server/engine/processor.py` (hold a flagged turn before judging), `contracts/ws_events/ws_events.py` (two additive events)

**Interfaces:**
- Produces: `find_near_miss(text: str, terms: list[str]) -> NearMiss | None` with `NearMiss(heard: str, suggestion: str, score: float)`; server event `ConfirmTerm(turn_id, heard, suggestion)`; client event `ConfirmReply(turn_id, accept: bool, text: str | None = None)`.

**Rules:**
1. Compare the turn's word n-grams (n = number of words in the term, same script only) against the pack's `terms` with normalized edit similarity. Flag when 0.75 ≤ score < 1.0 and the exact term does not appear anywhere in the turn. Cross-script matching (a Devanagari term against a Latin transcript) is out of scope; Sarvam `codemix` output for English science words is UNVERIFIED and gets checked on the bake-off clips first.
2. At most one confirm per student turn, for the highest-scoring near miss.
3. Server sends `ConfirmTerm`; the examiner does not speak. The screen shows "Did you say *stomata*?" with confirm and change.
4. `accept=True` → replace `heard` with `suggestion` in the turn text, then judge. `accept=False` with `text` → use the typed correction, then judge. No reply within 8 s → judge the turn as heard.
5. A confirm costs zero follow-ups, is stored on the turn (`repair="confirm"`), and G3 timing for that turn is reported separately (`Timing(stage="confirm_wait")`) so it does not distort the latency median.

- [ ] **Step 1: Failing tests** in `test_confirm.py`: `test_near_miss_flagged` ("tomato" vs term "stomata"); `test_exact_term_not_flagged`; `test_unrelated_word_not_flagged` (score < 0.75); `test_one_confirm_per_turn`; `test_accept_replaces_and_judges_once`; `test_typed_correction_used`; `test_timeout_judges_as_heard`; `test_confirm_costs_zero_followups`.
- [ ] **Step 2:** `uv run pytest server/engine/tests/test_confirm.py -q` → FAIL (module missing).
- [ ] **Step 3:** Implement the rules above; `rapidfuzz` is not needed (`difflib.SequenceMatcher.ratio()` is enough for short terms, and adds no dependency).
- [ ] **Step 4:** `uv run pytest -q` → all pass; re-run Task 7's sweep and confirm G3 still holds on unflagged turns.
- [ ] **Step 5:** PR tagged `contract` for the two events (Shubhra approves); commit `[aryaman] targeted transcript confirm`.

---

## Deepgram: what it is and what it does for us

Deepgram is a US speech-AI company with speech-to-text models (Nova-3, Flux), text-to-speech (Aura-2, Flux TTS) and a voice-agent API. In this plan it is **only the STT failover** behind Sarvam (Q19).

- **STT, Indic:** Nova-3 lists 11 Indian languages monolingually (Hindi, Bengali, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Punjabi, Odia, Urdu) and supports code-switching for 7 of them, including Hindi. Hinglish uses `language=multi`. No independent Hindi accuracy numbers; Deepgram's own Hinglish article shows WER from 27% to 70% across models, and third parties report Hindi misread as Spanish in `multi` mode. UNVERIFIED for our audio: test it on the bake-off's 20 STT clips.
- **TTS, Indic:** Aura-2 has no Hindi. Flux TTS (`/v2/speak`) lists Hindi, but Pipecat's Deepgram TTS uses `/v1/speak` (Aura), so it is not a drop-in for us. Keep Bulbul for TTS.
- **Cost:** $200 free credit, no card needed (Deepgram's pricing page); enough for a hackathon's failover traffic.

## Decisions (accepted 29 Nov 2026, all with the recommended option)

Ordered by how soon they block work. Status: done = already in this plan's code; action = still to do.

| # | Question | Decision | Rejected alternative | Where |
|---|---|---|---|---|
| D1 | Commit email for the public repo | Aryaman's personal Gmail, set by Aryaman on 29 Nov (public in history; the no-reply address was the first recommendation) | BITS email (private) | Task 0 |
| D2 | Rushil's GitHub handle | Get it today | Shubhra only on Lane B paths for now | CODEOWNERS |
| D3 | Who builds the bake-off and judge while Rushil is away | Aryaman (it feeds Aryaman's live-judge swap) | Shubhra keeps them alongside Lane C and A2/A3 | Task 8 |
| D4 | Does `judge(turn, pack)` return one `Verdict` or a list? | `list[Verdict]`: one explain answer covers several ideas (amended by D27: the list now sits inside `JudgeResult`) | One verdict per call, judge called per idea (breaks "one LLM call per turn") | Lane B `llm` contract |
| D5 | How does the engine get a pack? No contract has a loader | Add `load_pack(chapter_id) -> VivaPack` to the `viva_pack` contract | Engine reads Lane B's tables directly (cross-lane coupling) | Task 8 |
| D6 | What does the report read from the engine? | Engine writes one `engine_sessions` row (statuses, quotes, gaps as JSON) under a small contract; report reads only that | Report reads engine tables freely | Lane B report |
| D7 | When can a student say "ruko"? G3 says "ruko brings back listening ≤ 1.5 s", which implies talking over the examiner with an open mic | Tap is the interrupt; control words only inside a student turn; restate the G3 check as "tap to interrupt → listening ≤ 1.5 s" | Open mic during examiner audio with echo cancellation and barge-in (more latency and echo risk) | Task 3 scope, G3 |
| D8 | Session params: WebSocket query string or `session_start` body | Query string (STT language and keyterms are needed at connect time) | `session_start` body plus a reconnect of the STT socket | Contract |
| D9 | Sarvam endpointing | `manual` (taps end turns) | `vad` with taps only gating audio | Task 4 result |
| D10 | STT language | Fixed per talk language (`hi-IN`/`en-IN`) with `codemix` | Auto-detect per utterance (`language=None`) | Task 5 |
| D11 | Keyterms (STT hints) | Pack terms, heaviest ideas first, ≤ 50; needs a `terms` list per idea in `viva_pack` | No hints | Lane B pack schema |
| D12 | Deepgram at all? | Keep as STT failover (`nova-3`, `multi`), add it to the STT bake-off clips | Drop it; Sarvam REST as the only fallback (same vendor outage risk) | Task 5 |
| D13 | TTS fallback when Bulbul fails | Captions carry the turn, retry Sarvam HTTP TTS; no second TTS vendor | A second vendor with Hindi TTS (no ready Pipecat service found) | Task 10 |
| D14 | Bulbul v4 Flash voice for Hindi and English | Shubhra picks from Sarvam's catalogue (default is an English narration voice) | Model default | Task 5 |
| D15 | Pipecat version | 1.17.0 (checked) | 1.16.x per the bible plan (unchecked APIs) | Task 1 |
| D16 | `playback_done` resent every 120 ms | Send once; resend only after a reconnect (WebSocket is already reliable) | Keep the 120 ms resend | Task 9 |
| D17 | Where G3 latency is measured | In the browser: tap_finish → first sample played (`client_timing`) | Server first byte (misses network and jitter buffer) | G3 |
| D18 | Resume after a network drop (Stage 4) | Persist the machine state per `session_id`; reconnect resumes at the last completed turn | Restart the viva on reconnect | Task 10 |
| D19 | Shared test fixtures | Root `conftest.py` owned by Aryaman (needed for tests under `server/`) | Each lane copies fixtures | Ownership table |
| D20 | Sample viva content while Rushil is away | Provisional Life Processes pack and script in `server/engine/tests/fixtures/` until Lane B's land | Wait for Lane B | Task 3, G1 |
| D21 | Format of pre-rendered fixed lines | 24 kHz WAV (no decoder in the container) | MP3 (needs ffmpeg or a decoder) | Task 5 |
| D22 | Audio over the wire | Raw PCM (32 KB/s up, 48 KB/s down) | Opus (less bandwidth on mobile data, more code) | Task 9 |
| D23 | Docker, compose, gate.sh, CI | A separate short Stage 0 infra plan | Fold into this plan | Task 6 |
| D24 | Turn and session logic | Button-bounded turns with an explicit floor state machine, playback latch, ack timeout, merged STT finals, zero-cost repairs, write-as-you-go persistence and resume (Task 3b) | Task 3's loose `TurnState`, answering on every STT final | Task 3b |
| D25 | How screens get idea chip labels | `session_ready` event with session id, title and one label per idea; optional `label` per idea in `viva_pack` | Screens call a REST endpoint for the pack | Task 3b |
| D26 | Idea status words (Q1) | Option A: the judge says `shown` / `not_shown` (what the bake-off measured); the engine derives `not_assessed`, `not_shown_yet`, `shown_after_prompt`, `shown_unaided` from the phase and the follow-up target; a misconception note can be added later as an optional field | B: judge returns covered / partial / missing / misconception (untested, more false credit). C: A plus a misconception note now | Task 1 Step 5b, Task 2, session record, Task 8 |
| D27 | Where follow-up questions come from (Q2) | Option B: the judge returns an optional follow-up target and question in the same call; the engine validates it and falls back to the pack's written follow-up | A: pack only (not adaptive). C: a second LLM call (doubles LLM time, breaks one call per turn) | Task 1 Step 5b, Task 2, Task 7, Task 8 |
| D28 | Fixing a misheard phrase (Q3) | Option B now: Task 3b repairs (empty turn, lost audio, can't hear), zero follow-ups. Option D as the Stage 3 target: a targeted confirm only for near misses of pack terms (Task 12, go/no-go on G3 headroom) | A: no repair. C: confirm every turn (extra tap and 2 to 5 s per turn) | Task 3b, Task 12 |
| D29 | What a topic is (PRD Q1) | One NCERT section or subsection, stored as one database row (Lane B) | A single idea per topic | Task 3c, Lane B |
| D30 | Topic order (PRD Q2) | Strictly chronological by section number | Saved gap first, then chronological (roadmap) | Task 3c |
| D31 | Follow-ups (PRD Q3) | Up to 2 per topic | 1 per topic; 2 per session | Task 3c |
| D32 | Topics per session (PRD Q4) | Every topic of the chapter in one session, all loaded into the agent state at session start; no progress marker (changed from 5 per session plus a marker, 29 Nov) | 5 per session with a saved marker | Task 3c |
| D33 | Who writes the questions (PRD Q5) | Option C: the AI writes openers and follow-ups; the pack's written question is the fallback | AI only; pack only with AI rephrasing | Tasks 3c, 8 |
| D34 | Prompt shape (PRD Q6) | Option B: behaviour block (fixed, cacheable), topic block (per topic), state block (per turn). Behaviour block: a strict but kind teacher; Hindi written in Devanagari. Topic block: D41. State block being settled | Two blocks (behaviour + topic) | Tasks 3c, 8 |
| D35 | How the report is built (PRD Q9) | Option A: code assembles it from the verified live verdicts and quotes; one AI call only for wording (spoken summary, parent note) | One AI call over the whole transcript | Lane B report, D6 |
| D36 | Transcript storage (PRD Q10) | Every turn saved as it happens plus a final session transcript in the record | Final transcript only | Tasks 3b, 3c |
| D37 | Streaming AI speech (PRD Q11) | Yes: chunks to TTS, first at 24 characters, at most 550 ms wait | Wait for the full text | Task 8 |
| D38 | Re-teach source (PRD Q13) | Only the topic's checked content in the database | Model knowledge | Task 8, Lane B |
| D40 | Storage (PRD Q7) | SQLite (WAL, `synchronous=NORMAL`) plus in-process agent state on the Oracle VM; no Redis | Redis container with topics as keys | Tasks 3c, 6; Lane B hosting |
| D41 | Demo pack and topic block | Each topic carries its section text, a fallback opener, starter cue and follow-ups (also the style reference). *The idea-identification part is superseded by D44* | Hand-written ideas per topic | Tasks 3c, 8 |
| D42 | Science terms in Hindi | NCERT Hindi terms in Devanagari (प्रकाश संश्लेषण) | English term in Devanagari letters; both | Tasks 3c, 8 |
| D44 | Unit of the viva | The section of the chapter, not an idea: no idea component; the prompt generates questions from the section text. The pre-rendered audio for pack lines (proposed late 29 Nov) is dropped; the pre-rendered fixed lines (D21) stay | Ideas as components (D26, D41) | Tasks 3c, 8 |
| D45 | How a section is handled | Exactly as an idea was: D26 states, binary judge verdict per section, follow-up target is the section. Move on when the judge says shown or after 2 follow-ups. A guard stops simply reworded follow-ups (context per D55, which replaced "the whole session in every call"). No hidden checklist per section (S3 rejected). Per-section terms for STT hints can come later (S4). Vaguer grading and report accepted | Partial credit; a hidden checklist | Tasks 3c, 8 |
| D53 | Judge items (S6) | Option C: rank models with the bake-off as it is, then check only the winner on 8 items relabelled per section (about 30 to 40 min) | Relabel all 24; run as is | Task 8 |
| D54 | What counts as "shown" for a section (S10) | Shown when the student explains the section's main points in their own words with no wrong concept; one missing main point means not shown. A starting rule, to be tuned on real answers | Lenient: the gist is enough | Tasks 3c, 8 |
| D55 | Judge context (S11) | The current section's full questions and answers, every section's state, and a one-line list of questions asked in earlier sections; earlier answers dropped. Code keeps every asked question for the duplicate check | The whole session in every call (D45 as first written) | Task 8 |
| D56 | Winner check pass bar (S12) | No false credit, at least 7 of 8 verdicts matching, judge time with the real prompt within the Task 7 budget; ~~else the runner-up~~ (D59: if it fails, fix the prompt once, then `reasoning_effort=medium`, or `gpt-oss-20b` for time); if none passes, ship it and log it | No bar | Task 8 |
| D57 | Keyless judge (S13) | The FakeGrader (recorded verdicts per sample turn, including a follow-up and a `missing` note, with the `judge_delay_ms` knob) moves from Task 8 Step 6 into Task 3c; `KeywordJudge` is retired | Keep the keyword judge with demo terms | Tasks 3c, 7, 8 |
| D59 | LLM for the judge (30 Nov, Aryaman) | Groq `openai/gpt-oss-120b`, no model comparison; only the D53 accuracy check on 8 items plus timing, through the real judge with the real prompt. `reasoning_effort=low`, strict `json_schema`. Upgrade to Groq's Developer plan before the demo (1K requests a day, 8K tokens a minute now) | Bake-off of 5 candidates (Q14); Mistral Large 4 (always reasons, slower) | Tasks 7, 8, 11 |
| D60 | Judge time budget (Task 7) | 2.5 s per judge call including the follow-up question: the largest tested delay where first examiner audio (plus 240 ms for the browser) stays within a 3.5 s median and 5.0 s P95 (measured 3243 ms and 3579 ms) | Extrapolated ceiling about 2.75 s (untested) | Tasks 8, 11 |
| D58 | Hitting the 60-minute cap mid-chapter (S14) | Finish the current section, mark the sections not reached `not_assessed` (not gaps), then the normal ending | Cut immediately | Tasks 3c, 11 |
| D46 | Chips on the viva screen (S5a) | The current section's number and title plus one dot per section coloured by its state | One chip per section; current section only | Shubhra's screens; Task 3c |
| D47 | Report per section (S5b) | State, the student's checked quote, and for a not-shown section a one-line "revise this" note from the judge (`missing`, at most 120 characters) | State and quote only; add the re-teach text | Task 8; Lane B report |
| D48 | Saved gaps and session end (S5c) | Every not-shown section is saved as a gap; the first not-shown section in book order is re-taught and checked at the end | Save only the re-taught one; student picks; re-teach all | Task 3c |
| D49 | Wire names (S9) | Keep `idea_id` / `IdeaStatus` / `IdeaLabel` carrying section ids until after the submission | Rename to `section_*` now | Task 3c, contracts |
| D50 | Splitting chapters into sections (PRD Q14) | Lane B (Rushil) owns it and follows the recommendation: NCERT sections from the book's numbered headings in code; the AI splits only books without numbered headings, once, behind "Preparing"; showcase chapters hand-checked | AI split for every chapter | Lane B |
| D51 | Defaults | Starter cue on a stall (0 follow-ups, counts as after a prompt); live session cap 60 minutes plus a per-IP daily limit | No cue; 5-minute cap | Tasks 3c, 11 |
| D52 | When keys are requested | At the step that needs them, written into each task; Aryaman puts them in `.env` himself | Collect every key up front | Tasks 4, 5, 7, 8 |
| D43 | Building before Lane B's pack | Yes: provisional types and the demo pack, names aligned with Lane B's draft; Task 9 swaps imports | Wait for the final `viva_pack` | Tasks 3c, 9 |
| D39 | Live evaluator (PRD Q8) | Option A: one blocking judge call per answer returns the verdicts and the optional follow-up; code decides follow-up or next topic; the next opener is prefetched | B: no live evaluator; C: a second evaluator in parallel | Tasks 3c, 7, 8 |

**Open as of 30 Nov, about 1 am:** only PRD Q12 (quote check), deferred until Task 8 is built. S12 to S14 were settled as D56 to D58.

**Consequences accepted with D54 (no question):** "shown unaided" becomes rare, more sections use both follow-ups, so sessions run toward the long end (about 2.5 minutes a section) and leave more saved gaps.