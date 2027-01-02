"""Erststart im Fenster statt in der Konsole: Eine Seite auf diesem Rechner zeigt, was einmalig fehlt, lädt es erst nach einem Klick (fortsetzbar, mit Prüfsumme) oder liest es aus einem Ordner bzw. von einem USB-Stick ein,
und leitet zu Vyvy weiter, sobald Vyvy läuft. Geladen wird nur, was core/lieferumfang.json und core/ordner_einbetter.json festlegen; ohne Klick geschieht keine Verbindung nach außen.

Die Seite hört nur auf diesem Rechner und verlangt für jeden Aufruf ein Kennwort, das bei jedem Start neu entsteht und nur in der geöffneten Adresse steht."""
from __future__ import annotations

import hmac
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import ordnerwahl, paketstart
from .dienst import inhaltsregel

SEITE = Path(__file__).resolve().parent / "web" / "einrichtung.html"
KOPF = "X-Vyvy-Einrichtung"
LEERLAUF_S = 900.0  # so lange ohne geöffnete Seite, solange nichts läuft: Vyvy beendet sich, statt unsichtbar zu warten
EINLESEN_TIEFE, EINLESEN_HOECHSTENS = 3, 4000


class _Abgebrochen(Exception):
    pass


def groesse(n: int) -> str:
    """Wie auf der Seite: „2,7 GB“, „195 MB“."""
    return f"{n / 1e9:.1f}".replace(".", ",") + " GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


class Einrichtung:
    def __init__(self, basis: Path, hole=paketstart.laden) -> None:
        self.basis, self._hole = Path(basis), hole
        self.ordner = self.basis / "modell"
        self.token = secrets.token_urlsafe(24)
        self.abbruch, self.bereit, self.ende = threading.Event(), threading.Event(), threading.Event()
        self._sperre = threading.Lock()
        self._faden: threading.Thread | None = None
        self.phase, self.meldung, self.url = "fragen", "", ""
        self.fortschritt: dict[str, int] = {}
        self._verlauf: list[tuple[float, int]] = []
        self.gesehen = time.monotonic()
        self.suche = self._gemerkt()

    # ---- was fehlt ----
    def _gemerkt(self) -> bool | None:
        merk = self.basis / "suche.txt"
        return merk.read_text(encoding="utf-8").strip() == "ja" if merk.is_file() else None

    def _merke(self, suche: bool) -> None:
        self.basis.mkdir(parents=True, exist_ok=True)
        (self.basis / "suche.txt").write_text("ja" if suche else "nein", encoding="utf-8")
        self.suche = suche

    def teile(self, suche: bool | None = None) -> list[dict]:
        """Die Dateien, die dieser Rechner braucht, mit Herkunft; `da` heißt: vorhanden und geprüft."""
        suche = self.suche is not False if suche is None else suche
        m = paketstart.modellangaben()
        aus = [{"id": "sprache", "name": "Sprachmodell", "datei": m["datei"], "bytes": m["bytes"], "sha256": m["sha256"], "url": paketstart.adresse(m), "lizenz": m["lizenz"],
                "ziel": self.ordner / m["datei"], "da": paketstart.stimmt(self.ordner / m["datei"], m)}]
        if suche and paketstart.rezeptdatei().is_file():
            k = paketstart.einbetter_angaben()
            o = {**k["original"], "repo": k["repo"], "revision": k["revision"]}
            fertig, quelle = paketstart.stimmt(self.ordner / k["datei"], k), self.ordner / "original" / o["datei"]
            aus.append({"id": "suche", "name": "Ordnersuche", "datei": o["datei"], "bytes": o["bytes"], "sha256": o["sha256"], "url": paketstart.adresse(o), "lizenz": k["lizenz"],
                        "ziel": quelle, "da": fertig or paketstart.stimmt(quelle, o)})
        return aus

    def etwas_fehlt(self) -> bool:
        return any(not t["da"] for t in self.teile()) or self.suche is None and paketstart.rezeptdatei().is_file()

    # ---- Arbeit ----
    def _starte(self, arbeit, *angaben) -> bool:
        with self._sperre:
            if self._faden is not None and self._faden.is_alive():
                return False
            self.abbruch.clear()
            self.meldung = ""
            self._faden = threading.Thread(target=self._sicher, args=(arbeit, angaben), daemon=True)
            self._faden.start()
            return True

    def _sicher(self, arbeit, angaben) -> None:
        try:
            arbeit(*angaben)
        except _Abgebrochen:
            self.phase, self.meldung = "fragen", "Angehalten. Das bisher Geladene bleibt liegen; beim nächsten Mal geht es dort weiter."
        except paketstart.Abbruch as e:
            self.phase, self.meldung = "fragen", str(e)
        except OSError as e:
            self.phase, self.meldung = "fragen", "Das hat nicht geklappt: Die Verbindung oder die Festplatte hat nicht mitgemacht. Bitte noch einmal versuchen." if not getattr(e, "filename", None) else f"Auf eine Datei kann nicht zugegriffen werden: {Path(e.filename).name}"

    def _platz_pruefen(self, fehlend: list[dict]) -> None:
        self.ordner.mkdir(parents=True, exist_ok=True)
        noetig = sum(t["bytes"] for t in fehlend) + (250_000_000 if any(t["id"] == "suche" for t in fehlend) else 0)
        if (frei := shutil.disk_usage(self.ordner).free) < noetig:
            raise paketstart.Abbruch(f"Auf der Festplatte ist zu wenig Platz: Nötig sind {groesse(noetig)}, frei sind {groesse(frei)}.")

    def laden(self, suche: bool) -> bool:
        self._merke(suche)
        return self._starte(self._laden, suche)

    def _laden(self, suche: bool) -> None:
        fehlend = [t for t in self.teile(suche) if not t["da"]]
        self._platz_pruefen(fehlend)
        self.phase = "laden"
        self._verlauf = []
        for t in fehlend:
            t["ziel"].parent.mkdir(parents=True, exist_ok=True)
            if t["ziel"].exists():
                raise paketstart.Abbruch(f"Die Datei {t['ziel'].name} ist beschädigt. Bitte löschen Sie sie unter {t['ziel'].parent} und versuchen Sie es noch einmal.")
            teil = t["ziel"].with_name(t["ziel"].name + ".teil")

            def je_block(da: int, kennung=t["id"]) -> None:
                if self.abbruch.is_set():
                    raise _Abgebrochen
                self._stand(kennung, da)

            je_block(teil.stat().st_size if teil.is_file() else 0)
            if not (teil.is_file() and teil.stat().st_size == t["bytes"]):
                self._hole(t["url"], teil, t["bytes"], lambda _: None, je_block=je_block)
            self._uebernimm(t, teil)
        self._fertig()

    def einlesen(self, pfad: str, suche: bool) -> bool:
        quelle = Path(pfad.strip().strip('"')).expanduser()
        if not quelle.is_absolute() or not quelle.is_dir():
            self.meldung = "Diesen Ordner gibt es nicht. Bitte den vollständigen Pfad angeben, zum Beispiel E:\\Vyvy."
            return False
        self._merke(suche)
        return self._starte(self._einlesen, quelle, suche)

    def _einlesen(self, quelle: Path, suche: bool) -> None:
        fehlend = [t for t in self.teile(suche) if not t["da"]]
        self._platz_pruefen(fehlend)
        self.phase = "einlesen"
        groessen: dict[int, list[Path]] = {}
        gesehen = 0
        for wurzel, unter, dateien in os.walk(quelle):
            if len(Path(wurzel).relative_to(quelle).parts) >= EINLESEN_TIEFE - 1:
                unter.clear()
            for name in dateien:
                gesehen += 1
                if gesehen > EINLESEN_HOECHSTENS:
                    break
                p = Path(wurzel) / name
                try:
                    groessen.setdefault(p.stat().st_size, []).append(p)
                except OSError:
                    continue
            if gesehen > EINLESEN_HOECHSTENS:
                break
        fehlt = []
        for t in fehlend:
            treffer = False
            for kandidat in groessen.get(t["bytes"], []):
                t["ziel"].parent.mkdir(parents=True, exist_ok=True)
                teil = t["ziel"].with_name(t["ziel"].name + ".teil")
                with kandidat.open("rb") as von, teil.open("wb") as nach:
                    da = 0
                    while block := von.read(paketstart.BLOCK):
                        if self.abbruch.is_set():
                            raise _Abgebrochen
                        nach.write(block)
                        da += len(block)
                        self._stand(t["id"], da)
                if paketstart.pruefsumme(teil) == t["sha256"]:
                    self._uebernimm(t, teil, geprueft=True)
                    treffer = True
                    break
                teil.unlink()
            if not treffer:
                fehlt.append(f"{t['datei']} ({groesse(t['bytes'])})")
        if fehlt:
            raise paketstart.Abbruch("In diesem Ordner fehlt noch: " + ", ".join(fehlt) + ".")
        self._fertig()

    def _uebernimm(self, t: dict, teil: Path, geprueft: bool = False) -> None:
        davor, self.phase = self.phase, "pruefen"
        if not geprueft and (teil.stat().st_size != t["bytes"] or paketstart.pruefsumme(teil) != t["sha256"]):
            teil.unlink()
            raise paketstart.Abbruch(f"{t['name']}: Die Datei hat nicht die festgelegte Prüfsumme und wurde gelöscht. Bitte noch einmal versuchen.")
        os.replace(teil, t["ziel"])
        paketstart.stimmt(t["ziel"], t)
        self._stand(t["id"], t["bytes"])
        self.phase = davor

    def _fertig(self) -> None:
        self.phase = "starten"
        self.bereit.set()

    def _stand(self, kennung: str, da: int) -> None:
        self.fortschritt[kennung] = da
        jetzt = time.monotonic()
        self._verlauf = [(t, n) for t, n in self._verlauf if jetzt - t < 20.0] + [(jetzt, sum(self.fortschritt.values()))]

    def status(self) -> dict:
        teile = self.teile()
        gesamt = sum(t["bytes"] for t in teile)
        da = sum(t["bytes"] if t["da"] else min(self.fortschritt.get(t["id"], 0), t["bytes"]) for t in teile)
        rest = None
        if self.phase == "laden" and len(self._verlauf) > 1 and (dauer := self._verlauf[-1][0] - self._verlauf[0][0]) > 2 and (menge := self._verlauf[-1][1] - self._verlauf[0][1]) > 0:
            rest = int((gesamt - da) / (menge / dauer))
        return {"phase": self.phase, "meldung": self.meldung, "url": self.url, "gesamt": gesamt, "da": da, "rest_s": rest, "suche": self.suche is not False,
                "suche_moeglich": paketstart.rezeptdatei().is_file(), "ordnerdialog": ordnerwahl.befehl() is not None,
                "teile": [{k: t[k] for k in ("id", "name", "datei", "bytes", "lizenz", "url", "da")} for t in self.teile(True)]}


def _handler(e: Einrichtung):
    seite = SEITE.read_bytes()
    regel = inhaltsregel(seite)

    class H(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *a):
            pass

        def _senden(self, code: int, doc, typ: str = "application/json") -> None:
            raw = doc if isinstance(doc, bytes) else json.dumps(doc, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", typ + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", regel)
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(raw)

        def _darf(self) -> bool:
            """Nur unter eigenem Namen (kein fremder Rechnername, der auf diesen zeigt) und nur mit dem Kennwort dieses Starts."""
            port = self.server.server_address[1]
            eigene = {f"127.0.0.1:{port}", f"localhost:{port}"}
            herkunft = self.headers.get("Origin")
            if self.headers.get("Host") not in eigene or herkunft is not None and urllib.parse.urlsplit(herkunft).netloc not in eigene:
                return False
            frage = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("s", [""])[0]
            gegeben = self.headers.get(KOPF) or (frage if self.command == "GET" else "")
            return hmac.compare_digest(gegeben.encode(), e.token.encode())

        def do_GET(self):
            pfad = urllib.parse.urlsplit(self.path).path
            if pfad == "/health":
                return self._senden(200, {"vyvy": "einrichtung"})
            if not self._darf():
                return self._senden(403, {"fehler": "Bitte Vyvy über das Startmenü öffnen."})
            if pfad == "/":
                return self._senden(200, seite, "text/html")
            if pfad == "/stand":
                e.gesehen = time.monotonic()
                return self._senden(200, e.status())
            self._senden(404, {"fehler": "Nicht gefunden"})

        def do_POST(self):
            if not self._darf():
                return self._senden(403, {"fehler": "Bitte Vyvy über das Startmenü öffnen."})
            pfad = urllib.parse.urlsplit(self.path).path
            try:
                n = int(self.headers.get("Content-Length", "0"))
                doc = json.loads(self.rfile.read(n) or b"{}") if 0 <= n <= 4096 else None
            except ValueError:
                doc = None
            if not isinstance(doc, dict):
                return self._senden(400, {"fehler": "Ungültige Anfrage."})
            e.gesehen = time.monotonic()
            suche = doc.get("suche") is not False
            if pfad == "/laden":
                e.laden(suche)
            elif pfad == "/einlesen" and isinstance(doc.get("pfad"), str) and len(doc["pfad"]) <= 1000 and "\0" not in doc["pfad"]:
                e.einlesen(doc["pfad"], suche)
            elif pfad == "/abbrechen":
                e.abbruch.set()
            elif pfad == "/beenden":
                e.abbruch.set()
                e.ende.set()
            elif pfad == "/ordner-waehlen" and (aufruf := ordnerwahl.befehl()) is not None:
                try:
                    return self._senden(200, {"pfad": ordnerwahl.waehle(aufruf)})
                except (OSError, subprocess.SubprocessError):
                    return self._senden(503, {"fehler": "Der Ordnerdialog ließ sich nicht öffnen. Bitte den Pfad eintragen."})
            else:
                return self._senden(404, {"fehler": "Nicht gefunden"})
            self._senden(200, e.status())

    return H


def oeffne(e: Einrichtung, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """Startet die Seite; die Adresse enthält das Kennwort dieses Starts."""
    httpd = ThreadingHTTPServer(("127.0.0.1", port), _handler(e))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/?s={e.token}"


def warte(e: Einrichtung, uhr=time.monotonic, takt: float = 0.5) -> bool:
    """Wartet, bis alles da ist (True) oder die Person beendet bzw. die Seite lange geschlossen ist (False)."""
    while not e.bereit.is_set():
        if e.ende.is_set() or (e.phase == "fragen" and uhr() - e.gesehen > LEERLAUF_S):
            return False
        e.bereit.wait(takt)
    return True
