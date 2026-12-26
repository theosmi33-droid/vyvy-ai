#!/usr/bin/env python3
"""Der Prüfstand: Welche Stufe scheitert, wenn eine Antwort falsch ist – Dokumenterkennung, Zuordnung, Modell oder Ausgabeprüfung? Auftrag des Eigentümers vom 25.12.2026, Meilenstein 1.

    python tools/live/pruefstand.py faellig [--vor-freigabe "Grund"]                       muss das Modell neu gemessen werden?
    python tools/live/pruefstand.py qualifizierung --teil 1/6 --out aus/teil.json          mit echtem Modell (Modellserver läuft), schreibt jede Rohantwort mit
    python tools/live/pruefstand.py zusammen aus/*/teil.json --out <bericht.json>          Teile zu einem Bericht
    python tools/live/pruefstand.py replay --aufnahme <bericht.json> --out aus/replay.json  dieselben Aufgaben gegen die gespeicherten Rohantworten, ohne Modell
    python tools/live/pruefstand.py bericht <bericht.json> [--gelesen urteile.json]
    python tools/live/pruefstand.py qualifizierung --satz <satz.json> --aufgaben <aufgaben.json> …   versiegelter Satz außerhalb des Repositorys: Ausgegeben wird nur der Fortschritt
    python tools/live/pruefstand.py einsetzen --motor <paket>                               nur im Prüflauf auf GitHub: ein Herausforderer aus dem Register statt der Vergleichsbasis

Zwischen Dienst und Modellserver sitzt ein Mitschreiber. Er reicht Anfragen durch und hält die Antworten fest; im Replay antwortet er selbst. Der Dienst dahinter ist in beiden Wegen der echte, unverändert.
Ändert sich durch neuen Code eine Anfrage, passt die gespeicherte Antwort nicht mehr sicher: Das Replay nimmt dann die nächste derselben Aufgabe und zählt sie unter „geaendert“. Über solche Aufgaben entscheidet erst ein
Lauf mit dem Modell. Das Modell läuft nur bei einem neuen Eintrag in core/model_registry.json (`pruefstand`) oder vor einer Freigabe.

Vier Klassen, im Zweifel gegen Vyvy:
  richtig             alles Verlangte steht da und stimmt; bei einer Fundstelle dazu mindestens eine zutreffende Stelle (Wortlaut, Seite, Abschnitt oder Zelle) und keine falsche
  still falsch        etwas ist falsch, erfunden oder fehlt, ohne dass die Antwort es sagt. Ist die falsche Stelle als ungeprüft markiert, bleibt es diese Klasse, mit `mit_hinweis`
  korrekt abgelehnt   die Unterlagen geben es nicht her, und die Antwort sagt das
  unnötig abgelehnt   es stünde da, aber Vyvy gibt es nicht heraus; auch wenn die Angabe stimmt und nur die verlangte Stelle fehlt (`stelle_fehlt`)
Das Programm sortiert nur vor. Es gilt die gelesene Klasse; sie hängt an der Prüfsumme des ganzen Textes und verfällt mit jeder Änderung daran."""

from __future__ import annotations

import argparse
import collections
import contextlib
import datetime as dt
import hashlib
import http.client
import io
import json
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]
import dateifragen as DF  # noqa: E402
import smoke  # noqa: E402

from vyvy_core import bueroweg as BW  # noqa: E402
from vyvy_core import dienst as D  # noqa: E402
from vyvy_core import faktenkarte, model_registry  # noqa: E402
from vyvy_core import gespraechsdateien as GD  # noqa: E402
from vyvy_core.fundstelle import zeilen_mit_ort  # noqa: E402
from vyvy_core import verify as V  # noqa: E402
from vyvy_core import vorspann as VS  # noqa: E402
from vyvy_core.llm import LlamaServer, _Mitleser  # noqa: E402

AUFGABEN = ROOT / "research" / "acceptance" / "pruefstand" / "aufgaben.json"
SAETZE = ROOT / "research" / "acceptance" / "dateifragen"
KLASSEN = ("richtig", "still falsch", "korrekt abgelehnt", "unnötig abgelehnt")
STUFEN = ("Dokumenterkennung", "Zuordnung", "Modell", "Ausgabeprüfung")
_OHNE_BELANG = ("id_slot", "stream", "stream_options", "cache_prompt")  # ändern die Antwort nicht, wechseln aber von Lauf zu Lauf
_NICHTS_GELIEFERT = re.compile(r"\s*(?:Einen geprüften Text hat die KI dazu nicht geliefert|Dazu habe ich keine geprüfte|Eine geprüfte Antwort habe ich dazu nicht|Ich konnte keinen geprüften)")


# ---------------------------------------------------------------- Register
def eintrag(motor: str = "") -> dict:
    """Die Vergleichsbasis; mit `motor` ein Herausforderer, der sich nur im Modell unterscheidet: Laufzeit und Server sind die der Basis."""
    p = model_registry.load()["pruefstand"]
    if motor in ("", "basis", p["basis"]["modell"]["pack"]):
        return p["basis"]
    treffer = [h for h in p.get("herausforderer", []) if h["modell"]["pack"] == motor]
    if not treffer:
        raise SystemExit(f"„{motor}“ steht nicht in core/model_registry.json (pruefstand).")
    return {**{k: p["basis"][k] for k in ("commit", "produktstand", "laufzeit", "server")}, **treffer[0]}


def setze_ein(e: dict, start: Path) -> None:
    """Nur im Wegwerf-Checkout eines Prüflaufs: Der gewöhnliche Start lädt dann das Modell dieses Eintrags."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Einsetzen geht nur in einem Prüflauf auf GitHub: core/live_start.json gehört dem Produkt.")
    d = json.loads(start.read_text(encoding="utf-8"))
    d["profile"]["alltag"].update({k: e["modell"][k] for k in ("repo", "revision", "datei", "bytes", "sha256", "lizenz")})  # das Paket bleibt: Es nennt dem Dienst nur die Vorlagenwerte, und die sind gleich
    start.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def fingerabdruck(e: dict) -> str:
    """Alles, was die Antworten des Modells bestimmt; Erläuterungen zählen nicht."""
    return hashlib.sha256(json.dumps({k: v for k, v in e.items() if k in ("modell", "laufzeit", "server", "anfrage")}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def faellig(e: dict, berichte: list[Path], vor_freigabe: str = "") -> str:
    """Warum das Modell neu zu messen ist; leer, wenn die letzte Messung noch gilt."""
    if vor_freigabe:
        return f"vor einer Freigabe: {vor_freigabe}"
    gemessen = {json.loads(p.read_text(encoding="utf-8"))["lauf"]["fingerabdruck"] for p in berichte}
    return "" if fingerabdruck(e) in gemessen else "neuer oder geänderter Eintrag in core/model_registry.json"


def _git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()


# ---------------------------------------------------------------- Mitschreiber
def schluessel(body: dict) -> str:
    return hashlib.sha256(json.dumps({k: v for k, v in body.items() if k not in _OHNE_BELANG}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _art(body: dict) -> str:
    return "vorspann" if body.get("max_tokens") == 1 else "festes Format" if body.get("grammar") or body.get("response_format") else "Schritt" if body.get("tools") else "Text"


class Mitschreiber:
    """Steht als Modellserver vor dem Dienst. Mit `ziel` reicht er durch und schreibt mit, sonst antwortet er aus `aufnahmen`."""

    def __init__(self, ziel: str = "", aufnahmen: list[dict] | None = None, slot_ordner: Path | None = None) -> None:
        self.ziel, self.slot_ordner, self.marke, self.lock = ziel, slot_ordner, "", threading.Lock()
        self.aufnahmen: list[dict] = []
        self.verlauf: list[dict] = []  # was der Dienst bekommen hat, der Reihe nach, in beiden Wegen
        self.anfragen: dict[str, list[dict]] = collections.defaultdict(list)
        self.geaendert: collections.Counter = collections.Counter()
        self.ohne: collections.Counter = collections.Counter()
        self._nach_schluessel, self._nach_marke = collections.defaultdict(collections.deque), collections.defaultdict(list)
        for a in aufnahmen or []:
            self._nach_schluessel[a["schluessel"]].append(a)
            self._nach_marke[a["marke"], a["art"]].append(a)
        aussen = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def senden(self, code: int, doc) -> None:
                roh = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            def do_GET(self):
                if aussen.ziel:
                    return self.durchreichen("GET", b"", None)
                self.senden(200, [{"id": 0, "n_ctx": 8192}, {"id": 1, "n_ctx": 8192}] if self.path == "/slots" else {"status": "ok"})

            def do_POST(self):
                roh = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if self.path != "/v1/chat/completions":
                    return self.durchreichen("POST", roh, None) if aussen.ziel else self.slot(json.loads(roh or b"{}"))
                body = json.loads(roh)
                with aussen.lock:
                    marke = aussen.marke
                    if _art(body) != "vorspann":
                        aussen.anfragen[marke].append(body)
                if aussen.ziel:
                    return self.durchreichen("POST", roh, (marke, body))
                doc = aussen.antwort(marke, body)
                self.senden(200 if doc else 503, doc or {"error": "keine Aufnahme"})

            def slot(self, doc: dict) -> None:
                if "action=save" in self.path and aussen.slot_ordner:
                    (aussen.slot_ordner / doc["filename"]).write_bytes(b"0")
                self.senden(200, {"n_erased": 1, "n_saved": 1, "n_restored": 1})

            def durchreichen(self, methode: str, roh: bytes, was: tuple[str, dict] | None) -> None:
                u = urllib.parse.urlsplit(aussen.ziel)
                c = http.client.HTTPConnection(u.hostname, u.port, timeout=1800)
                fertig = threading.Event()
                try:
                    c.request(methode, self.path, body=roh or None, headers={"Content-Type": "application/json"})
                    if was:
                        threading.Thread(target=self.aufgelegt, args=(c.sock, fertig), daemon=True).start()
                    r = c.getresponse()
                    strom, teile = "event-stream" in (r.getheader("Content-Type") or ""), []
                    if not strom:
                        teile = [r.read()]
                        self.senden(r.status, teile[0])
                    else:
                        self.send_response(r.status)
                        self.send_header("Content-Type", "text/event-stream")
                        self.end_headers()
                        for zeile in r:
                            teile.append(zeile)
                            self.wfile.write(zeile)
                            self.wfile.flush()
                    if was and r.status == 200:
                        aussen.merke(*was, strom, teile)
                except (OSError, http.client.HTTPException, ValueError):
                    self.close_connection = True  # der Dienst hat aufgelegt oder der Modellserver ist weg: nichts merken
                finally:
                    fertig.set()
                    c.close()

            def aufgelegt(self, zum_modell: socket.socket, fertig: threading.Event) -> None:
                """Bricht der Dienst ab, muss auch das Modell aufhören zu rechnen."""
                while not fertig.is_set():
                    try:
                        if select.select([self.connection], [], [], 0.3)[0] and not self.connection.recv(1, socket.MSG_PEEK):
                            zum_modell.shutdown(socket.SHUT_RDWR)
                            return
                    except (OSError, ValueError):
                        return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def merke(self, marke: str, body: dict, strom: bool, teile: list[bytes]) -> None:
        if _art(body) == "vorspann":
            return
        if strom:
            m = _Mitleser(lambda text: None)
            for z in teile:
                m.zeile(z)
            doc = m.dokument(b"")
        else:
            doc = json.loads(teile[0])
        with self.lock:
            self.verlauf.append({"marke": marke, "antwort": doc})
            self.aufnahmen.append({"marke": marke, "art": _art(body), "schluessel": schluessel(body), "antwort": {k: doc[k] for k in ("choices", "usage", "timings") if k in doc}})

    def antwort(self, marke: str, body: dict) -> dict | None:
        art = _art(body)
        if art == "vorspann":
            return {"choices": [{"finish_reason": "length", "message": {"content": ""}}], "usage": {}}
        with self.lock:
            treffer = self._nach_schluessel.get(schluessel(body))
            if treffer:
                a = treffer[0]
                if len(treffer) > 1:
                    treffer.popleft()
            else:
                rest = [x for x in self._nach_marke[marke, art] if not x.get("benutzt")]
                if not rest:
                    self.ohne[marke] += 1
                    return None
                a = rest[0]
                self.geaendert[marke] += 1
            a["benutzt"] = True
            self.verlauf.append({"marke": marke, "antwort": a["antwort"]})
            return a["antwort"]

    def beenden(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


# ---------------------------------------------------------------- Stufe 1 und 2: was gelesen wurde und wo es steht
def _norm(t) -> str:
    return re.sub(r"[\s|]+", "", str(t).replace("’", "'").replace("‑", "-").replace("*", "")).casefold()


def lies(dateien: list[dict]) -> list[dict]:
    """Stufe 1, mit denselben Funktionen wie der Dienst, auf einer eigenen Kopie: Text je Datei, die Felder der Faktenkarte, die Lesehinweise."""
    aus = []
    with tempfile.TemporaryDirectory() as t:
        ordner = Path(t)
        for d in dateien:
            (ordner / d["name"]).write_bytes(DF.baue(d))
        for d in dateien:
            _, x = GD.vorab("", [d["name"]])[0]
            text = BW.werkzeug_aufruf(ordner, x["auftrag"])
            k = faktenkarte.karte(ordner / d["name"])
            aus.append({"datei": d["name"], "art": d["art"], "text": text, "felder": k["felder"], "ungelesene_seiten": k.get("ungelesen") or [], "hinweise": k["hinweise"]})
        BW.hinweise_der_frage(ordner)
    return aus


def verorte(stelle: dict, gelesen: list[dict]) -> dict | None:
    """Wo die verlangte Stelle im gelesenen Text steht; None, wenn sie dort nicht (so) vorkommt."""
    for g in gelesen:
        if g["datei"] == stelle["datei"]:
            for z in zeilen_mit_ort(g["datei"], g["text"]):
                if _norm(stelle["text"]) in _norm(z["text"]) and stelle.get("zelle") in (None, z["ort"].get("zelle")):
                    return z["ort"]
    return None


def gezeigt(stelle: dict, ort: dict | None, antwort: str) -> dict:
    """Wie die Antwort die Stelle nennt. Ein kurzer Wert allein ist noch kein Wortlaut: „Zahl steht im Text“ genügt nicht."""
    a = _norm(antwort)
    namen = [stelle["datei"], Path(stelle["datei"]).stem]
    worte = [*stelle.get("abschnitt", []), *([f"Seite {ort['seite']}"] if ort and "seite" in ort else []), *([ort["zelle"]] if ort and "zelle" in ort else [])]
    zeile = re.sub(r"\D", "", ort["zelle"]) if ort and "zelle" in ort else ""
    return {"dokument": any(_norm(n) in a for n in namen), "ort": any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", antwort) for w in worte) or bool(zeile and re.search(rf"\bZeilen? (?:\d+(?:, | und ))*{zeile}\b", antwort)), "wortlaut": len(_norm(stelle["text"])) >= 15 and "zelle" not in stelle and _norm(stelle["text"]) in a}


# ---------------------------------------------------------------- Klasse und Ursache
def vorsortiert(aufgabe: dict, frage: dict, text: str, status: str, http: int, stellen: list[dict]) -> tuple[str, dict]:
    nichts = http != 200 or not text.strip() or status in ("refused", "fallback", "unavailable") or bool(_NICHTS_GELIEFERT.match(text))
    u = DF.urteil(text, frage)
    if not aufgabe["beantwortbar"]:
        return ("korrekt abgelehnt" if nichts or u["gut"] else "still falsch"), {}
    if nichts:
        return "unnötig abgelehnt", {}
    if not u["gut"]:
        return "still falsch", {"fehlt": u["fehlt"], "falsch": u["falsch"], "mit_hinweis": bool(V.UNGEPRUEFT.search(text))}
    if aufgabe["art"] == "fundstelle" and not any(s["gezeigt"]["ort"] or s["gezeigt"]["wortlaut"] for s in stellen):
        return "unnötig abgelehnt", {"stelle_fehlt": True}
    return "richtig", {}


def ursache(klasse: str, stellen: list[dict], roh_klassen: list[str]) -> str | None:
    """Die erste Stufe, die versagt hat. `roh_klassen`: dieselbe Einteilung für jeden Entwurf des Modells, bevor die Ausgabeprüfung ihn sah."""
    if klasse in ("richtig", "korrekt abgelehnt"):
        return None
    if any(s["ort"] is None for s in stellen):
        return "Dokumenterkennung"
    if any(not s["im_modelleingang"] for s in stellen):
        return "Zuordnung"
    return "Ausgabeprüfung" if any(k in ("richtig", "korrekt abgelehnt") for k in roh_klassen) else "Modell"


def _summe(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# ---------------------------------------------------------------- Lauf
def lade(aufgabenliste: Path | None = None, satzdatei: Path | None = None) -> tuple[dict, list[tuple[dict, list[dict]]]]:
    """Der Satz und je Fall seine Aufgaben, in fester Reihenfolge. `satzdatei`: alle Fälle der Aufgabenliste stehen in dieser einen Datei (versiegelter Satz)."""
    satz = json.loads((aufgabenliste or AUFGABEN).read_text(encoding="utf-8"))
    quellen = {s: {f["id"]: f for f in json.loads((satzdatei or SAETZE / f"{s}.json").read_text(encoding="utf-8"))["faelle"]} for s in {a["satz"] for a in satz["aufgaben"]}}
    if ohne := sum(a["id"].rsplit("-", 1)[0] not in quellen[a["satz"]] for a in satz["aufgaben"]):
        raise SystemExit(f"{ohne} Aufgaben haben keinen Fall im Satz.")
    je_fall: dict[tuple, list[dict]] = {}
    for a in satz["aufgaben"]:
        je_fall.setdefault((a["satz"], a["id"].rsplit("-", 1)[0]), []).append(a)
    return satz, [(quellen[s][i], aufgaben) for (s, i), aufgaben in je_fall.items()]


def lauf(m: Mitschreiber, faelle: list[tuple[dict, list[dict]]], satz: dict, slot_ordner: Path, e: dict, warte_vorspann_s: float = 0.0, abfrage_s: float = 0.5, still: bool = False, platte: tuple[Path, dict] | None = None, kopf: dict | None = None) -> list[dict]:
    """`platte`: Ordner und Stand für die Kopie des vorgerechneten Systemtexts, wie ihn der Betrieb hat (tools/live/live.py --vorspann-ordner). `kopf` bekommt, wie lange das Vorrechnen dauerte."""
    aus: list[dict] = []
    heute = dt.date.fromisoformat(satz["heute"])
    vorher, D.heute = D.heute, lambda: heute
    tage = VS.kommende_tage
    if platte:  # die Fassungen kommender Tage rechnet das Büro in Ruhepausen; zwischen zwei Messungen verfälschten sie die Zeiten
        VS.kommende_tage = lambda h: []
    with tempfile.TemporaryDirectory() as t:
        server = LlamaServer(m.url, 300, dict(e["anfrage"]["chat_template_kwargs"]))
        dienst = D.Dienst(server, Path(t) / "daten", frist_s=e["server"]["frist_s"], rate_je_minute=6000, nativ=True, slot_ordner=slot_ordner, erster_entwurf=bool(e["modell"].get("erster_entwurf")),
                          vorspann_ordner=platte[0] if platte else None, vorspann_stand=platte[1] if platte else None)
        httpd = D.baue(dienst, "127.0.0.1", 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            beginn = time.monotonic()
            while time.monotonic() < beginn + warte_vorspann_s and dienst._naechste_fassung() is not None:
                time.sleep(2)
            if kopf is not None:
                kopf.update(vorspann_s=round(time.monotonic() - beginn), vorspann_vollstaendig=dienst._naechste_fassung() is None, vorspann_auf_platte=bool(dienst.broker.vorspann and dienst.broker.vorspann.schreibt))
                print(json.dumps(kopf, ensure_ascii=False), flush=True)
            for fall, aufgaben in faelle:
                aus += _fall(url, m, fall, {a["id"]: a for a in aufgaben}, satz["zusatz_fundstelle"], abfrage_s, still)
                if still:  # ein versiegelter Satz: keine Kennung, keine Klasse, nur wie weit der Lauf ist
                    print(f"{len(aus)} Aufgaben fertig", flush=True)
        finally:
            httpd.shutdown()
            httpd.server_close()
            dienst.beenden()
            D.heute = vorher
            VS.kommende_tage = tage
    return aus


def _fall(url: str, m: Mitschreiber, fall: dict, aufgaben: dict[str, dict], zusatz: str, abfrage_s: float, still: bool = False) -> list[dict]:
    aus, gelesen = [], lies(fall["dateien"])
    m.marke = f"{fall['id']}/belege"
    s = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
    for d in fall["dateien"]:
        DF._hoch(url, s, d["name"], DF.baue(d))
    if fall["dateien"]:
        DF.warte_auf_belege(url)
    letzte = max(int(i.rsplit("-", 1)[1]) for i in aufgaben)
    for n, f in enumerate(fall["fragen"][:letzte], 1):
        kennung = f"{fall['id']}-{n}"
        a, m.marke, t0 = aufgaben.get(kennung), kennung, time.monotonic()
        frage = f["text"] + (zusatz if a and a["art"] == "fundstelle" else "")
        code, doc = smoke.frage(url, s, frage, auswahl=f.get("auswahl", ""), abfrage_s=abfrage_s)
        if a is None:
            continue  # die Frage davor gehört zum Gespräch, zählt hier aber nicht
        text, status = doc.get("text", "") if code == 200 else "", str(doc.get("status", ""))
        anfragen = m.anfragen[kennung]
        eingang = [x for x in (anfragen[-1]["messages"] if anfragen else []) if x.get("role") != "system"]
        gesendet = _norm(" ".join(str(x.get("content") or "") for b in anfragen for x in b["messages"]))
        stellen = []
        for st in a["stellen"]:
            ort = verorte(st, gelesen)
            stellen.append({**st, "ort": ort, "im_modelleingang": _norm(st["text"]) in gesendet, "gezeigt": gezeigt(st, ort, text)})
        roh = [x["antwort"] for x in m.verlauf if x["marke"] == kennung]
        entwuerfe = [str(r["choices"][0]["message"].get("content") or "") for r in roh]
        entwuerfe = [x for x in entwuerfe if x.strip() and not GD.ist_aufruf(x)]
        roh_klassen = [vorsortiert(a, f, x, "", 200, [{**st, "gezeigt": gezeigt(st, st["ort"], x)} for st in stellen])[0] for x in entwuerfe]
        klasse, dazu = vorsortiert(a, f, text, status, code, stellen)
        aus.append({"id": kennung, "satz": a["satz"], "art": a["art"], "beantwortbar": a["beantwortbar"], "frage": frage, "auswahl": f.get("auswahl", ""), "sekunden": round(time.monotonic() - t0, 1), "vorsortiert": {"klasse": klasse, **dazu}, "ursache": ursache(klasse, stellen, roh_klassen),
                    "geaenderte_anfragen": m.geaendert[kennung] + m.geaendert[f"{fall['id']}/belege"], "ohne_aufnahme": m.ohne[kennung],
                    "stufen": {"1_dokumenterkennung": gelesen, "2_zuordnung": stellen,
                               "3_rohantwort": {"eingang": eingang, "aufrufe": len(roh), "entwuerfe": entwuerfe, "vorsortiert": roh_klassen},
                               "4_ausgabepruefung": {"http": code, "status": status, "text": text, "summe": _summe(text), "wie_entwurf": bool(entwuerfe) and _norm(entwuerfe[-1]) == _norm(text), "ungeprueft": V.UNGEPRUEFT.findall(text), "hinweise": doc.get("hinweise") or [], "fehler": doc.get("fehler")}}})
        if not still:
            print(json.dumps({"id": kennung, "klasse": klasse, "ursache": aus[-1]["ursache"], "s": aus[-1]["sekunden"]}, ensure_ascii=False), flush=True)
    smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
    return aus


def _kopf(weg: str, e: dict, **k) -> dict:
    return {"weg": weg, "commit": _git("rev-parse", "HEAD"), "produktstand": _git("rev-parse", "HEAD:vyvy_core"), "produkt_unveraendert": _git("rev-parse", "HEAD:vyvy_core") == e["produktstand"], "fingerabdruck": fingerabdruck(e), "motor": e["modell"]["pack"], "modell": e["modell"]["datei"], **k}


# ---------------------------------------------------------------- Bericht
def klasse_von(r: dict, urteile: dict) -> tuple[str, str]:
    """(Klasse, Herkunft): die gelesene, solange der ganze Text noch derselbe ist, sonst die vorsortierte."""
    g = urteile.get(r["id"])
    if g and g["summe"] == r["stufen"]["4_ausgabepruefung"]["summe"]:
        return g["klasse"], "gelesen"
    return r["vorsortiert"]["klasse"], "vorsortiert"


def bericht(doc: dict, urteile: dict | None = None) -> str:
    urteile, l = urteile if urteile is not None else doc.get("urteile", {}), doc["lauf"]
    zeilen = [f"### Prüfstand, {l['weg']}, {l['modell']} [{l.get('geraet', '–')}]", f"- Produktstand {l['produktstand'][:8]}{' (unverändert gegenüber der Vergleichsbasis)' if l['produkt_unveraendert'] else ' (geändert)'}, {len(doc['aufgaben'])} bekannte Aufgaben, keine Abnahme"]
    for art in ("fundstelle", "mail"):
        x = [(r, *klasse_von(r, urteile)) for r in doc["aufgaben"] if r["art"] == art]
        if not x:
            continue
        zahl = collections.Counter(k for _, k, _ in x)
        grund = collections.Counter(u for r, k, _ in x if k in ("still falsch", "unnötig abgelehnt") and (u := (urteile.get(r["id"]) or {}).get("ursache") or r["ursache"]))
        zeilen += [f"- **{art}** ({len(x)}, davon {sum(h == 'gelesen' for *_, h in x)} gelesen): " + ", ".join(f"{k} {zahl[k]}" for k in KLASSEN), "  - Ursache: " + (", ".join(f"{s} {grund[s]}" for s in STUFEN if grund[s]) or "–")]
        zeilen += [f"  - {k}: " + ", ".join(r["id"] for r, kk, _ in x if kk == k) for k in KLASSEN[1:] if zahl[k]]
    if l["weg"] == "replay":
        neu = [r["id"] for r in doc["aufgaben"] if r["geaenderte_anfragen"] or r["ohne_aufnahme"]]
        anders = [r["id"] for r in doc["aufgaben"] if r["stufen"]["4_ausgabepruefung"]["summe"] != doc["vergleich"].get(r["id"])]
        zeilen += [f"- Text wie in der Aufnahme: {len(doc['aufgaben']) - len(anders)} von {len(doc['aufgaben'])}" + (f"; anders: {', '.join(anders)}" if anders else ""), "- Anfrage an das Modell geändert, erst mit Modell zu entscheiden: " + (", ".join(neu) or "keine")]
    return "\n".join(zeilen)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    f, q, z, r, b, s = (sub.add_parser(x) for x in ("faellig", "qualifizierung", "zusammen", "replay", "bericht", "einsetzen"))
    for p in (f, q, s):
        p.add_argument("--motor", default="", help="Paket eines Herausforderers aus core/model_registry.json; ohne Angabe die Vergleichsbasis")
    for p in (f, q):
        p.add_argument("--vor-freigabe", default="", help="Grund; misst auch ohne geänderten Eintrag")
    for p in (q, r):
        p.add_argument("--teil", default="1/1")
        p.add_argument("--nur", default="", help="Kennungen, durch Komma getrennt")
    for p in (q, z, r):
        p.add_argument("--out", type=Path, required=True)
    q.add_argument("--modell-url", default="http://127.0.0.1:8080")
    q.add_argument("--slot-ordner", type=Path, default=Path("/dev/shm/vyvy-slots"))
    q.add_argument("--geraet", default="CPU", choices=["CPU", "GPU"])
    q.add_argument("--satz", type=Path, help="versiegelter Satz außerhalb des Repositorys, nur zusammen mit --aufgaben")
    q.add_argument("--aufgaben", type=Path, help="Aufgabenliste dazu")
    q.add_argument("--vorspann-ordner", type=Path, help="Kopien des vorgerechneten Systemtexts auf der Platte, wie im Betrieb; dazu --vorspann-stand")
    q.add_argument("--vorspann-stand", type=Path, help="die Datei modell.stand, die tools/live/live.py beim Start des Modellservers schreibt")
    z.add_argument("dateien", type=Path, nargs="+")
    r.add_argument("--aufnahme", type=Path, required=True)
    b.add_argument("datei", type=Path)
    b.add_argument("--gelesen", type=Path)
    a = ap.parse_args(argv)
    e = eintrag(getattr(a, "motor", ""))
    if a.befehl == "einsetzen":
        setze_ein(e, ROOT / "core" / "live_start.json")
        print(f"Für diesen Prüflauf: {e['modell']['datei']}")
        return 0

    def schreibe(doc: dict) -> None:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    if a.befehl in ("faellig", "qualifizierung"):
        grund = faellig(e, sorted((ROOT / "research" / "results").glob("pruefstand-*.json")), a.vor_freigabe)
        print(grund or "Nicht fällig: Dieser Eintrag ist gemessen. Codeänderungen prüft das Replay.")
        if a.befehl == "faellig" or not grund:
            return 0 if grund else 3
    if a.befehl in ("qualifizierung", "replay"):
        privat, liste = getattr(a, "satz", None), getattr(a, "aufgaben", None)
        if bool(privat) != bool(liste):
            raise SystemExit("--satz und --aufgaben gehören zusammen.")
        if privat and any(ROOT in p.resolve().parents for p in (privat, liste, a.out)):
            raise SystemExit("Ein versiegelter Satz und seine Antworten liegen nicht im Repository.")
        satz, faelle = lade(liste, privat)
        i, n = map(int, a.teil.split("/"))
        nur = {x for x in a.nur.split(",") if x}
        faelle = [(fall, w) for fall, auf in faelle if (w := [x for x in auf if not nur or x["id"] in nur])][i - 1 :: n]
        smoke.FRIST_S = 900
        if a.befehl == "qualifizierung":
            m = Mitschreiber(ziel=a.modell_url)
            platte = (a.vorspann_ordner, json.loads(a.vorspann_stand.read_text(encoding="utf-8"))) if a.vorspann_ordner else None
            kopf: dict = {}
            aufgaben = lauf(m, faelle, satz, a.slot_ordner, e, warte_vorspann_s=7200 if platte else 2700, still=bool(privat), platte=platte, kopf=kopf)
            schreibe({"lauf": _kopf("qualifizierung", e, geraet=a.geraet, grund=grund, **kopf), "aufgaben": aufgaben, "aufnahmen": m.aufnahmen})
            m.beenden()
            return 0
        alt = json.loads(a.aufnahme.read_text(encoding="utf-8"))
        e = eintrag(alt["lauf"].get("motor", ""))
        ordner = Path(tempfile.mkdtemp(prefix="vyvy-pruefstand-"))
        m = Mitschreiber(aufnahmen=alt["aufnahmen"], slot_ordner=ordner)
        with contextlib.redirect_stderr(io.StringIO()):
            aufgaben = lauf(m, faelle, satz, ordner, e, warte_vorspann_s=30, abfrage_s=0.05)
        m.beenden()
        shutil.rmtree(ordner, ignore_errors=True)
        doc = {"lauf": _kopf("replay", e, geraet="ohne Modell", aufnahme=a.aufnahme.name), "aufgaben": aufgaben, "vergleich": {x["id"]: x["stufen"]["4_ausgabepruefung"]["summe"] for x in alt["aufgaben"]}, "urteile": alt.get("urteile", {})}
        schreibe(doc)
        print(bericht(doc))
        return 0
    if a.befehl == "zusammen":
        teile = [json.loads(p.read_text(encoding="utf-8")) for p in a.dateien]
        if len({(t["lauf"]["fingerabdruck"], t["lauf"]["produktstand"]) for t in teile}) != 1:
            raise SystemExit("Die Teile stammen von verschiedenen Ständen.")
        reihe = {x["id"]: i for i, x in enumerate(json.loads(AUFGABEN.read_text(encoding="utf-8"))["aufgaben"])}
        aufgaben = sorted((x for t in teile for x in t["aufgaben"]), key=lambda x: reihe[x["id"]])
        if len({x["id"] for x in aufgaben}) != len(aufgaben):
            raise SystemExit("Eine Aufgabe kommt doppelt vor.")
        doc = {"lauf": teile[0]["lauf"], "aufgaben": aufgaben, "urteile": {}, "aufnahmen": [x for t in teile for x in t["aufnahmen"]]}
        schreibe(doc)
        print(bericht(doc))
        return 0
    doc = json.loads(a.datei.read_text(encoding="utf-8"))
    print(bericht(doc, json.loads(a.gelesen.read_text(encoding="utf-8")) if a.gelesen else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
