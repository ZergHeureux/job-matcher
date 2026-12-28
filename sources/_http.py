import asyncio
import html
import logging
import re
from collections import defaultdict
from urllib.parse import urlparse

import httpx

log = logging.getLogger("http")

UA = "job-matcher/1.0 (personal job search script)"
_host_locks: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(2))
DELAY = 0.5  # seconds between requests to the same host, per slot


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, headers={"User-Agent": UA}, follow_redirects=True)


async def get_json(c: httpx.AsyncClient, url: str, params: dict | None = None, retries: int = 3):
    """GET JSON with polite per-host throttling and exponential backoff. Raises on final failure."""
    async with _host_locks[urlparse(url).netloc]:
        for attempt in range(retries + 1):
            try:
                r = await c.get(url, params=params)
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.HTTPStatusError(f"{r.status_code}", request=r.request, response=r)
                r.raise_for_status()
                return r.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as e:
                status = getattr(getattr(e, "response", None), "status_code", None)
                if attempt == retries or (status and 400 <= status < 500 and status != 429):
                    raise
                await asyncio.sleep(2 ** attempt)
            finally:
                await asyncio.sleep(DELAY)


def strip_html(s: str | None) -> str:
    s = html.unescape(s or "")  # Greenhouse double-escapes
    s = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", s)).strip()


def is_remote(*texts: str | None) -> bool | None:
    t = " ".join(x or "" for x in texts).lower()
    return True if re.search(r"\bremote\b|anywhere|distributed", t) else None
