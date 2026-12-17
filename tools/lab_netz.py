"""Der Netztransport des Labors für den allgemeinen Kern (Websuche, Seitenleser).

Das Produktpaket vyvy_core öffnet selbst keine Verbindung (Datenhoheit DS-02, tests/test_compliance_register.py); der Kern prüft, ob ein Abruf erlaubt ist
(nur https, nur Hosts der Registry, robots.txt), und übergibt den Abruf diesem Adapter. Das Labor registriert ihn beim Start; ohne ihn bleibt der Kern ohne Netz.
Hier liegt, was den Weg nach draußen sicher macht: ein Transport für alle Abrufe (Festnagel: einmal auflösen, nur öffentliche Adressen, Verbindung zur geprüften
Adresse, Gesamtfrist ab dem Verbindungsaufbau), keine automatische Weiterleitung, Abstand je Host, Größengrenze der Antwort. Experimentelle Entwicklungsumgebung, nicht der Releaseumfang (A11).
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import ssl
import threading
import time
import urllib.parse
from typing import Callable

from vyvy_core import kern as K
from vyvy_core.suche import USER_AGENT, lies, oeffentlich

_letzte: dict[str, float] = {}


def sicher(host: str) -> None:
    """Resolve the host and refuse it when any address it names is not public (the same check as the transport; kept for callers that only check)."""
    try:
        ips = {str(i[4][0]) for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError as e:
        raise ValueError("Name nicht auflösbar") from e
    if not ips or not all(oeffentlich(ip) for ip in ips):
        raise ValueError("interne Adresse")


def _abstand(host: str) -> None:
    wait = K.INTERVALL.get(host, 1.1) - (time.monotonic() - _letzte.get(host, 0.0))
    if wait > 0:
        time.sleep(wait)
    _letzte[host] = time.monotonic()


def hole_json(url: str, timeout: float = 20.0) -> object:
    """One JSON request to a host the core has allowed (https and registry checked there), over the same pinned transport as the search; a redirect is not followed."""
    _abstand(urllib.parse.urlsplit(url).hostname or "")
    st, ort, body, *_ = _NETZ(url, frist=max(2.0, timeout), max_bytes=K.MAX_BYTES)
    if ort or st != 200:
        raise ValueError(f"Antwort {st}" + (" mit Weiterleitung" if ort else ""))
    return json.loads(body)


def roh(url: str) -> tuple[int, str, bytes, str]:
    """One GET without following a redirect, over the pinned transport (the checked IP is the one connected); every hop is checked by the page reader of the core. Returns (status, location, body, content type)."""
    _abstand(urllib.parse.urlsplit(url).hostname or "")
    st, ort, body, typ, *_ = _NETZ(url, frist=20.0, max_bytes=4_000_000)
    return st, ort, body, typ


def _verbinde(ip: str, host: str, pfad: str, frist: float, max_bytes: int, accept: str | None = None) -> tuple:
    """One GET to exactly this IP; TLS with the name of the host (SNI and the check of the certificate). No redirect is followed, no cookie kept. `frist` is the time for the whole fetch (a server that
    trickles is cut off), at most `max_bytes` + 1 bytes are read (a larger announced length is refused before reading)."""
    ende = time.monotonic() + frist
    ctx = ssl.create_default_context()
    c = http.client.HTTPSConnection(host, 443, timeout=frist, context=ctx)
    roh_sock = socket.create_connection((ip, 443), frist)
    wache = threading.Timer(frist, _abbrechen, (roh_sock,))  # the whole fetch – handshake, headers, body – ends at the deadline, however slowly the server sends
    wache.daemon = True
    wache.start()
    try:
        c.sock = ctx.wrap_socket(roh_sock, server_hostname=host)
        if time.monotonic() >= ende:
            raise ValueError("Zeit der Frage aufgebraucht")
        c.sock.settimeout(ende - time.monotonic())
        c.request("GET", pfad, headers={"User-Agent": USER_AGENT, "Accept": accept or "text/html,text/plain,application/json,application/xml", "Accept-Encoding": "identity"})
        r = c.getresponse()
        kopf = {k.lower(): v for k, v in r.getheaders()}
        if (kopf.get("content-length") or "0").isdigit() and int(kopf.get("content-length") or 0) > max_bytes:
            raise ValueError("Seite zu groß")
        body = lies(r, c.sock.settimeout, ende, max_bytes)
        return r.status, kopf.get("location", "") if r.status in (301, 302, 303, 307, 308) else "", body, kopf.get("content-type", ""), kopf
    except OSError as e:
        if time.monotonic() >= ende - 0.05 or isinstance(e, TimeoutError):
            raise ValueError("Zeit der Frage aufgebraucht") from e
        raise
    finally:
        wache.cancel()
        c.close()
        roh_sock.close()


def _abbrechen(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class Festnagel:
    """The transport of the search (host side; the package itself opens no connection): the host is resolved ONCE, every address it names must be public (fail-closed), and the connection goes to the address that was checked – a second answer of the
    name service (DNS rebinding) never reaches the connection. `aufloesen` and `verbinde` are replaceable (tests, a proxy of the operator)."""

    def __init__(self, aufloesen: Callable = socket.getaddrinfo, verbinde: Callable = _verbinde, timeout: float = 8.0, max_bytes: int = 8_000_000) -> None:
        self.aufloesen, self.verbinde, self.timeout, self.max_bytes = aufloesen, verbinde, timeout, max_bytes

    def __call__(self, url: str, frist: float | None = None, max_bytes: int | None = None, accept: str | None = None) -> tuple:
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
        sicher_ = "/%:@!$&'()*+,;=-._~"  # already encoded parts stay as they are; umlauts and spaces are encoded (the request line is ASCII)
        pfad = urllib.parse.quote(p.path or "/", safe=sicher_) + (f"?{urllib.parse.quote(p.query, safe=sicher_ + '?')}" if p.query else "")
        return self.verbinde(ips[0], host, pfad, min(self.timeout, frist or self.timeout), min(self.max_bytes, max_bytes or self.max_bytes), **({"accept": accept} if accept else {}))


_NETZ = Festnagel(timeout=20.0)


def _suchdatei() -> str:
    """The index of the lab lies in a file, never in memory (measured 17.12.2026: a full index in memory +91 MB of the process); in the lab's data folder when there is one."""
    import tempfile

    ordner = os.path.expanduser("~/lab-data")
    return os.path.join(ordner if os.path.isdir(ordner) else tempfile.gettempdir(), "vyvy-suche.sqlite")


def registriere() -> None:
    """Give the core its network transport (called by the lab at start)."""
    K.TRANSPORT.update({"json": hole_json, "roh": roh})
    from vyvy_core import suche

    K.SUCHMOTOR["motor"] = suche.Suchmotor(roh=_NETZ, pfad=os.environ.get("VYVY_LAB_SUCHE") or _suchdatei(), einstellungen=suche.Einstellungen(organisation_erlaubt=True))  # the personal lab: its owner is the organisation; the person's switch is the web switch; the search brings its own transport (the checked IP pinned)
