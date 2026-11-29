"""Isolated PDF text extractor. Run ONLY as:  python -I pdf_worker.py --pdf <file> --out <json> [--extractors ...]

Downloaded PDFs are untrusted. This script is self-contained (no package imports; -I keeps the script's
directory, the CWD, PYTHONPATH and user site-packages off sys.path) and is started by extract.py as a
subprocess with a timeout, with its CWD set to the PDF's own folder. It writes plain text per page.
"""

import argparse
import json
import sys
import time


def with_pymupdf(path):
    import pymupdf  # PyMuPDF >= 1.24

    doc = pymupdf.open(path)
    pages, fonts = [], {}
    for page in doc:
        pages.append(page.get_text("text", sort=False))
        for f in page.get_fonts(full=False):
            # (xref, ext, type, basefont, name, encoding)
            key = f"{f[3]}|{f[2]}|{f[5]}"
            fonts[key] = fonts.get(key, 0) + 1
    meta = {k: v for k, v in (doc.metadata or {}).items() if v}
    return {"pages": pages, "fonts": fonts, "meta": meta, "page_count": doc.page_count}


def with_layout(path):
    """One row per text line: page, max font size (0.5 pt steps), bold, text, and (font, text) segments.
    Used to find headings, and as the text source for legacy-font Hindi (converted per segment).
    Unicode text otherwise comes from pdftotext, which handles NCERT's Hindi far better (99.8 vs 68)."""
    import pymupdf

    doc = pymupdf.open(path)
    lines = []
    for pno, page in enumerate(doc, start=1):
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                size = max(s["size"] for s in spans)
                bold = all((s["flags"] & 16) or "bold" in s["font"].lower() for s in spans)
                segs = [[s["font"], s["text"]] for s in line["spans"]]  # keeps space-only spans
                text = "".join(t for _, t in segs).strip()
                lines.append(
                    {
                        "p": pno,
                        "size": round(size * 2) / 2,
                        "bold": bool(bold),
                        "text": text,
                        "segs": segs,
                    }
                )
    return {"lines": lines}


def with_pdfplumber(path):
    import pdfplumber

    pages = []
    with pdfplumber.open(path) as pdf:
        for p in pdf.pages:
            pages.append(p.extract_text() or "")
            p.flush_cache()
    return {"pages": pages}


def render_pages(path, outdir, pages, dpi):
    import pymupdf

    doc = pymupdf.open(path)
    out = []
    for i in pages:
        if 0 <= i < doc.page_count:
            pix = doc[i].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            fn = f"{outdir}/page_{i + 1:03d}.png"
            pix.save(fn)
            out.append(fn)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--extractors", default="pymupdf")
    ap.add_argument(
        "--render", default="", help="comma-separated 0-based page indexes to render as PNG"
    )
    ap.add_argument("--render-dir", default="")
    ap.add_argument("--dpi", type=int, default=300)
    a = ap.parse_args()
    res = {}
    for name in [x for x in a.extractors.split(",") if x]:
        t0 = time.monotonic()
        try:
            r = {"pymupdf": with_pymupdf, "pdfplumber": with_pdfplumber, "layout": with_layout}[
                name
            ](a.pdf)
            r["seconds"] = round(time.monotonic() - t0, 3)
        except Exception as e:  # noqa: BLE001 - report, never crash the parent
            r = {"error": f"{type(e).__name__}: {e}", "seconds": round(time.monotonic() - t0, 3)}
        res[name] = r
    if a.render and a.render_dir:
        res["rendered"] = render_pages(
            a.pdf, a.render_dir, [int(x) for x in a.render.split(",")], a.dpi
        )
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
