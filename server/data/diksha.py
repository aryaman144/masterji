"""Small, polite client for the DIKSHA open API (https://diksha.gov.in/api/...).

No login or key is needed. Verified endpoints (27 Nov 2026):
  POST /api/content/v1/search          {"request": {"filters":..., "fields":..., "facets":..., "limit":N, "offset":M}}
  GET  /api/course/v1/hierarchy/{do_id}  textbook tree (units -> resources)
  GET  /api/content/v1/read/{do_id}      one content item (artifactUrl, license, ...)

Politeness rules baked in:
  * at most 3 requests per second across the process (MIN_INTERVAL)
  * retries with exponential backoff on timeouts, 429 and 5xx; honours Retry-After
  * a hard stop (DikshaUnavailable) after repeated failures, so callers back off instead of hammering
  * every successful JSON response is cached on disk (cache/diksha/), keyed by method+url+body
  * pagination via offset with a modest page size (a limit of 1000 has returned nothing before)
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from .paths import CACHE_DIR, ssl_context

BASE = "https://diksha.gov.in"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MIN_INTERVAL = 0.34  # seconds between requests => <= ~3 req/s
PAGE_SIZE = 100  # modest; DIKSHA returned nothing for limit=1000
MAX_RETRIES = 4
TIMEOUT = httpx.Timeout(20.0, connect=10.0)

# Default fields for chapter-PDF (eTextbook) searches.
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
    "license",
    "copyright",
    "size",
    "lastUpdatedOn",
    "contentType",
    "status",
    "se_boards",
    "se_gradeLevels",
    "se_mediums",
    "se_subjects",
    "textbook_name",
    "keywords",
    "description",
    "index",
    "creator",
]
TEXTBOOK_FIELDS = [
    "identifier",
    "name",
    "board",
    "gradeLevel",
    "medium",
    "subject",
    "primaryCategory",
    "license",
    "copyright",
    "lastUpdatedOn",
    "status",
    "leafNodesCount",
    "se_boards",
    "se_gradeLevels",
    "se_mediums",
    "se_subjects",
    "creator",
    "mimeTypesCount",
    "contentTypesCount",
    "organisation",
    "channel",
    "framework",
    "description",
]

# Fields kept per node when a hierarchy is cached (full trees run to ~2 MB; pruned ones to ~5%).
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
    """Raised when DIKSHA keeps failing; callers should fall back (e.g. NCERT direct) and not retry hard."""


class DikshaClient:
    def __init__(
        self, cache_dir: Path | None = None, use_cache: bool = True, offline: bool = False
    ):
        self.cache_dir = Path(cache_dir or (CACHE_DIR / "diksha"))
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.use_cache = use_cache
        self.offline = offline  # cache-only mode
        self._lock = threading.Lock()
        self._last = 0.0
        self.stats = {"network": 0, "cache_hits": 0, "retries": 0, "errors": 0}
        self.log: list[str] = []  # notable events (backoffs, misbehaviour) for the README
        self._client = httpx.Client(
            verify=ssl_context(),
            timeout=TIMEOUT,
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
    def _key(self, method: str, url: str, body: Any) -> Path:
        raw = method + " " + url + " " + json.dumps(body, sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256(raw.encode()).hexdigest()
        return self.cache_dir / h[:2] / f"{h}.json"

    def _throttle(self) -> None:
        with self._lock:
            wait = self._last + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()

    def _request(
        self, method: str, path: str, body: Any = None, params: dict | None = None, transform=None
    ) -> dict:
        url = BASE + path
        if params:
            url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
        key = self._key(method, url, body)
        if self.use_cache and key.exists():
            self.stats["cache_hits"] += 1
            return json.loads(key.read_text())
        if self.offline:
            raise DikshaUnavailable(f"offline mode and no cache for {method} {url}")

        last_err = ""
        for attempt in range(MAX_RETRIES + 1):
            self._throttle()
            try:
                self.stats["network"] += 1
                if method == "POST":
                    r = self._client.post(url, json=body)
                else:
                    r = self._client.get(url)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_err = f"{type(e).__name__}: {e}"
            else:
                if r.status_code == 200:
                    try:
                        data = r.json()
                    except ValueError:
                        last_err = f"non-JSON 200 ({r.headers.get('content-type')})"
                        # A WAF/HTML page: treat as misbehaviour, back off.
                    else:
                        if transform is not None and data.get("responseCode") == "OK":
                            data = transform(data)
                        if self.use_cache and data.get("responseCode") == "OK":
                            key.parent.mkdir(parents=True, exist_ok=True)
                            key.write_text(json.dumps(data, ensure_ascii=False))
                        return data
                elif r.status_code in (429, 500, 502, 503, 504):
                    last_err = f"HTTP {r.status_code}"
                    ra = r.headers.get("retry-after")
                    if ra and ra.isdigit():
                        time.sleep(min(int(ra), 60))
                else:
                    # 4xx other than 429: not retryable (bad id, bad request)
                    self.stats["errors"] += 1
                    try:
                        return r.json()
                    except ValueError:
                        raise DikshaUnavailable(f"HTTP {r.status_code} for {method} {url}")
            if attempt < MAX_RETRIES:
                self.stats["retries"] += 1
                delay = min(2**attempt, 16) + random.uniform(0, 0.5)
                self.log.append(
                    f"{time.strftime('%H:%M:%S')} retry {attempt + 1} {method} {path}: {last_err}; sleeping {delay:.1f}s"
                )
                time.sleep(delay)
        self.stats["errors"] += 1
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

    def search_all(
        self,
        filters: dict,
        fields: list[str] | None = None,
        page_size: int = PAGE_SIZE,
        max_items: int = 2000,
        sort_by: dict | None = None,
    ) -> Iterator[dict]:
        """Yield every matching item, paging by offset. max_items guards against accidental bulk crawls."""
        offset = 0
        sort_by = sort_by or {"identifier": "asc"}  # stable order across pages
        while offset < max_items:
            res = self.search(
                filters, fields=fields, limit=page_size, offset=offset, sort_by=sort_by
            )
            items = res.get("content") or []
            yield from items
            count = res.get("count", 0)
            offset += page_size
            if not items or offset >= count:
                break

    def count(self, filters: dict) -> int:
        return self.search(filters, fields=["identifier"], limit=0)["count"]

    def facets(self, filters: dict, facets: list[str]) -> dict[str, dict[str, int]]:
        """Return {facet_name: {value: count}} for the given filters (limit 0, so no items fetched)."""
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


_default: DikshaClient | None = None


def client() -> DikshaClient:
    global _default
    if _default is None:
        _default = DikshaClient()
    return _default
