"""Search provider for a SearXNG instance the tenant runs (or trusts): one HTTP GET, JSON back, nothing else leaves.

SearXNG (AGPL-3.0) is used as a separate service over HTTP; no SearXNG code is linked into Vyvy, and the provider can be replaced by any object with
`search(...)`. The query that arrives here has already passed the confidentiality gateway (`Search.run`); this module sends exactly the query text, the
language and the format, no cookies, no identifiers, no referrer, and follows no redirect.

Rules enforced here: https, or plain http only to loopback or (with `allow_private=True`) to a private network address of the office; no credentials in the
URL; a response cap and a time limit; only JSON; every result URL must be http(s) with a host (no javascript:, data:, file:); text is stripped of markup and
control characters and shortened. Every result carries the time it was fetched, its domain and the engines that returned it, so a statement built on it
can name its source and date.
"""

from __future__ import annotations

import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .gateway import Result

LANGUAGE = {"DE": "de-DE", "AT": "de-AT", "CH": "de-CH"}
TLD_COUNTRY = {".de": "DE", ".at": "AT", ".ch": "CH"}
_TAGS = re.compile(r"<[^>]{0,200}>")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class SearchError(RuntimeError):
    """The provider could not deliver an answer; the message says why."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_a, **_k):
        return None


def _is_private_host(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return host == "localhost" or host.endswith(".local") or host.endswith(".lan")
    return ip.is_loopback or ip.is_private or ip.is_link_local


def _clean(text: str, limit: int) -> str:
    text = _CONTROL.sub(" ", _TAGS.sub(" ", text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _date(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


class SearxngProvider:
    name = "searxng"

    def __init__(self, base_url: str, *, allow_private: bool = False, timeout: float = 8.0, max_bytes: int = 2 * 1024 * 1024) -> None:
        parts = urllib.parse.urlsplit(base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("the search instance needs an http or https address")
        if parts.username or parts.password:
            raise ValueError("no credentials inside the address")
        host = parts.hostname
        loopback = host in ("localhost", "127.0.0.1", "::1")
        if parts.scheme == "http" and not (loopback or (allow_private and _is_private_host(host))):
            raise ValueError("plain http is only allowed to this computer or, if configured, to a private network address")
        if parts.scheme == "https" and _is_private_host(host) and not (loopback or allow_private):
            raise ValueError("a private network address needs allow_private=True")
        self.base = base_url.rstrip("/")
        self.timeout, self.max_bytes = timeout, max_bytes
        self._opener = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))

    def search(self, query: str, *, country: str, language: str, limit: int) -> list[Result]:
        params = urllib.parse.urlencode({"q": query, "format": "json", "language": LANGUAGE.get(country, "de-DE"), "safesearch": "1", "pageno": "1"})
        request = urllib.request.Request(f"{self.base}/search?{params}", headers={"Accept": "application/json", "User-Agent": "Vyvy-Search/1"})
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                if "json" not in response.headers.get("Content-Type", "").lower():
                    raise SearchError("the search instance did not answer with JSON")
                body = response.read(self.max_bytes + 1)
        except urllib.error.HTTPError as exc:
            raise SearchError(f"the search instance answered {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SearchError(f"the search instance is not reachable ({type(exc).__name__})") from exc
        if len(body) > self.max_bytes:
            raise SearchError("the answer is larger than the limit")
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SearchError("the answer is not valid JSON") from exc
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out: list[Result] = []
        for item in data.get("results", []) if isinstance(data, dict) else []:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "")
            parts = urllib.parse.urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                continue
            host = parts.hostname.lower()
            hint = next((c for tld, c in TLD_COUNTRY.items() if host.endswith(tld)), None)
            engines = item.get("engines") or ([item["engine"]] if item.get("engine") else [])
            out.append(Result(url=urllib.parse.urlunsplit(parts._replace(fragment="")), title=_clean(str(item.get("title") or ""), 300),
                              snippet=_clean(str(item.get("content") or ""), 600), published=_date(item.get("publishedDate")), country_hint=hint,
                              retrieved=now, domain=host, engines=tuple(str(e)[:40] for e in engines[:5])))
            if len(out) >= limit:
                break
        return out
