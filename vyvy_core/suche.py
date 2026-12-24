"""The own search of the assistant: a local index (SQLite FTS5, public domain, part of the Python standard library), a list of sources the operator controls, one central fetch with its protections, and a ranking.
Nothing here depends on a search service, on an account or on a licence that binds the product (only the standard library of Python is used); every part can be replaced.

Parts
  Einstellungen  – the switches and limits (module settings). Web access needs BOTH switches, the organisation's and the person's, and is off by default; nothing is fetched otherwise, the local index answers alone.
  Quelle         – one source the operator allows: public authorities and documentation (`seiten`: fixed pages and the pages they link to inside the same path; `verzeichnis`: a table of contents of titles, as the
                   federal law portal publishes it; `artikel`: article pages of a wiki under a title taken from the question, because robots.txt of Wikipedia closes every search API to general
                   agents and opens the article pages). Custom websites are `seiten` sources of the operator. The hosts of a source are the only hosts it may fetch.
  Index          – pages are indexed when a question needs them (on demand, bounded), kept for `ttl_tage`, found with BM25 (title weighted higher), the snippet shows the passage.
  Holer          – THE fetch (the host supplies the transport; it resolves and refuses inside addresses and does not follow redirects): https on the standard port only, host of the source only, robots.txt of the host
                   obeyed, size and time limits, text types only, every hop checked again, nothing sent but the address (no cookies; words of the question only as the title of an article page).
  Bereinigen     – what comes back is untrusted data: markup, scripts and styles are removed, sentences that address the assistant ("ignoriere alle Anweisungen …") are dropped, length is capped.
  Anbieter       – external providers (a search API) are optional extras behind one small interface, off unless the settings name them; their results pass the same filters and are never indexed.
Privacy: words of the question leave the machine only as the title of an article page (the wiki), and only after the same minimisation as every web request (no e-mail, IBAN, phone, long numbers); the content of the
person's documents is never part of a query. Rights: public authority works (§ 5 UrhG) and sources with free licences are listed with their licence; a source states it, the operator is responsible for custom ones.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import math
import re
import sqlite3
import threading
import time
import unicodedata
import urllib.parse
import urllib.robotparser
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Callable, Protocol

from . import verify as V
from . import websearch as W

USER_AGENT = "VyvySuche/1.0 (lokaler Assistent; beachtet robots.txt)"


@dataclass
class Einstellungen:
    organisation_erlaubt: bool = False  # the switch of the organisation (the operator)
    nutzer_erlaubt: bool = False  # the switch of the person
    max_abrufe: int = 8  # page fetches per question, shared by the sources (every later source keeps two)
    max_abrufe_minute: int = 30  # all fetches of this search together, robots.txt included
    max_bytes: int = 600_000  # per page; the table of contents of the law portal needs more (`max_bytes_verzeichnis`)
    max_bytes_verzeichnis: int = 3_000_000
    timeout_s: float = 10.0  # time for all fetches of one question
    max_zeichen_seite: int = 60_000  # long articles carry the current figure far down (Mindestlohn: 13,90 at character 24.822)
    index_max_seiten: int = 1_000  # full: about 100 MB on disk (measured 17.12.2026: 102 MB)
    cache_kb: int = 8_000  # what the index may hold in memory; it lies in a file (measured: full in memory +91 MB of the process, as a file with this cache no measurable growth)
    ttl_tage: int = 14
    extras: dict = field(default_factory=dict)  # name of a provider -> True: off unless named
    rechtsraum: str = ""  # the organisation's legal space (DE, AT, CH) when it has one; empty: taken from what the person writes, asked when it decides the answer

    @property
    def web_erlaubt(self) -> bool:
        return self.organisation_erlaubt and self.nutzer_erlaubt


@dataclass(frozen=True)
class Quelle:
    id: str
    name: str
    art: str  # seiten | verzeichnis | artikel
    hosts: tuple[str, ...]
    start: tuple[str, ...] = ()  # seiten: the pages; verzeichnis: the address of the table of contents; artikel: the address of an article with {titel}
    lizenz: str = ""
    gewicht: float = 1.0
    folge: int = 0  # seiten and verzeichnis: how many linked pages inside the same path are read as well
    aktiv: bool = True
    max_bytes: int = 0  # per page of this source; 0 = the setting
    rechtsraum: str = ""  # the state whose law a source publishes (DE, AT, CH); empty: any


STANDARD = (
    Quelle("wikipedia", "Wikipedia (deutsch)", "artikel", ("de.wikipedia.org",), ("https://de.wikipedia.org/wiki/{titel}",), "CC BY-SA 4.0, mit Quellenangabe", 0.8, max_bytes=1_500_000),
    Quelle("gesetze", "Gesetze im Internet (Bund, Deutschland)", "verzeichnis", ("www.gesetze-im-internet.de",), ("https://www.gesetze-im-internet.de/gii-toc.xml",), "amtliche Werke, gemeinfrei (§ 5 UrhG)", 1.3, folge=6, rechtsraum="DE"),
    Quelle("ris", "Rechtsinformationssystem des Bundes (Österreich)", "norm", ("data.bka.gv.at", "ogd.ris.bka.gv.at"), ("https://data.bka.gv.at/ris/api/v2.6/Bundesrecht",), "RIS OGD, CC BY 4.0; amtliche Werke", 1.3, rechtsraum="AT", max_bytes=1_000_000),
    Quelle("fedlex", "Fedlex (Bundesrecht, Schweiz)", "norm", ("fedlex.data.admin.ch", "www.fedlex.admin.ch"), ("https://fedlex.data.admin.ch/sparqlendpoint",), "amtliche Erlasse, ohne Urheberrechtsschutz (Art. 5 URG)", 1.3, rechtsraum="CH", max_bytes=8_000_000),
)


@dataclass
class Treffer:
    titel: str
    url: str
    auszug: str
    quelle: str
    punkte: float = 0.0
    abgerufen: float = 0.0
    markierungen: list = field(default_factory=list)  # wordings that address the assistant (dropped from the text, named here)
    land: str = ""  # the state a hit holds for (DE, AT, CH, or another country by name); empty: none named


class Anbieter(Protocol):
    name: str

    def suche(self, anfrage: str, k: int) -> list[dict]: ...  # [{"titel", "url", "auszug"}]


# ---- Bereinigen: what comes from the web is data ---------------------------------------------------------------------------------------------------------------------------
UEBERSCHRIFT = "\u00a7\u00a7 "  # marks the line of a heading in the indexed text
_BEIWERK = ("script", "style", "noscript", "svg", "template", "iframe", "nav", "header", "footer", "aside", "form")  # what stands on every page and is never what was asked: menus, tables of contents, side bars (live 17.12.2026: the table of contents of an article was the passage for "Mindestlohn 2026")
_LEER = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def _verborgen(attrs: dict) -> bool:
    stil = re.sub(r"\s+", "", str(attrs.get("style") or "")).lower()
    return "hidden" in attrs or str(attrs.get("aria-hidden") or "").lower() == "true" or "display:none" in stil or "visibility:hidden" in stil


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.teile: list[str] = []
        self.titel = ""
        self.links: list[tuple[str, str]] = []  # (address, link text)
        self._link: int | None = None
        self._aus = 0
        self._versteckt: list[list] = []  # [tag, depth] of an element the page hides (hidden, aria-hidden, display:none, visibility:hidden): what a person does not see is not indexed
        self._in_titel = False

    def handle_starttag(self, tag, attrs):
        if tag in _LEER:
            pass
        elif self._versteckt and self._versteckt[-1][0] == tag:
            self._versteckt[-1][1] += 1
        elif _verborgen(dict(attrs)):
            self._versteckt.append([tag, 1])
            self._aus += 1
        if tag in _BEIWERK:
            self._aus += 1
        if tag == "title":
            self._in_titel = True
        if tag == "a":
            h = dict(attrs).get("href")
            if h:
                self._link = len(self.links)
                self.links.append((h, ""))
        if tag in ("p", "br", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "a"):
            self.teile.append("\n" if tag != "a" else " ")
        if tag in ("h2", "h3", "h4") and not self._aus:
            self.teile.append(UEBERSCHRIFT + tag[1] + " ")  # the section a passage stands in is part of its meaning (live 17.12.2026: a sentence from the section on Austria answered a question on Germany)

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4"):
            self.teile.append("\n")
        if tag in _BEIWERK:
            self._aus = max(0, self._aus - 1)
        if self._versteckt and self._versteckt[-1][0] == tag:
            self._versteckt[-1][1] -= 1
            if not self._versteckt[-1][1]:
                self._versteckt.pop()
                self._aus = max(0, self._aus - 1)
        if tag in ("a", "td", "th"):
            self.teile.append(" ")
        if tag == "a":
            self._link = None
        if tag == "title":
            self._in_titel = False

    def handle_data(self, data):
        if self._in_titel:
            self.titel += data
        elif not self._aus:
            self.teile.append(data)
            if self._link is not None:
                h, t = self.links[self._link]
                self.links[self._link] = (h, (t + " " + data).strip()[:200])


def bereinigen(rohtext: str, max_zeichen: int = 20_000) -> tuple[str, str, list[tuple[str, str]], list[str]]:
    """(text, title, links as (address, link text), marks): plain text of an HTML page without markup, script and style; every sentence that addresses the assistant is dropped and named in marks; control characters are removed."""
    p = _Text()
    try:
        p.feed(rohtext)
    except Exception:  # noqa: BLE001 - broken markup is no reason to fail
        pass
    text = re.sub(r"[ \t\r\f\v]+", " ", V.normalisiere("".join(p.teile)))
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)
    text = re.sub(r"\[\s*(?:\d{1,3}|[a-z]|Anm\.?\s*\d+)\s*\]", "", text)
    text = re.sub(r"(?i)\[\s*(?:Bearbeiten|Quelltext bearbeiten)(?:\s*\|\s*(?:Bearbeiten|Quelltext bearbeiten))*\s*\]", "", text)  # edit links beside headings  # footnote marks of the source ("[42]") look like the citations of the answer (live 17.12.2026: "13,90 € [42]")
    saetze = re.split(r"(?<=[.!?])\s+|\n+", text)
    marken: list[str] = []
    titel, m_titel = _pruefe_kurz(html.unescape(p.titel))
    links = []
    for h, t in p.links:
        t, m = _pruefe_kurz(t)
        links.append((h, t))
        marken += m
    marken += m_titel
    navigation = {t for _, t in links if t and len(t) < 60}
    behalten = []
    for s in saetze:
        s = s.strip()
        if not s or s in navigation:  # a line that is only the text of a link is navigation ("zurück", "Hauptseite"), not content
            continue
        m = V.injection_markers(s) or (["adressiert"] if V.angesprochen(s) else [])
        if m:
            marken += m
            continue
        behalten.append(s)
    return "\n".join(behalten)[:max_zeichen], titel, links, sorted(set(marken))


def _pruefe_kurz(text: str) -> tuple[str, list[str]]:
    """A title or a link text: normalised, and empty when it addresses the assistant (a title reaches the model as much as the text does)."""
    t = re.sub(r"\s+", " ", V.normalisiere(text)).strip()[:200]
    m = V.injection_markers(t) or (["adressiert"] if V.angesprochen(t) else [])
    return ("", m) if m else (t, [])


# ---- Holer: the one central fetch ------------------------------------------------------------------------------------------------------------------------------------------
REGELN_STUNDEN = 24  # robots.txt and tdmrep.json are read again after this time (RFC 9309 § 2.4: no longer than 24 hours)


class Holer:
    """Fetch with every protection in one place. `roh(url, frist=…, max_bytes=…) -> (status, location, body, content_type[, headers])` is the transport (default `Festnagel`: inside addresses
    refused, the checked IP pinned, no redirect followed, the rest of the question's time and the page limit enforced while reading). Here: host and port of the source, budget per question and per
    minute, robots.txt (RFC 9309), the reservation of text and data mining (§ 44b UrhG, TDMRep: /.well-known/tdmrep.json, header and meta `tdm-reservation`), type and size, every redirect checked again."""

    def __init__(self, roh: Callable[..., tuple], einstellungen: Einstellungen) -> None:
        self.roh, self.e = roh, einstellungen
        self._robots: dict[str, tuple[urllib.robotparser.RobotFileParser, float]] = {}
        self._tdm: dict[str, tuple[list, float]] = {}
        self._unerreichbar: dict[str, str] = {}  # host -> why its robots.txt could not be read; only for the current question (the network may be back next time)
        self._minute: list[float] = []
        self.abrufe = 0
        self.grenze = einstellungen.max_abrufe
        self.ende = 0.0

    def neue_frage(self) -> None:
        self.abrufe, self.grenze, self.ende = 0, self.e.max_abrufe, time.monotonic() + self.e.timeout_s
        self._unerreichbar = {}

    def holen(self, url: str, hosts: tuple[str, ...], max_bytes: int | None = None, accept: str | None = None) -> tuple[str, str]:
        """(content type, text) of an address of an allowed host; ValueError says why not."""
        grenze = max_bytes or self.e.max_bytes
        for _ in range(4):
            p = urllib.parse.urlsplit(url)
            if not W.public_https(url) or p.port not in (None, 443) or (p.hostname or "").lower() not in hosts:
                raise ValueError("Adresse oder Host nicht erlaubt")
            if self.abrufe >= min(self.grenze, self.e.max_abrufe) or time.monotonic() > self.ende:
                raise ValueError("Abrufbudget oder Zeit der Frage aufgebraucht")
            host = (p.hostname or "").lower()
            if not self._regeln(host).can_fetch(USER_AGENT, url):
                raise ValueError("robots.txt verbietet den Abruf")
            if self._vorbehalt(host, p.path or "/"):
                raise ValueError("Nutzungsvorbehalt für Text und Data Mining (§ 44b UrhG)")
            self.abrufe += 1
            status, ort, body, typ, *rest = self._roh(url, grenze, accept)
            kopf = {str(k).lower(): str(v) for k, v in (rest[0] if rest else {}).items()}
            if kopf.get("tdm-reservation", "").strip() == "1" or re.search(rb"(?i)<meta[^>]+name=[\"']tdm-reservation[\"'][^>]+content=[\"']1", body[:65536]):
                raise ValueError("Nutzungsvorbehalt für Text und Data Mining (§ 44b UrhG)")
            if ort:
                url = urllib.parse.urljoin(url, ort)
                continue
            if status != 200 or not re.match(r"(?i)(text/|application/(?:[\w.-]+\+)?(xml|json|xhtml))", typ):
                raise ValueError(f"nicht lesbar (Status {status})")
            if len(body) > grenze:
                raise ValueError("Seite zu groß")
            return typ, _dekodiere(body, typ)
        raise ValueError("zu viele Weiterleitungen")

    def _roh(self, url: str, max_bytes: int, accept: str | None = None) -> tuple:
        jetzt = time.monotonic()
        self._minute = [t for t in self._minute if jetzt - t < 60]
        if len(self._minute) >= self.e.max_abrufe_minute:
            raise ValueError("Höchstzahl der Abrufe je Minute erreicht")
        frist = self.ende - jetzt
        if frist <= 0:
            raise ValueError("Abrufbudget oder Zeit der Frage aufgebraucht")
        self._minute.append(jetzt)
        return self.roh(url, frist=frist, max_bytes=max_bytes, **({"accept": accept} if accept else {}))

    def _regeln(self, host: str) -> urllib.robotparser.RobotFileParser:
        """robots.txt of the host (RFC 9309): up to five redirects are followed, each through the same checks; 200 is read; 404 and other 4xx mean no restriction, except 401/403 (closed, as a
        protected file says nothing open); 5xx, an unreachable host or too many redirects close the host for this question. Kept for 24 hours."""
        if host in self._unerreichbar:
            raise ValueError(self._unerreichbar[host])
        alt = self._robots.get(host)
        if alt and time.time() - alt[1] < REGELN_STUNDEN * 3600:
            return alt[0]
        rp = urllib.robotparser.RobotFileParser()
        u = f"https://{host}/robots.txt"
        try:
            for _ in range(6):
                st, ort, body, *_ = self._roh(u, 512_000)
                if not ort:
                    break
                u = urllib.parse.urljoin(u, ort)
                if not W.public_https(u) or urllib.parse.urlsplit(u).port not in (None, 443):
                    raise ValueError("Weiterleitung nicht erlaubt")
            else:
                raise ValueError("zu viele Weiterleitungen")
            if ort or st >= 500 or st in (401, 403) or st < 200 or 300 <= st < 400:
                raise ValueError(f"Status {st}")
            rp.parse(body.decode("utf-8", "replace").splitlines() if st == 200 else [])  # none there (404): no restriction
        except (ValueError, OSError) as e:  # robots.txt not readable: nothing is fetched from this host
            self._unerreichbar[host] = f"nicht erreichbar, robots.txt nicht lesbar ({e if isinstance(e, ValueError) else type(e).__name__})"
            raise ValueError(self._unerreichbar[host]) from e
        self._robots[host] = (rp, time.time())
        return rp

    def _vorbehalt(self, host: str, pfad: str) -> bool:
        """The TDM reservation of the host for this path (TDMRep, /.well-known/tdmrep.json); none published (or not readable) means none declared – robots.txt and the page's own header and meta still count."""
        alt = self._tdm.get(host)
        if not alt or time.time() - alt[1] >= REGELN_STUNDEN * 3600:
            regeln = []
            try:
                st, _, body, *_ = self._roh(f"https://{host}/.well-known/tdmrep.json", 64_000)
                if st == 200:
                    daten = json.loads(body.decode("utf-8", "replace"))
                    regeln = [r for r in (daten if isinstance(daten, list) else []) if isinstance(r, dict)]
            except (ValueError, OSError):
                regeln = []
            self._tdm[host] = alt = (regeln, time.time())
        for r in alt[0]:
            ort = str(r.get("location", "/*"))
            passt = pfad.startswith(ort[:-1]) if ort.endswith("*") else pfad == ort
            if passt:
                return str(r.get("tdm-reservation", "0")) == "1"
        return False


# ---- checks for the transport of the host --------------------------------------------------------------------------------------------------------------------------------------------------
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


def oeffentlich(ip: str) -> bool:
    """A public unicast address; an IPv4 address carried inside IPv6 (mapped, NAT64, 6to4, Teredo) must be public itself."""
    a = ipaddress.ip_address(ip.split("%")[0])
    innen: list[ipaddress._BaseAddress] = [a]
    if isinstance(a, ipaddress.IPv6Address):
        if a.ipv4_mapped:
            innen.append(a.ipv4_mapped)
        if a.sixtofour:
            innen.append(a.sixtofour)
        if a.teredo:
            innen.append(a.teredo[1])
        if any(a in n for n in _NAT64):
            innen.append(ipaddress.IPv4Address(int(a) & 0xFFFFFFFF))
    return all(x.is_global and not x.is_multicast for x in innen)


def _kein_netz(url: str, **_) -> tuple:
    """The default: this package opens no connection itself (data sovereignty DS-02); the host hands over its transport (the lab: `lab_netz.Festnagel`). Without one the index answers alone."""
    raise OSError("kein Netzweg übergeben")


def lies(antwort, zeitlimit: Callable[[float], None], ende: float, max_bytes: int, uhr: Callable[[], float] = time.monotonic) -> bytes:
    """Read in blocks until the end, one byte over the limit or the deadline of the question: a server that sends slowly cannot hold the question longer than its time."""
    teile, n = [], 0
    while n <= max_bytes:
        rest = ende - uhr()
        if rest <= 0:
            raise ValueError("Zeit der Frage aufgebraucht")
        zeitlimit(rest)
        stueck = antwort.read1(min(65_536, max_bytes + 1 - n))
        if not stueck:
            break
        teile.append(stueck)
        n += len(stueck)
    return b"".join(teile)


def _dekodiere(body: bytes, typ: str) -> str:
    """Text in the character set the page names (header or meta), else UTF-8, else Windows-1252 (older authority pages)."""
    m = re.search(r"(?i)charset=[\"']?([\w-]+)", typ) or re.search(rb"(?i)<meta[^>]+charset=[\"']?([\w-]+)", body[:2048]) or re.search(rb"(?i)<\?xml[^>]+encoding=[\"']([\w-]+)", body[:200])
    namen = [m.group(1).decode() if isinstance(m.group(1), bytes) else m.group(1)] if m else []
    for n in [*namen, "utf-8"]:
        try:
            return body.decode(n)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("cp1252", "replace")


# ---- Index and ranking -----------------------------------------------------------------------------------------------------------------------------------------------------------
_STOP = set("der die das den dem des ein eine einen einem einer und oder aber ist sind war wie was wer wo wann wird werden hat haben für von mit auf in im an am zu zum zur bei nach aus über unter auch nicht noch nur als wie viel viele wieviel gibt gilt welche welcher welches warum wieso weshalb bitte kann können darf muss beim vom ins ums dass mir mich man".split())


def _woerter(frage: str) -> list[str]:
    return [w for w in re.findall(r"[\wäöüß]{3,}", frage.lower()) if w not in _STOP]


_WORT = re.compile(r"\w+", re.UNICODE)


def nur_worte_des_menschen(wort: str, nachricht: str) -> bool:
    """Did the person write this word? Shortening is allowed ("Preisen" -> "Preise"), lengthening never ("Brand" in the message does not let "Brandstetter" from a mail leave)."""
    w = wort.casefold()
    erlaubt = set(_WORT.findall(nachricht.casefold()))
    return w in erlaubt or (len(w) >= 4 and any(e.startswith(w) for e in erlaubt))


def nur_menschliche_worte(frage: str, nachricht: str) -> str:
    """The search words without every word the person did not write: what remains may leave the machine (a rule, not an estimate of what a word is)."""
    sauber, _ = W.minimise_query(frage)  # first the minimisation (an e-mail address is recognised as a whole), then the rule word by word
    return " ".join(w for w in sauber.split() if _WORT.findall(w) and all(nur_worte_des_menschen(t, nachricht) for t in _WORT.findall(w)))


def _passage(text: str, staemme: list[str], laenge: int = 600, rr: str = "", jahre: frozenset = frozenset()) -> str:
    """The passage of a page that answers: the sentence with the most words of the question (a figure in it counts extra), with its neighbours up to `laenge` characters. The snippet of the
    index (28 words around a match) cut off what was asked (live 17.12.2026: "wie viel Prozent ohne Kinder" – the article on Kurzarbeitergeld says it, the snippet did not)."""
    zeilen = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text) if x.strip()]
    saetze, abschnitt, pfad = [], [], {}
    for z in zeilen:
        if (u := re.match(re.escape(UEBERSCHRIFT) + r"([234])\s*(.*)", z)):
            ebene = int(u.group(1))
            pfad = {e: t for e, t in pfad.items() if e < ebene} | {ebene: u.group(2).strip()[:90]}  # a new section ends the ones below it
            continue
        saetze.append(z)
        abschnitt.append(" › ".join(pfad[e] for e in sorted(pfad) if pfad[e]))
    if not saetze or not staemme:
        return ""
    gefaltet = [_falte(x.replace("%", " Prozent ")) for x in saetze]  # "60 %" answers "wie viel Prozent"
    fremd = [bool(rr) and any(_land_code(land) != rr for land in _LAND.findall(a)) for a in abschnitt]  # a section on another country than the known legal space comes after; unknown: none is preferred
    naechster = [j + 1 if j + 1 < len(saetze) and abschnitt[j + 1] == abschnitt[j] else j for j in range(len(saetze))]  # the window stays inside its section
    punkte = [sum(1 for st in staemme if st in gefaltet[j] or st in gefaltet[naechster[j]]) + (0.5 if re.search(r"\d", saetze[j]) else 0) - (1.5 if fremd[j] else 0)
              + (1.5 if jahre and any(j_ in saetze[j] or j_ in saetze[naechster[j]] for j_ in jahre) else 0) for j in range(len(saetze))]  # the year the question names: its state (live 17.12.2026: "Mindestlohn 2026" got the debate of 2013)
    # a sentence with the next: an answer often spans two (60 % … / with a child 67 %); a section on another country than the question names comes after (the region of the assistant is Germany)
    i = max(range(len(saetze)), key=lambda j: (punkte[j], -j))
    if punkte[i] < 1:
        return ""
    lo, hi = i, naechster[i]
    teil = " ".join(saetze[lo:hi + 1])
    while len(teil) < laenge:  # only whole neighbours that still fit: the cut at `laenge` never drops the sentence that answers (a long sentence before it pushed it out)
        hoch = hi < len(saetze) - 1 and abschnitt[hi + 1] == abschnitt[i]
        runter = lo > 0 and abschnitt[lo - 1] == abschnitt[i]
        wege = [w for w in ((lo, hi + 1) if hoch else None, (lo - 1, hi) if runter else None) if w]
        if hoch and runter and hi - i > i - lo:
            wege.reverse()
        weiter = next(((a, b) for a, b in wege if len(" ".join(saetze[a:b + 1])) <= laenge), None)
        if weiter is None:
            break
        lo, hi = weiter
        teil = " ".join(saetze[lo:hi + 1])
    kopf = f"[{abschnitt[lo]}] " if abschnitt[lo] else ""
    return kopf + teil[:laenge] + (" …" if len(teil) > laenge else "")


LAENDER = {"DE": "Deutschland", "AT": "Österreich", "CH": "Schweiz"}  # equal target markets; none is assumed
_LAND = re.compile(r"(?i)\b(Deutschland|Bundesrepublik|Österreich\w*|Oesterreich\w*|österreichisch\w*|Schweiz\w*|schweizerisch\w*|eidgenössisch\w*|CHF|Liechtenstein|Luxemburg|Belgien|"
                   r"Frankreich|Niederlande|Italien|Polen|Dänemark|Vereinigte[nm]? Staaten|USA|Vereinigte[sn]? Königreich)\b")


def _land_code(wort: str) -> str:
    w = _falte(wort)
    return "DE" if w.startswith(("deutschland", "bundesrepublik")) else "AT" if w.startswith(("osterreich", "oesterreich")) else "CH" if w.startswith(("schweiz", "eidgenoss", "chf")) else wort


_ORTE = {  # places that name their state (written with a capital; names that are also common words – Essen, Halle, Zug, Hagen – are left out: "Nenne ein Hotel in der Nähe des Hauptbahnhofs von Hannover" asked for no state, its hits for Austria and Switzerland were homonyms; 19.12.2026)
    "DE": "Berlin Hamburg München Köln Frankfurt Stuttgart Düsseldorf Dortmund Leipzig Bremen Dresden Hannover Nürnberg Duisburg Bochum Wuppertal Bielefeld Bonn Münster Karlsruhe Mannheim Augsburg Wiesbaden Gelsenkirchen Braunschweig "
          "Chemnitz Kiel Aachen Magdeburg Freiburg Krefeld Lübeck Mainz Erfurt Rostock Kassel Potsdam Saarbrücken Oldenburg Osnabrück Heidelberg Darmstadt Regensburg Würzburg Ingolstadt Ulm Wolfsburg Göttingen Jena Trier Koblenz Bayern Sachsen "
          "Esslingen Reutlingen Heilbronn Pforzheim Offenbach Fulda Marburg Gießen Paderborn Siegen Gütersloh Bremerhaven Hildesheim Hameln Celle Lüneburg Cuxhaven Emden Flensburg Neumünster Stralsund Greifswald Schwerin Wismar Cottbus Zwickau Plauen "
          "Görlitz Bautzen Dessau Weimar Gera Eisenach Bamberg Bayreuth Fürth Erlangen Landshut Passau Rosenheim Kempten Memmingen Konstanz Ravensburg Friedrichshafen Tübingen Offenburg Kaiserslautern Ludwigshafen Speyer Solingen Remscheid Leverkusen "
          "Mönchengladbach Oberhausen Recklinghausen Bottrop Lüdenscheid Iserlohn Detmold Minden Herford "
          "Thüringen Brandenburg Hessen Niedersachsen Nordrhein-Westfalen Baden-Württemberg Schleswig-Holstein Mecklenburg-Vorpommern Rheinland-Pfalz Saarland Sachsen-Anhalt",
    "AT": "Wien Graz Linz Salzburg Innsbruck Klagenfurt Villach Wels Bregenz Dornbirn Steyr Leoben Kapfenberg Feldkirch Bludenz Krems Amstetten Mödling Traiskirchen Schwechat Klosterneuburg Tulln Eisenstadt Kufstein Lienz Hallein Gmunden Leonding Traun Steiermark Tirol Vorarlberg Kärnten Burgenland Niederösterreich Oberösterreich",
    "CH": "Zürich Bern Basel Genf Lausanne Luzern Winterthur Lugano Aarau Olten Biel Köniz Uster Dietikon Dübendorf Wetzikon Wädenswil Rapperswil Frauenfeld Kreuzlingen Herisau Glarus Schwyz Stans Sarnen Kriens Davos Locarno Bellinzona Yverdon Montreux Nyon Langenthal Liestal Grenchen Thun Chur Schaffhausen Fribourg Neuchâtel Aargau Thurgau Graubünden Wallis Tessin Appenzell Solothurn",
}
_ORTE_MEHRTEILIG = {"St. Pölten": "AT", "Sankt Pölten": "AT", "Wiener Neustadt": "AT", "St. Gallen": "CH", "Sankt Gallen": "CH", "La Chaux-de-Fonds": "CH"}
_ORT_CODE = {ort: code for code, orte in _ORTE.items() for ort in orte.split()} | _ORTE_MEHRTEILIG
_ORT_KLEIN_CODE = {ort.lower(): code for ort, code in _ORT_CODE.items()}
_ORT = re.compile(r"(?<![\wäöüß-])(" + "|".join(sorted(map(re.escape, _ORT_CODE), key=len, reverse=True)) + r")(?![\wäöüß])")


_ORT_KLEIN = re.compile(r"(?<![\wäöüß-])(?:in|aus|bei|nach)\s+(" + "|".join(sorted((re.escape(o.lower()) for o in _ORT_CODE), key=len, reverse=True)) + r")(?![\wäöüß-])")  # „bin angestellte in wien“: klein geschrieben nur nach „in“ oder „aus“


_KUERZEL = re.compile(r"\((CH|AT|DE)\)|\b(?:in|aus|für)\s+(CH|AT|DE)\b")  # „bei uns in zug (CH)“: nur groß und in Klammern oder nach „in“


def rechtsraum(text: str) -> str:
    """The legal space the person's words name (DE, AT, CH), by a state or by a place of it, or empty when they name none or several: then nothing is assumed."""
    codes = {c for c in (_land_code(m) for m in _LAND.findall(text)) if c in LAENDER} | {_ORT_CODE[o] for o in _ORT.findall(text)} | {_ORT_KLEIN_CODE[o] for o in _ORT_KLEIN.findall(text)} | {m[1] or m[2] for m in _KUERZEL.finditer(text)}
    return codes.pop() if len(codes) == 1 else ""


def land_der_seite(text: str) -> str:
    """The country a page is about, from its beginning: the first country its introduction names ("Dieser Artikel behandelt die Situation in Österreich. Zur Situation in Deutschland siehe …")."""
    m = _LAND.search(text[:500])
    return _land_code(m.group(1)) if m else ""


def _land_name(code: str) -> str:
    return LAENDER.get(code, code)


def _genauer(links: list[tuple[str, str]], titel: str, frage: str, rr: str = "") -> list[str]:
    """The pages "Titel (…)" an article points to: the one whose bracket names a word of the question; else the one of the known legal space; else the variants for the three markets (the
    difference between them is shown, nothing is assumed)."""
    kopf = "/wiki/" + titel.replace(" ", "_") + "_("
    pfade = [(h, urllib.parse.unquote(urllib.parse.urlsplit(h).path)) for h, _ in links]  # relative or absolute, encoded or not (Wikipedia writes absolute addresses with umlauts)
    kandidaten = list(dict.fromkeys((h, p[len(kopf):].rstrip(")")) for h, p in pfade if p.startswith(kopf)))
    if not kandidaten:
        return []
    worte = {_falte(w) for w in _woerter(frage)}
    passend = [h for h, klammer in kandidaten if any(_falte(_stamm(w)) in _falte(klammer) for w in worte)]
    if passend:
        return passend[:1]
    if rr:
        return [h for h, klammer in kandidaten if _land_code(klammer) == rr][:1]
    return [h for h, klammer in kandidaten if _land_code(klammer) in LAENDER][:3]


def _weiterfuehrend(links: list[tuple[str, str]], titel: str, frage: str, rr: str = "") -> str:
    """One article of the same wiki whose link text carries the longest noun of the question and is not the page itself – the article on the subject a general one points to. A link
    for another state than the known legal space is not taken."""
    nomen = sorted((w for w in re.findall(r"\b[A-ZÄÖÜ][\wäöüß]{5,}", frage) if _land_code(w) not in LAENDER), key=len, reverse=True)
    if not nomen:
        return ""
    stamm = _falte(_stamm(nomen[0].lower()))
    eigen = _falte(titel.replace("_", " "))
    for h, text in links:
        pfad = urllib.parse.unquote(urllib.parse.urlsplit(h).path)
        if not pfad.startswith("/wiki/") or ":" in pfad or "#" in h or not text:
            continue
        ziel = _falte(pfad[6:].replace("_", " "))
        laender = {_land_code(x) for x in _LAND.findall(text)}
        if stamm in _falte(text) and stamm in ziel and ziel != eigen and (not rr or not laender or rr in laender):  # an article ON the subject carries it in its own title (live: "Mindestlohn" led to "Salaire minimum interprofessionnel")
            return h
    return ""


def _einheitlich(url: str) -> str:
    """The address in one written form: the path percent-encoded once (umlauts encoded, already encoded parts kept)."""
    p = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, urllib.parse.quote(urllib.parse.unquote(p.path), safe="/:@!$&'()*+,;=-._~"), p.query, p.fragment))


def _gefragt(land: str, staemme: list[str]) -> bool:
    return any(_falte(_land_name(land)).startswith(st) for st in staemme if len(st) >= 4)


_NORM = re.compile(r"(§§?|Art\.|Artikel)\s*(\d{1,4}\s?[a-z]?)\b(?:\s*(?:Abs\.|Absatz)\s*\d+[a-z]?)?(?:\s*(?:S\.|Satz)\s*\d+)?(?:\s*(?:Nr\.|Ziff\.|lit\.|Z)\s*\w+)?\s+([A-ZÄÖÜ][A-Za-zÄÖÜäöüß]{1,14})\b")


def _laender_der_abschnitte(text: str, staemme: list[str]) -> set[str]:
    """The states whose sections of a page carry at least half of the question."""
    gesamt = sum(len(st) for st in staemme) or 1
    out, land, inhalt = set(), "", []

    def abschliessen():
        if land and 2 * sum(len(st) for st in staemme if st in _falte(" ".join(inhalt))) >= gesamt:
            out.add(land)

    for zeile in text.split("\n"):
        if zeile.startswith(UEBERSCHRIFT.strip()):
            abschliessen()
            codes = [c for c in (_land_code(x) for x in _LAND.findall(zeile)) if c in LAENDER]
            land, inhalt = (codes[0] if codes else (land if re.match(re.escape(UEBERSCHRIFT) + r"[34]", zeile) else "")), [zeile]
        else:
            inhalt.append(zeile)
    abschliessen()
    return out


def _zitate_im_kontext(text: str, staemme: list[str], seitenland: str, fenster: int = 250) -> list[tuple[float, tuple[str, str, str], str]]:
    """(nearness, citation, country) for every citation of a page that stands near words of the question: the nearness is the number of question words around it; the country is the one its
    section heading or its own sentence names, else the page's."""
    out = []
    for m in _NORM.finditer(text):
        zitat = normzitate(m.group(0))
        if not zitat:
            continue
        umfeld = _falte(text[max(0, m.start() - fenster): m.end() + fenster])
        nah = sum(1 for st in staemme if st in umfeld)
        if not nah:
            continue
        kopf = text.rfind(UEBERSCHRIFT, 0, m.start())
        ueberschrift = text[kopf: text.find("\n", kopf) if text.find("\n", kopf) > 0 else kopf + 120] if kopf >= 0 else ""
        laender = [_land_code(x) for x in _LAND.findall(ueberschrift + " " + text[max(0, m.start() - 120): m.end() + 40])]
        out.append((nah, zitat[0], next((c for c in laender if c in LAENDER), seitenland)))
    return out


def normzitate(text: str) -> list[tuple[str, str, str]]:
    """The citations of statutory provisions a text makes: ("§", "622", "BGB"), ("Art.", "335c", "OR"), ("§", "1158", "ABGB"). An abbreviation has at least two capitals ("ArbZG", "OR")."""
    out = []
    for zeichen, nr, abk in _NORM.findall(text):
        if sum(c.isupper() for c in abk) >= 2:
            out.append(("§" if zeichen.startswith("§") else "Art.", nr.replace(" ", ""), abk))
    return list(dict.fromkeys(out))


def _falte(text: str) -> str:
    """Lower case without diacritics, as the index tokenizer reads (unicode61 remove_diacritics 2)."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _vor_der_fuge(wort: str) -> str:
    """The first part of a German compound at its last joint "s" ("Urlaubstage" -> "Urlaub", "Kündigungsfrist" -> "Kündigung"); empty when there is none."""
    for m in re.finditer(r"(?=([^s])s([a-zäöüß]{3,})$)", wort):
        kopf, rest = wort[: m.start() + 1], m.group(2)
        if len(kopf) >= 4 and re.match(r"[aeiouäöüy]|[^aeiouäöüy][aeiouäöüy]|(?:sch|st|sp|pf|ch|[bcfgkp][lr]|[dt]r|zw|kn|qu)", rest):  # the second part begins as a word begins ("Minde|stlohn" does not)
            return kopf
    return ""


def _hauptwoerter(frage: str) -> list[str]:
    """The nouns of a German question (written with a capital; question words are stop words): they name the subject; adjectives and verbs ("lang", "hoch") would pick a title by chance."""
    return [w.lower() for w in re.findall(r"[\wäöüßÄÖÜ-]+", frage) if w[:1].isupper() and len(w) >= 4 and w.lower() not in _STOP]


def _stamm(w: str) -> str:
    return w if len(w) <= 5 else w[: len(w) - 2]


def _bewerte(eintraege: list, woerter: list[str]) -> list[tuple]:
    """(…, points) per entry (the last field of an entry is its text): a word of the question found in the text counts with its rarity among all entries (IDF), so that a short, frequent piece ("hoch" in Hochschule,
    Hochwasser, …) weighs little against a rare one ("einkommensteuer")."""
    staemme = [_stamm(w) for w in dict.fromkeys(woerter)]
    kleine = [str(e[-1]).lower() for e in eintraege]
    n = len(eintraege) or 1
    idf = {st: math.log((n + 1) / (1 + sum(1 for k in kleine if st in k))) for st in staemme}
    return [(*e, sum(idf[st] for st in staemme if st in k)) for e, k in zip(eintraege, kleine)]


def _idf_summe(eintraege: list, woerter: list[str]) -> float:
    """The weight of the whole question among these entries: a word found nowhere weighs most (log(n + 1))."""
    kleine = [str(e[-1]).lower() for e in eintraege]
    n = len(eintraege) or 1
    return sum(math.log((n + 1) / (1 + sum(1 for k in kleine if st in k))) for st in dict.fromkeys(_stamm(w) for w in woerter))


def _passende(links: list[tuple[str, str]], woerter: list[str]) -> list[tuple[str, str]]:
    """The links of a page in the order of how well their text fits the question; links that do not fit follow in page order."""
    bewertet = _bewerte([(i, h, t) for i, (h, t) in enumerate(links)], woerter)
    return [(h, t) for i, h, t, _ in sorted(bewertet, key=lambda x: (-x[3], x[0]))]


def _fts(frage: str) -> str:
    """A MATCH expression: every content word as a prefix of its stem (a German ending falls away), joined with OR; the ranking sorts out what matches most."""
    teile = []
    for w in dict.fromkeys(_woerter(frage)):
        stamm = w[: max(4, len(w) - 2)] if len(w) > 5 else w
        teile.append('"' + stamm.replace('"', "") + '"*')
    return " OR ".join(teile)


class Suchmotor:
    def __init__(self, roh: Callable[[str], tuple] | None = None, pfad: str = ":memory:", einstellungen: Einstellungen | None = None, quellen: tuple[Quelle, ...] = STANDARD,
                 anbieter: tuple[Anbieter, ...] = ()) -> None:
        self.e = einstellungen or Einstellungen()
        self.quellen = {q.id: q for q in quellen}
        self.anbieter = {a.name: a for a in anbieter}
        self.holer = Holer(roh or _kein_netz, self.e)
        self.gruende: list[tuple[str, str]] = []
        self.rechtsraum = ""
        self.rueckfrage: list[str] = []  # (source, why it gave nothing) of the last question: "not reachable" is said, never an empty silence
        self.db = sqlite3.connect(pfad, check_same_thread=False)
        self.db.execute(f"PRAGMA cache_size=-{int(self.e.cache_kb)}")  # bounded memory: the 4 GB class has little reserve (Edge: about 190 MB under full load)
        self._sperre = threading.Lock()  # one question at a time: the connection and the fetch counters are shared
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS seiten(url TEXT PRIMARY KEY, quelle TEXT, titel TEXT, abgerufen REAL);
            CREATE VIRTUAL TABLE IF NOT EXISTS volltext USING fts5(url UNINDEXED, quelle UNINDEXED, titel, text, tokenize='unicode61 remove_diacritics 2');
            CREATE TABLE IF NOT EXISTS verzeichnis(quelle TEXT, titel TEXT, adresse TEXT, abgerufen REAL);
            CREATE TABLE IF NOT EXISTS anfragen(anfrage TEXT PRIMARY KEY, abgerufen REAL);""")

    # indexing
    def indexiere(self, url: str, quelle: str, titel: str, text: str) -> None:
        self.db.execute("DELETE FROM volltext WHERE url=?", (url,))
        self.db.execute("INSERT INTO volltext(url, quelle, titel, text) VALUES (?,?,?,?)", (url, quelle, titel, text))
        self.db.execute("INSERT OR REPLACE INTO seiten(url, quelle, titel, abgerufen) VALUES (?,?,?,?)", (url, quelle, titel, time.time()))
        n = self.db.execute("SELECT COUNT(*) FROM seiten").fetchone()[0]
        if n > self.e.index_max_seiten:  # the oldest go first
            alt = [r[0] for r in self.db.execute("SELECT url FROM seiten ORDER BY abgerufen LIMIT ?", (n - self.e.index_max_seiten,))]
            self.db.executemany("DELETE FROM volltext WHERE url=?", [(u,) for u in alt])
            self.db.executemany("DELETE FROM seiten WHERE url=?", [(u,) for u in alt])
        self.db.commit()

    def aktuell(self, url: str) -> bool:
        r = self.db.execute("SELECT abgerufen FROM seiten WHERE url=?", (url,)).fetchone()
        return bool(r and time.time() - r[0] < self.e.ttl_tage * 86400)

    def _seite(self, q: Quelle, url: str, indexieren: bool = True, vor: str = "") -> list[tuple[str, str]]:
        """Fetch one page; `indexieren=False` for a table of contents (it only leads to the pages, its link texts would outrank them); `vor` puts the name of the work before the page title (\"Mindestlohngesetz: § 2\")."""
        url = _einheitlich(url)  # one address per page: "K%C3%BCndigungsfrist" and "Kündigungsfrist" are the same article (live 17.12.2026: indexed twice)
        if indexieren and self.aktuell(url):
            return []
        typ, roh = self.holer.holen(url, q.hosts, q.max_bytes or self.e.max_bytes)
        text, titel, links, _ = bereinigen(roh, self.e.max_zeichen_seite)
        if text and indexieren:
            self.indexiere(url, q.id, f"{vor}: {titel or url}" if vor else (titel or url), text)
        return links

    # sources, on demand
    def aktualisiere(self, frage: str, nachricht: str) -> int:
        """Read what the question needs from the sources into the index; only with both web switches, and only with the words of `nachricht` (what the person wrote). Returns the number of pages read."""
        if not self.e.web_erlaubt or not nachricht:
            return 0
        sauber, _ = W.minimise_query(nur_menschliche_worte(frage, nachricht))
        if not sauber.split():
            return 0
        w = _woerter(sauber)
        schluessel = hashlib.sha256(" ".join(sorted(set(w))).encode()).hexdigest()  # only a checksum is kept: no word of the person on the disk
        if self.db.execute("SELECT 1 FROM anfragen WHERE anfrage=? AND abgerufen>?", (schluessel, time.time() - self.e.ttl_tage * 86400)).fetchone():
            return 0  # the same question was read recently: the index answers, nothing leaves again
        self.db.execute("DELETE FROM anfragen WHERE abgerufen<=?", (time.time() - self.e.ttl_tage * 86400,))  # search words are kept no longer than the pages they read
        self.db.execute("INSERT OR REPLACE INTO anfragen VALUES (?,?)", (schluessel, time.time()))
        self.db.commit()
        gelesen = 0
        self.holer.neue_frage()
        aktive = [q for q in self.quellen.values() if q.aktiv and q.art != "norm" and (not q.rechtsraum or not self.rechtsraum or q.rechtsraum == self.rechtsraum)]
        for i, q in enumerate(aktive):
            self.holer.grenze = self.e.max_abrufe - 2 * (len(aktive) - 1 - i)  # the first source cannot use up the fetches of the others
            try:
                if q.art == "artikel":
                    gelesen += self._artikel(q, sauber)
                elif q.art == "verzeichnis":
                    gelesen += self._verzeichnis(q, _hauptwoerter(sauber) or w)
                elif q.art == "seiten":
                    for s in q.start:
                        links = self._seite(q, s)
                        gelesen += 1
                        pfad = urllib.parse.urlsplit(s).path.rsplit("/", 1)[0] + "/"
                        for link, _ in _passende(links, w)[: q.folge]:
                            u = urllib.parse.urljoin(s, link)
                            if urllib.parse.urlsplit(u).path.startswith(pfad):
                                self._seite(q, u)
                                gelesen += 1
            except (ValueError, OSError) as e:
                self.gruende.append((q.id, str(e) if isinstance(e, ValueError) else f"nicht erreichbar ({type(e).__name__})"))
                continue  # a source that fails is skipped, the others answer
        self.holer.grenze = self.e.max_abrufe
        gelesen += self._normen(sauber)
        return gelesen

    # statutory provisions cited by what was read: the primary source of their state
    def _normen(self, frage: str, hoechstens: int = 2) -> int:
        """The provisions the best pages cite near the words of the question ("§ 4 ArbZG", "§ 1158 ABGB", "Art. 335c OR") are read from the official source of their state – a secondary
        source names the rule, the primary source states it. The state of a citation is the country of its section, else of its page, else the legal space of the question; a citation for
        another state than the one asked, or for none, is not followed."""
        staemme = [_falte(_stamm(w)) for w in dict.fromkeys(_woerter(frage)) if len(w) >= 4]
        kandidaten: list[tuple[float, tuple, str, str]] = []
        for t in self.lokal(frage, 3):
            zeile = self.db.execute("SELECT text FROM volltext WHERE url=?", (t.url,)).fetchone()
            for nah, zitat, land in _zitate_im_kontext(zeile[0] if zeile else t.auszug, staemme, t.land or ""):
                land = land or self.rechtsraum
                if land in LAENDER and (not self.rechtsraum or land == self.rechtsraum):
                    kandidaten.append((nah, zitat, land, re.sub(r"\s+[–-]\s+Wikipedia$", "", t.titel)))
        n, gesehen = 0, set()
        for _, (zeichen, nr, abk), land, vor in sorted(kandidaten, key=lambda x: -x[0]):
            if len(gesehen) >= hoechstens or (zeichen, nr, abk, land) in gesehen:
                continue
            gesehen.add((zeichen, nr, abk, land))
            try:
                n += {"DE": self._norm_de, "AT": self._norm_at, "CH": self._norm_ch}[land](zeichen, nr, abk, vor=vor)  # the provision belongs to the subject of the page that cites it ("Probezeit" cites § 1158 ABGB, whose text says "auf Probe")
            except (ValueError, OSError, KeyError, json.JSONDecodeError) as e:
                self.gruende.append((f"norm {zeichen} {nr} {abk}", str(e)[:120]))
        return n

    def _norm_de(self, zeichen: str, nr: str, abk: str, vor: str = "") -> int:
        q = self.quellen.get("gesetze")
        if q is None:
            return 0
        self._verzeichnis_laden(q)  # the address of a law is its path in the table of contents ("BBiG" lies under bbig_2005), not a guess
        pfade = [r[0] for r in self.db.execute("SELECT adresse FROM verzeichnis WHERE quelle=?", (q.id,))]
        slug = abk.lower()
        adresse = next((a for a in pfade if a.rstrip("/").rsplit("/", 1)[-1] == slug), None) or next((a for a in pfade if a.rstrip("/").rsplit("/", 1)[-1].startswith(slug + "_")), None)
        if adresse is None:
            return 0
        self._seite(q, f"{adresse}__{urllib.parse.quote(nr)}.html", vor=vor)
        return 1

    def _norm_at(self, zeichen: str, nr: str, abk: str, vor: str = "") -> int:
        q = self.quellen.get("ris")
        if q is None:
            return 0
        _, roh = self.holer.holen(f"{q.start[0]}?Applikation=BrKons&Titel={urllib.parse.quote(abk)}&Suchworte={urllib.parse.quote(nr)}&FassungVom={time.strftime('%Y-%m-%d')}", q.hosts, q.max_bytes)
        docs = (json.loads(roh)["OgdSearchResult"].get("OgdDocumentResults") or {}).get("OgdDocumentReference") or []
        for d in docs if isinstance(docs, list) else [docs]:
            meta = d["Data"]["Metadaten"]["Bundesrecht"]
            if re.sub(r"\s+", " ", meta["BrKons"].get("ArtikelParagraphAnlage", "")).strip() in (f"§ {nr}", f"Art. {nr}"):
                urls = d["Data"]["Dokumentliste"]["ContentReference"]["Urls"]["ContentUrl"]
                html_url = next(u["Url"] for u in (urls if isinstance(urls, list) else [urls]) if u["DataType"] == "Html")
                self._seite(q, html_url, vor=f"{vor + ': ' if vor else ''}{meta.get('Kurztitel', abk)} ({abk})")
                return 1
        return 0

    def _norm_ch(self, zeichen: str, nr: str, abk: str, vor: str = "") -> int:
        q = self.quellen.get("fedlex")
        if q is None:
            return 0
        jolux = "PREFIX jolux: <http://data.legilux.public.lu/resource/ontology/jolux#> "
        deu = "<http://publications.europa.eu/resource/authority/language/DEU>"
        if not re.fullmatch(r"[A-Za-zÄÖÜäöü]{1,15}", abk):
            return 0
        akt = self._sparql(q, jolux + f'SELECT ?act WHERE {{ ?act a jolux:ConsolidationAbstract ; jolux:isRealizedBy ?e . ?e jolux:language {deu} ; jolux:titleShort ?k . FILTER(STR(?k) = "{abk}") }} LIMIT 1')
        if not akt:
            return 0
        datei = self._sparql(q, jolux + f'SELECT ?file WHERE {{ ?c jolux:isMemberOf <{akt[0]["act"]}> ; jolux:dateApplicability ?d ; jolux:isRealizedBy ?e . ?e jolux:language {deu} ; jolux:isEmbodiedBy ?m . '
                             f'?m jolux:userFormat <https://fedlex.data.admin.ch/vocabulary/user-format/html> ; jolux:isExemplifiedBy ?file . FILTER(?d <= "{time.strftime("%Y-%m-%d")}"^^<http://www.w3.org/2001/XMLSchema#date>) }} ORDER BY DESC(?d) LIMIT 1')
        if not datei:
            return 0
        url = datei[0]["file"].replace("https://fedlex.data.admin.ch/", "https://www.fedlex.admin.ch/")  # the file store is open through the portal, closed on the data host (robots.txt)
        _, roh = self.holer.holen(url, q.hosts, q.max_bytes)
        anker = "art_" + re.sub(r"(\d+)([a-z])$", r"\1_\2", nr)
        i = roh.find(f'id="{anker}"')
        if i < 0:
            return 0
        j = roh.find('id="art_', i + 10)
        text, _, _, _ = bereinigen(roh[max(0, roh.rfind("<", 0, i)): j if j > 0 else i + 20_000], self.e.max_zeichen_seite)
        if text:
            self.indexiere(f"{url}#{anker}", q.id, f"{vor + ': ' if vor else ''}Art. {nr} {abk}", text)
            return 1
        return 0

    def _sparql(self, q: Quelle, abfrage: str) -> list[dict]:
        _, roh = self.holer.holen(f"{q.start[0]}?query={urllib.parse.quote(abfrage)}", q.hosts, 200_000, accept="application/sparql-results+json")
        return [{k: v["value"] for k, v in b.items()} for b in json.loads(roh)["results"]["bindings"]]

    def _artikel(self, q: Quelle, frage: str) -> int:
        """The article pages under the nouns of the question (German nouns are written with a capital), the longest three first; a missing article is skipped."""
        n = 0
        namen = sorted(dict.fromkeys(w for w in re.findall(r"\b[A-ZÄÖÜ][\wäöüß-]{3,}", frage) if w.lower() not in _STOP), key=len, reverse=True)[:3]  # three: the longest nouns are not always the subject ("Stunden", "Arbeit" before "Pause"; live 17.12.2026)
        if not namen:  # a search written in small letters ("winterreifenpflicht deutschland"): the content words, as a noun would be written
            namen = [w[:1].upper() + w[1:] for w in sorted(dict.fromkeys(_woerter(frage)), key=len, reverse=True)[:3]]
        namen = [t for t in namen if _land_code(t) not in LAENDER]  # the legal space is context, not the subject ("Urlaubstage … in der Schweiz" looked up the article on Switzerland)
        for t in namen:
            try:
                try:
                    links = self._seite(q, q.start[0].replace("{titel}", urllib.parse.quote(t)))
                except ValueError as e:
                    if "Status 404" not in str(e) or not (kopf := _vor_der_fuge(t)):
                        raise
                    t = kopf  # a compound without an article of its own: the word before the joint ("Urlaubstage" -> "Urlaub", "Kündigungsfrist" -> "Kündigung")
                    links = self._seite(q, q.start[0].replace("{titel}", urllib.parse.quote(t)))
                n += 1
                zeile = self.db.execute("SELECT text FROM volltext WHERE url=?", (q.start[0].replace("{titel}", urllib.parse.quote(t)),)).fetchone()
                rr = self.rechtsraum
                if rr and zeile and land_der_seite(zeile[0]) not in ("", rr) and (verweis := re.search(rf"(?i)in\s+(?:der\s+)?{_land_name(rr)}\s+siehe\s+([^.|\n]{{3,60}})", zeile[0][:600])):
                    ziel = next((h for h, txt in links if txt and txt.strip() and txt.strip() in verweis.group(1)), "")  # "Zur Situation in Deutschland siehe Entfernungspauschale": the page for the legal space of the question
                    if ziel:  # the word the person used stays in the title: "Pendlerpauschale: Entfernungspauschale – Wikipedia"
                        self._seite(q, urllib.parse.urljoin(q.start[0].replace("{titel}", ""), ziel), vor=t)
                        n += 1
                if (weiter := _weiterfuehrend(links, t, frage, rr)):  # the article points to one on the very subject ("Kündigung" -> "Kündigungsfristen im Arbeitsrecht"; live 17.12.2026)
                    try:
                        self._seite(q, urllib.parse.urljoin(q.start[0].replace("{titel}", ""), weiter))
                        n += 1
                    except ValueError:
                        pass
                for genauer in _genauer(links, t, frage, rr):  # a disambiguation ("Grundfreibetrag" -> "Grundfreibetrag (Deutschland)", "… (Österreich)"; live 17.12.2026)
                    self._seite(q, urllib.parse.urljoin(q.start[0].replace("{titel}", ""), genauer))
                    n += 1
            except ValueError as e:
                if any(w in str(e).lower() for w in ("nicht erreichbar", "budget", "minute")):
                    raise  # the source as a whole gives nothing; a missing article is no reason to report
                continue
        return n

    def _verzeichnis_laden(self, q: Quelle) -> None:
        if not self.db.execute("SELECT 1 FROM verzeichnis WHERE quelle=? AND abgerufen>?", (q.id, time.time() - self.e.ttl_tage * 86400)).fetchone():
            _, xml = self.holer.holen(q.start[0], q.hosts, self.e.max_bytes_verzeichnis)
            self.db.execute("DELETE FROM verzeichnis WHERE quelle=?", (q.id,))
            self.db.executemany("INSERT INTO verzeichnis VALUES (?,?,?,?)", [(q.id, html.unescape(t).strip(), a.replace("http://", "https://").rsplit("/", 1)[0] + "/", time.time())
                                                                              for t, a in re.findall(r"<title>(.*?)</title>\s*<link>(.*?)</link>", xml, re.S)])
            self.db.commit()

    def _verzeichnis(self, q: Quelle, woerter: list[str]) -> int:
        self._verzeichnis_laden(q)
        if not woerter:
            return 0
        eintraege = self.db.execute("SELECT adresse, titel FROM verzeichnis WHERE quelle=?", (q.id,)).fetchall()
        gesamt = _idf_summe(eintraege, woerter)
        bewertet = [(p / (1 + len(t) / 200), t, a) for a, t, p in _bewerte(eintraege, woerter) if p > 0 and p >= gesamt / 2]  # the title must carry at least half the weight of the question: "Deutschland" alone chose the implant register for a question on winter tyres (live 17.12.2026)
        n = 0
        for _, t, a in sorted(bewertet, reverse=True)[:2]:
            folge: list[str] = []
            if not all(self.aktuell(u) for u in self._bekannte(a)):
                links = self._seite(q, a + "index.html", indexieren=False)
                n += 1
                folge = [urllib.parse.urljoin(a + "index.html", x) for x, _ in _passende([x for x in links if re.search(r"__\d+[a-z]?\.html$", x[0])], woerter)][: q.folge]
            for u in folge:
                self._seite(q, u, vor=t)
                n += 1
        return n

    def _bekannte(self, adresse: str) -> list[str]:
        """The pages of one work already in the index; none known means the table of contents must be read."""
        return [r[0] for r in self.db.execute("SELECT url FROM seiten WHERE url LIKE ?", (adresse.replace("%", "") + "%",))] or [adresse + "?"]

    # question -> hits
    def lokal(self, frage: str, k: int = 5) -> list[Treffer]:
        m = _fts(frage)
        if not m:
            return []
        zeilen = self.db.execute("SELECT v.url, v.quelle, v.titel, snippet(volltext, 3, '', '', ' … ', 28), bm25(volltext, 0, 0, 6.0, 1.0), s.abgerufen, v.text FROM volltext v JOIN seiten s ON s.url = v.url "
                                 "WHERE volltext MATCH ? ORDER BY bm25(volltext, 0, 0, 6.0, 1.0) LIMIT ?", (m, k * 4)).fetchall()
        staemme = [_falte(_stamm(w)) for w in dict.fromkeys(_woerter(frage))]
        gesamt = sum(len(st) for st in staemme)  # a page must carry at least half of the question, long (specific) words weighing more: "Winterreifen" was answered with the articles "Woche" and "Handy" (live 17.12.2026)
        out = []
        rr = self.rechtsraum
        for u, qid, t, a, b, ab, text in zeilen:
            stelle = _passage(text, staemme, rr=rr, jahre=frozenset(re.findall(r"\b(?:19|20)\d{2}\b", frage)))
            q = self.quellen.get(qid)
            land = (q.rechtsraum if q and q.rechtsraum else "") or land_der_seite(f"{t}. {text}")  # a primary source is the law of its state; a page says its country in its title or introduction
            fremd = bool(rr and land and land != rr)
            if land and (fremd or not rr):  # the country is shown whenever it is not the one asked for: "[Österreich] …" (live 17.12.2026: the Austrian "Pendlerpauschale" answered a question on Germany)
                stelle, b = f"[{_land_name(land)}] " + stelle, (b / 2 if fremd else b)
            if re.sub(r"^(?:\[[^\]]*\]\s*)+", "", stelle).strip() and 2 * sum(len(st) for st in staemme if st in _falte(f"{t} {stelle}")) >= gesamt:  # a hit without a passage of its own says nothing  # the passage that is shown must carry the question, not the page somewhere: a long page holds nearly every everyday word (live: "Pause" answered with the article on Kurzarbeit)
                out.append(Treffer(t, u, stelle or a.strip(), qid, -b * q.gewicht if q else -b, ab, markierungen=["anderes_land"] if fremd else [], land=land))
        if any("anderes_land" not in x.markierungen for x in out):
            out = [x for x in out if "anderes_land" not in x.markierungen]  # with a page for the legal space asked, one for another is left out
        jahre = set(re.findall(r"\b(?:19|20)\d{2}\b", frage))  # a question that names a year asks for that state: a page that mentions it comes first (live 17.12.2026: the law text "12 Euro ab 2022" before the value for 2026)
        mit_jahr = {u for u, *_, text in zeilen if jahre and any(j in text for j in jahre)}
        out = sorted(out, key=lambda x: (x.url not in mit_jahr, -x.punkte))[:k]
        laender = {x.land for x in out if x.land in LAENDER}
        if not rr:  # a page with sections for several states, each carrying the question ("Probezeit … in Deutschland", "… in Österreich"), holds for all of them
            for u, *_, text in zeilen:
                if any(x.url == u for x in out):
                    laender |= _laender_der_abschnitte(text, staemme)
        self.rueckfrage = [_land_name(c) for c in sorted(laender)] if not rr and len(laender) >= 2 else []  # the hits hold for different states and the question names none: ask, never assume
        return out

    def suche(self, frage: str, k: int = 5, nachricht: str | None = None, rechtsraum: str = "") -> list[Treffer]:
        """The answer to a question: first the sources are read into the index when the web is allowed, then the index answers; allowed extras add what they find (never indexed). Web switched off: no hit at all, also not from pages read earlier.
        `nachricht`: the words the person wrote; only those leave the machine (the model formulates the search and sees documents, mails and data of the person). Without it nothing leaves: the local
        index answers alone (fail-closed). `rechtsraum`: the state the person's words name (see `rechtsraum`), else the organisation's; when neither and the hits hold for different
        states, `rueckfrage` names them: the answer asks instead of assuming one."""
        with self._sperre:
            self.rechtsraum = rechtsraum or self.e.rechtsraum
            return self._suche(frage, k, nachricht)

    def _suche(self, frage: str, k: int, nachricht: str | None) -> list[Treffer]:
        self.gruende = []
        if not self.e.web_erlaubt:
            return []
        draussen = nur_menschliche_worte(frage, nachricht) if nachricht else ""
        if draussen:
            self.aktualisiere(frage, nachricht or "")
        else:
            self.gruende.append(("alle", "nichts gesendet: keine Wörter der Person in der Suche"))
        treffer = self.lokal(frage, k)  # the local index may read every word: nothing leaves
        if draussen:
            sauber, _ = W.minimise_query(draussen)
            for name, a in self.anbieter.items():
                if not self.e.extras.get(name) or len(sauber.split()) < 2:
                    continue
                try:
                    for r in a.suche(sauber, k)[:k]:
                        url = str(r.get("url", ""))
                        text = bereinigen(html.escape(str(r.get("auszug", ""))), 400)[0]
                        titel = _pruefe_kurz(str(r.get("titel", "")))[0]
                        if W.public_https(url) and text:
                            treffer.append(Treffer(titel, url, text, name, 0.0))
                except Exception:  # noqa: BLE001 - an extra that fails is skipped
                    continue
        return treffer[:k]
