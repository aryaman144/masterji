"""The content database: catalogue, chapter sections and the book items inside them. Owner: Rushil.

One SQLite file (`MASTERJI_CONTENT_DB`, default var/content.sqlite), separate from the engine's
var/masterji.sqlite, so the content can be rebuilt or replaced without touching session data. It is
built offline by scripts/preload/build_db.py and only read by the app. Book text never goes in git
(NCERT terms): with no file present every read returns nothing and chapters show "coming soon".

Pure stdlib. WAL with synchronous=NORMAL on the VM (D40).
"""

import json
import sqlite3
import time
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from . import boards as B
from .paths import SETTINGS

SCHEMA_VERSION = 1
READY, COMING_SOON = "ready", "coming_soon"
NCERT_STATUSES = ("verified", "dikshalinked", "proxy")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS data_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS data_books (
    book_code TEXT PRIMARY KEY, class INTEGER, subject TEXT, medium TEXT, title TEXT,
    chapters INTEGER, profile TEXT
);
CREATE TABLE IF NOT EXISTS data_chapters (
    chapter_id TEXT PRIMARY KEY,          -- "ncert:jesc105"
    book_code TEXT, chapter_no INTEGER, class INTEGER, subject TEXT, medium TEXT,
    source_board TEXT DEFAULT 'NCERT', book_title TEXT, chapter_title TEXT,
    source_url TEXT, licence TEXT, pdf_bytes INTEGER,
    extractor TEXT, quality_score REAL, quality_verdict TEXT, script_ok INTEGER,
    split_mode TEXT, split_score REAL, sections INTEGER,
    availability TEXT, reason TEXT, batch INTEGER, built_at REAL
);
CREATE INDEX IF NOT EXISTS data_chapters_pick ON data_chapters (class, medium, subject, book_code, chapter_no);
CREATE TABLE IF NOT EXISTS data_sections (
    chapter_id TEXT, number TEXT, ord INTEGER, parent TEXT, depth INTEGER, title TEXT, text TEXT,
    chars INTEGER, page_from INTEGER, page_to INTEGER, flags TEXT,
    PRIMARY KEY (chapter_id, number)
);
CREATE TABLE IF NOT EXISTS data_items (
    chapter_id TEXT, ord INTEGER, section_number TEXT, kind TEXT, text TEXT,
    PRIMARY KEY (chapter_id, ord)
);
CREATE TABLE IF NOT EXISTS data_batches (
    batch INTEGER PRIMARY KEY, chapters TEXT, bytes INTEGER, status TEXT,
    started_at REAL, finished_at REAL, note TEXT
);
"""


def connect(path: str | Path | None = None, readonly: bool = False) -> sqlite3.Connection | None:
    """Open the content DB. Read-only opens return None when the file doesn't exist yet."""
    p = Path(path or SETTINGS.content_db)
    if readonly:
        if not p.is_file():
            return None
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(p, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript(_SCHEMA)
        conn.execute(
            "INSERT OR REPLACE INTO data_meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),)
        )
    conn.row_factory = sqlite3.Row
    return conn


# ----------------------------------------------------------------------------- writes (preload only)
def availability(row: dict) -> tuple[str, str]:
    """ready only when the text is clean and the split is trustworthy; else why not."""
    if not row.get("script_ok", True):
        return COMING_SOON, "font_not_decoded"
    if row.get("quality_verdict") not in ("good", "usable"):
        return COMING_SOON, "text_quality"
    if (row.get("split_score") or 0) < 70 or not row.get("sections"):
        return COMING_SOON, "split_quality"
    return READY, ""


def save_book(conn: sqlite3.Connection, book: dict, profile: dict | None) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO data_books VALUES (?,?,?,?,?,?,?)",
        (
            book["code"],
            int(book["class"]),
            book["subject"],
            book["medium"],
            book["title"],
            int(book["last"]),
            json.dumps(profile, ensure_ascii=False) if profile else None,
        ),
    )


def save_chapter(
    conn: sqlite3.Connection,
    row: dict,
    sections: Iterable[dict] = (),
    items: Iterable[dict] = (),
) -> str:
    """Replace one chapter's row, sections and items. Returns its availability."""
    sections, items = list(sections), list(items)
    row = dict(row, sections=sum(1 for s in sections if "header" not in (s.get("flags") or [])))
    if "availability" not in row:
        row["availability"], row["reason"] = availability(row)
    cid = row["chapter_id"]
    conn.execute("DELETE FROM data_sections WHERE chapter_id = ?", (cid,))
    conn.execute("DELETE FROM data_items WHERE chapter_id = ?", (cid,))
    cols = [
        "chapter_id", "book_code", "chapter_no", "class", "subject", "medium", "source_board",
        "book_title", "chapter_title", "source_url", "licence", "pdf_bytes", "extractor",
        "quality_score", "quality_verdict", "script_ok", "split_mode", "split_score", "sections",
        "availability", "reason", "batch", "built_at",
    ]  # fmt: skip
    row.setdefault("source_board", "NCERT")
    row.setdefault("built_at", time.time())
    conn.execute(
        f"INSERT OR REPLACE INTO data_chapters ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        [row.get(c) for c in cols],
    )
    conn.executemany(
        "INSERT INTO data_sections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                cid, s["number"], s["ord"], s.get("parent"), s.get("depth", 1), s["title"],
                s["text"], len(s["text"]), s.get("page_from"), s.get("page_to"),
                json.dumps(s.get("flags") or []),
            )
            for s in sections
        ],
    )  # fmt: skip
    conn.executemany(
        "INSERT INTO data_items VALUES (?,?,?,?,?)",
        [(cid, k, i.get("section_number"), i["kind"], i["text"]) for k, i in enumerate(items)],
    )
    return row["availability"]


def batch_done(conn: sqlite3.Connection, batch: int) -> bool:
    r = conn.execute("SELECT status FROM data_batches WHERE batch = ?", (batch,)).fetchone()
    return bool(r and r["status"] == "done")


def mark_batch(
    conn: sqlite3.Connection,
    batch: int,
    chapters: list[str],
    nbytes: int,
    status: str,
    note: str = "",
) -> None:
    now = time.time()
    conn.execute(
        """INSERT INTO data_batches (batch, chapters, bytes, status, started_at, finished_at, note)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(batch) DO UPDATE SET status=excluded.status, finished_at=excluded.finished_at,
           note=excluded.note""",
        (batch, json.dumps(chapters), nbytes, status, now, now if status == "done" else None, note),
    )


# ----------------------------------------------------------------------------- reads (the app)
def _rows(sql: str, args: tuple = (), path: str | Path | None = None) -> list[dict]:
    conn = connect(path, readonly=True)
    if conn is None:
        return []
    with closing(conn):
        try:
            return [dict(r) for r in conn.execute(sql, args)]
        except sqlite3.OperationalError:  # a half-built or older file: treat as empty
            return []


def source_board(board: str | None, class_level: int | None, subject: str | None = None) -> str:
    """Whose books a board uses. Boards that use NCERT books read the NCERT rows (verified rules only)."""
    if not board:
        return "NCERT"
    b = B.find_board(board)
    if b is None:
        return board
    if b.key == "ncert":
        return "NCERT"
    rule = B.ncert_rule(b, class_level or 0, None) if class_level else None
    # verified, or linked to NCERT books by DIKSHA itself; ICSE uses NCERT as a topic proxy (27 Nov)
    return "NCERT" if rule and rule.status in NCERT_STATUSES else (b.diksha or b.label)


def facets(path: str | Path | None = None) -> dict:
    """What the onboarding dropdowns can offer: classes, mediums and subjects that exist."""
    rows = _rows(
        "SELECT class, medium, subject, COUNT(*) AS chapters, SUM(availability = 'ready') AS ready "
        "FROM data_chapters GROUP BY class, medium, subject ORDER BY class, medium, subject",
        path=path,
    )
    return {"boards": [b.label for b in B.BOARDS if not b.out_of_scope], "options": rows}


def list_catalogue(
    board: str | None = None,
    class_level: int | None = None,
    medium: str | None = None,
    subject: str | None = None,
    path: str | Path | None = None,
) -> list[dict]:
    """Chapters for the chapter picker, in book order, with their availability. A board with no
    books of its own yet gets the NCERT rows, each marked fallback=True (Q7)."""

    def query(source: str) -> list[dict]:
        where, args = ["source_board = ?"], [source]
        for col, val in (("class", class_level), ("medium", medium), ("subject", subject)):
            if val is not None:
                where.append(f"{col} = ?")
                args.append(val)
        return _rows(
            "SELECT chapter_id, book_code, book_title, chapter_no, chapter_title, class, medium, "
            "subject, sections, availability, reason FROM data_chapters WHERE "
            + " AND ".join(where)
            + " ORDER BY class, subject, book_code, chapter_no",
            tuple(args),
            path,
        )

    source = source_board(board, class_level, subject)
    rows = query(source)
    fallback = not rows and source != "NCERT"
    if fallback:
        rows = query("NCERT")
    return [r | {"fallback": fallback} for r in rows]


def get_chapter(chapter_id: str, path: str | Path | None = None) -> dict | None:
    rows = _rows("SELECT * FROM data_chapters WHERE chapter_id = ?", (chapter_id,), path)
    return rows[0] if rows else None


def get_sections(
    chapter_id: str, units_only: bool = False, path: str | Path | None = None
) -> list[dict]:
    """A chapter's sections in book order. units_only drops empty headers and the intro (not viva units)."""
    rows = _rows(
        "SELECT * FROM data_sections WHERE chapter_id = ? ORDER BY ord", (chapter_id,), path
    )
    for r in rows:
        r["flags"] = json.loads(r["flags"] or "[]")
    if units_only:
        units = [r for r in rows if "header" not in r["flags"] and r["number"] != "0"]
        rows = units or rows  # a chapter that is all intro is one unit
    return rows


def get_items(
    chapter_id: str, kind: str | None = None, path: str | Path | None = None
) -> list[dict]:
    sql = "SELECT section_number, kind, text FROM data_items WHERE chapter_id = ?"
    args: tuple = (chapter_id,)
    if kind:
        sql, args = sql + " AND kind = ?", (chapter_id, kind)
    return _rows(sql + " ORDER BY ord", args, path)


def pack_sections(chapter_id: str, path: str | Path | None = None) -> list[dict]:
    """The engine's section rows (Task 3c shape): id, order, number, title, text, opener, starter_cue,
    followups, reteach, check_question, terms. Fallback questions come from the book's own questions;
    the AI writes the live ones (D33, D38). Empty list when the chapter isn't ready."""
    ch = get_chapter(chapter_id, path)
    if not ch or ch["availability"] != READY:
        return []
    hindi = ch["medium"] == "Hindi"
    items = get_items(chapter_id, path=path)
    out = []
    for order, s in enumerate(get_sections(chapter_id, units_only=True, path=path)):
        own = [
            i["text"] for i in items
            if i["section_number"] == s["number"] and i["kind"] in ("in_text_question", "exercise")
        ]  # fmt: skip
        title = s["title"]
        explain = (
            f"{title} के बारे में अपने शब्दों में समझाइए।"
            if hindi
            else f"Explain {title} in your own words."
        )
        example = f"{title} का एक उदाहरण दीजिए।" if hindi else f"Give one example of {title}."
        out.append(
            {
                "id": s["number"],
                "order": order,
                "number": s["number"],
                "title": title,
                "text": s["text"],
                "opener": own[0] if own else explain,
                "starter_cue": title,
                "followups": own[1:3] or [example],
                "reteach": _first_sentences(s["text"], 320),
                "check_question": own[-1] if len(own) > 1 else example,
                "terms": [],
            }
        )
    return out


def _first_sentences(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    cut = max(flat.rfind(p, 0, limit) for p in (". ", "। ", "? "))
    return flat[: cut + 1] if cut > limit // 3 else flat[:limit]
