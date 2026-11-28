"""HTTP/WebSocket routes for server.tanay. Registered once in server/app.py; add routes here only."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/tanay", tags=["tanay"])
