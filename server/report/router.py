"""HTTP/WebSocket routes for server.report. Registered once in server/app.py; add routes here only."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/report", tags=["report"])
