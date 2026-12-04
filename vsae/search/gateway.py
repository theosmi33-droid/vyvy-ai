"""Confidentiality gateway for outgoing search queries, and the provider interface behind it.

Before a query leaves the machine it is screened for what must not leave: contact data, account and card numbers, secrets, internal names the tenant
listed, long identifier-like numbers. The result is `allow`, or `block` with the reasons; the gateway never rewrites a query on its own, it can only suggest a
redacted wording that a person (or the model, then screened again) may submit. Offline mode and a missing provider mean no query at all.

Results come back marked as untrusted content (vsae.guard.gate.UNTRUSTED): text from the web can describe actions, it can never grant them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

COUNTRIES = ("DE", "AT", "CH")
OFFICIAL_SUFFIXES = {"DE": (".bund.de", ".bundesregierung.de", ".bundesgesetzblatt.de", "gesetze-im-internet.de", "bmf.de", "destatis.de"),
                     "AT": (".gv.at", "ris.bka.gv.at", "oesterreich.gv.at"),
                     "CH": (".admin.ch", "fedlex.admin.ch", ".ch.ch"),
                     "EU": ("europa.eu", "eur-lex.europa.eu")}

_PATTERNS = [
    ("email address", re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,4})?\b")),
    ("phone number", re.compile(r"(?<!\d)(?:\+|00)\d{1,3}[\s/-]?\(?\d{1,5}\)?[\s/-]?\d{3,}(?:[\s/-]?\d{2,})*|(?<!\d)0\d{2,5}[\s/-]\d{4,}")),
    ("secret or key", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}|eyJ[A-Za-z0-9_-]{20,}\.)")),
    ("credential word with a value", re.compile(r"(?i)\b(?:passwort|kennwort|password|pwd|token|pin)\s*[:=]\s*\S+")),
    ("internal file path", re.compile(r"(?:[A-Za-z]:\\|/Users/|/home/|\\\\[\w.-]+\\)\S+")),
    ("tax or social security number", re.compile(r"\b(?:\d{2}[ /]\d{3}[ /]\d{5}|\d{3}\.\d{4}\.\d{4}\.\d{2}|\d{11})\b")),
]


def luhn(digits: str) -> bool:
    d = [int(c) for c in digits][::-1]
    return sum(x if i % 2 == 0 else (x * 2 - 9 if x * 2 > 9 else x * 2) for i, x in enumerate(d)) % 10 == 0


@dataclass
class Screening:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    suggestion: str | None = None  # the query with the found parts replaced, for a person to review; never sent by the gateway


def screen(query: str, *, internal_terms: tuple[str, ...] = (), max_len: int = 300) -> Screening:
    reasons: list[str] = []
    redacted = query
    if not query.strip():
        return Screening(False, ["empty query"])
    if len(query) > max_len:
        reasons.append(f"query longer than {max_len} characters (a pasted document is not a search)")
    for label, pat in _PATTERNS:
        if pat.search(query):
            reasons.append(label)
            redacted = pat.sub("[entfernt]", redacted)
    for m in re.finditer(r"\b(?:\d[ -]?){13,19}\b", query):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and luhn(digits):
            reasons.append("card number")
            redacted = redacted.replace(m.group(), "[entfernt]")
    low = query.lower()
    for term in internal_terms:
        if term and term.lower() in low:
            reasons.append("internal name from the tenant's list")
            redacted = re.sub(re.escape(term), "[entfernt]", redacted, flags=re.I)
    if re.search(r"\b\d{9,}\b", query) and "card number" not in reasons:
        reasons.append("long number (customer, invoice or account number?)")
    reasons = list(dict.fromkeys(reasons))
    return Screening(not reasons, reasons, redacted if reasons and redacted != query else None)


@dataclass
class Result:
    url: str
    title: str
    snippet: str
    published: str | None = None  # ISO date when the provider gives one
    country_hint: str | None = None
    origin: str = "untrusted_content"
    retrieved: str | None = None  # when this answer was fetched (UTC, ISO), set by the provider
    domain: str | None = None
    engines: tuple[str, ...] = ()


class Provider(Protocol):
    name: str

    def search(self, query: str, *, country: str, language: str, limit: int) -> list[Result]: ...


class Search:
    """The only way a query leaves. No provider and offline mode mean no network call."""

    def __init__(self, provider: Provider | None, *, offline: bool = False, internal_terms: tuple[str, ...] = ()) -> None:
        self.provider, self.offline, self.internal_terms = provider, offline, internal_terms
        self.sent: list[str] = []

    def run(self, query: str, *, country: str = "DE", language: str = "de", limit: int = 8) -> tuple[Screening, list[Result]]:
        if country not in COUNTRIES:
            raise ValueError(f"country must be one of {COUNTRIES}")
        if self.offline:
            return Screening(False, ["offline mode"]), []
        if self.provider is None:
            return Screening(False, ["no search provider configured"]), []
        s = screen(query, internal_terms=self.internal_terms)
        if not s.allowed:
            return s, []
        self.sent.append(query)
        return s, rank(self.provider.search(query, country=country, language=language, limit=limit), country)


def official(url: str, country: str) -> bool:
    host = re.sub(r"^https?://", "", url.lower()).split("/")[0]
    return any(host == s.lstrip(".") or host.endswith(s if s.startswith(".") else "." + s) for s in OFFICIAL_SUFFIXES[country] + OFFICIAL_SUFFIXES["EU"])


def rank(results: list[Result], country: str) -> list[Result]:
    """Official sources of the asked country first, then the ones with a date, then provider order. No result is invented or dropped."""
    def key(ir):
        i, r = ir
        return (0 if official(r.url, country) else 1, 0 if r.published else 1, i)
    return [r for _, r in sorted(enumerate(results), key=key)]
