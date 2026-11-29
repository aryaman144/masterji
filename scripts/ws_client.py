"""Headless Masterji client: plays WAV turns over /api/voice/ws, prints events and latency.

  uv run python scripts/ws_client.py --wav tests/fixtures/speech_en_16k.wav --turns 9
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
    first = None
    while True:
        msg = await ws.recv()
        if isinstance(msg, bytes):
            if first is None and t_end is not None:
                first = (time.monotonic() - t_end) * 1000
            continue
        ev = json.loads(msg)
        if ev["type"] == "caption" and ev.get("final", True):
            print(f"  {ev['role']:>8}: {ev['text']}")
        elif ev["type"] in ("idea_status", "timing", "error"):
            print(f"  {ev}")
        if ev["type"] == "report_ready":
            return first, True
        if ev["type"] == "session_ready":
            print(f"  session {ev['session_id']} ({len(ev['ideas'])} sections)")
        if ev["type"] == "audio_end":  # what the browser does once playback drains (D16)
            await ws.send(
                json.dumps({"type": "playback_done", "generation_id": ev["generation_id"]})
            )
        if ev["type"] == "state" and ev.get("your_turn"):
            return first, False


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://localhost:3000")
    ap.add_argument("--wav", default="tests/fixtures/speech_en_16k.wav")
    ap.add_argument("--turns", type=int, default=9)  # the sample session (sample_script.py)
    ap.add_argument("--chapter", default="ncert:jesc105")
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
