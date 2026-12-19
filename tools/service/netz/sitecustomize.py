"""Netzprüfung (nur für die Prüfung): jeder Python-Prozess, der mit PYTHONPATH auf diesen Ordner und VYVY_NETZPROTOKOLL=<Datei> startet, trägt jeden Verbindungsversuch auf eine NICHT-Loopback-Adresse
(und jede Namensauflösung eines fremden Namens) mit Prozess und Ziel in die Datei ein. Die Datei bleibt leer, wenn der Dienst nie nach außen wollte. Kein Eingriff in das Verhalten: der Versuch läuft
weiter und scheitert im Container ohne Netz."""

import ipaddress
import os
import sys

_DATEI = os.environ.get("VYVY_NETZPROTOKOLL", "")


def _loopback(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    if host in ("localhost", "ip6-localhost"):
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _eintragen(ereignis, ziel) -> None:
    with open(_DATEI, "a", encoding="utf-8") as f:
        f.write(f"{os.getpid()} {os.path.basename(sys.argv[0] or '-')} {ereignis} {ziel!r}\n")


def _hook(ereignis, args):
    if ereignis in ("socket.connect", "socket.sendto", "socket.bind"):
        adresse = args[1]
        if not isinstance(adresse, tuple):  # Unix-Socket: kein Netz
            return
        host = adresse[0]
        if ereignis == "socket.bind" and host in ("", "0.0.0.0", "::"):
            return
        if not _loopback(host):
            _eintragen(ereignis, adresse)
    elif ereignis == "socket.getaddrinfo":
        if not _loopback(args[0]):
            _eintragen(ereignis, args[0])


if _DATEI:
    sys.addaudithook(_hook)
