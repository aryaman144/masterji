"""NCERT direct-URL fallback.

Chapter PDFs live at https://ncert.nic.in/textbook/pdf/{code}{NN}.pdf, e.g. jesc101 = Class 10,
English medium, Science, chapter 1. The book codes come from the official index page
https://ncert.nic.in/textbook.php (one request, cached in cache/ncert/), whose JavaScript lists every
book as  options[i].text="<title>"; options[i].value="textbook.php?<code>=<first>-<last>".
Commented-out options (//) are retired books and are skipped.

Code scheme (verified on the live site 27 Nov 2026):
  letter 1 = class (a=1 ... l=12), letter 2 = medium (e=English, h=Hindi, u=Urdu, ...),
  letters 3-4 = subject (sc, mh, ss, ph, ch, bo, ...), then the book number in that series.

Note: NCERT answers HEAD requests for PDFs with an HTML page, so existence checks must use a ranged GET.
"""

from __future__ import annotations

import json
import re
import time

import httpx

from .diksha import USER_AGENT
from .paths import CACHE_DIR, ssl_context

INDEX_URL = "https://ncert.nic.in/textbook.php"
PDF_URL = "https://ncert.nic.in/textbook/pdf/{code}{nn:02d}.pdf"
CACHE = CACHE_DIR / "ncert"
INDEX_HTML = CACHE / "textbook.php.html"
CATALOG_JSON = CACHE / "ncert_books.json"

CLASS_LETTER = {c: n for n, c in enumerate("abcdefghijkl", start=1)}
# Medium letters. e/h/u verified; the rest inferred from book titles on the index page (see catalog()).
MEDIUM_LETTER = {"e": "English", "h": "Hindi", "u": "Urdu"}

_BLOCK = re.compile(
    r"tclass\.value\s*==\s*(\d+)\s*\)\s*&&\s*\(document\.test\.tsubject\.options\[sind\]\.text\s*==\s*\"([^\"]+)\"\s*\)\s*\)"
)
_OPT = re.compile(
    r"^(?P<comment>\s*//)?\s*document\.test\.tbook\.options\[(?P<i>\d+)\]\.(?P<kind>text|value)\s*=\s*\"(?P<val>[^\"]*)\"",
    re.MULTILINE,
)


def fetch_index(force: bool = False) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    if INDEX_HTML.exists() and not force:
        return INDEX_HTML.read_text(errors="replace")
    r = httpx.get(
        INDEX_URL,
        headers={"User-Agent": USER_AGENT},
        timeout=40,
        follow_redirects=True,
        verify=ssl_context(),
    )
    r.raise_for_status()
    INDEX_HTML.write_text(r.text)
    return r.text


def parse_index(html: str) -> list[dict]:
    """Return one dict per live book: {class, subject, title, code, medium_letter, first, last}."""
    books: list[dict] = []
    starts = [(m.start(), int(m.group(1)), m.group(2)) for m in _BLOCK.finditer(html)]
    for i, (pos, cls, subject) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(html)
        block = html[pos:end]
        texts: dict[int, str] = {}
        values: dict[int, tuple[str, bool]] = {}
        for m in _OPT.finditer(block):
            idx = int(m.group("i"))
            if m.group("kind") == "text":
                if not m.group("comment"):
                    texts[idx] = m.group("val").strip()
            else:
                values[idx] = (m.group("val"), bool(m.group("comment")))
        for idx, (val, commented) in values.items():
            if commented or idx == 0:
                continue
            mv = re.match(r"textbook\.php\?([a-z]+\d+)=(\d+)-(\d+)", val)
            if not mv:
                continue
            code = mv.group(1)
            books.append(
                {
                    "class": cls,
                    "subject": subject,
                    "title": texts.get(idx, ""),
                    "code": code,
                    "class_from_code": CLASS_LETTER.get(code[0]),
                    "medium_letter": code[1],
                    "medium": MEDIUM_LETTER.get(code[1]),
                    "first": int(mv.group(2)),
                    "last": int(mv.group(3)),
                }
            )
    # de-duplicate (the same book can be listed under two subjects)
    seen, out = set(), []
    for b in books:
        k = (b["class"], b["code"])
        if k not in seen:
            seen.add(k)
            out.append(b)
    return out


def catalog(force: bool = False) -> list[dict]:
    if CATALOG_JSON.exists() and not force:
        return json.loads(CATALOG_JSON.read_text())
    books = parse_index(fetch_index(force=force))
    CATALOG_JSON.write_text(json.dumps(books, ensure_ascii=False, indent=1))
    return books


def chapter_url(code: str, number: int) -> str:
    return PDF_URL.format(code=code, nn=number)


def code_from_url(url: str | None) -> str | None:
    """Pull an NCERT book code out of a DIKSHA artifact/appIcon URL such as .../jesc105.pdf or jesc1cc.thumb.jpg."""
    if not url:
        return None
    m = re.search(r"/([a-l][a-z]{3}\d)(\d{2}|cc|ps)[^/]*$", url)
    return m.group(1) if m else None


def books_for(cls: int, medium: str, subject_matcher) -> list[dict]:
    """NCERT books for a class + medium whose index subject or title matches (subject_matcher(text) -> bool)."""
    letter = {v.lower(): k for k, v in MEDIUM_LETTER.items()}.get(medium.lower())
    out = []
    for b in catalog():
        if b["class"] != cls or (letter and b["medium_letter"] != letter):
            continue
        if subject_matcher(b["subject"]) or subject_matcher(b["title"]):
            out.append(b)
    return out


def probe(url: str, client: httpx.Client | None = None) -> dict:
    """Ranged GET of the first 1 KB: is it really a PDF, and how big is it? (HEAD is unreliable on ncert.nic.in.)"""
    own = client is None
    client = client or httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=25, follow_redirects=True, verify=ssl_context()
    )
    t0 = time.monotonic()
    try:
        r = client.get(url, headers={"Range": "bytes=0-1023"})
        head = r.content[:8]
        total = None
        cr = r.headers.get("content-range", "")
        if "/" in cr:
            try:
                total = int(cr.rsplit("/", 1)[1])
            except ValueError:
                total = None
        if total is None and r.status_code == 200:
            total = int(r.headers.get("content-length", 0)) or None
        return {
            "url": url,
            "status": r.status_code,
            "content_type": r.headers.get("content-type"),
            "is_pdf": head.startswith(b"%PDF-"),
            "size": total,
            "seconds": round(time.monotonic() - t0, 3),
        }
    finally:
        if own:
            client.close()
