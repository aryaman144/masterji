"""HTTP/WebSocket routes for server.engine. Registered once in server/app.py; add routes here only."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/engine", tags=["engine"])
