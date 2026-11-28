"""Gap and session storage (engine_ tables). Owner: Aryaman."""

import sqlite3
import time
from pathlib import Path

from contracts.session_record.session_record import SessionRecord


class GapStore:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_gaps (student_id TEXT, chapter_id TEXT,"
            " idea_id TEXT, fixed INTEGER, session_id TEXT, created_at REAL)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_sessions (session_id TEXT PRIMARY KEY,"
            " student_id TEXT, chapter_id TEXT, record_json TEXT, finished_at REAL)"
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

    def save_session(self, record: SessionRecord) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO engine_sessions VALUES (?, ?, ?, ?, ?)",
            (
                record.session_id,
                record.student_id,
                record.chapter_id,
                record.model_dump_json(),
                record.finished_at,
            ),
        )
        self._db.commit()

    def load_session(self, session_id: str) -> SessionRecord | None:
        row = self._db.execute(
            "SELECT record_json FROM engine_sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        return SessionRecord.model_validate_json(row[0]) if row else None
