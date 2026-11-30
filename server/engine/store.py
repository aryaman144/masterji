"""Gap and session storage (engine_ tables). Owner: Aryaman."""

import json
import sqlite3
import time
from pathlib import Path

from contracts.session_record.session_record import SessionRecord


class GapStore:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        if path != ":memory:":
            # D40: WAL lets the report read while a viva writes; NORMAL is safe with WAL.
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_gaps (student_id TEXT, chapter_id TEXT,"
            " idea_id TEXT, fixed INTEGER, session_id TEXT, created_at REAL)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_sessions (session_id TEXT PRIMARY KEY,"
            " student_id TEXT, chapter_id TEXT, record_json TEXT, finished_at REAL)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_session_state (session_id TEXT PRIMARY KEY,"
            " student_id TEXT, chapter_id TEXT, talk_language TEXT, status TEXT,"
            " machine_json TEXT, last_examiner_text TEXT, updated_at REAL)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_turns (session_id TEXT, seq INTEGER, turn_id TEXT,"
            " speaker TEXT, text TEXT, reason TEXT, repair TEXT, generation_id INTEGER,"
            " partial INTEGER, created_at REAL, PRIMARY KEY (session_id, turn_id))"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS engine_terms (chapter_id TEXT PRIMARY KEY, terms TEXT,"
            " created_at REAL)"
        )

    # ---- chapter terms, written once per chapter by the LLM (D63) -------------------------
    def get_terms(self, chapter_id: str) -> dict | None:
        row = self._db.execute(
            "SELECT terms FROM engine_terms WHERE chapter_id = ?", (chapter_id,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def save_terms(self, chapter_id: str, terms: dict) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO engine_terms VALUES (?, ?, ?)",
                (chapter_id, json.dumps(terms, ensure_ascii=False), time.time()),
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

    # ---- live session state (Task 3b section 7, D18) ---------------------------------
    def start_session(
        self, session_id: str, student_id: str, chapter_id: str, talk_language: str
    ) -> None:
        """One active session per student: older active rows for this student are abandoned."""
        self._db.execute(
            "UPDATE engine_session_state SET status = 'abandoned', updated_at = ?"
            " WHERE student_id = ? AND status = 'active' AND session_id != ?",
            (time.time(), student_id, session_id),
        )
        self._db.execute(
            "INSERT OR IGNORE INTO engine_session_state VALUES (?, ?, ?, ?, 'active', '{}', '', ?)",
            (session_id, student_id, chapter_id, talk_language, time.time()),
        )
        self._db.commit()

    def session_student(self, session_id: str) -> str | None:
        row = self._db.execute(
            "SELECT student_id FROM engine_session_state WHERE session_id = ?", (session_id,)
        ).fetchone()
        return row[0] if row else None

    def session_status(self, session_id: str) -> str | None:
        row = self._db.execute(
            "SELECT status FROM engine_session_state WHERE session_id = ?", (session_id,)
        ).fetchone()
        return row[0] if row else None

    def save_snapshot(self, session_id: str, snapshot: dict, last_examiner_text: str) -> None:
        self._db.execute(
            "UPDATE engine_session_state SET machine_json = ?, last_examiner_text = ?,"
            " updated_at = ? WHERE session_id = ?",
            (json.dumps(snapshot, ensure_ascii=False), last_examiner_text, time.time(), session_id),
        )
        self._db.commit()

    def load_snapshot(self, session_id: str) -> tuple[dict, str] | None:
        """(machine snapshot, last examiner line) for an active session, else None."""
        row = self._db.execute(
            "SELECT machine_json, last_examiner_text FROM engine_session_state"
            " WHERE session_id = ? AND status = 'active'",
            (session_id,),
        ).fetchone()
        if not row or row[0] in (None, "", "{}"):
            return None
        return json.loads(row[0]), row[1] or ""

    def finish_session(self, session_id: str) -> None:
        self._db.execute(
            "UPDATE engine_session_state SET status = 'finished', updated_at = ?"
            " WHERE session_id = ?",
            (time.time(), session_id),
        )
        self._db.commit()

    def save_turn(
        self,
        session_id: str,
        turn_id: str,
        speaker: str,
        text: str,
        reason: str = "",
        repair: str = "",
        generation_id: int = 0,
    ) -> bool:
        """Write a turn once. False when this turn id is already stored (never count twice)."""
        seq = self._db.execute(
            "SELECT COUNT(*) FROM engine_turns WHERE session_id = ?", (session_id,)
        ).fetchone()[0]
        cur = self._db.execute(
            "INSERT OR IGNORE INTO engine_turns VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (
                session_id,
                seq + 1,
                turn_id,
                speaker,
                text,
                reason,
                repair,
                generation_id,
                time.time(),
            ),
        )
        self._db.commit()
        return cur.rowcount == 1

    def turn_exists(self, session_id: str, turn_id: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM engine_turns WHERE session_id = ? AND turn_id = ?", (session_id, turn_id)
        ).fetchone()
        return row is not None

    def mark_partial(self, session_id: str, turn_id: str) -> None:
        self._db.execute(
            "UPDATE engine_turns SET partial = 1 WHERE session_id = ? AND turn_id = ?",
            (session_id, turn_id),
        )
        self._db.commit()

    def turns(self, session_id: str) -> list[dict]:
        rows = self._db.execute(
            "SELECT turn_id, speaker, text, reason, repair, partial FROM engine_turns"
            " WHERE session_id = ? ORDER BY seq",
            (session_id,),
        )
        keys = ("turn_id", "speaker", "text", "reason", "repair", "partial")
        return [dict(zip(keys, r, strict=True)) for r in rows]
