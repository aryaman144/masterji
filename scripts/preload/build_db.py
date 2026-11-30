"""Build the content DB: NCERT Classes 6-12, English + Hindi, current editions. Owner: Rushil.

  uv run --with pymupdf python scripts/preload/build_db.py plan              # sizes + batches, no PDFs
  uv run --with pymupdf python scripts/preload/build_db.py run [--limit N]   # the build
  uv run python scripts/preload/build_db.py report                           # what's ready, what isn't

Batches of up to --batch-gb (default 1 GB) of PDFs: download (3 at a time) -> extract -> split ->
save -> delete. No PDF outlives its batch. Resumable: finished batches are recorded in
data_batches and skipped. Book text lives only in the content DB and in var/ (gitignored).
Anything over 20 minutes needs Aryaman's OK (plan ground rules).
"""

import argparse
import json
import shutil
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import httpx

from server.data import extract as X
from server.data import fetch as F
from server.data import ncert as N
from server.data import sections as S
from server.data import store
from server.data.diksha import USER_AGENT
from server.data.paths import CACHE_DIR, ssl_context

PLAN = CACHE_DIR / "build_plan.json"
EXTRACTED = CACHE_DIR / "extracted"  # per-chapter text until its whole book is split
CLASSES = range(6, 13)
MEDIUMS = ("English", "Hindi")
# New NCF series; where one exists for a class x subject x medium, the old book is dropped (30 Nov).
NEW_SERIES = (
    "ganita prakash",
    "curiosity",
    "jigyasa",
    "exploring society",
    "samaj ka aadhyan",
    "poorvi",
    "malhar",
)
LICENCE = "NCERT; free official copy (ncert.nic.in); CC BY-NC-ND on DIKSHA"
# Physical Education PDFs are mostly photos, up to 253 MB, and NCERT drops them mid-download;
# the big ones are left out (Rushil, 30 Nov) and listed as coming soon.
LARGE_PE = ("Physical Education and Well Being", 60_000_000)


def scope_books() -> list[dict]:
    books = [b for b in N.catalog() if int(b["class"]) in CLASSES and b.get("medium") in MEDIUMS]
    groups: dict[tuple, list] = defaultdict(list)
    for b in books:
        groups[(int(b["class"]), b["subject"], b["medium"])].append(b)
    out = []
    for g in groups.values():
        new = [b for b in g if any(s in b["title"].lower() for s in NEW_SERIES)]
        out += new or g
    return sorted(out, key=lambda b: (int(b["class"]), b["subject"], b["medium"], b["code"]))


def _size(client: httpx.Client, url: str) -> tuple[int | None, int | None]:
    for _ in range(3):
        try:
            r = client.get(url, headers={"Range": "bytes=0-1023"})
            cr = r.headers.get("content-range", "")
            size = int(cr.rsplit("/", 1)[1]) if cr.rsplit("/", 1)[-1].isdigit() else None
            return r.status_code, size if r.content[:5] == b"%PDF-" else None
        except httpx.HTTPError:
            time.sleep(2)
    return None, None


def plan(batch_gb: float) -> dict:
    """Size every chapter PDF with a 1 KB range request, then group chapters into batches."""
    books = scope_books()
    jobs = [(b, n) for b in books for n in range(1, int(b["last"]) + 1)]
    client = httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True, verify=ssl_context()
    )

    def one(job):
        time.sleep(0.25)  # 4 workers -> about 4 requests a second
        b, n = job
        status, size = _size(client, N.chapter_url(b["code"], n))
        return {"code": b["code"], "n": n, "status": status, "bytes": size}

    with ThreadPoolExecutor(4) as ex:
        sized = list(ex.map(one, jobs))
    limit = int(batch_gb * 1e9)
    batches, cur, cur_bytes = [], [], 0
    for s in sized:
        if not s["bytes"]:
            continue
        if cur and cur_bytes + s["bytes"] > limit:
            batches.append(cur)
            cur, cur_bytes = [], 0
        cur.append(f"{s['code']}:{s['n']}")
        cur_bytes += s["bytes"]
    if cur:
        batches.append(cur)
    out = {"books": books, "sizes": sized, "batches": batches, "batch_gb": batch_gb}
    PLAN.parent.mkdir(parents=True, exist_ok=True)
    PLAN.write_text(json.dumps(out, ensure_ascii=False))
    ok = [s for s in sized if s["bytes"]]
    print(
        f"{len(books)} books, {len(sized)} chapter files: {len(ok)} PDFs "
        f"({sum(s['bytes'] for s in ok) / 1e9:.2f} GB), {len(sized) - len(ok)} missing; "
        f"{len(batches)} batches of <= {batch_gb} GB"
    )
    return out


def _record(b: dict, n: int) -> dict:
    return {
        "chapter_id": f"ncert:{b['code']}{n:02d}",
        "pdf_url": N.chapter_url(b["code"], n),
        "medium": b["medium"],
        "subject": b["subject"],
    }


def _row(b: dict, n: int, batch: int) -> dict:
    return {
        "chapter_id": f"ncert:{b['code']}{n:02d}", "book_code": b["code"], "chapter_no": n,
        "class": int(b["class"]), "subject": b["subject"], "medium": b["medium"],
        "book_title": b["title"], "chapter_title": f"Chapter {n}", "source_url": N.chapter_url(b["code"], n),
        "licence": LICENCE, "batch": batch,
    }  # fmt: skip


def _cid(key: str) -> str:
    code, n = key.split(":")
    return f"ncert:{code}{int(n):02d}"


def _cache(cid: str) -> Path:
    return EXTRACTED / f"{F.safe_id(cid)}.json"


def _finish_books(conn, p: dict, batch: int, done_files: list) -> Counter:
    """Split and save every book whose chapters have all been extracted (or have failed)."""
    counts: Counter = Counter()
    have = {f"{s['code']}:{s['n']}" for s in p["sizes"] if s["bytes"] and not s.get("excluded")}
    saved = {r[0] for r in conn.execute("SELECT chapter_id FROM data_chapters WHERE batch >= 0")}
    for b in p["books"]:
        mine = [_cid(k) for k in have if k.split(":")[0] == b["code"]]
        files = [_cache(cid) for cid in mine if cid not in saved]
        # a book is finished when each chapter is extracted now or was saved in an earlier batch
        if not files or not all(f.exists() for f in files):
            continue
        chs = [json.loads(f.read_text()) for f in files]
        good = [
            c for c in chs if c.get("quality_verdict") in ("good", "usable") and c.get("script_ok")
        ]
        stored = conn.execute(
            "SELECT profile FROM data_books WHERE book_code = ?", (b["code"],)
        ).fetchone()
        if stored and stored[0]:  # retried chapters reuse the book's profile
            profile = json.loads(stored[0])
        elif good:
            profile = S.detect_profile(
                sorted(good, key=lambda c: c["chapter_no"])[:3], b["subject"]
            )
        else:
            profile = None
        store.save_book(conn, b, profile)
        for c in sorted(chs, key=lambda c: c["chapter_no"]):
            row = _row(b, c["chapter_no"], batch) | {
                k: c.get(k)
                for k in ("pdf_bytes", "extractor", "quality_score", "quality_verdict", "script_ok")
            }
            if c.get("failed"):
                row |= {"availability": store.COMING_SOON, "reason": c["failed"]}
                counts[store.save_chapter(conn, row)] += 1
                continue
            row["chapter_title"] = S.chapter_title(
                c["layout"], c.get("title_from_pdf") or row["chapter_title"]
            )
            try:
                split = S.split(
                    {
                        "pages": c["pages"],
                        "layout": c["layout"],
                        "chapter_no": c["chapter_no"],
                        "title": row["chapter_title"],
                        "subject": b["subject"],
                    },
                    profile or {"mode": "lesson"},
                ).as_dict()
            except Exception as e:  # noqa: BLE001 - one bad chapter must never stop the run
                row |= {
                    "availability": store.COMING_SOON,
                    "reason": f"split_failed: {type(e).__name__}",
                }
                counts[store.save_chapter(conn, row)] += 1
                continue
            row |= {"split_mode": split["mode"], "split_score": split["score"]}
            counts[store.save_chapter(conn, row, split["sections"], split["items"])] += 1
        done_files.extend(files)
    return counts


def run(limit: int | None, workers: int, retry_failed: bool = False, rebuild: str = "") -> None:
    if not PLAN.exists():
        sys.exit("no plan yet: run `build_db.py plan` first")
    p = json.loads(PLAN.read_text())
    books = {b["code"]: b for b in p["books"]}
    F.MAX_BYTES = 300 * 1024 * 1024
    F.MAX_DOWNLOADS = 10**6
    subject, limit_bytes = LARGE_PE
    for s in p["sizes"]:
        s["excluded"] = bool(
            s["bytes"] and s["bytes"] > limit_bytes and books[s["code"]]["subject"] == subject
        )
    excluded = {f"{s['code']}:{s['n']}" for s in p["sizes"] if s["excluded"]}
    p["batches"] = [[c for c in b if c not in excluded] for b in p["batches"]]
    conn = store.connect()
    only: set[int] | None = None
    if retry_failed or rebuild:  # one extra batch: failed chapters, or a listed set to redo
        if rebuild:  # ids from the file itself, so a rerun still works after its rows were deleted
            keys = [f"{cid[6:-2]}:{int(cid[-2:])}" for cid in Path(rebuild).read_text().split()]
        else:
            failed = conn.execute(
                "SELECT book_code, chapter_no FROM data_chapters WHERE reason LIKE '%_failed%'"
            ).fetchall()
            keys = [f"{code}:{n}" for code, n in failed]
        keys = [k for k in keys if k not in excluded]
        with conn:
            conn.executemany(
                "DELETE FROM data_chapters WHERE chapter_id = ?", [(_cid(k),) for k in keys]
            )
        # a fresh batch number: earlier retries and rebuilds stay done, this one is new
        last = conn.execute("SELECT MAX(batch) FROM data_batches").fetchone()[0]
        nxt = max(len(p["batches"]), (last if last is not None else -1) + 1)
        p["batches"] = p["batches"] + [[] for _ in range(nxt - len(p["batches"]))] + [keys]
        only = {len(p["batches"]) - 1}  # a retry or rebuild touches nothing but its own list
        print(f"redoing {len(keys)} chapters", flush=True)
    with conn:  # chapters with no PDF on NCERT's site, or left out, are listed as coming soon
        for s in p["sizes"]:
            if not s["bytes"] or s["excluded"]:
                row = _row(books[s["code"]], s["n"], -1) | {
                    "availability": store.COMING_SOON,
                    "reason": "excluded_large_pe" if s["excluded"] else "no_pdf",
                }
                store.save_chapter(conn, row)
    EXTRACTED.mkdir(parents=True, exist_ok=True)
    done_chapters = 0
    t0 = time.monotonic()
    for k, batch in enumerate(p["batches"]):
        if store.batch_done(conn, k) or (only is not None and k not in only):
            continue
        if limit is not None and done_chapters >= limit:
            break
        saved = {
            r[0] for r in conn.execute("SELECT chapter_id FROM data_chapters WHERE batch >= 0")
        }
        remaining = [c for c in batch if _cid(c) not in saved and not _cache(_cid(c)).exists()]
        todo = remaining if limit is None else remaining[: max(0, limit - done_chapters)]
        tb = time.monotonic()

        def fetch(key: str):
            code, n = key.split(":")
            rec = _record(books[code], int(n))
            try:
                return key, rec, F.download(rec["pdf_url"], rec["chapter_id"]), None
            except Exception as e:  # noqa: BLE001 - recorded as coming soon, never stops the run
                return key, rec, None, f"download_failed: {type(e).__name__}"

        with ThreadPoolExecutor(workers) as ex:
            got = list(ex.map(fetch, todo))
        nbytes = sum(d["bytes"] for _, _, d, _ in got if d)
        for key, rec, dl, err in got:
            out = {"chapter_no": int(key.split(":")[1]), "pdf_bytes": dl["bytes"] if dl else None}
            if err:
                out["failed"] = err
            else:
                try:
                    r = X.prepare_chapter(rec, downloaded=dl)  # deletes the PDF when done
                    q = r["quality"][r["extractor"]]
                    out |= {
                        "extractor": r["extractor"], "quality_score": q["score"], "quality_verdict": q["verdict"],
                        "script_ok": r["script_ok"], "title_from_pdf": r["metadata"].get("title_from_pdf"),
                        "pages": r["pages"], "layout": r["layout"],
                    }  # fmt: skip
                except Exception as e:  # noqa: BLE001
                    out["failed"] = f"extract_failed: {type(e).__name__}"
                finally:
                    F.discard(dl["folder"])
            _cache(rec["chapter_id"]).write_text(json.dumps(out, ensure_ascii=False))
            done_chapters += 1
        shutil.rmtree(
            F.PDF_DIR, ignore_errors=True
        )  # the batch's PDFs are gone before the next one
        done_files: list[Path] = []
        with conn:
            counts = _finish_books(conn, p, k, done_files)
            complete = len(todo) == len(remaining)
            store.mark_batch(conn, k, batch, nbytes, "done" if complete else "partial")
        for f in done_files:  # only after the batch is committed, so a crash never loses text
            f.unlink(missing_ok=True)
        print(
            f"batch {k + 1}/{len(p['batches'])}: {len(todo)} chapters, {nbytes / 1e6:.0f} MB, "
            f"{time.monotonic() - tb:.0f} s; saved {dict(counts)}; total {time.monotonic() - t0:.0f} s",
            flush=True,
        )
    report()


def report() -> None:
    conn = store.connect(readonly=True)
    if conn is None:
        print("no content DB yet")
        return
    rows = [
        dict(r)
        for r in conn.execute("SELECT availability, reason, medium, class FROM data_chapters")
    ]
    print(
        f"chapters: {len(rows)}; "
        + ", ".join(f"{k}: {v}" for k, v in Counter(r["availability"] for r in rows).items())
    )
    print(
        "not ready, why: "
        + json.dumps(Counter(r["reason"] for r in rows if r["availability"] != "ready"))
    )
    low = conn.execute(
        "SELECT book_code, COUNT(*) n, ROUND(AVG(split_score),1) s FROM data_chapters "
        "WHERE availability != 'ready' AND reason = 'split_quality' GROUP BY book_code ORDER BY n DESC LIMIT 15"
    ).fetchall()
    if low:
        print(
            "books to review (split): "
            + ", ".join(f"{r['book_code']} x{r['n']} (avg {r['s']})" for r in low)
        )


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("cmd", choices=["plan", "run", "report"])
    ap.add_argument("--batch-gb", type=float, default=1.0)
    ap.add_argument(
        "--limit", type=int, default=None, help="stop after this many chapters (a trial run)"
    )
    ap.add_argument("--workers", type=int, default=3, help="parallel downloads")
    ap.add_argument(
        "--retry-failed", action="store_true", help="retry chapters whose download failed"
    )
    ap.add_argument("--rebuild", default="", help="file of chapter ids to extract and split again")
    a = ap.parse_args()
    if a.cmd == "plan":
        plan(a.batch_gb)
    elif a.cmd == "run":
        run(a.limit, a.workers, a.retry_failed, a.rebuild)
    else:
        report()


if __name__ == "__main__":
    main()
