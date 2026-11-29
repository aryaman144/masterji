"""resolve(class, board, medium, subject) -> books with chapters; resolve_chapter(..., chapter) -> one chapter record.

Order of sources for a request:
  1. boards.source_plan(): which DIKSHA boards to search (e.g. CBSE -> NCERT books), with mapping status
  2. DIKSHA "Digital Textbook" search for (board, class, medium); local subject filter and "main book" ranking
  3. textbook hierarchy -> chapter order and titles; chapter PDF = the unit's eTextbook leaf
     (state trees without eTextbook leaves fall back to the best-matching PDF in the unit, flagged)
  4. one batch identifier search to confirm each leaf is still Live and get its current artifactUrl
     (trees can point at retired or re-uploaded files)
  5. NCERT direct URL (ncert.nic.in/textbook/pdf/{code}{NN}.pdf) as fallback_url for NCERT chapters, and as the
     whole source when DIKSHA is unavailable (titles then come from the PDF at extract time)
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from . import boards as B
from . import matching as M
from . import ncert as N
from .diksha import TEXTBOOK_FIELDS, DikshaClient, DikshaUnavailable
from .diksha import client as default_client

NCERT_LICENCE_DIRECT = (
    "NCERT copyright: download for study/reference allowed; re-hosting on other sites "
    "prohibited (per NCERT terms, unverified wording)"
)

# Books that are not the student's main textbook: bridge courses, remedial books, teacher manuals, bundles...
JUNK = re.compile(
    r"teacher|शिक्षक|ಶಿಕ್ಷಕ|શિક્ષક|handbook|hand book|pocket|\bmanual\b|ಕೈಪಿಡಿ|marusinchana|ಮರುಸಿಂಚನ|setubandh|ಸೇತುಬಂಧ|"
    r"\bbridge\b|\bdemo\b|not for regular use|toolkit|\btraining|\bhpc\b|\bvsls?\b|आभासी|kaushal|question bank|"
    r"model question|\bfocus\b|parikshavani|मार्गदर्शिका|માર્ગદર્શિકા|\bstem\b|shikshak|teacher edition|\baudio\b|ಆಡಿಯೋ|"
    r"\(practical\)|ek bharat|lab manual|exemplar|workbook|work book|अभ्यास पुस्तिका|वित्तीय|rozgar|prayer|d\.el\.ed|"
    r"\bsab\b|\bthb\b|_sab\b|_thb\b|ध्यानाकर्षण|आधारशिला",
    re.IGNORECASE,
)
# PDFs inside a unit that are not the chapter text
NOT_CHAPTER_PDF = re.compile(
    r"concept[\s_-]*map|mind[\s_-]*map|question|\bquiz|worksheet|\btest\b|assessment|ಪರೀಕ್ಷೆ|स्व अध्ययन|સ્વ અધ્યયન|"
    r"અધ્યયનપોથી|answer key|\bactivity\b|experiment[\s_-]*\d|graphic[\s_-]*novel|project[\s_-]*\d|lesson plan|"
    r"पाठ योजना|\bsummary\b|सारांश|प्रश्न",
    re.IGNORECASE,
)


def _j(s: Any) -> dict:
    if isinstance(s, dict):
        return s
    try:
        return json.loads(s) if s else {}
    except (TypeError, ValueError):
        return {}


def _norm_request(cls, board, medium, subject) -> dict:
    c = M.class_number(cls)
    b = B.find_board(str(board))
    m = M.medium_name(str(medium))
    s = M.subject_key(str(subject))
    errors = []
    if c is None:
        errors.append(f"class not understood: {cls!r}")
    if b is None:
        errors.append(f"board not understood: {board!r}")
    if m is None:
        errors.append(f"medium not understood: {medium!r}")
    if s is None:
        errors.append(f"subject not understood: {subject!r}")
    if errors:
        raise ValueError("; ".join(errors))
    return {"class": c, "board": b, "medium": m, "subject": s, "subject_spoken": str(subject)}


def _subject_hit(req_subject: str, values: list[str], name: str, cls: int) -> tuple[bool, int]:
    """Does a textbook belong to the requested subject? Returns (hit, number of distinct subjects tagged)."""
    keys = {M.subject_key(v) for v in values or []} - {None}
    if not keys:
        keys = {M.subject_key(name)} - {None}
    hit = req_subject in keys
    if not hit and req_subject == "social_science" and keys & M.SOCIAL_PARTS:
        hit = True
    if not hit and req_subject in M.SOCIAL_PARTS and "social_science" in keys:
        # e.g. a history chapter asked for in a combined Social Science book
        hit = M.subject_key(name) in (req_subject, None, "social_science")
    return hit, len(keys)


def _rank_books(items: list[dict], req: dict) -> list[dict]:
    ranked = []
    for it in items:
        name = (it.get("name") or "").strip()
        hit, nsub = _subject_hit(req["subject"], it.get("subject") or [], name, req["class"])
        if not hit:
            continue
        ctc, mtc = _j(it.get("contentTypesCount")), _j(it.get("mimeTypesCount"))
        n_etext = int(ctc.get("eTextBook", 0) or 0)
        n_pdf = int(mtc.get("application/pdf", 0) or 0)
        junk = bool(JUNK.search(name))
        score = 10.0
        score += 4 if n_etext else 0
        score += 1 if n_pdf else 0
        score += 2 if name.lower().startswith("(new)") else 0
        score -= 9 if junk else 0
        score -= 4 if nsub > 2 else 0
        score -= 6 if not (it.get("leafNodesCount") or 0) else 0
        ranked.append(
            {
                "item": it,
                "score": score,
                "n_etext": n_etext,
                "n_pdf": n_pdf,
                "junk": junk,
                "nsub": nsub,
            }
        )
    ranked.sort(key=lambda r: (-r["score"], -(r["n_etext"]), r["item"].get("name") or ""))
    if not ranked:
        return []
    best = ranked[0]["score"]
    keep = [r for r in ranked if r["score"] >= best - 6 and not r["junk"]]
    return keep[:8] or ranked[:1]


def _walk_pdfs(node: dict, depth: int = 0) -> list[tuple[int, dict]]:
    out = []
    for ch in node.get("children") or []:
        if ch.get("children"):
            out.extend(_walk_pdfs(ch, depth + 1))
        elif ch.get("mimeType") == "application/pdf":
            out.append((depth + 1, ch))
    return out


def _is_unit(n: dict) -> bool:
    return (
        bool(n.get("children")) or n.get("mimeType") == "application/vnd.ekstep.content-collection"
    )


def _chapter_units(tree: dict) -> list[dict]:
    units = [c for c in (tree.get("children") or []) if _is_unit(c)]
    out: list[dict] = []
    for u in sorted(units, key=lambda x: x.get("index") or 0):
        subs = [c for c in (u.get("children") or []) if _is_unit(c)]
        direct_et = [
            c for c in (u.get("children") or []) if c.get("primaryCategory") == "eTextbook"
        ]
        subs_with_et = [
            s
            for s in subs
            if any(l.get("primaryCategory") == "eTextbook" for _, l in _walk_pdfs(s))
        ]
        numbered = [s for s in subs_with_et if M.leading_number(s.get("name") or "")]
        if not direct_et and len(subs_with_et) >= 2 and len(numbered) >= 2:
            out.extend(sorted(subs_with_et, key=lambda x: x.get("index") or 0))  # part -> chapters
        else:
            out.append(u)
    return out


def _pick_pdf(unit: dict) -> tuple[dict | None, str]:
    pdfs = [l for _, l in _walk_pdfs(unit)]
    uname = unit.get("name") or ""
    et = [l for l in pdfs if l.get("primaryCategory") == "eTextbook"]
    if et:
        good = [
            l
            for l in et
            if not NOT_CHAPTER_PDF.search(
                (l.get("name") or "") + " " + (l.get("artifactUrl") or "")
            )
        ]
        pool = good or et
        pool.sort(key=lambda l: (-M.title_score(uname, l.get("name") or ""), l.get("index") or 0))
        return pool[0], "etextbook"
    cand = [
        l
        for l in pdfs
        if not NOT_CHAPTER_PDF.search((l.get("name") or "") + " " + (l.get("artifactUrl") or ""))
    ]
    if not cand:
        return None, "none"
    cand.sort(
        key=lambda l: (
            -M.title_score(M.strip_number(uname), l.get("name") or ""),
            -(l.get("size") or 0),
        )
    )
    best = cand[0]
    if M.title_score(M.strip_number(uname), best.get("name") or "") < 0.5:
        return best, "other-pdf-weak"
    return best, "explanation-pdf"


def _chapters_from_tree(tree: dict) -> list[dict]:
    chapters = []
    for pos, u in enumerate(_chapter_units(tree), start=1):
        leaf, kind = _pick_pdf(u)
        uname = (u.get("name") or "").strip()
        num = M.leading_number(uname) or (
            M.leading_number(leaf.get("name") or "") if leaf else None
        )
        if num is None:
            num = u.get("index") or pos
        aliases = [uname]
        if leaf and leaf.get("name"):
            aliases.append(leaf["name"])
        chapters.append(
            {
                "unit_id": u.get("identifier"),
                "number": num,
                "position": pos,
                "title": M.strip_number(uname),
                "aliases": aliases,
                "leaf": leaf,
                "pdf_kind": kind,
            }
        )
    return chapters


def _confirm_live(dc: DikshaClient, leaves: list[dict]) -> dict[str, dict]:
    ids = sorted({l["identifier"] for l in leaves if l and l.get("identifier")})
    live: dict[str, dict] = {}
    for i in range(0, len(ids), 100):
        res = dc.search(
            {"identifier": ids[i : i + 100], "status": ["Live"]},
            fields=[
                "identifier",
                "status",
                "artifactUrl",
                "license",
                "copyright",
                "size",
                "name",
                "appIcon",
                "organisation",
                "mimeType",
                "lastPublishedOn",
            ],
            limit=100,
        )
        for it in res.get("content") or []:
            live[it["identifier"]] = it
    return live


def _ncert_code_for_leaf(leaf: dict, live: dict | None) -> tuple[str | None, int | None]:
    for u in (
        (live or {}).get("appIcon"),
        leaf.get("appIcon"),
        (live or {}).get("artifactUrl"),
        leaf.get("artifactUrl"),
    ):
        if not u:
            continue
        m = re.search(r"/([a-l][a-z]{3}\d)(\d{2})\.pdf$", u)
        if m:
            return m.group(1), int(m.group(2))
        code = N.code_from_url(u)
        if code:
            return code, None
    return None, None


def _book_record(it: dict, step: dict, req: dict, rank: dict) -> dict:
    return {
        "textbook_id": it.get("identifier"),
        "name": (it.get("name") or "").strip(),
        "book_board": step["diksha_board"],
        "via": step["via"],
        "mapping_status": step["status"],
        "mapping_evidence": step.get("evidence", ""),
        "class": req["class"],
        "medium": req["medium"],
        "subject_values": it.get("subject"),
        "licence": it.get("license"),
        "copyright": it.get("copyright"),
        "n_etextbook": rank["n_etext"],
        "n_pdf": rank["n_pdf"],
        "rank_score": rank["score"],
        "last_updated": it.get("lastUpdatedOn"),
        "source": "diksha",
        "chapters": [],
    }


def _fill_chapters(dc: DikshaClient, book: dict, req: dict) -> None:
    tree = dc.hierarchy(book["textbook_id"])
    chs = _chapters_from_tree(tree)
    live = _confirm_live(dc, [c["leaf"] for c in chs if c["leaf"]])
    out = []
    for c in chs:
        leaf = c["leaf"]
        rec = {
            "chapter_id": None,
            "title": c["title"],
            "number": c["number"],
            "position": c["position"],
            "board": req["board"].label,
            "class": req["class"],
            "medium": req["medium"],
            "subject": req["subject"],
            "source": "diksha",
            "pdf_url": None,
            "licence": None,
            "copyright": None,
            "textbook_id": book["textbook_id"],
            "textbook_name": book["name"],
            "book_board": book["book_board"],
            "mapping_status": book["mapping_status"],
            "pdf_kind": c["pdf_kind"],
            "pdf_status": "missing",
            "size": None,
            "aliases": c["aliases"],
            "unit_id": c["unit_id"],
            "fallback_url": None,
            "uses_ncert_pdf": False,
        }
        if leaf:
            lv = live.get(leaf["identifier"])
            rec["chapter_id"] = leaf["identifier"]
            if lv:
                rec.update(
                    pdf_url=lv.get("artifactUrl"),
                    licence=lv.get("license"),
                    copyright=lv.get("copyright"),
                    size=lv.get("size"),
                    pdf_status="live",
                )
            else:
                rec.update(
                    licence=leaf.get("license"),
                    copyright=leaf.get("copyright"),
                    pdf_status="not-live",
                    stale_url=leaf.get("artifactUrl"),
                )
            code, nn = _ncert_code_for_leaf(leaf, lv)
            org = (
                " ".join((lv or leaf).get("organisation") or [])
                + " "
                + str((lv or leaf).get("copyright") or "")
            )
            if code or "ncert" in org.lower():
                rec["uses_ncert_pdf"] = True
            if code:
                rec["ncert_code"] = code
                rec["fallback_url"] = N.chapter_url(code, nn or c["number"])
                rec["fallback_kind"] = "ncert-direct"
            elif not lv and leaf.get("artifactUrl"):
                # retired on DIKSHA but the file usually still sits on the object store: last resort, flagged
                rec["fallback_url"] = leaf["artifactUrl"]
                rec["fallback_kind"] = "retired-diksha-file"
        out.append(rec)
    book["chapters"] = out
    codes = {r.get("ncert_code") for r in out if r.get("ncert_code")}
    book["ncert_code"] = min(codes) if len(codes) == 1 else (sorted(codes) or None)


ORPHAN_FIELDS = [
    "identifier",
    "name",
    "artifactUrl",
    "license",
    "copyright",
    "size",
    "subject",
    "appIcon",
    "organisation",
    "collections",
    "status",
]


def _orphan_fill(
    dc: DikshaClient, step: dict, req: dict, book: dict, min_score: float = 0.8
) -> int:
    """Chapters whose tree leaf is retired/missing: look for a Live eTextbook item with a matching title.

    Trees are snapshots; boards re-upload chapter PDFs without re-publishing the tree (Karnataka retired its
    Class 10 Science PDFs in Mar 2023 but the tree still points at them), and some trees never had eTextbook
    leaves (NCERT Hindi Class 10 Democratic Politics). One cached search per board/class/medium.
    """
    need = [c for c in book["chapters"] if not c["pdf_url"]]
    if not need:
        return 0
    filters = {
        "primaryCategory": ["eTextbook"],
        "status": ["Live"],
        "board": [step["diksha_board"]],
        "gradeLevel": [f"Class {req['class']}"],
        "medium": [req["medium"]],
    }
    pool = []
    for it in dc.search_all(filters, fields=ORPHAN_FIELDS, page_size=100, max_items=800):
        keys = {M.subject_key(v) for v in it.get("subject") or []} - {None}
        if keys and not (
            req["subject"] in keys
            or (req["subject"] == "social_science" and keys & M.SOCIAL_PARTS)
            or (req["subject"] in M.SOCIAL_PARTS and "social_science" in keys)
        ):
            continue
        if NOT_CHAPTER_PDF.search((it.get("name") or "") + " " + (it.get("artifactUrl") or "")):
            continue
        pool.append(it)
    used = {c["chapter_id"] for c in book["chapters"] if c["pdf_url"]}
    filled = 0
    for c in need:
        best, bs = None, 0.0
        for it in pool:
            if it["identifier"] in used:
                continue
            nm = M.strip_number(it.get("name") or "")
            s = max(M.title_score(a, nm) for a in [c["title"]] + c["aliases"] if a)
            n_it = M.leading_number(it.get("name") or "")
            if n_it is not None and n_it == c["number"]:
                s += 0.05
            if s > bs:
                best, bs = it, s
        if best is not None and bs >= min_score:
            used.add(best["identifier"])
            c.update(
                chapter_id=best["identifier"],
                pdf_url=best.get("artifactUrl"),
                licence=best.get("license"),
                copyright=best.get("copyright"),
                size=best.get("size"),
                pdf_status="live",
                pdf_kind="etextbook-orphan-match",
                orphan_match_score=round(bs, 3),
                aliases=c["aliases"] + [best.get("name") or ""],
            )
            code, nn = _ncert_code_for_leaf(best, best)
            if code:
                c["ncert_code"], c["uses_ncert_pdf"] = code, True
                c["fallback_url"] = N.chapter_url(code, nn or c["number"])
            filled += 1
    return filled


def _diksha_books(dc: DikshaClient, step: dict, req: dict, require_pdf: bool = True) -> list[dict]:
    filters = {
        "primaryCategory": ["Digital Textbook"],
        "status": ["Live"],
        "board": [step["diksha_board"]],
        "gradeLevel": [f"Class {req['class']}"],
        "medium": [req["medium"]],
    }
    items = list(dc.search_all(filters, fields=TEXTBOOK_FIELDS, page_size=100, max_items=600))
    books = []
    for r in _rank_books(items, req):
        b = _book_record(r["item"], step, req, r)
        _fill_chapters(dc, b, req)
        b["orphan_filled"] = _orphan_fill(dc, step, req, b)
        if any(c["pdf_url"] for c in b["chapters"]) or (not require_pdf and b["chapters"]):
            books.append(b)
        else:
            b["dropped"] = "no live chapter PDFs in tree"
    # NCERT: if several editions survive, keep the ones whose files are in NCERT's current index
    if step["diksha_board"] == "NCERT" and len(books) > 1:
        current = {x["code"] for x in N.catalog()}

        def old_edition(b: dict) -> bool:  # has NCERT codes, and none of them is in today's index
            codes = {c.get("ncert_code") for c in b["chapters"] if c.get("ncert_code")}
            return bool(codes) and not (codes & current)

        books = [b for b in books if not old_edition(b)] or books
    return books


def _ncert_direct_books(req: dict, status: str, evidence: str) -> list[dict]:
    subj = req["subject"]

    def matcher(text: str) -> bool:
        k = M.subject_key(text)
        return (
            k == subj
            or (subj == "social_science" and k in M.SOCIAL_PARTS)
            or (k == "social_science" and subj in M.SOCIAL_PARTS)
        )

    books = []
    for nb in N.books_for(req["class"], req["medium"], matcher):
        chs = []
        for n in range(max(1, nb["first"]), nb["last"] + 1):
            chs.append(
                {
                    "chapter_id": f"ncert:{nb['code']}{n:02d}",
                    "title": None,
                    "number": n,
                    "position": n,
                    "board": req["board"].label,
                    "class": req["class"],
                    "medium": req["medium"],
                    "subject": subj,
                    "source": "ncert-direct",
                    "pdf_url": N.chapter_url(nb["code"], n),
                    "licence": NCERT_LICENCE_DIRECT,
                    "copyright": "NCERT",
                    "textbook_id": f"ncert:{nb['code']}",
                    "textbook_name": nb["title"],
                    "book_board": "NCERT",
                    "mapping_status": status,
                    "pdf_kind": "ncert-chapter",
                    "pdf_status": "unchecked",
                    "aliases": [],
                    "fallback_url": None,
                    "uses_ncert_pdf": True,
                    "ncert_code": nb["code"],
                }
            )
        books.append(
            {
                "textbook_id": f"ncert:{nb['code']}",
                "name": nb["title"],
                "book_board": "NCERT",
                "via": "ncert-direct",
                "mapping_status": status,
                "mapping_evidence": evidence,
                "class": req["class"],
                "medium": req["medium"],
                "licence": NCERT_LICENCE_DIRECT,
                "source": "ncert-direct",
                "ncert_code": nb["code"],
                "chapters": chs,
            }
        )
    return books


def resolve(
    cls,
    board,
    medium,
    subject,
    dc: DikshaClient | None = None,
    force_source: str | None = None,
    require_pdf: bool = True,
) -> dict:
    """Books (with chapters) for class x board x medium x subject.

    force_source="ncert-direct" skips DIKSHA (used to test the fallback and as the outage path).
    """
    t0 = time.monotonic()
    dc = dc or default_client()
    net0 = dc.stats["network"]
    req = _norm_request(cls, board, medium, subject)
    b: B.Board = req["board"]
    notes: list[str] = []
    if b.note:
        notes.append(b.note)
    if b.out_of_scope:
        return {
            "request": _req_out(req),
            "plan": [],
            "books": [],
            "notes": notes + ["Board is out of scope."],
        }
    plan = B.source_plan(b, req["class"], req["subject"])
    books: list[dict] = []
    used = None
    for step in plan:
        if force_source == "ncert-direct":
            break
        try:
            books = _diksha_books(dc, step, req, require_pdf=require_pdf)
        except DikshaUnavailable as e:
            notes.append(f"DIKSHA unavailable for {step['diksha_board']}: {e}")
            books = []
        if books:
            used = step
            break
        notes.append(
            f"No live chapter PDFs on DIKSHA for {step['diksha_board']} / Class {req['class']} / "
            f"{req['medium']} / {req['subject']}."
        )
    if not books:
        ncert_step = next((s for s in plan if s["diksha_board"] == "NCERT"), None)
        if ncert_step or force_source == "ncert-direct":
            st = ncert_step or {"status": "forced", "evidence": "forced NCERT-direct fallback"}
            books = _ncert_direct_books(req, st["status"], st.get("evidence", ""))
            used = {"diksha_board": "NCERT", "via": "ncert-direct", "status": st["status"]}
            if books:
                notes.append("Using NCERT direct URLs (titles come from the PDF at extract time).")
    if not books:
        notes.append("GAP: no source found for this combination.")
    return {
        "request": _req_out(req),
        "plan": plan,
        "used": used,
        "books": books,
        "notes": notes,
        "timing": {
            "seconds": round(time.monotonic() - t0, 3),
            "network_requests": dc.stats["network"] - net0,
        },
    }


def _req_out(req: dict) -> dict:
    return {
        "class": req["class"],
        "board": req["board"].label,
        "board_key": req["board"].key,
        "medium": req["medium"],
        "subject": req["subject"],
        "subject_spoken": req.get("subject_spoken"),
    }


def _part_no(name: str) -> int | None:
    s = M.to_devanagari(name or "")
    m = re.search(r"(?:part|bhag|bhaag|भाग)\s*[-–:]?\s*(\d+|[ivx]+)\b", s, re.IGNORECASE)
    if not m:
        return None
    v = m.group(1).lower()
    return int(v) if v.isdigit() else {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}.get(v)


def _sibling_titles(dc: DikshaClient, res: dict) -> dict[tuple[str, int], list[str]]:
    """Titles of the same chapters in a sibling-medium edition: {(my_textbook_id, chapter_number): [titles]}.

    A student in a Hindi- or Kannada-medium class often names a chapter in English ("life processes"), and an
    English-medium student may say the Hindi name ("jaiv prakram"). Editions of one book share chapter numbers:
    NCERT English <-> Hindi (paired by book code, jesc1 <-> jhsc1), state boards own-medium <-> English
    (paired by part number, or one book each).
    """
    req = res["request"]
    if not res["books"]:
        return {}
    ncert = res["books"][0]["book_board"] == "NCERT"
    if ncert and req["medium"] in ("English", "Hindi"):
        other = "Hindi" if req["medium"] == "English" else "English"
        board = "NCERT"
    elif req["medium"] != "English":
        other, board = "English", ("NCERT" if ncert else req["board_key"])
    else:
        return {}
    try:
        sib = resolve(req["class"], board, other, req["subject"], dc=dc, require_pdf=False)
    except (ValueError, DikshaUnavailable):
        return {}
    pairs: list[tuple[dict, dict]] = []
    mine, theirs = list(res["books"]), list(sib["books"])
    letter = {"English": "e", "Hindi": "h"}
    for b in mine:  # 1) NCERT code pairing
        code = b.get("ncert_code")
        if isinstance(code, str) and other in letter:
            want = code[0] + letter[other] + code[2:]
            hit = next((t for t in theirs if t.get("ncert_code") == want), None)
            if hit:
                pairs.append((b, hit))
    left_m = [b for b in mine if all(b is not p[0] for p in pairs)]
    left_t = [t for t in theirs if all(t is not p[1] for p in pairs)]
    if len(left_m) == 1 and len(left_t) == 1:
        pairs.append((left_m[0], left_t[0]))
    else:  # 2) part-number pairing
        for b in left_m:
            pn = _part_no(b["name"])
            hit = next((t for t in left_t if pn is not None and _part_no(t["name"]) == pn), None)
            if hit:
                pairs.append((b, hit))
    out: dict[tuple[str, int], list[str]] = {}
    for b, t in pairs:
        for c in t["chapters"]:
            if c.get("title"):
                out.setdefault((b["textbook_id"], c["number"]), []).extend(
                    [c["title"]] + c.get("aliases", [])
                )
    return out


def resolve_chapter(
    cls,
    board,
    medium,
    subject,
    chapter,
    dc: DikshaClient | None = None,
    force_source: str | None = None,
    min_score: float = 0.6,
) -> dict:
    """One chapter record for spoken input ('life processes', 'jaiv prakram', 'जैव प्रक्रम', 'chapter 5')."""
    t0 = time.monotonic()
    dc = dc or default_client()
    net0 = dc.stats["network"]
    res = resolve(cls, board, medium, subject, dc=dc, force_source=force_source)
    chapters = [c for b in res["books"] for c in b["chapters"]]
    out: dict[str, Any] = {
        "request": res["request"] | {"chapter_spoken": str(chapter)},
        "notes": res["notes"],
        "used": res.get("used"),
    }
    if not chapters:
        out.update(chapter=None, match=None, alternatives=[])
        return _timed(out, t0, dc, net0)

    q = str(chapter)
    num = M.parse_number(q)
    scored: list[tuple[float, str, dict]] = []
    if num is not None:
        for c in chapters:
            if c["number"] == num:
                scored.append((1.0, "number", c))
    else:
        for c in chapters:
            names = [c["title"] or ""] + c.get("aliases", [])
            s = max(M.title_score(q, n) for n in names if n) if any(names) else 0.0
            scored.append((s, "title", c))
        scored.sort(key=lambda x: -x[0])
        if not scored or scored[0][0] < min_score:
            sib = _sibling_titles(dc, res)
            if sib:
                for c in chapters:
                    titles = sib.get((c["textbook_id"], c["number"]), [])
                    if titles:
                        s = max(M.title_score(q, t) for t in titles)
                        scored.append((s, "sibling-edition-title", c))
    scored.sort(key=lambda x: (-x[0], x[2]["position"]))
    seen, uniq = set(), []
    for s, how, c in scored:
        k = (c["textbook_id"], c["number"], c["chapter_id"])
        if k not in seen:
            seen.add(k)
            uniq.append((s, how, c))
    if not uniq:
        out.update(
            chapter=None,
            match={"query": q, "number": num, "score": 0, "method": None},
            alternatives=[],
        )
        return _timed(out, t0, dc, net0)
    s, how, best = uniq[0]
    ambiguous = len(uniq) > 1 and uniq[1][0] >= s - 0.05 and how == "number"
    out["chapter"] = best
    out["match"] = {
        "query": q,
        "number": num,
        "score": s,
        "method": how,
        "confident": s >= min_score,
        "ambiguous": ambiguous,
    }
    out["alternatives"] = [
        {
            "title": c["title"],
            "number": c["number"],
            "textbook": c["textbook_name"],
            "score": sc,
            "method": h,
            "chapter_id": c["chapter_id"],
        }
        for sc, h, c in uniq[1:4]
    ]
    return _timed(out, t0, dc, net0)


def _timed(out: dict, t0: float, dc: DikshaClient, net0: int) -> dict:
    out["timing"] = {
        "seconds": round(time.monotonic() - t0, 3),
        "network_requests": dc.stats["network"] - net0,
    }
    return out
