"""HTTP/WebSocket routes for server.data. Registered once in server/app.py; add routes here only."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/data", tags=["data"])
