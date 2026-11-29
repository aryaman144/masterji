"""NCERT direct source: the textbook.php listing and chapter PDF URLs. Ported from data layer v0.

Chapter PDFs live at https://ncert.nic.in/textbook/pdf/{code}{NN}.pdf, e.g. jesc105 = Class 10,
English medium, Science, chapter 5. The index page https://ncert.nic.in/textbook.php (one request,
cached under <cache>/ncert/) lists every book in JavaScript as
    document.test.tbook.options[i].text="<title>";  ...options[i].value="textbook.php?<code>=0-<last>"
inside one `if (tclass.value==N && tsubject...text=="<Subject>")` block per class and subject.
Commented-out options (//) are retired books and are skipped. The listing has no chapter titles;
those come from DIKSHA (catalogue.py) or from the PDF at extraction time.

Code scheme (verified on the live site 27-28 Nov 2026):
  letter 1     class, a=1 ... l=12
  medium       1-2 letters: e=English, h=Hindi, u=Urdu, plus two-letter regional codes (kn=Kannada,
               tm=Tamil, ...), decoded below from the book titles on the index page
  2 letters    subject series (sc, mh, ss, ph, ch, bo, ff, jm, ...)
  digit(s)     book number in the series (lemh1, lemh2 = Class 12 Maths parts 1 and 2)

NCERT truncates long downloads (curl exit 18 seen on jhsc105, 28 Nov); extract.py resumes with Range.
"""

from __future__ import annotations

import json
import re

import httpx

from . import USER_AGENT, cache_dir

INDEX_URL = "https://ncert.nic.in/textbook.php"
PDF_URL = "https://ncert.nic.in/textbook/pdf/{code}{nn:02d}.pdf"
LICENCE = "NCERT copyright: free download for study; re-hosting not allowed"

CLASS_LETTER = {c: n for n, c in enumerate("abcdefghijkl", start=1)}
MEDIUM_CODE = {
    "e": "English",
    "h": "Hindi",
    "u": "Urdu",
    # two-letter codes, decoded from "(Language)" in the book titles of the 28 Nov listing (35 books each)
    "as": "Assamese",
    "bd": "Bodo",
    "bn": "Bengali",
    "dg": "Dogri",
    "gj": "Gujarati",
    "kn": "Kannada",
    "ko": "Konkani",
    "ks": "Kashmiri",
    "ml": "Malayalam",
    "mn": "Manipuri",
    "mr": "Marathi",
    "mt": "Maithili",
    "np": "Nepali",
    "or": "Odia",
    "pn": "Punjabi",
    "si": "Sindhi",
    "sk": "Sanskrit",
    "sn": "Santhali",
    "tl": "Telugu",
    "tm": "Tamil",
}
LANGS = sorted(set(MEDIUM_CODE.values()) | {"Oriya", "Gujrati", "Maithli"}, key=len, reverse=True)
_LANG_FIX = {"Oriya": "Odia", "Gujrati": "Gujarati", "Maithli": "Maithili"}

CODE_RX = re.compile(r"^([a-l])([a-z]{1,2})([a-z]{2})(\d{1,2})$")
_BLOCK = re.compile(
    r"tclass\.value\s*==\s*(\d+)\s*\)\s*&&\s*\(document\.test\.tsubject\.options\[sind\]\.text\s*==\s*\"([^\"]+)\"\s*\)\s*\)"
)
_OPT = re.compile(
    r"^(?P<comment>\s*//)?\s*document\.test\.tbook\.options\[(?P<i>\d+)\]\.(?P<kind>text|value)\s*=\s*\"(?P<val>[^\"]*)\"",
    re.MULTILINE,
)


def split_code(code: str) -> dict | None:
    """'jhsc1' -> {class: 10, medium_code: 'h', series: 'sc', book_no: 1}; None if not an NCERT code."""
    m = CODE_RX.match(code)
    if not m:
        return None
    return {
        "class": CLASS_LETTER[m.group(1)],
        "medium_code": m.group(2),
        "series": m.group(3),
        "book_no": int(m.group(4)),
    }


def medium_for(code: str, title: str = "", subject: str = "") -> str:
    parts = split_code(code)
    if parts and parts["medium_code"] in MEDIUM_CODE:
        return MEDIUM_CODE[parts["medium_code"]]
    for lang in LANGS:  # odd one-letter codes: trust "(Language)" in the title
        if re.search(rf"\(\s*{lang}\s*\)", title, re.IGNORECASE):
            return _LANG_FIX.get(lang, lang)
    if subject.strip() in LANGS:  # a language textbook (e.g. Sanskrit) is in that language
        return _LANG_FIX.get(subject.strip(), subject.strip())
    return "Unknown"


def sibling_code(code: str, medium_code: str) -> str | None:
    """Same class, series and book number in another medium: sibling_code('jesc1', 'h') -> 'jhsc1'."""
    p = split_code(code)
    if not p:
        return None
    return f"{code[0]}{medium_code}{p['series']}{p['book_no']}"


def fetch_index(force: bool = False, client: httpx.Client | None = None) -> str:
    path = cache_dir() / "ncert" / "textbook.php.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not force:
        return path.read_text(encoding="utf-8", errors="replace")
    own = client is None
    client = client or httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=40, follow_redirects=True
    )
    try:
        r = client.get(INDEX_URL)
        r.raise_for_status()
    finally:
        if own:
            client.close()
    path.write_text(r.text, encoding="utf-8")
    return r.text


def parse_index(html: str) -> list[dict]:
    """One dict per live book: {code, class, subject, title, medium, chapters, listed_class}.

    `class` comes from the code letter (the listing's own class is 13 for "XI & XII combined");
    `chapters` is the last number in the listing range (chapter files are 01..chapters).
    """
    books: list[dict] = []
    starts = [(m.start(), int(m.group(1)), m.group(2)) for m in _BLOCK.finditer(html)]
    for i, (pos, listed_cls, subject) in enumerate(starts):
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
            parts = split_code(code)
            if not parts:  # e.g. 'class4', 'mehc1': not the class-letter scheme
                continue
            title = texts.get(idx, "")
            last = int(mv.group(3))
            if last < 1:
                continue
            books.append(
                {
                    "code": code,
                    "class": parts["class"],
                    "listed_class": listed_cls,
                    "subject": subject.strip(),
                    "title": title or subject.strip(),
                    "medium": medium_for(code, title, subject),
                    "chapters": last,
                }
            )
    seen, out = set(), []
    for b in books:  # the same book can be listed under two subjects
        if b["code"] not in seen:
            seen.add(b["code"])
            out.append(b)
    return out


def books(force: bool = False) -> list[dict]:
    path = cache_dir() / "ncert" / "ncert_books.json"
    if path.exists() and not force:
        return json.loads(path.read_text(encoding="utf-8"))
    out = parse_index(fetch_index(force=force))
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def chapter_url(code: str, number: int) -> str:
    return PDF_URL.format(code=code, nn=number)


def chapter_id(code: str, number: int) -> str:
    return f"ncert:{code}{number:02d}"


_URL_CODE = re.compile(r"/([a-l][a-z]{1,2}[a-z]{2}\d)(cc|ps|an|\d{2})[^/]*$")


def code_from_url(url: str | None, known: set[str] | None = None) -> str | None:
    """NCERT book code from a DIKSHA appIcon/artifact URL such as .../artifact/jhsc1cc.thumb.jpg or .../jesc105.pdf.
    With `known`, only codes present in the NCERT listing are returned (avoids false positives)."""
    if not url:
        return None
    m = _URL_CODE.search(url)
    if not m:
        return None
    code = m.group(1)
    if known is not None and code not in known:
        return None
    return code


def chapter_from_filename(url: str | None, code: str) -> int | None:
    """Chapter number from an artifact filename: '.../jhsc105.pdf' or '.../sc105.pdf' with code 'jhsc1' -> 5."""
    if not url:
        return None
    fn = url.rsplit("/", 1)[-1].lower()
    p = split_code(code)
    if not p:
        return None
    tail = f"{p['series']}{p['book_no']}"
    m = re.fullmatch(rf"(?:{re.escape(code)}|{re.escape(tail)})(\d{{2}})\.pdf", fn)
    return int(m.group(1)) if m else None
