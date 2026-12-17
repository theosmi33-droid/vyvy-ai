"""Der Netztransport des Labors für den allgemeinen Kern (Websuche, Seitenleser).

Das Produktpaket vyvy_core öffnet selbst keine Verbindung (Datenhoheit DS-02, tests/test_compliance_register.py); der Kern prüft, ob ein Abruf erlaubt ist
(nur https, nur Hosts der Registry, robots.txt), und übergibt den Abruf diesem Adapter. Das Labor registriert ihn beim Start; ohne ihn bleibt der Kern ohne Netz.
Hier liegt, was den Weg nach draußen sicher macht: Auflösung des Hosts und Ablehnung interner Adressen, keine automatische Weiterleitung, Abstand je Host,
Größengrenze der Antwort. Experimentelle Entwicklungsumgebung, nicht der Releaseumfang (A11).
"""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from vyvy_core import kern as K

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


def registriere() -> None:
    """Give the core its network transport (called by the lab at start)."""
    K.TRANSPORT.update({"json": hole_json, "roh": roh})
    from vyvy_core import suche

    K.SUCHMOTOR["motor"] = suche.Suchmotor(pfad=os.environ.get("VYVY_LAB_SUCHE", ":memory:"), einstellungen=suche.Einstellungen(organisation_erlaubt=True))  # the personal lab: its owner is the organisation; the person's switch is the web switch; the search brings its own transport (the checked IP pinned)
