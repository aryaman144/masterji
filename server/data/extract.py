"""Fetch one chapter PDF, extract text two ways, clean it, score it, keep the best, delete the PDF.

Extractors
  pdftotext   poppler CLI (reading order, honours ActualText); run with CWD = the PDF's folder
  pymupdf     PyMuPDF, run in an isolated subprocess (python -I masterji_data/pdf_worker.py)
  pdfplumber  optional third opinion (slow, ~10x PyMuPDF), same isolated worker

NCERT fixes (from the teammate's ingestion code, rewritten)
  * private-use-area remap: U+F020..U+F0FF -> subtract 0xF000 (NCERT symbol-font bug)
  * duplicated bold headings: "CCCChhhhaaaapppptttteeeerrrr" -> "Chapter"; then runs of 4+ identical letters -> 1
  * a Python-library page that is > 20% garbage ((cid:N), U+FFFD, PUA) is replaced by `pdftotext -layout` for
    that page
  * ~2000-character chunks (200-character minimum) that keep page references
Plus: NFC, ligatures, soft hyphens, C1 control characters via cp1252 (activity-box bullets), InDesign slug
lines (".indd", print timestamps, "Reprint 2026-27"), bare page numbers.
Indic text then goes through quality.repair_indic() and quality.score_text().

Output: out/chapters/<chapter_id>.json  {chapter_id, metadata, pages, text, extractor, quality, chunks, timings}
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

from . import fetch as F
from . import legacy_fonts as L
from . import quality as Q
from .paths import HERE, OUT_DIR

PDFTOTEXT = shutil.which("pdftotext") or "/opt/homebrew/bin/pdftotext"
WORKER = HERE / "pdf_worker.py"
CHAPTER_DIR = OUT_DIR / "chapters"
LEGACY_SHARE = (
    0.3  # share of a chapter's characters in a legacy Hindi font that makes it a legacy book
)
# Literature (poetry, Braj, Awadhi) shares few everyday Hindi words, so it gets the syllable check only.
LITERATURE = {"Hindi", "Sanskrit", "English", "Urdu"}
LANG_HINT = {
    "Hindi": "hi",
    "Marathi": "mr",
    "Sanskrit": "sa",
    "Nepali": "ne",
    "Konkani": "kok",
    "Maithili": "mai",
    "Bodo": "brx",
    "Dogri": "doi",
}

# ----------------------------------------------------------------------------- cleaning (NCERT fixes)
_SLUG = [
    re.compile(r"^\s*(?:Reprint|Rationalised|Rationalized)\s+20\d\d[-–]\d\d\s*$", re.IGNORECASE),
    re.compile(r"^.*\.indd\s+\d+\s*$", re.IGNORECASE),
    re.compile(
        r"^\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?\s*$",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*[\d०-९]{1,3}\s*$"),
]
_LIG = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "­": ""}


def remap_pua(s: str) -> tuple[str, int]:
    n = 0
    out = []
    for ch in s:
        o = ord(ch)
        if 0xF020 <= o <= 0xF0FF:
            out.append(chr(o - 0xF000))
            n += 1
        else:
            out.append(ch)
    return "".join(out), n


def _undouble_token(tok: str) -> str:
    if len(tok) < 8:
        return tok
    for k in (4, 3, 2):
        if len(tok) % k == 0 and all(tok[i : i + k] == tok[i] * k for i in range(0, len(tok), k)):
            return tok[::k]
    return tok


def collapse_duplicated(s: str) -> tuple[str, int]:
    n = 0

    def fix_tok(m):
        nonlocal n
        t = m.group()
        u = _undouble_token(t)
        if u != t:
            n += 1
        return u

    s = re.sub(r"\S{8,}", fix_tok, s)
    s, k = re.subn(r"([A-Za-z])\1{3,}", r"\1", s)
    return s, n + k


def _c1_to_cp1252(s: str) -> tuple[str, int]:
    n = 0
    out = []
    for ch in s:
        o = ord(ch)
        if 0x80 <= o <= 0x9F:
            n += 1
            try:
                c = bytes([o]).decode("cp1252")
            except UnicodeDecodeError:
                c = ""
            out.append("•" if c in ("„", "•", "‚") else c)
        else:
            out.append(ch)
    return "".join(out), n


# Adobe Symbol private-use pieces of tall brackets (matrices, determinants) -> Unicode bracket pieces.
_SYMBOL_PIECES = str.maketrans(
    {0xF8E5 + i: ch for i, ch in enumerate("\u23af\u23d0\u23af®©™⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪⎮⎞⎟⎠⎤⎥⎦⎫⎬⎭")}
)


def clean_text(s: str) -> tuple[str, dict]:
    stats: dict = {}
    s = unicodedata.normalize("NFC", s)
    stats["symbol_pieces_mapped"] = sum(1 for ch in s if 0xF8E5 <= ord(ch) <= 0xF8FE)
    s = s.translate(_SYMBOL_PIECES)
    s, stats["pua_remapped"] = remap_pua(s)
    s, stats["c1_controls_mapped"] = _c1_to_cp1252(s)
    for a, b in _LIG.items():
        s = s.replace(a, b)
    s, stats["duplicated_letters_collapsed"] = collapse_duplicated(s)
    lines, dropped = [], 0
    for line in s.split("\n"):
        if any(rx.match(line) for rx in _SLUG):
            dropped += 1
            continue
        lines.append(line.rstrip())
    stats["slug_lines_dropped"] = dropped
    s = "\n".join(lines)
    s, stats["hyphen_joins"] = re.subn(r"([a-z])-\n([a-z])", r"\1\2", s)
    # drop caps: a lone first letter on its own line ("ह\n\nम जैव" -> "हम जैव", "T\n\nhe" -> "The")
    s, stats["drop_caps_joined"] = re.subn(
        r"(?m)^([A-Z\u0905-\u0939])\n\n?(?=[a-z\u0900-\u097F])", r"\1", s
    )
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s, {k: v for k, v in stats.items() if v}


def garbage_share(s: str) -> float:
    if not s.strip():
        return 0.0
    bad = (
        len(re.findall(r"\(cid:\d+\)", s)) * 7
        + s.count("�")
        + sum(1 for ch in s if 0xE000 <= ord(ch) <= 0xF8FF)
    )
    return bad / max(len(s.strip()), 1)


# ----------------------------------------------------------------------------- extractors
def run_pdftotext(
    pdf: Path, layout: bool = False, page: int | None = None
) -> tuple[list[str], float]:
    args = [PDFTOTEXT, "-enc", "UTF-8"]
    if layout:
        args.append("-layout")
    if page:
        args += ["-f", str(page), "-l", str(page)]
    args += [str(pdf), "-"]
    t0 = time.monotonic()
    r = subprocess.run(args, capture_output=True, cwd=pdf.parent, timeout=180, check=False)
    secs = time.monotonic() - t0
    if r.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {r.stderr.decode(errors='replace')[:300]}")
    pages = r.stdout.decode("utf-8", errors="replace").split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return pages, secs


def run_worker(pdf: Path, extractors: list[str]) -> tuple[dict, float]:
    out = pdf.parent / "worker_out.json"
    t0 = time.monotonic()
    r = subprocess.run(
        [
            sys.executable,
            "-I",
            str(WORKER),
            "--pdf",
            str(pdf),
            "--out",
            str(out),
            "--extractors",
            ",".join(extractors),
        ],
        capture_output=True,
        text=True,
        cwd=pdf.parent,
        timeout=300,
        check=False,
    )
    secs = time.monotonic() - t0
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"worker failed ({r.returncode}): {r.stderr[-400:]}")
    return json.loads(out.read_text()), secs


# ----------------------------------------------------------------------------- chunking + titles
def chunk_pages(pages: list[str], target: int = 2000, minimum: int = 200) -> tuple[str, list[dict]]:
    text_parts, chunks = [], []
    offset = 0
    cur_start, cur_len, cur_pages = None, 0, []
    for pno, ptxt in enumerate(pages, start=1):
        for line in ptxt.split("\n"):
            seg = line + "\n"
            if cur_start is None:
                cur_start, cur_pages = offset, [pno]
            text_parts.append(seg)
            offset += len(seg)
            cur_len += len(seg)
            if pno not in cur_pages:
                cur_pages.append(pno)
            if cur_len >= target and line.strip() == "" or cur_len >= target * 1.25:
                chunks.append(
                    {"start": cur_start, "end": offset, "pages": [cur_pages[0], cur_pages[-1]]}
                )
                cur_start, cur_len, cur_pages = None, 0, []
        text_parts.append("\n")
        offset += 1
    if cur_start is not None:
        if chunks and cur_len < minimum:
            chunks[-1]["end"] = offset
            chunks[-1]["pages"][1] = cur_pages[-1]
        else:
            chunks.append(
                {"start": cur_start, "end": offset, "pages": [cur_pages[0], cur_pages[-1]]}
            )
    text = "".join(text_parts)
    for i, c in enumerate(chunks):
        c["id"] = i
        c["chars"] = c["end"] - c["start"]
    return text, chunks


def title_from_text(text: str) -> str | None:
    lines = [l.strip() for l in text.split("\n") if l.strip()][:15]
    for i, l in enumerate(lines):
        if re.match(r"^(chapter|अध्याय|पाठ|unit)\s*[\d०-९]+\s*$", l, re.IGNORECASE) and i + 1 < len(
            lines
        ):
            return lines[i + 1][:120]
    for l in lines:
        if (
            3 <= len(l) <= 90
            and not re.match(r"^[\d\W]+$", l)
            and not re.match(r"^(chapter|अध्याय)\b", l, re.IGNORECASE)
        ):
            return l
    return None


# ----------------------------------------------------------------------------- main entry
def _process(raw_pages: list[str], hint: str | None) -> dict:
    cleaned, stats = [], {}
    for p in raw_pages:
        c, st = clean_text(p)
        cleaned.append(c)
        for k, v in st.items():
            stats[k] = stats.get(k, 0) + v
    q_raw = Q.score_text("\n\n".join(cleaned), hint)
    script = q_raw["script"]
    repairs: dict = {}
    rep_pages = cleaned
    if script in Q.BLOCKS:
        # one document-wide pass: the lexicon repairs need document word counts; no rule crosses "\n\f\n"
        whole, repairs = Q.repair_indic(
            "\n\f\n".join(cleaned), use_lexicon=(script == "devanagari")
        )
        rep_pages = whole.split("\n\f\n")
        if len(rep_pages) != len(cleaned):  # safety: never lose page alignment
            rep_pages = [Q.repair_indic(c, use_lexicon=False)[0] for c in cleaned]
    q_rep = Q.score_text("\n\n".join(rep_pages), hint) if rep_pages is not cleaned else q_raw
    return {
        "pages": rep_pages,
        "clean_stats": stats,
        "repairs": repairs,
        "quality_raw": q_raw,
        "quality": q_rep,
    }


def quality_hint(record: dict) -> str | None:
    """Language hint for the quality score. NCERT lists Sanskrit books under medium "Hindi"."""
    subject = record.get("subject") or ""
    if subject == "Sanskrit":
        return "sa"
    hint = LANG_HINT.get(record.get("medium") or "")
    return "hi-lit" if hint == "hi" and subject in LITERATURE else hint


def legacy_share(layout: list[dict]) -> float:
    total = legacy = 0
    for ln in layout:
        for font, text in ln.get("segs") or []:
            n = len(text.strip())
            total += n
            if L.is_legacy_font(font):
                legacy += n
    return legacy / total if total else 0.0


def convert_layout(layout: list[dict]) -> list[str]:
    """Legacy-font book: convert each line's legacy segments to Unicode (in place), return page texts."""
    pages: dict[int, list[str]] = {}
    for ln in layout:
        text = "".join(L.convert(t) if L.is_legacy_font(f) else t for f, t in ln.get("segs") or [])
        ln["text"] = text.strip()
        pages.setdefault(ln["p"], []).append(ln["text"])
    return ["\n".join(pages.get(p, [])) for p in range(1, max(pages, default=0) + 1)]


def prepare_chapter(
    record: dict, use_pdfplumber: bool = False, write: bool = False, downloaded: dict | None = None
) -> dict:
    """Download -> extract (pdftotext + PyMuPDF [+ pdfplumber], or converted legacy-font spans) -> clean ->
    score -> delete PDF. Pass `downloaded` (a fetch.download() result) when the PDF is already on disk,
    as the batched preload does. Never writes book text unless write=True (a local debugging aid)."""
    t_all = time.monotonic()
    cid = record.get("chapter_id") or "unknown"
    hint = quality_hint(record)
    urls = [u for u in (record.get("pdf_url"), record.get("fallback_url")) if u]
    if not urls:
        raise F.FetchError("record has no pdf_url or fallback_url")
    dl, used_url, err = downloaded, (urls[0] if downloaded else None), None
    for u in [] if downloaded else urls:
        try:
            dl = F.download(u, cid)
            used_url = u
            break
        except Exception as e:  # noqa: BLE001 - any failure means: try the fallback URL next
            err = e
    if dl is None:
        raise F.FetchError(f"all URLs failed: {err}")
    pdf = Path(dl["path"])
    timings = {"precheck": dl["precheck_seconds"], "download": dl["download_seconds"]}
    results: dict = {}
    meta: dict = {}
    try:
        pages_pt, t_pt = run_pdftotext(pdf)
        timings["pdftotext"] = round(t_pt, 3)
        names = ["pymupdf"] + (["pdfplumber"] if use_pdfplumber else [])
        wres, t_w = run_worker(pdf, names + ["layout"])
        layout = (wres.get("layout") or {}).get("lines") or []
        timings["worker_total"] = round(t_w, 3)
        t_proc = time.monotonic()
        results["pdftotext"] = _process(pages_pt, hint)
        for n in names:
            w = wres.get(n) or {}
            if w.get("error"):
                results[n] = {"error": w["error"]}
                continue
            pages = list(w["pages"])
            fallback_pages = 0
            for i, p in enumerate(pages):  # NCERT fix: >20% garbage page -> pdftotext -layout
                if garbage_share(p) > 0.20:
                    lp, _ = run_pdftotext(pdf, layout=True, page=i + 1)
                    pages[i] = lp[0] if lp else p
                    fallback_pages += 1
            timings[n] = w.get("seconds")
            results[n] = _process(pages, hint)
            results[n]["layout_fallback_pages"] = fallback_pages
            if n == "pymupdf":
                meta = {
                    "page_count": w.get("page_count"),
                    "pdf_meta": w.get("meta"),
                    "fonts": sorted(w.get("fonts", {}), key=lambda k: -w["fonts"][k])[:12],
                }
        share = legacy_share(layout)
        if (
            share >= LEGACY_SHARE
        ):  # pdftotext/PyMuPDF text is Latin glyph codes here; only this is real
            results["legacy"] = _process(convert_layout(layout), hint)
            meta["legacy_font_share"] = round(share, 3)
        timings["clean_repair_score"] = round(time.monotonic() - t_proc, 3)
    finally:
        F.discard(dl["folder"])  # the PDF never outlives its extraction
    ok = {k: v for k, v in results.items() if "quality" in v}
    order = {"pdftotext": 0, "pymupdf": 1, "tesseract": 2, "pdfplumber": 3}
    if "legacy" in ok:
        best = "legacy"
    else:
        best = max(ok, key=lambda k: (ok[k]["quality"]["score"], -order.get(k, 9)))
    # A Hindi or Sanskrit book whose text isn't Devanagari is in a font we can't decode yet.
    expect_deva = hint in ("hi", "hi-lit", "sa")
    script_ok = not expect_deva or ok[best]["quality"]["script"] == "devanagari"
    text, chunks = chunk_pages(ok[best]["pages"])
    title_pdf = title_from_text(text)
    timings["total_prepare"] = round(time.monotonic() - t_all, 3)
    out = {
        "chapter_id": cid,
        "metadata": {k: v for k, v in record.items() if k not in ("leaf",)}
        | {"pdf_url_used": used_url, "pdf_bytes": dl["bytes"], "title_from_pdf": title_pdf, **meta},
        "extractor": best,
        "script_ok": script_ok,
        "quality": {
            k: {
                "score": v["quality"]["score"],
                "verdict": v["quality"]["verdict"],
                "raw_score": v["quality_raw"]["score"],
                "report": v["quality"],
                "raw_report": v["quality_raw"],
                "repairs": v.get("repairs"),
                "clean_stats": v.get("clean_stats"),
                "layout_fallback_pages": v.get("layout_fallback_pages"),
            }
            for k, v in ok.items()
        }
        | {k: {"error": v["error"]} for k, v in results.items() if "error" in v},
        "pages": ok[best]["pages"],
        "text": text,
        "chunks": chunks,
        "chars": len(text),
        # one row per PDF line: page, font size, bold, text (heading detection); segments dropped
        "layout": [{k: v for k, v in ln.items() if k != "segs"} for ln in layout],
        "timings": timings,
    }
    if write:
        CHAPTER_DIR.mkdir(parents=True, exist_ok=True)
        (CHAPTER_DIR / f"{F.safe_id(cid)}.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=1)
        )
    return out
