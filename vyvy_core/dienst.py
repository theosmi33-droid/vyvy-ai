"""Der HTTP-Dienst des Assistenten: eine Seite im Browser und eine kleine Schnittstelle, ein Prozess, nur die Standardbibliothek.

Er verbindet, was es schon gibt, und fügt keine Regel hinzu: EIN Modellserver auf 127.0.0.1 (mit den Pflicht-Flags der Isolation), `SlotBroker` und `SessionRegistry` (je Sitzung ein eigener Slot und ein
eigener Assistant), `dialog.antworte` (der eine Weg von Produkt, Labor und Tests). Neu sind nur die Haut aus HTTP, Zeitgrenzen, Mengenbegrenzung und die ehrliche Antwort „alle Plätze belegt“.

  GET  /                      die Seite (vyvy_core/web/index.html, keine Schriften und Skripte von außen)
  GET  /health                200 mit Zahlen, 503 solange das Sprachmodell nicht antwortet (nie Inhalte, nie Sitzungsnamen)
  POST /v1/sitzung            neue Sitzung; Antwort {"sitzung": "<zufällig>"}; sie trägt Slot und Verlauf
  POST /v1/antwort            {"frage": "...", "auswahl": "..."} mit Kopf X-Vyvy-Sitzung; Antwort {"text", "status", ...}
  GET  /v1/datei/<name>       eine Datei, die die Antwort der Sitzung erzeugt hat (nur diese Sitzung)
  DELETE /v1/sitzung          beendet die Sitzung und löscht ihren Slot

Mandant und Sitzung kommen NIE aus den Worten oder Parametern der Person: der Mandant steht in der Einrichtung, die Sitzung vergibt der Dienst selbst (unratbar) und die Person nennt sie nur im Kopf.
Mit VYVY_DIENST_TOKEN ist für /v1 ein Bearer-Token nötig; ohne Token startet der Dienst nur auf der Loopback-Adresse (oder mit ausdrücklichem --ohne-token, wenn davor ein angemeldeter Zugang steht,
zum Beispiel die private Portweiterleitung eines Codespaces). Es gibt keinen ausgehenden Verkehr außer dem zum Modellserver auf 127.0.0.1, die Websuche ist aus. Anfragen und Antworten werden nie
protokolliert: das Protokoll nennt Verb, Pfad (ohne Abfrage), Status und Dauer. Nachweisstand: Implementiert, getestet gegen einen Ersatz-Modellserver (tests/test_vyvy_dienst.py); nicht am echten Modell gemessen.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hmac
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import acceptance as acc
from . import dateien, dialog, model_pack
from .auth import Identity, Ledger, Policy
from .cloud_sessions import SessionRegistry
from .data import NichtVerbundeneDaten
from .llm import LlamaServer
from .router import Assistant
from .slot_broker import Overloaded, SlotBroker, flags_missing

SEITE = Path(__file__).resolve().parent / "web" / "index.html"
MAX_BODY = 64 * 1024
MAX_FRAGE = 4000
MAX_AUSWAHL = 20000
DATEINAME = re.compile(r"[\w][\w .()-]{0,78}")
SITZUNG_KOPF = "X-Vyvy-Sitzung"
LOOPBACK = ("127.0.0.1", "localhost", "::1")


class Begrenzer:
    """Ein Eimer je Schlüssel: `rate` Anfragen je Minute, Stoß bis `stoss`. Gibt zurück, wie viele Sekunden zu warten sind (0 = erlaubt)."""

    def __init__(self, rate: float, stoss: int, uhr=time.monotonic, maximal: int = 4096) -> None:
        self.rate, self.stoss, self.uhr, self.maximal = rate / 60.0, float(stoss), uhr, maximal
        self._eimer: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()

    def pruefe(self, schluessel: str) -> float:
        jetzt = self.uhr()
        with self._lock:
            fuellung, zuletzt = self._eimer.pop(schluessel, (self.stoss, jetzt))
            fuellung = min(self.stoss, fuellung + (jetzt - zuletzt) * self.rate)
            erlaubt = fuellung >= 1.0
            self._eimer[schluessel] = (fuellung - 1.0 if erlaubt else fuellung, jetzt)
            while len(self._eimer) > self.maximal:
                self._eimer.popitem(last=False)
            return 0.0 if erlaubt else (1.0 - fuellung) / self.rate if self.rate > 0 else 60.0


class _MerkeUeberlast:
    """Der Chat einer Sitzung; merkt sich, dass kein Slot frei wurde. Der Kern fängt jeden OSError (auch Overloaded) als „Modell nicht erreichbar“, der Dienst muss beides unterscheiden können."""

    def __init__(self, chat) -> None:
        self._chat, self.ueberlastet = chat, False

    def complete(self, *a, **k):
        try:
            return self._chat.complete(*a, **k)
        except Overloaded:
            self.ueberlastet = True
            raise

    def __getattr__(self, name):
        return getattr(self._chat, name)


class Dienst:
    def __init__(self, server: LlamaServer, daten: Path, *, mandant: str = "live", max_sitzungen: int = 50, warten_s: float = 8.0, frist_s: float = 120.0, rate_je_minute: float = 20.0,
                 stoss: int = 5, token: str = "", slots: list[int] | None = None, uhr=time.monotonic) -> None:
        self.server, self.daten, self.mandant, self.frist_s, self.token = server, Path(daten), mandant, frist_s, token
        try:
            self.broker = SlotBroker(server, slots=slots, wait_s=warten_s)
        except ValueError as e:
            raise RuntimeError(f"Der Modellserver ist nicht bereit oder läuft ohne --slot-save-path: {e}") from None
        self.registry = SessionRegistry(self.broker, self._baue, max_sessions=max_sitzungen)
        self.begrenzer = Begrenzer(rate_je_minute, stoss, uhr)
        self._ids: OrderedDict[str, None] = OrderedDict()  # vom Dienst vergebene Sitzungen; was nicht hier steht, kennt der Dienst nicht
        self._max_ids = max_sitzungen * 4
        self._lock = threading.Lock()
        self.who = Identity("person", mandant, frozenset({"buero"}))
        self.katalog = {"mails": {}, "docs": {}, "sheets": {}, "projects": {}}
        self.beendet = threading.Event()

    def _baue(self, chat) -> Assistant:
        d = NichtVerbundeneDaten()
        chat = _MerkeUeberlast(chat)
        a = Assistant(chat, d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: dt.datetime.now().astimezone().date())
        a.dienst_verlauf, a.dienst_chat = [], chat
        return a

    # ---- Sitzungen ----
    def neue_sitzung(self) -> str:
        with self._lock:
            sitzung = secrets.token_urlsafe(16)
            self._ids[sitzung] = None
            while len(self._ids) > self._max_ids:
                self._ids.popitem(last=False)
        return sitzung

    def kenne(self, sitzung: str) -> bool:
        with self._lock:
            return sitzung in self._ids

    def schliessen(self, sitzung: str) -> bool:
        with self._lock:
            self._ids.pop(sitzung, None)
        ok = self.registry.close(self.mandant, sitzung)
        ordner = self.daten / "dateien" / sitzung
        if ordner.is_dir():
            for f in ordner.iterdir():
                f.unlink(missing_ok=True)
            ordner.rmdir()
        return ok

    def beenden(self) -> None:
        """Alle Sitzungen enden und ihre Slots werden gelöscht (Abschaltung des Dienstes)."""
        with self._lock:
            ids = list(self._ids)
        for s in ids:
            self.schliessen(s)
        self.beendet.set()

    # ---- Antworten ----
    def antworten(self, sitzung: str, frage: str, auswahl: str = "") -> tuple[int, dict]:
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        warten = self.begrenzer.pruefe(sitzung)
        if warten > 0:
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        t0 = time.monotonic()
        ordner = self.daten / "dateien" / sitzung

        def lauf(a: Assistant):
            a.dienst_chat.ueberlastet = False
            a.datei_sink = lambda art, name, inhalt: dateien.erzeuge(art, name, inhalt, ordner)
            antwort = dialog.antworte(a, self.who, frage, self.katalog, web=False, verlauf=a.dienst_verlauf, frist=self.frist_s, auswahl=auswahl)
            return antwort, a.dienst_chat.ueberlastet

        belegt = {"fehler": "Alle Plätze sind gerade belegt. Bitte in einigen Sekunden noch einmal senden.", "wiederholen_in_s": 5}
        try:
            ans, ueberlastet = self.registry.mit_sitzung(self.mandant, sitzung, self.who, lauf)
        except Overloaded:
            return 503, belegt
        except (OSError, TimeoutError):
            return 503, {"fehler": "Das Sprachmodell antwortet gerade nicht. Es wurde nichts ausgeführt."}
        if ans.status == "unavailable" and ueberlastet:
            return 503, belegt
        if ans.status == "unavailable":
            return 503, {"fehler": "Das Sprachmodell antwortet gerade nicht. Es wurde nichts ausgeführt. Bitte noch einmal versuchen."}
        return 200, {"text": ans.text, "status": ans.status, "quellen": ans.sources, "modus": ans.trace.get("modus"), "weg_regel": ans.trace.get("weg_regel"), "sekunden": round(time.monotonic() - t0, 2),
                     "dateien": [{"name": f["name"]} for f in (ans.trace.get("dateien") or [])]}

    def datei(self, sitzung: str, name: str) -> Path | None:
        if not self.kenne(sitzung) or not DATEINAME.fullmatch(name):
            return None
        p = self.daten / "dateien" / sitzung / name
        return p if p.is_file() else None

    def gesundheit(self) -> tuple[int, dict]:
        modell = bool(self.server.slot_ids())  # der Dienst öffnet selbst keine Verbindung: der Modellserver wird über den Client des Modells (llm.py, nur Loopback) gefragt
        z = {"modell": modell, "sitzungen": self.registry.count(), **self.broker.status()}
        return (200 if modell else 503), z


def handler(dienst: Dienst):
    seite = SEITE.read_bytes() if SEITE.is_file() else b"<!doctype html><title>Vyvy</title>"

    class H(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *a):  # nie Inhalt, nie Abfrage (Zero-Retention): siehe _protokoll
            pass

        def _protokoll(self, status: int, t0: float) -> None:
            pfad = self.path.split("?", 1)[0]
            pfad = re.sub(r"^(/v1/datei/).*$", r"\1<name>", pfad)
            print(f"{self.command} {pfad} {status} {time.monotonic() - t0:.2f}s", file=sys.stderr, flush=True)

        def _senden(self, status: int, doc, t0: float, typ: str = "application/json", extra: dict | None = None) -> None:
            raw = doc if isinstance(doc, bytes) else json.dumps(doc, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", typ + ("; charset=utf-8" if typ.startswith("text/") or typ == "application/json" else ""))
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(raw)
            self._protokoll(status, t0)

        def _erlaubt(self) -> bool:
            if not dienst.token:
                return True
            kopf = self.headers.get("Authorization", "")
            return kopf.startswith("Bearer ") and hmac.compare_digest(kopf[7:].encode(), dienst.token.encode())

        def _koerper(self) -> dict | None:
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return None
            if n < 0 or n > MAX_BODY:
                return None
            try:
                doc = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return None
            return doc if isinstance(doc, dict) else None

        def do_GET(self):
            t0 = time.monotonic()
            pfad = self.path.split("?", 1)[0]
            if pfad == "/":
                return self._senden(200, seite, t0, "text/html")
            if pfad == "/health":
                code, z = dienst.gesundheit()
                return self._senden(code, z, t0)
            if pfad.startswith("/v1/datei/"):
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                p = dienst.datei(self.headers.get(SITZUNG_KOPF, ""), pfad[len("/v1/datei/"):])
                if p is None:
                    return self._senden(404, {"fehler": "Datei nicht gefunden"}, t0)
                return self._senden(200, p.read_bytes(), t0, "application/octet-stream", {"Content-Disposition": f'attachment; filename="{p.name}"'})
            self._senden(404, {"fehler": "Nicht gefunden"}, t0)

        def do_POST(self):
            t0 = time.monotonic()
            pfad = self.path.split("?", 1)[0]
            if not pfad.startswith("/v1/"):
                return self._senden(404, {"fehler": "Nicht gefunden"}, t0)
            if not self._erlaubt():
                return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
            doc = self._koerper()
            if doc is None:
                return self._senden(400, {"fehler": "Die Anfrage ist kein gültiges JSON-Objekt oder zu groß."}, t0)
            if pfad == "/v1/sitzung":
                return self._senden(200, {"sitzung": dienst.neue_sitzung()}, t0)
            if pfad == "/v1/antwort":
                frage, auswahl = doc.get("frage"), doc.get("auswahl", "")
                if not isinstance(frage, str) or not frage.strip() or len(frage) > MAX_FRAGE or not isinstance(auswahl, str) or len(auswahl) > MAX_AUSWAHL:
                    return self._senden(400, {"fehler": f"Die Frage fehlt oder ist länger als {MAX_FRAGE} Zeichen."}, t0)
                code, antwort = dienst.antworten(self.headers.get(SITZUNG_KOPF, ""), frage, auswahl)
                return self._senden(code, antwort, t0, extra={"Retry-After": antwort["wiederholen_in_s"]} if "wiederholen_in_s" in antwort else None)
            self._senden(404, {"fehler": "Nicht gefunden"}, t0)

        def do_DELETE(self):
            t0 = time.monotonic()
            if self.path.split("?", 1)[0] != "/v1/sitzung":
                return self._senden(404, {"fehler": "Nicht gefunden"}, t0)
            if not self._erlaubt():
                return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
            sitzung = self.headers.get(SITZUNG_KOPF, "")
            if not dienst.kenne(sitzung):
                return self._senden(404, {"fehler": "Sitzung unbekannt"}, t0)
            self._senden(200, {"geloescht": dienst.schliessen(sitzung)}, t0)

    return H


def baue(dienst: Dienst, host: str, port: int) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), handler(dienst))
    httpd.daemon_threads = True
    return httpd


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Vyvy-Dienst: Seite und Schnittstelle für einen laufenden Modellserver")
    ap.add_argument("--server-url", default=os.environ.get("VYVY_SERVER_URL", "http://127.0.0.1:8080"), help="der Modellserver auf diesem Rechner (nur Loopback)")
    ap.add_argument("--pack", default="qwen3.5-4b", help="Name des Modellpakets in core/model_packs.json (Vorlagenparameter)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--daten", type=Path, default=Path(os.environ.get("VYVY_DATEN", "/tmp/vyvy-daten")))
    ap.add_argument("--mandant", default="live")
    ap.add_argument("--max-sitzungen", type=int, default=50)
    ap.add_argument("--warten", type=float, default=8.0, help="Sekunden, die eine Anfrage auf einen freien Slot wartet, bevor „alle Plätze belegt“ kommt")
    ap.add_argument("--frist", type=float, default=120.0, help="Sekunden, die eine Antwort höchstens dauern darf (auf einer CPU mit kleinem Modell länger wählen)")
    ap.add_argument("--rate", type=float, default=20.0, help="Anfragen je Minute und Sitzung")
    ap.add_argument("--ohne-token", action="store_true", help="auf einer Nicht-Loopback-Adresse ohne Token starten (nur hinter einem angemeldeten Zugang)")
    ap.add_argument("--server-befehl", default="", help="(nur Prüfung) die Zeile, mit der der Modellserver gestartet wurde; ohne die Pflicht-Flags startet der Dienst nicht")
    a = ap.parse_args(argv)
    token = os.environ.get("VYVY_DIENST_TOKEN", "")
    if a.host not in LOOPBACK and not token and not a.ohne_token:
        print("Der Dienst hört nicht nur auf der Loopback-Adresse: VYVY_DIENST_TOKEN setzen oder --ohne-token (nur hinter einem angemeldeten Zugang).", file=sys.stderr)
        return 2
    if a.server_befehl and (fehlt := flags_missing(a.server_befehl.split())):
        print(f"Der Modellserver läuft ohne die Pflicht-Flags der Isolation: {fehlt}", file=sys.stderr)
        return 2
    server = LlamaServer.for_pack(model_pack.load()[a.pack], a.server_url, timeout=300)
    dienst = Dienst(server, a.daten, mandant=a.mandant, max_sitzungen=a.max_sitzungen, warten_s=a.warten, frist_s=a.frist, rate_je_minute=a.rate, token=token)
    httpd = baue(dienst, a.host, a.port)

    def ende(*_):
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, ende)
    signal.signal(signal.SIGINT, ende)
    print(f"Vyvy-Dienst auf http://{a.host}:{httpd.server_address[1]}  (Modellserver {server.url}, {dienst.broker.status()['slots']} Slots)", file=sys.stderr, flush=True)
    try:
        httpd.serve_forever()
    finally:
        dienst.beenden()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
