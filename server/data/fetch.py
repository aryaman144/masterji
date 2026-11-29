"""Download one chapter PDF safely.

* ranged GET of the first 1 KB first (HEAD lies on ncert.nic.in): must start with %PDF- and have a sane size
* each PDF goes into its own new, empty folder under cache/pdf/<id>/, and is deleted by extract.py after use
* a ledger (cache/download_ledger.json) records every full download; MAX_DOWNLOADS caps one process
  (the preload sets it per run); a dropped or failed download deletes its partial file and retries
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
from pathlib import Path

import httpx

from .diksha import USER_AGENT
from .paths import CACHE_DIR, ssl_context

MAX_DOWNLOADS = 60  # per process; the preload raises it for a run
RETRIES = 2  # NCERT drops about 1 in 20 large downloads mid-stream
MAX_BYTES = 60 * 1024 * 1024  # the preload raises it (Physical Education PDFs reach 253 MB)
PDF_DIR = CACHE_DIR / "pdf"
LEDGER = CACHE_DIR / "download_ledger.json"


class FetchError(RuntimeError):
    pass


def ledger() -> list[dict]:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text())
    return []


_LOCK = threading.Lock()  # downloads may run in parallel threads


def _record(entry: dict) -> None:
    with _LOCK:
        rows = ledger()
        rows.append(entry)
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(json.dumps(rows, indent=1))


_used = 0  # full downloads in this process


def downloads_used() -> int:
    return _used


def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*"},
        timeout=httpx.Timeout(60.0, connect=15.0),
        follow_redirects=True,
        verify=ssl_context(),
    )


def precheck(url: str, client: httpx.Client) -> dict:
    t0 = time.monotonic()
    r = client.get(url, headers={"Range": "bytes=0-1023"})
    total = None
    cr = r.headers.get("content-range", "")
    if "/" in cr and cr.rsplit("/", 1)[1].isdigit():
        total = int(cr.rsplit("/", 1)[1])
    elif r.status_code == 200 and r.headers.get("content-length", "").isdigit():
        total = int(r.headers["content-length"])
    return {
        "status": r.status_code,
        "content_type": r.headers.get("content-type"),
        "size": total,
        "is_pdf": r.content[:5] == b"%PDF-",
        "seconds": round(time.monotonic() - t0, 3),
    }


def safe_id(chapter_id: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]", "_", chapter_id or "")[:80]
    return s or hashlib.sha1((chapter_id or "x").encode()).hexdigest()[:16]


def download(url: str, chapter_id: str) -> dict:
    """Precheck + download to cache/pdf/<id>/chapter.pdf, retrying dropped transfers.
    Any failure deletes the chapter's folder first, so no partial PDF is ever left on disk."""
    for attempt in range(RETRIES + 1):
        try:
            return _download_once(url, chapter_id)
        except (httpx.TransportError, httpx.HTTPStatusError):
            discard(PDF_DIR / safe_id(chapter_id))
            if attempt == RETRIES:
                raise
            time.sleep(2 * (attempt + 1))
        except BaseException:
            discard(PDF_DIR / safe_id(chapter_id))
            raise
    raise AssertionError("unreachable")


def _download_once(url: str, chapter_id: str) -> dict:
    global _used
    if downloads_used() >= MAX_DOWNLOADS:
        raise FetchError(f"download cap reached ({MAX_DOWNLOADS} PDFs)")
    folder = PDF_DIR / safe_id(chapter_id)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    path = folder / "chapter.pdf"
    t0 = time.monotonic()
    with _client() as c:
        pc = precheck(url, c)
        if not pc["is_pdf"] or pc["status"] not in (200, 206):
            _record(
                {
                    "url": url,
                    "chapter_id": chapter_id,
                    "full_download": False,
                    "precheck": pc,
                    "when": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
            shutil.rmtree(folder, ignore_errors=True)
            raise FetchError(f"not a PDF: {pc}")
        if pc["size"] and pc["size"] > MAX_BYTES:
            shutil.rmtree(folder, ignore_errors=True)
            raise FetchError(f"too large: {pc['size']} bytes")
        n = 0
        t1 = time.monotonic()
        with c.stream("GET", url) as r:
            r.raise_for_status()
            with open(path, "wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    n += len(chunk)
                    if n > MAX_BYTES:
                        break
                    f.write(chunk)
        dl = time.monotonic() - t1
    with _LOCK:
        _used += 1
    _record(
        {
            "url": url,
            "chapter_id": chapter_id,
            "full_download": True,
            "bytes": n,
            "when": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    if n > MAX_BYTES:
        shutil.rmtree(folder, ignore_errors=True)
        raise FetchError("exceeded size cap while streaming")
    with open(path, "rb") as f:
        if f.read(5) != b"%PDF-":
            shutil.rmtree(folder, ignore_errors=True)
            raise FetchError("downloaded body is not a PDF")
    return {
        "path": str(path),
        "folder": str(folder),
        "bytes": n,
        "precheck": pc,
        "precheck_seconds": pc["seconds"],
        "download_seconds": round(dl, 3),
        "total_seconds": round(time.monotonic() - t0, 3),
        "mbps": round(n * 8 / 1e6 / max(dl, 1e-6), 2),
    }


def discard(folder: str | Path) -> None:
    """Delete the PDF and its folder (always called after extraction)."""
    p = Path(folder).resolve()
    if PDF_DIR.resolve() in p.parents:
        shutil.rmtree(p, ignore_errors=True)
