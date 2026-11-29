"""Masterji data layer (Lane B): catalogue, chapter text and viva-pack storage.

Ported from the bible's data layer v0 (data-layer/masterji_data/) and finished for R2.

Modules
-------
diksha     polite, cached client for the DIKSHA open API (no login)
ncert      NCERT textbook.php listing -> book codes, titles, chapter ranges; chapter URL builder
boards     BoardSource rows: which boards use whose books (CBSE -> NCERT, ...)
matching   spoken-name helpers: romanise Devanagari, chapter-number parsing, subject keys
catalogue  NCERT listing + DIKSHA eTextbook search -> CatalogueChapter rows
pdftext    ActualText-aware text decoder on top of PyMuPDF (fixes NCERT Hindi conjuncts, no poppler)
quality    explainable 0-100 extraction quality score (Devanagari sanity, Latin word shapes)
extract    fetch one chapter PDF -> text + quality score + timings; the PDF is deleted afterwards
store      SQLite tables prefixed data_ (catalogue, board sources, chapter text, packs)

Paths (relative to the working directory, both gitignored):
  MASTERJI_DB     default var/masterji.db
  MASTERJI_CACHE  default cache/   (DIKSHA responses, NCERT index, temporary PDFs)
"""

from __future__ import annotations

import os
from pathlib import Path


def db_path() -> Path:
    return Path(os.environ.get("MASTERJI_DB") or "var/masterji.db")


def cache_dir() -> Path:
    return Path(os.environ.get("MASTERJI_CACHE") or "cache")


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Below this extraction quality a chapter is shown as "coming soon" (plan Q18: no OCR in R2).
QUALITY_THRESHOLD = float(os.environ.get("MASTERJI_QUALITY_MIN") or 85.0)

__all__ = ["QUALITY_THRESHOLD", "USER_AGENT", "cache_dir", "db_path"]
