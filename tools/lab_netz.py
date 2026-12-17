"""Der Netztransport des Labors für den allgemeinen Kern (Websuche, Seitenleser).

Das Produktpaket vyvy_core öffnet selbst keine Verbindung (Datenhoheit DS-02, tests/test_compliance_register.py); der Kern prüft, ob ein Abruf erlaubt ist
(nur https, nur Hosts der Registry, robots.txt), und übergibt den Abruf diesem Adapter. Das Labor registriert ihn beim Start; ohne ihn bleibt der Kern ohne Netz.
Hier liegt, was den Weg nach draußen sicher macht: Auflösung des Hosts und Ablehnung interner Adressen, keine automatische Weiterleitung, Abstand je Host,
Größengrenze der Antwort. Experimentelle Entwicklungsumgebung, nicht der Releaseumfang (A11).
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import os
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from vyvy_core import kern as K
from vyvy_core.suche import USER_AGENT, lies, oeffentlich

_letzte: dict[str, float] = {}


def sicher(host: str) -> None:
    """Resolve the host and refuse private, loopback and link-local addresses (no access to the inside network)."""
    for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("interne Adresse")


class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # a redirect could lead outside the list: refused; the page reader checks every hop itself
        return None


def _abstand(host: str) -> None:
    wait = K.INTERVALL.get(host, 1.1) - (time.monotonic() - _letzte.get(host, 0.0))
    if wait > 0:
        time.sleep(wait)
    _letzte[host] = time.monotonic()


def hole_json(url: str, timeout: float = 20.0) -> object:
    """One JSON request to a host the core has allowed (https and registry checked there)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    sicher(host)
    _abstand(host)
    op = urllib.request.build_opener(_KeineWeiterleitung)
    with op.open(urllib.request.Request(url, headers={"User-Agent": K.USER_AGENT, "Accept": "application/json"}), timeout=max(2.0, timeout)) as r:  # noqa: S310 - https and host list checked by the core
        return json.loads(r.read(K.MAX_BYTES))


def roh(url: str) -> tuple[int, str, bytes, str]:
    """One GET without following a redirect; every hop is checked by the page reader of the core. Returns (status, location, body, content type)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    sicher(host)
    _abstand(host)
    op = urllib.request.build_opener(_KeineWeiterleitung)
    try:
        with op.open(urllib.request.Request(url, headers={"User-Agent": K.USER_AGENT, "Accept": "text/html,text/plain,application/json,application/xml"}), timeout=20) as r:  # noqa: S310 - https and public address checked
            return r.status, "", r.read(4_000_001), r.headers.get("Content-Type", "")  # one byte over the largest limit of a reader (the table of contents of the law portal): the reader sees "too big" instead of a cut page
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location", "") if e.code in (301, 302, 303, 307, 308) else "", b"", ""


def _verbinde(ip: str, host: str, pfad: str, frist: float, max_bytes: int) -> tuple:
    """One GET to exactly this IP; TLS with the name of the host (SNI and the check of the certificate). No redirect is followed, no cookie kept. `frist` is the time for the whole fetch (a server that
    trickles is cut off), at most `max_bytes` + 1 bytes are read (a larger announced length is refused before reading)."""
    ende = time.monotonic() + frist
    ctx = ssl.create_default_context()
    c = http.client.HTTPSConnection(host, 443, timeout=frist, context=ctx)
    try:
        c.sock = ctx.wrap_socket(socket.create_connection((ip, 443), frist), server_hostname=host)
        c.request("GET", pfad, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain,application/json,application/xml", "Accept-Encoding": "identity"})
        r = c.getresponse()
        kopf = {k.lower(): v for k, v in r.getheaders()}
        if (kopf.get("content-length") or "0").isdigit() and int(kopf.get("content-length") or 0) > max_bytes:
            raise ValueError("Seite zu groß")
        body = lies(r, c.sock.settimeout, ende, max_bytes)
        return r.status, kopf.get("location", "") if r.status in (301, 302, 303, 307, 308) else "", body, kopf.get("content-type", ""), kopf
    except (TimeoutError, socket.timeout) as e:
        raise ValueError("Zeit der Frage aufgebraucht") from e
    finally:
        c.close()


class Festnagel:
    """The transport of the search (host side; the package itself opens no connection): the host is resolved ONCE, every address it names must be public (fail-closed), and the connection goes to the address that was checked – a second answer of the
    name service (DNS rebinding) never reaches the connection. `aufloesen` and `verbinde` are replaceable (tests, a proxy of the operator)."""

    def __init__(self, aufloesen: Callable = socket.getaddrinfo, verbinde: Callable = _verbinde, timeout: float = 8.0, max_bytes: int = 4_000_000) -> None:
        self.aufloesen, self.verbinde, self.timeout, self.max_bytes = aufloesen, verbinde, timeout, max_bytes

    def __call__(self, url: str, frist: float | None = None, max_bytes: int | None = None) -> tuple:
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
        return self.verbinde(ips[0], host, pfad, min(self.timeout, frist or self.timeout), min(self.max_bytes, max_bytes or self.max_bytes))


def registriere() -> None:
    """Give the core its network transport (called by the lab at start)."""
    K.TRANSPORT.update({"json": hole_json, "roh": roh})
    from vyvy_core import suche

    K.SUCHMOTOR["motor"] = suche.Suchmotor(roh=Festnagel(), pfad=os.environ.get("VYVY_LAB_SUCHE", ":memory:"), einstellungen=suche.Einstellungen(organisation_erlaubt=True))  # the personal lab: its owner is the organisation; the person's switch is the web switch; the search brings its own transport (the checked IP pinned)
