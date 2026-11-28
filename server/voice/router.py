"""HTTP/WebSocket routes for server.voice. Registered once in server/app.py; add routes here only."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/voice", tags=["voice"])
