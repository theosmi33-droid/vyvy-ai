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

import html
import http.client
import ipaddress
import json
import math
import re
import socket
import sqlite3
import ssl
import time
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
    max_zeichen_seite: int = 20_000
    index_max_seiten: int = 5_000
    ttl_tage: int = 14
    extras: dict = field(default_factory=dict)  # name of a provider -> True: off unless named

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


STANDARD = (
    Quelle("wikipedia", "Wikipedia (deutsch)", "artikel", ("de.wikipedia.org",), ("https://de.wikipedia.org/wiki/{titel}",), "CC BY-SA 4.0, mit Quellenangabe", 0.8, max_bytes=1_500_000),
    Quelle("gesetze", "Gesetze im Internet (Bund)", "verzeichnis", ("www.gesetze-im-internet.de",), ("https://www.gesetze-im-internet.de/gii-toc.xml",), "amtliche Werke, gemeinfrei (§ 5 UrhG)", 1.3, folge=6),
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


class Anbieter(Protocol):
    name: str

    def suche(self, anfrage: str, k: int) -> list[dict]: ...  # [{"titel", "url", "auszug"}]


# ---- Bereinigen: what comes from the web is data ---------------------------------------------------------------------------------------------------------------------------
class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.teile: list[str] = []
        self.titel = ""
        self.links: list[tuple[str, str]] = []  # (address, link text)
        self._link: int | None = None
        self._aus = 0
        self._in_titel = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg", "template", "iframe"):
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

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg", "template", "iframe"):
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
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.teile))
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)
    saetze = re.split(r"(?<=[.!?])\s+|\n+", text)
    navigation = {t for _, t in p.links if len(t) < 60}
    behalten, marken = [], []
    for s in saetze:
        s = s.strip()
        if not s or s in navigation:  # a line that is only the text of a link is navigation ("zurück", "Hauptseite"), not content
            continue
        m = V.injection_markers(s) or (["adressiert"] if V.ADDRESSED.search(s) else [])
        if m:
            marken += m
            continue
        behalten.append(s)
    return "\n".join(behalten)[:max_zeichen], re.sub(r"\s+", " ", html.unescape(p.titel)).strip()[:200], p.links, sorted(set(marken))


# ---- Holer: the one central fetch ------------------------------------------------------------------------------------------------------------------------------------------
class Holer:
    """Fetch with every protection in one place. `roh(url) -> (status, location, body, content_type[, headers])` is the transport (default `Festnagel`: inside addresses refused, the checked IP pinned, no
    redirect followed). Here: host and port of the source, budget per question and per minute, robots.txt, the reservation of text and data mining (§ 44b UrhG, TDMRep: /.well-known/tdmrep.json, header
    and meta `tdm-reservation`), type and size, every redirect checked again."""

    def __init__(self, roh: Callable[[str], tuple], einstellungen: Einstellungen) -> None:
        self.roh, self.e = roh, einstellungen
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._tdm: dict[str, list] = {}
        self._unerreichbar: dict[str, str] = {}  # host -> why its robots.txt could not be read; only for the current question (the network may be back next time)
        self._minute: list[float] = []
        self.abrufe = 0
        self.grenze = einstellungen.max_abrufe
        self.ende = 0.0

    def neue_frage(self) -> None:
        self.abrufe, self.grenze, self.ende = 0, self.e.max_abrufe, time.monotonic() + self.e.timeout_s
        self._unerreichbar = {}

    def holen(self, url: str, hosts: tuple[str, ...], max_bytes: int | None = None) -> tuple[str, str]:
        """(content type, text) of an address of an allowed host; ValueError says why not."""
        for _ in range(4):
            p = urllib.parse.urlsplit(url)
            if not W.public_https(url) or p.port not in (None, 443) or (p.hostname or "").lower() not in hosts:
                raise ValueError("Adresse oder Host nicht erlaubt")
            if self.abrufe >= min(self.grenze, self.e.max_abrufe) or time.monotonic() > self.ende:
                raise ValueError("Abrufbudget oder Zeit der Frage aufgebraucht")
            if p.hostname in self._unerreichbar:
                raise ValueError(self._unerreichbar[p.hostname])
            if p.hostname not in self._robots:
                rp = urllib.robotparser.RobotFileParser()
                try:
                    st, _, body, *_ = self._roh(f"https://{p.hostname}/robots.txt")
                    if st >= 500 or st in (401, 403):
                        raise ValueError(f"Status {st}")
                    rp.parse(body.decode("utf-8", "replace").splitlines() if st == 200 else [])  # none there (404): no restriction
                except (ValueError, OSError) as e:  # robots.txt not readable: nothing is fetched from this host
                    self._unerreichbar[p.hostname] = f"nicht erreichbar, robots.txt nicht lesbar ({e if isinstance(e, ValueError) else type(e).__name__})"
                    raise ValueError(self._unerreichbar[p.hostname]) from e
                self._robots[p.hostname] = rp
            if not self._robots[p.hostname].can_fetch(USER_AGENT, url):
                raise ValueError("robots.txt verbietet den Abruf")
            if self._vorbehalt(p.hostname, p.path or "/"):
                raise ValueError("Nutzungsvorbehalt für Text und Data Mining (§ 44b UrhG)")
            self.abrufe += 1
            status, ort, body, typ, *rest = self._roh(url)
            kopf = {str(k).lower(): str(v) for k, v in (rest[0] if rest else {}).items()}
            if kopf.get("tdm-reservation", "").strip() == "1" or re.search(rb"(?i)<meta[^>]+name=[\"']tdm-reservation[\"'][^>]+content=[\"']1", body[:65536]):
                raise ValueError("Nutzungsvorbehalt für Text und Data Mining (§ 44b UrhG)")
            if ort:
                url = urllib.parse.urljoin(url, ort)
                continue
            if status != 200 or not re.match(r"(?i)(text/|application/(xml|json|xhtml))", typ):
                raise ValueError(f"nicht lesbar (Status {status})")
            if len(body) > (max_bytes or self.e.max_bytes):
                raise ValueError("Seite zu groß")
            return typ, _dekodiere(body, typ)
        raise ValueError("zu viele Weiterleitungen")

    def _roh(self, url: str) -> tuple:
        jetzt = time.monotonic()
        self._minute = [t for t in self._minute if jetzt - t < 60]
        if len(self._minute) >= self.e.max_abrufe_minute:
            raise ValueError("Höchstzahl der Abrufe je Minute erreicht")
        self._minute.append(jetzt)
        return self.roh(url)

    def _vorbehalt(self, host: str, pfad: str) -> bool:
        """The TDM reservation of the host for this path (TDMRep, /.well-known/tdmrep.json); none published (or not readable) means none declared – robots.txt and the page's own header and meta still count."""
        if host not in self._tdm:
            regeln = []
            try:
                st, _, body, *_ = self._roh(f"https://{host}/.well-known/tdmrep.json")
                if st == 200:
                    daten = json.loads(body.decode("utf-8", "replace"))
                    regeln = [r for r in (daten if isinstance(daten, list) else []) if isinstance(r, dict)]
            except (ValueError, OSError):
                regeln = []
            self._tdm[host] = regeln
        for r in self._tdm[host]:
            ort = str(r.get("location", "/*"))
            passt = pfad.startswith(ort[:-1]) if ort.endswith("*") else pfad == ort
            if passt:
                return str(r.get("tdm-reservation", "0")) == "1"
        return False


# ---- Festnagel: the transport ----------------------------------------------------------------------------------------------------------------------------------------------------
def oeffentlich(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_global and not a.is_multicast


def _verbinde(ip: str, host: str, pfad: str, timeout: float, max_bytes: int) -> tuple:
    """One GET to exactly this IP; TLS with the name of the host (SNI and the check of the certificate). No redirect is followed, no cookie kept."""
    ctx = ssl.create_default_context()
    c = http.client.HTTPSConnection(host, 443, timeout=timeout, context=ctx)
    try:
        c.sock = ctx.wrap_socket(socket.create_connection((ip, 443), timeout), server_hostname=host)
        c.request("GET", pfad, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain,application/json,application/xml", "Accept-Encoding": "identity"})
        r = c.getresponse()
        body = r.read(max_bytes)
        kopf = {k.lower(): v for k, v in r.getheaders()}
        return r.status, kopf.get("location", "") if r.status in (301, 302, 303, 307, 308) else "", body, kopf.get("content-type", ""), kopf
    finally:
        c.close()


class Festnagel:
    """The transport of the search: the host is resolved ONCE, every address it names must be public (fail-closed), and the connection goes to the address that was checked – a second answer of the
    name service (DNS rebinding) never reaches the connection. `aufloesen` and `verbinde` are replaceable (tests, a proxy of the operator)."""

    def __init__(self, aufloesen: Callable = socket.getaddrinfo, verbinde: Callable = _verbinde, timeout: float = 8.0, max_bytes: int = 4_000_001) -> None:
        self.aufloesen, self.verbinde, self.timeout, self.max_bytes = aufloesen, verbinde, timeout, max_bytes

    def __call__(self, url: str) -> tuple:
        p = urllib.parse.urlsplit(url)
        host = (p.hostname or "").lower()
        if p.scheme != "https" or not host or p.port not in (None, 443):
            raise ValueError("nur https auf Port 443")
        try:
            ips = sorted({str(i[4][0]) for i in self.aufloesen(host, 443, type=socket.SOCK_STREAM)})
        except OSError as e:
            raise ValueError(f"Name nicht auflösbar ({type(e).__name__})") from e
        if not ips or not all(oeffentlich(ip) for ip in ips):
            raise ValueError("Adresse nicht öffentlich")
        pfad = (p.path or "/") + (f"?{p.query}" if p.query else "")
        return self.verbinde(ips[0], host, pfad, self.timeout, self.max_bytes)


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
_STOP = set("der die das den dem des ein eine einen einem einer und oder aber ist sind war wie was wer wo wann wird werden hat haben für von mit auf in im an am zu zum zur bei nach aus über unter auch nicht noch nur als wie viel viele wieviel gibt gilt welche welcher welches warum wieso weshalb bitte kann können darf muss".split())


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
    return " ".join(w for w in re.findall(r"[\wäöüßÄÖÜ-]+", frage) if all(nur_worte_des_menschen(t, nachricht) for t in _WORT.findall(w)))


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
        self.holer = Holer(roh or Festnagel(), self.e)
        self.gruende: list[tuple[str, str]] = []  # (source, why it gave nothing) of the last question: "not reachable" is said, never an empty silence
        self.db = sqlite3.connect(pfad, check_same_thread=False)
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
        if indexieren and self.aktuell(url):
            return []
        typ, roh = self.holer.holen(url, q.hosts, q.max_bytes or self.e.max_bytes)
        text, titel, links, _ = bereinigen(roh, self.e.max_zeichen_seite)
        if text and indexieren:
            self.indexiere(url, q.id, f"{vor}: {titel or url}" if vor else (titel or url), text)
        return links

    # sources, on demand
    def aktualisiere(self, frage: str) -> int:
        """Read what the question needs from the sources into the index; only with both web switches. Returns the number of pages read."""
        if not self.e.web_erlaubt:
            return 0
        sauber, _ = W.minimise_query(frage)
        if not sauber.split():
            return 0
        w = _woerter(sauber)
        schluessel = " ".join(sorted(set(w)))
        if self.db.execute("SELECT 1 FROM anfragen WHERE anfrage=? AND abgerufen>?", (schluessel, time.time() - self.e.ttl_tage * 86400)).fetchone():
            return 0  # the same question was read recently: the index answers, nothing leaves again
        self.db.execute("INSERT OR REPLACE INTO anfragen VALUES (?,?)", (schluessel, time.time()))
        self.db.commit()
        gelesen = 0
        self.holer.neue_frage()
        aktive = [q for q in self.quellen.values() if q.aktiv]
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
        return gelesen

    def _artikel(self, q: Quelle, frage: str) -> int:
        """The article pages under the nouns of the question (German nouns are written with a capital), the longest two first; a missing article is skipped."""
        n = 0
        namen = sorted(dict.fromkeys(w for w in re.findall(r"\b[A-ZÄÖÜ][\wäöüß-]{3,}", frage) if w.lower() not in _STOP), key=len, reverse=True)[:2]
        for t in namen:
            try:
                self._seite(q, q.start[0].replace("{titel}", urllib.parse.quote(t)))
                n += 1
            except ValueError as e:
                if any(w in str(e).lower() for w in ("nicht erreichbar", "budget", "minute")):
                    raise  # the source as a whole gives nothing; a missing article is no reason to report
                continue
        return n

    def _verzeichnis(self, q: Quelle, woerter: list[str]) -> int:
        if not self.db.execute("SELECT 1 FROM verzeichnis WHERE quelle=? AND abgerufen>?", (q.id, time.time() - self.e.ttl_tage * 86400)).fetchone():
            _, xml = self.holer.holen(q.start[0], q.hosts, self.e.max_bytes_verzeichnis)
            self.db.execute("DELETE FROM verzeichnis WHERE quelle=?", (q.id,))
            self.db.executemany("INSERT INTO verzeichnis VALUES (?,?,?,?)", [(q.id, html.unescape(t).strip(), a.replace("http://", "https://").rsplit("/", 1)[0] + "/", time.time())
                                                                              for t, a in re.findall(r"<title>(.*?)</title>\s*<link>(.*?)</link>", xml, re.S)])
            self.db.commit()
        if not woerter:
            return 0
        eintraege = self.db.execute("SELECT adresse, titel FROM verzeichnis WHERE quelle=?", (q.id,)).fetchall()
        bewertet = [(p / (1 + len(t) / 200), t, a) for a, t, p in _bewerte(eintraege, woerter) if p > 0]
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
        zeilen = self.db.execute("SELECT v.url, v.quelle, v.titel, snippet(volltext, 3, '', '', ' … ', 28), bm25(volltext, 0, 0, 6.0, 1.0), s.abgerufen FROM volltext v JOIN seiten s ON s.url = v.url "
                                 "WHERE volltext MATCH ? ORDER BY bm25(volltext, 0, 0, 6.0, 1.0) LIMIT ?", (m, k * 3)).fetchall()
        out = [Treffer(t, u, a.strip(), qid, -b * self.quellen[qid].gewicht if qid in self.quellen else -b, ab) for u, qid, t, a, b, ab in zeilen]
        return sorted(out, key=lambda x: -x.punkte)[:k]

    def suche(self, frage: str, k: int = 5, nachricht: str | None = None) -> list[Treffer]:
        """The answer to a question: first the sources are read into the index when the web is allowed, then the index answers; allowed extras add what they find (never indexed). Web switched off: no hit at all, also not from pages read earlier.
        `nachricht`: the words the person wrote; only those leave the machine (the model formulates the search and sees documents, mails and data of the person)."""
        self.gruende = []
        if not self.e.web_erlaubt:
            return []
        draussen = nur_menschliche_worte(frage, nachricht) if nachricht is not None else frage
        self.aktualisiere(draussen)
        treffer = self.lokal(frage, k)  # the local index may read every word: nothing leaves
        if self.e.web_erlaubt:
            sauber, _ = W.minimise_query(draussen)
            for name, a in self.anbieter.items():
                if not self.e.extras.get(name) or len(sauber.split()) < 2:
                    continue
                try:
                    for r in a.suche(sauber, k)[:k]:
                        url = str(r.get("url", ""))
                        text = bereinigen(html.escape(str(r.get("auszug", ""))), 400)[0]
                        if W.public_https(url) and text:
                            treffer.append(Treffer(str(r.get("titel", ""))[:200], url, text, name, 0.0))
                except Exception:  # noqa: BLE001 - an extra that fails is skipped
                    continue
        return treffer[:k]
