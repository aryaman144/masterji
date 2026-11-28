"""FastAPI entry. Owner: Aryaman.

Every package's router is registered here in Stage 0. After that nobody edits this file:
new routes go in the owning package's router.py.
"""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from contracts.config.config import Settings
from server.data.router import router as data_router
from server.engine.router import router as engine_router
from server.report.router import router as report_router
from server.tanay.router import router as tanay_router
from server.voice.router import router as voice_router

WEB_DIST = Path(os.getenv("WEB_DIST", Path(__file__).resolve().parent.parent / "web" / "dist"))

app = FastAPI(title="Masterji")

for r in (voice_router, engine_router, data_router, report_router, tanay_router):
    app.include_router(r)


def mode() -> str:
    """'live' when voice keys are set, else 'sample'. Reads env only; never calls a provider."""
    return Settings().mode


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "mode": mode()}


_FALLBACK = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Masterji</title></head>
<body><div id="root" data-app="masterji">Masterji: web build not present yet.</div></body></html>
"""

if (WEB_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
else:

    @app.get("/", response_class=HTMLResponse)
    def fallback_home() -> str:
        return _FALLBACK
