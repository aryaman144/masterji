"""Small, polite client for the DIKSHA open API (https://diksha.gov.in/api/...). Ported from data layer v0.

No login or key is needed. Verified endpoints (27-28 Nov 2026):
  POST /api/content/v1/search            {"request": {"filters":..., "fields":..., "facets":..., "limit":N, "offset":M}}
  GET  /api/course/v1/hierarchy/{do_id}  textbook tree (units -> resources)
  GET  /api/content/v1/read/{do_id}      one content item (artifactUrl, license, ...)

Politeness rules baked in:
  * at most 3 requests per second across the process, even with several worker threads (MIN_INTERVAL)
  * retries with exponential backoff on timeouts, 429 and 5xx; honours Retry-After
  * a hard stop (DikshaUnavailable) after repeated failures, so callers back off instead of hammering
  * every successful JSON response is cached on disk (<cache>/diksha/), keyed by method + url + body
  * pagination via offset with page size 100 (limit 1000 has returned nothing)

Search quirk (verified 28 Nov): the index is Elasticsearch with max_result_window = 10,000, so
offset + limit must stay <= 10,000. Larger result sets (NCERT eTextbooks: 15,207) must be split by a
facet such as gradeLevel. That error comes back as HTTP 500 and is not retried (ResultWindowTooLarge).
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Self

import httpx

from . import USER_AGENT, cache_dir

BASE = "https://diksha.gov.in"
MIN_INTERVAL = 0.34  # seconds between requests => <= ~3 req/s
PAGE_SIZE = 100
RESULT_WINDOW = 10_000
MAX_RETRIES = 4
TIMEOUT = httpx.Timeout(20.0, connect=10.0)

ETEXTBOOK = {"primaryCategory": ["eTextbook"], "status": ["Live"]}
TEXTBOOK = {"primaryCategory": ["Digital Textbook"], "status": ["Live"]}

# Fields for chapter-PDF (eTextbook) rows in the catalogue. Keep this list short: it sets the cache size.
ETEXTBOOK_FIELDS = [
    "identifier",
    "name",
    "board",
    "gradeLevel",
    "medium",
    "subject",
    "primaryCategory",
    "mimeType",
    "artifactUrl",
    "appIcon",
    "license",
    "copyright",
    "collections",
    "size",
    "keywords",
    "lastPublishedOn",
]
TEXTBOOK_FIELDS = ["identifier", "name", "board", "gradeLevel", "medium", "subject"]

HIER_KEEP = (
    "identifier",
    "name",
    "primaryCategory",
    "mimeType",
    "artifactUrl",
    "index",
    "status",
    "license",
    "copyright",
    "size",
    "board",
    "gradeLevel",
    "medium",
    "subject",
    "lastUpdatedOn",
    "lastPublishedOn",
    "organisation",
    "leafNodesCount",
    "framework",
    "contentType",
    "keywords",
    "appIcon",
)


def prune_hierarchy(node: dict) -> dict:
    out = {k: node[k] for k in HIER_KEEP if k in node}
    kids = node.get("children") or []
    if kids:
        out["children"] = [prune_hierarchy(c) for c in kids]
    return out


class DikshaUnavailable(RuntimeError):
    """DIKSHA keeps failing; callers should fall back (e.g. NCERT direct) and not retry hard."""


class ResultWindowTooLarge(DikshaUnavailable):
    """offset + limit > 10,000: split the query by a facet instead of paging deeper."""


class DikshaClient:
    def __init__(
        self,
        cache: Path | None = None,
        use_cache: bool = True,
        offline: bool = False,
        transport: httpx.BaseTransport | None = None,
    ):
        self.cache_dir = Path(cache or (cache_dir() / "diksha"))
        self.use_cache = use_cache
        self.offline = offline  # cache-only mode (tests, outage drills)
        self._lock = threading.Lock()
        self._stats_lock = threading.Lock()
        self._last = 0.0
        self.stats = {
            "network": 0,
            "cache_hits": 0,
            "retries": 0,
            "errors": 0,
            "seconds_waiting": 0.0,
        }
        self.log: list[str] = []
        self._client = httpx.Client(
            timeout=TIMEOUT,
            transport=transport,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
                "Origin": BASE,
                "Referer": BASE + "/",
            },
            follow_redirects=True,
        )

    # ------------------------------------------------------------------ plumbing
    def _bump(self, key: str, n: float = 1) -> None:
        with self._stats_lock:
            self.stats[key] += n

    def _key(self, method: str, url: str, body: Any) -> Path:
        raw = method + " " + url + " " + json.dumps(body, sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256(raw.encode()).hexdigest()
        return self.cache_dir / h[:2] / f"{h}.json"

    def _throttle(self) -> None:
        with self._lock:
            wait = self._last + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
                self._bump("seconds_waiting", wait)
            self._last = time.monotonic()

    def _request(
        self, method: str, path: str, body: Any = None, params: dict | None = None, transform=None
    ) -> dict:
        url = BASE + path
        if params:
            url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
        key = self._key(method, url, body)
        if self.use_cache and key.exists():
            self._bump("cache_hits")
            return json.loads(key.read_text(encoding="utf-8"))
        if self.offline:
            raise DikshaUnavailable(f"offline mode and no cache for {method} {url}")

        last_err = ""
        for attempt in range(MAX_RETRIES + 1):
            self._throttle()
            try:
                self._bump("network")
                r = self._client.post(url, json=body) if method == "POST" else self._client.get(url)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_err = f"{type(e).__name__}: {e}"
            else:
                if r.status_code == 200:
                    try:
                        data = r.json()
                    except ValueError:  # a WAF/HTML page: misbehaviour, back off
                        last_err = f"non-JSON 200 ({r.headers.get('content-type')})"
                    else:
                        if transform is not None and data.get("responseCode") == "OK":
                            data = transform(data)
                        if self.use_cache and data.get("responseCode") == "OK":
                            key.parent.mkdir(parents=True, exist_ok=True)
                            tmp = key.with_suffix(".tmp")
                            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                            tmp.replace(key)
                        return data
                elif r.status_code == 500 and "Result window is too large" in r.text:
                    self._bump("errors")
                    raise ResultWindowTooLarge(f"{method} {path}: offset + limit > {RESULT_WINDOW}")
                elif r.status_code in (429, 500, 502, 503, 504):
                    last_err = f"HTTP {r.status_code}"
                    ra = r.headers.get("retry-after")
                    if ra and ra.isdigit():
                        time.sleep(min(int(ra), 60))
                else:  # other 4xx: not retryable (bad id, bad request)
                    self._bump("errors")
                    try:
                        return r.json()
                    except ValueError:
                        raise DikshaUnavailable(
                            f"HTTP {r.status_code} for {method} {url}"
                        ) from None
            if attempt < MAX_RETRIES:
                self._bump("retries")
                delay = min(2**attempt, 16) + random.uniform(0, 0.5)
                self.log.append(
                    f"{time.strftime('%H:%M:%S')} retry {attempt + 1} {method} {path}: {last_err}; "
                    f"sleeping {delay:.1f}s"
                )
                time.sleep(delay)
        self._bump("errors")
        self.log.append(f"{time.strftime('%H:%M:%S')} GAVE UP {method} {path}: {last_err}")
        raise DikshaUnavailable(f"{method} {url} failed after {MAX_RETRIES + 1} tries: {last_err}")

    # ------------------------------------------------------------------ API
    def search(
        self,
        filters: dict,
        fields: list[str] | None = None,
        facets: list[str] | None = None,
        limit: int = PAGE_SIZE,
        offset: int = 0,
        sort_by: dict | None = None,
        query: str | None = None,
    ) -> dict:
        if limit > PAGE_SIZE:
            raise ValueError(f"limit {limit} > {PAGE_SIZE}: DIKSHA returns nothing for large pages")
        if offset + limit > RESULT_WINDOW:
            raise ResultWindowTooLarge(f"offset {offset} + limit {limit} > {RESULT_WINDOW}")
        req: dict[str, Any] = {"filters": filters, "limit": limit, "offset": offset}
        if fields is not None:
            req["fields"] = fields
        if facets:
            req["facets"] = facets
        if sort_by:
            req["sort_by"] = sort_by
        if query:
            req["query"] = query
        data = self._request("POST", "/api/content/v1/search", {"request": req})
        if data.get("responseCode") != "OK":
            raise DikshaUnavailable(f"search not OK: {data.get('params', {})}")
        return data["result"]

    def page(self, filters: dict, offset: int, fields: list[str] | None = None) -> list[dict]:
        """One page of items in a stable order (identifier ascending)."""
        res = self.search(
            filters, fields=fields, limit=PAGE_SIZE, offset=offset, sort_by={"identifier": "asc"}
        )
        return res.get("content") or []

    def search_all(
        self, filters: dict, fields: list[str] | None = None, max_items: int = 2000
    ) -> Iterator[dict]:
        """Yield every matching item, paging by offset. max_items guards against accidental bulk crawls."""
        offset = 0
        while offset < min(max_items, RESULT_WINDOW):
            items = self.page(filters, offset, fields)
            yield from items
            offset += PAGE_SIZE
            if len(items) < PAGE_SIZE:
                break

    def count(self, filters: dict) -> int:
        return int(self.search(filters, fields=["identifier"], limit=0)["count"])

    def facets(self, filters: dict, facets: list[str]) -> dict[str, dict[str, int]]:
        """{facet_name: {value: count}} for the given filters (limit 0, so no items are fetched).
        Note: DIKSHA lower-cases facet values ('state (karnataka)'); filters accept either case."""
        res = self.search(filters, fields=["identifier"], facets=facets, limit=0)
        out: dict[str, dict[str, int]] = {}
        for f in res.get("facets") or []:
            out[f["name"]] = {v["name"]: v["count"] for v in f.get("values", [])}
        return out

    def hierarchy(self, do_id: str) -> dict:
        def _prune(d: dict) -> dict:
            d["result"]["content"] = prune_hierarchy(d["result"]["content"])
            return d

        data = self._request("GET", f"/api/course/v1/hierarchy/{do_id}", transform=_prune)
        if data.get("responseCode") != "OK":
            raise DikshaUnavailable(f"hierarchy not OK for {do_id}: {data.get('params', {})}")
        return data["result"]["content"]

    def read(self, do_id: str, fields: list[str] | None = None) -> dict:
        params = {"fields": ",".join(fields)} if fields else None
        data = self._request("GET", f"/api/content/v1/read/{do_id}", params=params)
        if data.get("responseCode") != "OK":
            raise DikshaUnavailable(f"read not OK for {do_id}: {data.get('params', {})}")
        return data["result"]["content"]

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
