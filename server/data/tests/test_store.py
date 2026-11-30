"""Content DB: save, the picker's reads, board mapping, the engine's section rows. Temp files only."""

from fastapi.testclient import TestClient

from server.data import store

TEXT = "Plants make food from carbon dioxide and water using sunlight. " * 12


def row(cid: str, n: int, **kw) -> dict:
    return {
        "chapter_id": cid, "book_code": "jesc1", "chapter_no": n, "class": 10, "subject": "Science",
        "medium": "English", "book_title": "Science", "chapter_title": f"Chapter {n}",
        "quality_verdict": "good", "script_ok": True, "split_mode": "numbered", "split_score": 92.0,
    } | kw  # fmt: skip


SECTIONS = [
    {"number": "0", "ord": 0, "title": "Life Processes", "text": TEXT, "flags": []},
    {"number": "5.1", "ord": 1, "title": "What are Life Processes?", "text": TEXT, "flags": []},
    {"number": "5.2", "ord": 2, "title": "Nutrition", "text": "", "flags": ["header"]},
    {"number": "5.2.1", "ord": 3, "title": "Autotrophic Nutrition", "parent": "5.2", "depth": 3, "text": TEXT, "flags": []},
]  # fmt: skip
ITEMS = [
    {"section_number": "5.2.1", "kind": "in_text_question", "text": "1. What are the raw materials for photosynthesis?"},
    {"section_number": "5.2.1", "kind": "in_text_question", "text": "2. Where do plants get carbon dioxide from?"},
    {"section_number": None, "kind": "summary", "text": "Plants make their own food."},
]  # fmt: skip


def build(tmp_path):
    db = tmp_path / "content.sqlite"
    conn = store.connect(db)
    with conn:
        store.save_chapter(conn, row("ncert:jesc105", 5), SECTIONS, ITEMS)
        store.save_chapter(conn, row("ncert:jesc106", 6, split_score=40.0), SECTIONS[:2])
        store.save_chapter(
            conn, row("ncert:jesc107", 7, availability="coming_soon", reason="no_pdf")
        )
    conn.close()
    return db


def test_missing_db_reads_as_empty(tmp_path):
    db = tmp_path / "nothing.sqlite"
    assert store.list_catalogue(path=db) == []
    assert store.get_chapter("ncert:jesc105", path=db) is None
    assert store.pack_sections("ncert:jesc105", path=db) == []
    assert not db.exists()  # reads never create the file


def test_availability_reasons(tmp_path):
    db = build(tmp_path)
    got = {c["chapter_id"]: (c["availability"], c["reason"]) for c in store.list_catalogue(path=db)}
    assert got == {
        "ncert:jesc105": ("ready", ""),
        "ncert:jesc106": ("coming_soon", "split_quality"),
        "ncert:jesc107": ("coming_soon", "no_pdf"),
    }
    assert store.availability({"script_ok": False}) == ("coming_soon", "font_not_decoded")
    assert store.availability({"script_ok": True, "quality_verdict": "poor"})[1] == "text_quality"


def test_catalogue_filters_and_board_mapping(tmp_path):
    db = build(tmp_path)
    assert len(store.list_catalogue("CBSE", 10, "English", "Science", path=db)) == 3
    assert len(store.list_catalogue(None, 9, path=db)) == 0
    assert store.source_board("CBSE", 10) == "NCERT"
    assert store.source_board("up board", 10) == "NCERT"  # DIKSHA links UP 9-12 to NCERT books
    assert store.source_board("Maharashtra", 10) != "NCERT"  # own books: a later run
    # Q7: no Maharashtra books yet, so the NCERT rows, marked as a fallback
    assert all(r["fallback"] for r in store.list_catalogue("Maharashtra", 10, path=db))


def test_units_skip_intro_and_headers(tmp_path):
    db = build(tmp_path)
    assert [s["number"] for s in store.get_sections("ncert:jesc105", path=db)] == [
        "0",
        "5.1",
        "5.2",
        "5.2.1",
    ]
    units = store.get_sections("ncert:jesc105", units_only=True, path=db)
    assert [s["number"] for s in units] == ["5.1", "5.2.1"]
    assert store.get_chapter("ncert:jesc105", path=db)["sections"] == 3  # headers don't count


def test_pack_sections_shape_and_fallbacks(tmp_path):
    db = build(tmp_path)
    pack = store.pack_sections("ncert:jesc105", path=db)
    assert [s["order"] for s in pack] == [0, 1]
    first, second = pack
    assert set(first) == {
        "id", "order", "number", "title", "text", "opener", "starter_cue", "followups", "reteach",
        "check_question", "terms",
    }  # fmt: skip
    assert (
        first["opener"] == "Explain What are Life Processes? in your own words."
    )  # no book question
    assert second["opener"].startswith("1. What are the raw materials")  # the book's own question
    assert second["check_question"].startswith("2. Where do plants get")
    assert len(second["reteach"]) <= 320 and second["starter_cue"] == "Autotrophic Nutrition"
    assert store.pack_sections("ncert:jesc106", path=db) == []  # not ready -> no pack


def test_hindi_fallbacks_are_devanagari(tmp_path):
    db = tmp_path / "hi.sqlite"
    conn = store.connect(db)
    with conn:
        store.save_chapter(
            conn, row("ncert:jhsc105", 5, medium="Hindi"), [SECTIONS[1] | {"title": "जैव प्रक्रम"}]
        )
    pack = store.pack_sections("ncert:jhsc105", path=db)
    assert pack[0]["opener"] == "जैव प्रक्रम के बारे में अपने शब्दों में समझाइए।"


def test_resave_replaces_sections(tmp_path):
    db = build(tmp_path)
    conn = store.connect(db)
    with conn:
        store.save_chapter(conn, row("ncert:jesc105", 5), SECTIONS[1:2])
    assert len(store.get_sections("ncert:jesc105", path=db)) == 1
    assert store.get_items("ncert:jesc105", path=db) == []


def test_batches_are_recorded(tmp_path):
    conn = store.connect(tmp_path / "b.sqlite")
    with conn:
        store.mark_batch(conn, 0, ["jesc1:1"], 1000, "partial")
    assert not store.batch_done(conn, 0)
    with conn:
        store.mark_batch(conn, 0, ["jesc1:1"], 1000, "done")
    assert store.batch_done(conn, 0)


def test_routes(tmp_path, monkeypatch):
    db = build(tmp_path)
    monkeypatch.setattr(store.SETTINGS, "content_db", db)
    from server.app import app

    client = TestClient(app)
    cat = client.get("/api/data/catalogue", params={"board": "CBSE", "class_level": 10}).json()
    assert [c["availability"] for c in cat] == ["ready", "coming_soon", "coming_soon"]
    ch = client.get("/api/data/chapters/ncert:jesc105").json()
    assert [u["number"] for u in ch["units"]] == ["5.1", "5.2.1"]
    assert client.get("/api/data/chapters/ncert:nope").status_code == 404
    assert client.get("/api/data/facets").json()["options"][0]["ready"] == 1


def test_board_without_books_falls_back_to_ncert(tmp_path):
    from server.data import boards as B

    db = build(tmp_path)
    other = next(
        b.label
        for b in B.BOARDS
        if not b.out_of_scope and store.source_board(b.label, 10) != "NCERT"
    )
    rows = store.list_catalogue(other, 10, "English", "Science", path=db)
    assert rows and all(r["fallback"] for r in rows)
    ncert = store.list_catalogue("NCERT", 10, "English", "Science", path=db)
    assert ncert and not any(r["fallback"] for r in ncert)
