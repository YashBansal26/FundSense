"""HTTP client with browser-like headers and retries for public data sites."""
from __future__ import annotations

import logging
import time

import httpx

log = logging.getLogger(__name__)

BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}


def client(**kw) -> httpx.Client:
    headers = {**BROWSER_HEADERS, **kw.pop("headers", {})}
    return httpx.Client(headers=headers, timeout=kw.pop("timeout", 120), follow_redirects=True, **kw)


def request_with_retry(c: httpx.Client, method: str, url: str, tries: int = 4, **kw) -> httpx.Response:
    last: Exception | None = None
    for i in range(tries):
        try:
            r = c.request(method, url, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            r.raise_for_status()
            return r
        except httpx.HTTPError as e:  # noqa: PERF203
            last = e
            wait = 2 ** i
            log.warning("%s %s failed (%s); retrying in %ss", method, url, e, wait)
            time.sleep(wait)
    raise RuntimeError(f"{method} {url} failed after {tries} tries: {last}")
