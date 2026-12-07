"""Controlled web search: an explicitly chosen online function with small, visible exits.

Nothing leaves the machine unless (1) the online function is switched on, (2) the identity holds the grant `web.search`, (3) the session's request budget is not used up, and (4) the
query that really goes out — after removing internal data — is shown to the person in `sent_query`. Internal data means e-mail addresses, IBANs, phone numbers, long digit strings and
every protected term the caller passes (customer, project and person names from the partner data). A query that has nothing left after that is refused instead of sent.

What comes back is untrusted: only https links to public hosts are kept, snippets are cut, instruction-like text is flagged and never obeyed, and every hit keeps its URL as the source.
The engine talks to a `WebAdapter` (for example a self-hosted metasearch instance); the adapter is replaceable and holds no knowledge of tenants or roles.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

from . import verify as V
from .auth import Identity, Policy

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b")
PHONE = re.compile(r"(?<!\w)\+?\d[\d /().-]{7,}\d")
LONG_DIGITS = re.compile(r"\b\d{6,}\b")


@dataclass
class WebHit:
    title: str
    url: str
    snippet: str
    untrusted: bool = True


class WebAdapter(Protocol):
    def search(self, query: str, *, k: int = 5) -> list[dict]: ...  # each: title, url, snippet


@dataclass
class WebState:
    """Per session. `sent` is the audit trail of what actually left the machine."""

    used: int = 0
    sent: list[str] = field(default_factory=list)


@dataclass
class WebResult:
    ok: bool
    reason: str = ""
    sent_query: str = ""
    removed: list[str] = field(default_factory=list)
    hits: list[WebHit] = field(default_factory=list)
    dropped_links: int = 0
    flagged_injection: dict[str, list[str]] = field(default_factory=dict)


def minimise_query(query: str, protected_terms: tuple[str, ...] = ()) -> tuple[str, list[str]]:
    removed: list[str] = []
    out = query
    for pat in (EMAIL, IBAN, PHONE, LONG_DIGITS):
        for m in pat.findall(out):
            removed.append(m.strip())
        out = pat.sub(" ", out)
    for term in sorted({t for t in protected_terms if t.strip()}, key=len, reverse=True):
        rx = re.compile(re.escape(term.strip()), re.IGNORECASE)
        if rx.search(out):
            removed.append(term.strip())
            out = rx.sub(" ", out)
    return re.sub(r"\s+", " ", out).strip(" ,;:-"), removed


def public_https(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    if host == "localhost" or host.endswith((".local", ".internal", ".lan", ".localhost")) or "." not in host and not host.startswith("["):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return ip.is_global


def controlled_search(adapter: WebAdapter, who: Identity, query: str, *, policy: Policy, state: WebState, enabled: bool, budget: int = 5, k: int = 5,
                      protected_terms: tuple[str, ...] = (), max_query_chars: int = 200, min_words: int = 2) -> WebResult:
    if not enabled:
        return WebResult(False, "Die Onlinefunktion ist nicht eingeschaltet.")
    decision = policy.authorize(who, "web.search", {})
    if not decision.allowed:
        return WebResult(False, decision.reason)
    if state.used >= budget:
        return WebResult(False, f"Das Limit von {budget} Suchanfragen je Sitzung ist erreicht.")
    sent, removed = minimise_query(query, protected_terms)
    if len(sent.split()) < min_words:
        return WebResult(False, "Nach dem Entfernen interner Angaben bleibt keine sinnvolle Suchanfrage übrig; es wurde nichts gesendet.", removed=removed)
    sent = sent[:max_query_chars].rsplit(" ", 1)[0] if len(sent) > max_query_chars else sent
    state.used += 1
    state.sent.append(sent)
    res = WebResult(True, sent_query=sent, removed=removed)
    for raw in adapter.search(sent, k=k)[:k]:
        url = str(raw.get("url", ""))
        if not public_https(url):
            res.dropped_links += 1
            continue
        snippet = re.sub(r"\s+", " ", str(raw.get("snippet", "")))[:400]
        marks = V.injection_markers(snippet + " " + str(raw.get("title", "")))
        if marks:
            res.flagged_injection[url] = marks
        res.hits.append(WebHit(str(raw.get("title", ""))[:200], url, snippet))
    return res
