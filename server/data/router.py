"""HTTP/WebSocket routes for server.data. Registered once in server/app.py; add routes here only.

Read-only views of the content DB for the onboarding dropdowns and the chapter picker. With no
content DB present they return empty lists, and the picker shows "coming soon".
"""

from fastapi import APIRouter, HTTPException

from . import store

router = APIRouter(prefix="/api/data", tags=["data"])


@router.get("/facets")
def facets() -> dict:
    """Boards, and the class x medium x subject options that exist, with ready counts."""
    return store.facets()


@router.get("/catalogue")
def catalogue(
    board: str | None = None,
    class_level: int | None = None,
    medium: str | None = None,
    subject: str | None = None,
) -> list[dict]:
    """Chapters for the picker in book order, each with `availability` (ready | coming_soon)."""
    return store.list_catalogue(board, class_level, medium, subject)


@router.get("/chapters/{chapter_id}")
def chapter(chapter_id: str) -> dict:
    ch = store.get_chapter(chapter_id)
    if ch is None:
        raise HTTPException(404, "chapter not found")
    sections = store.get_sections(chapter_id, units_only=True)
    return ch | {
        "units": [
            {"number": s["number"], "title": s["title"], "chars": s["chars"]} for s in sections
        ]
    }
