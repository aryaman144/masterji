"""Task 9 adapter: content DB rows -> VivaPack (D61, D62). Temp DBs only."""

from server.data import store
from server.engine.pack import load_pack, with_terms

TEXT = "Plants make food from carbon dioxide and water using sunlight. " * 12
HI_TEXT = "पौधे सूर्य के प्रकाश से कार्बन डाइऑक्साइड और जल से भोजन बनाते हैं। " * 12


def row(cid, medium="English", **kw):
    return {
        "chapter_id": cid, "book_code": cid.split(":")[1][:-2], "chapter_no": 5, "class": 10,
        "subject": "Science", "medium": medium, "book_title": "Science",
        "chapter_title": "Life Processes", "quality_verdict": "good", "script_ok": True,
        "split_mode": "numbered", "split_score": 92.0,
    } | kw  # fmt: skip


def build(tmp_path, medium="English"):
    text = HI_TEXT if medium == "Hindi" else TEXT
    db = tmp_path / "content.sqlite"
    conn = store.connect(db)
    with conn:
        store.save_chapter(
            conn,
            row("ncert:jesc105", medium),
            [
                {"number": "0", "ord": 0, "title": "Intro", "text": text, "flags": []},
                {"number": "5.1", "ord": 1, "title": "What are Life Processes?", "text": text, "flags": []},
                {"number": "5.2", "ord": 2, "title": "Nutrition", "text": "", "flags": ["header"]},
                {"number": "5.2.1", "ord": 3, "title": "Autotrophic Nutrition", "text": text, "flags": []},
            ],
            [
                {"section_number": "5.2.1", "kind": "in_text_question", "text": "1. What are the raw materials for photosynthesis?"},
                {"section_number": "5.2.1", "kind": "in_text_question", "text": "2. Where do plants get carbon dioxide from?"},
                {"section_number": "5.2.1", "kind": "exercise", "text": "(a) How is food made in leaves?"},
            ],
        )  # fmt: skip
        store.save_chapter(conn, row("ncert:jesc106", split_score=40.0), [])
    conn.close()
    return db


def test_not_ready_or_missing_gives_none(tmp_path):
    db = build(tmp_path)
    assert load_pack("ncert:jesc106", "hi", path=db) is None  # coming_soon
    assert load_pack("ncert:nope", "hi", path=db) is None
    assert load_pack("ncert:jesc105", "hi", path=tmp_path / "absent.sqlite") is None


def test_units_ids_title_and_order(tmp_path):
    pack = load_pack("ncert:jesc105", "en", path=build(tmp_path))
    assert pack.chapter_id == "ncert:jesc105" and pack.title == "Life Processes"
    assert [s.id for s in pack.sections] == ["jesc105-5.1", "jesc105-5.2.1"]
    assert [s.order for s in pack.sections] == [0, 1]
    assert pack.sections[1].text == TEXT.strip()


def test_same_language_uses_book_questions_without_numbering(tmp_path):
    s = load_pack("ncert:jesc105", "en", path=build(tmp_path)).sections[1]
    assert s.opener == "What are the raw materials for photosynthesis?"
    assert s.followups == (
        "Where do plants get carbon dioxide from?",
        "How is food made in leaves?",
    )
    assert s.check_question == "How is food made in leaves?"
    assert s.reteach and len(s.reteach) <= 320 and s.reteach in TEXT


def test_hindi_talk_on_english_book_uses_tum_templates_and_no_book_reteach(tmp_path):
    s = load_pack("ncert:jesc105", "hi", path=build(tmp_path)).sections[1]
    assert s.opener == "Autotrophic Nutrition के बारे में अपने शब्दों में समझाओ।"
    assert all("ाइए" not in q for q in (s.opener, *s.followups, s.check_question))
    assert s.reteach == ""  # D64: written by the AI in the talk language, or skipped


def test_hindi_book_never_reads_book_text_as_reteach(tmp_path):
    """D64a: Hindi book text has broken letter order from old fonts; never read it aloud."""
    s = load_pack("ncert:jesc105", "hi", path=build(tmp_path, "Hindi")).sections[0]
    assert s.reteach == ""


def test_with_terms_sets_section_terms_and_chapter_keyterms(tmp_path):
    pack = load_pack("ncert:jesc105", "hi", path=build(tmp_path))
    pack = with_terms(pack, {"5.2.1": ["photosynthesis", "प्रकाश संश्लेषण", "x" * 65]})
    assert pack.sections[1].terms == ("photosynthesis", "प्रकाश संश्लेषण")
    assert pack.keyterms == ["photosynthesis", "प्रकाश संश्लेषण"]


def one_unit_db(tmp_path, text, title="RESPIRATION", number="5.3"):
    db = tmp_path / "one.sqlite"
    conn = store.connect(db)
    with conn:
        store.save_chapter(
            conn,
            row("ncert:jesc105"),
            [
                {"number": number, "ord": 1, "title": title, "text": text, "flags": []},
                {"number": "5.9", "ord": 2, "title": "Tiny", "text": "Too short.", "flags": []},
            ],
        )
    conn.close()
    return db


def test_capital_titles_become_title_case_and_tiny_units_are_skipped(tmp_path):
    pack = load_pack("ncert:jesc105", "en", path=one_unit_db(tmp_path, TEXT))
    assert [s.title for s in pack.sections] == ["Respiration"]  # "Tiny" (under 150 chars) skipped


def test_long_unit_splits_into_parts_at_paragraphs(tmp_path):
    """D72: over 4,000 characters -> parts of about 3,000; a tail under 800 joins the last part."""
    para = ("Cells break down glucose to release energy in the mitochondria. " * 8).strip()
    text = "\n\n".join([para] * 20)  # about 10,000 characters
    pack = load_pack("ncert:jesc105", "en", path=one_unit_db(tmp_path, text))
    parts = pack.sections
    assert len(parts) == 4  # 20 paragraphs of ~510 chars: 5 per part fit under 3,000
    assert [s.id for s in parts] == [f"jesc105-5.3-p{n}" for n in range(1, 5)]
    assert [s.number for s in parts] == [f"5.3 ({n})" for n in range(1, 5)]
    assert [s.order for s in parts] == [0, 1, 2, 3]
    assert all(2000 <= len(s.text) <= 4000 for s in parts)
    assert len({s.opener for s in parts}) == 4  # no part repeats another's question
    assert "part 2" in parts[1].opener
    assert "".join(s.text.replace("\n\n", "") for s in parts) == text.replace("\n\n", "")


def test_unit_just_over_the_limit_never_leaves_a_tiny_part(tmp_path):
    para = "x" * 1050
    text = "\n\n".join([para] * 4)  # about 4,200 characters
    parts = load_pack("ncert:jesc105", "en", path=one_unit_db(tmp_path, text)).sections
    assert all(len(s.text) >= 800 for s in parts)


def test_one_huge_paragraph_splits_at_sentences(tmp_path):
    text = (
        "Plants make food using sunlight and water. " * 230
    )  # about 9,900 characters, one paragraph
    parts = load_pack("ncert:jesc105", "en", path=one_unit_db(tmp_path, text)).sections
    assert len(parts) >= 3 and all(len(s.text) <= 4000 for s in parts)


def test_long_titles_and_long_book_questions_never_make_long_openers(tmp_path):
    title = "India boasts of a rich tapestry of dances, each deeply rooted in the country's diverse heritage and"
    pack = load_pack("ncert:jesc105", "en", path=one_unit_db(tmp_path, TEXT, title=title))
    s = pack.sections[0]
    assert s.title == title and len(s.opener) <= 200 and len(s.check_question) <= 200
    assert s.starter_cue.startswith("India boasts") and len(s.starter_cue) <= 80


def test_terms_with_commas_become_separate_terms(tmp_path):
    """Sarvam rejects keyterms with commas or semicolons; each term is its own item."""
    pack = load_pack("ncert:jesc105", "hi", path=build(tmp_path))
    pack = with_terms(pack, {"5.2.1": ["जैव प्रक्रम, Biological process", "a; b"]})
    assert pack.sections[1].terms == ("जैव प्रक्रम", "Biological process", "a", "b")
    assert all("," not in t and ";" not in t for t in pack.keyterms)


def test_hindi_book_questions_are_not_spoken(tmp_path):
    db = tmp_path / "hq.sqlite"
    conn = store.connect(db)
    with conn:
        store.save_chapter(
            conn,
            row("ncert:jhsc105", "Hindi"),
            [
                {"number": "5.1", "ord": 1, "title": "जैव प्रक्रम", "text": HI_TEXT, "flags": []},
            ],
            [
                {
                    "section_number": "5.1",
                    "kind": "in_text_question",
                    "text": "1. हम किस मापदडं का उपयोग करें गे?",
                }
            ],
        )
    conn.close()
    s = load_pack("ncert:jhsc105", "hi", path=db).sections[0]
    assert "मापदडं" not in s.opener + " ".join(s.followups) + s.check_question
