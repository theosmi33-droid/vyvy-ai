"""Vorgerechneter Vorspann (vyvy_core/vorspann.py): der immer gleiche Anfang (Anweisungen und Werkzeugliste) wird einmal gerechnet, als Slot-Datei abgelegt und jeder neuen Sitzung mitgegeben. Entscheidend ist, was
NIE in so einer Datei stehen kann: Worte einer Person. Mit einem Ordner auf der Platte überstehen die Dateien einen Neustart; dort gilt dasselbe, und jede Abweichung führt zum Neurechnen.
Nachweisstand: Attrappe, die den Slot-Zustand wirklich in die Datei schreibt und daraus lädt; Tempo und Wirkung am echten Modell stehen in research/DECISIONS.md."""

import datetime as dt
import json
import os
import re
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.ersatzprogramm import nur_eigene_person, schreibschutz
from tests.test_vyvy_dienst import rufe, sitzung
from vyvy_core import dienst as D
from vyvy_core import kern as K
from vyvy_core.llm import LlamaServer

STAND = {"modell": "a" * 64, "server": "version: 1.0 (build 13065, commit abc1234)", "kontext": 4096, "kv": "f16"}
DIENSTAG, FREITAG = dt.date(2026, 12, 15), dt.date(2026, 12, 18)


class Server:
    """Ersatz für llama-server mit Slot-Zustand: merkt sich je Slot die Nachrichten, speichert und lädt sie wie eine Slot-Datei, und zählt, wie viel eines Aufrufs neu gelesen werden musste."""

    def __init__(self, ordner, slots=2, langsam_s=0.0, kann_laden=True, kann_speichern=True):
        self.kann_speichern = kann_speichern  # True, False oder wie viele Dateien in den Ordner passen
        self.ordner, self.slots, self.langsam_s, self.kann_laden = ordner, {i: None for i in range(slots)}, langsam_s, kann_laden
        self.ablauf, self.dateien = [], {}
        self.skript, self.link_als_ziel = [], []  # Antworten auf echte Fragen in der Reihenfolge der Aufrufe; Speicherziele, die ein Link waren
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, doc):
                raw = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self._send(200, [{"id": i} for i in outer.slots] if self.path == "/slots" else {"status": "ok"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if m := re.fullmatch(r"/slots/(\d+)\?action=(erase|save|restore)", self.path):
                    slot, was, name = int(m.group(1)), m.group(2), body.get("filename")
                    outer.ablauf.append((was, slot, name))
                    if was == "erase":
                        outer.slots[slot] = None
                        return self._send(200, {"n_erased": 1})
                    if was == "save" and (outer.kann_speichern is False or (outer.kann_speichern is not True and len([p for p in outer.ordner.iterdir() if p.name != name]) >= outer.kann_speichern)):
                        (outer.ordner / name).write_bytes(b"halb")
                        return self._send(400, {"error": "Unable to save slot"})
                    if was == "save":
                        outer.dateien[name] = outer.slots[slot]
                        if (outer.ordner / name).is_symlink():
                            outer.link_als_ziel.append(name)
                        (outer.ordner / name).write_text(json.dumps(outer.slots[slot]))
                        return self._send(200, {"n_saved": 10, "n_written": 7})
                    if not outer.kann_laden or not (outer.ordner / name).is_file():
                        outer.slots[slot] = None
                        return self._send(400, {"error": "kaputt"})
                    outer.slots[slot] = tuple(json.loads((outer.ordner / name).read_text()))
                    return self._send(200, {"n_restored": 10})
                anfang = json.dumps([body.get("tools"), body["messages"][0]], sort_keys=True)
                slot = body["id_slot"]
                warm = outer.slots[slot] is not None and outer.slots[slot][0] == anfang
                outer.ablauf.append(("frage", slot, body["messages"][-1]["content"], warm, body["max_tokens"], outer.slots[slot] and outer.slots[slot][0], anfang))
                time.sleep(outer.langsam_s)
                outer.slots[slot] = (anfang, json.dumps(body["messages"]))
                text = json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Antwort des Ersatzmodells."})
                antwort = {"content": text if not body.get("tools") else "Antwort des Ersatzmodells."}
                if outer.skript and body["messages"][-1]["content"] != "Hallo":
                    antwort = outer.skript.pop(0)
                self._send(200, {"choices": [{"message": antwort, "finish_reason": "stop"}], "usage": {}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def fragen(self):
        return [a for a in self.ablauf if a[0] == "frage"]

    def ende(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture()
def aufbau(tmp_path):
    offen = []

    def baue(vorrechnen=False, platte=None, stand=STAND, **kw):
        ordner = tmp_path / "slots"
        ordner.mkdir(exist_ok=True)
        s = Server(ordner, **kw)
        d = D.Dienst(LlamaServer(s.url, timeout=20), tmp_path / "daten", nativ=True, slot_ordner=ordner, vorrechnen=vorrechnen, rate_je_minute=6000, stoss=100, **({"vorspann_ordner": platte, "vorspann_stand": stand} if platte else {}))
        httpd = D.baue(d, "127.0.0.1", 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        offen.append((s, d, httpd))
        return s, d, f"http://127.0.0.1:{httpd.server_address[1]}", ordner

    yield baue
    for s, d, httpd in offen:
        d.beenden()
        httpd.shutdown()
        httpd.server_close()
        s.ende()


def frage(url, s, text):
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": text}, {D.SITZUNG_KOPF: s})
    assert code == 200, doc


def test_die_zweite_sitzung_beginnt_mit_dem_fertigen_vorspann(aufbau):
    s, _, url, ordner = aufbau()
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    assert [a[0] for a in s.ablauf][:4] == ["erase", "frage", "save", "frage"] and s.fragen()[1][3] is True, "die erste Frage rechnet den Vorspann, legt ihn ab und nutzt ihn sofort"
    n = len(s.ablauf)
    frage(url, sitzung(url), "Wie heißt der höchste Berg Europas?")
    neu = s.ablauf[n:]
    assert [a[0] for a in neu] == ["erase", "restore", "frage"] and neu[-1][3] is True
    assert len(list(ordner.iterdir())) == 1


def test_in_der_datei_stehen_nie_worte_einer_person(aufbau):
    s, _, url, _ = aufbau()
    for i in range(3):
        a = sitzung(url)
        frage(url, a, f"Merke dir das Codewort {'KANARI' * (i + 1)}.")
        frage(url, a, "Berechne 12 Prozent von 80 Euro und sag mir das Datum in 14 Tagen.")
        frage(url, a, "Und noch einmal KANARI, bitte.")
    assert len(s.dateien) >= 2 and "KANARI" not in json.dumps(list(s.dateien.values())) and "80 Euro" not in json.dumps(list(s.dateien.values()))
    for i, a in enumerate(s.ablauf):  # vor jedem Ablegen: derselbe Slot wurde geleert, danach lief nur der neutrale Aufruf
        if a[0] == "save":
            assert s.ablauf[i - 1][0] == "frage" and s.ablauf[i - 1][2] == "Hallo" and s.ablauf[i - 1][4] == 1 and s.ablauf[i - 2][:2] == ("erase", a[1])


def test_wechselt_die_werkzeugliste_im_gespraech_wird_der_passende_vorspann_geladen(aufbau):
    s, _, url, _ = aufbau()
    a = sitzung(url)
    rechnen, wissen = "Berechne 12 Prozent von 80 Euro und sag mir das Datum in 14 Tagen.", "Was ist die Hauptstadt von Australien?"
    for text in (wissen, rechnen):
        frage(url, sitzung(url), text)
    n = len(s.ablauf)
    frage(url, a, wissen)
    frage(url, a, "Und die von Kanada?")
    assert [x[0] for x in s.ablauf[n:]] == ["erase", "restore", "frage", "frage"], "gleiche Liste: der Slot der Sitzung bleibt, wie er ist"
    n = len(s.ablauf)
    frage(url, a, rechnen)
    assert "restore" in [x[0] for x in s.ablauf[n:]] and s.fragen()[-1][3] is True


def test_angaben_ueber_die_person_im_systemtext_verhindern_den_vorspann(aufbau):
    s, d, url, ordner = aufbau()
    assert d.broker.vorspann.schluessel([{"role": "system", "content": d.broker.vorspann.neutral()[0][0] + "\nBekannt über die Person: Präferenz: kurz"}, {"role": "user", "content": "x"}], []) == ""
    assert d.broker.vorspann.schluessel([{"role": "system", "content": "etwas anderes"}], []) == "" and d.broker.vorspann.schluessel([], None) == ""
    fremd = [{"type": "function", "function": {"name": "fremd", "description": "Frau Muster", "parameters": {}}}]
    assert d.broker.vorspann.schluessel([{"role": "system", "content": d.broker.vorspann.neutral()[0][0]}], fremd) == ""


def test_laesst_sich_die_datei_nicht_laden_wird_neu_gerechnet_und_nichts_bleibt_stehen(aufbau):
    s, _, url, ordner = aufbau()
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    s.kann_laden = False
    n = len(s.ablauf)
    frage(url, sitzung(url), "Was ist die Hauptstadt von Kanada?")
    assert [a[0] for a in s.ablauf[n:]] == ["erase", "restore", "erase", "frage", "save", "frage"]


def test_ist_kein_platz_fuer_die_datei_hoert_der_dienst_nach_einem_versuch_auf(aufbau):
    """Codespace 22.12.2026: /dev/shm hatte 64 MB, das Ablegen scheiterte, und der Dienst rechnete denselben Vorspann ohne Ende neu."""
    s, d, url, ordner = aufbau(vorrechnen=True, kann_speichern=False)
    time.sleep(3)
    n = len(s.ablauf)
    assert sum(a[0] == "save" for a in s.ablauf) == 1 and list(ordner.iterdir()) == []
    time.sleep(2)
    assert len(s.ablauf) == n
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    assert [a[0] for a in s.ablauf[n:]] in (["erase", "frage"], ["frage"], ["erase", "erase", "frage"]), "danach wie ohne Vorspann"
    assert s.fragen()[-1][2] != "Hallo"


def test_passen_nur_zwei_dateien_bleiben_die_zuletzt_benutzten_und_nichts_rechnet_im_kreis(aufbau):
    """Container mit 512 MB für die Slots: zwei Dateien zu 250 MB passen, die dritte nicht."""
    s, d, url, ordner = aufbau(vorrechnen=True, kann_speichern=2)
    time.sleep(6)
    n = len(s.ablauf)
    assert len(list(ordner.iterdir())) == 2 and d.broker.vorspann.platz == 2
    time.sleep(2)
    assert len(s.ablauf) == n, "kein Rechnen im Kreis"
    frage(url, sitzung(url), "Welches Datum ist in 14 Tagen?")
    frage(url, sitzung(url), "Welches Datum ist in 21 Tagen?")
    assert len(list(ordner.iterdir())) == 2 and s.fragen()[-1][3] is True


def test_die_zahl_der_dateien_ist_begrenzt_und_beim_ende_sind_sie_weg(aufbau, monkeypatch):
    monkeypatch.setattr(D.vorspann, "MAX_DATEIEN", 1)
    monkeypatch.setattr(D.vorspann, "MAX_IM_SPEICHER", 1)
    s, d, url, ordner = aufbau()
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    frage(url, sitzung(url), "Berechne 12 Prozent von 80 Euro und sag mir das Datum in 14 Tagen.")
    assert len(list(ordner.iterdir())) == 1
    d.beenden()
    assert list(ordner.iterdir()) == []


def test_ein_neuer_tag_rechnet_neu_und_loescht_den_alten_vorspann(aufbau, monkeypatch):
    s, d, url, ordner = aufbau()
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    alt = {p.name for p in ordner.iterdir()}
    morgen = D.dt.date.today() + D.dt.timedelta(days=1)
    monkeypatch.setattr(D, "heute", lambda: morgen)
    frage(url, sitzung(url), "Was ist die Hauptstadt von Kanada?")
    neu = {p.name for p in ordner.iterdir()}
    assert len(neu) == 1 and neu.isdisjoint(alt), "das Tagesdatum steht im Systemtext"


def test_der_dienst_rechnet_in_ruhe_vor_und_weicht_einer_echten_frage(aufbau):
    s, d, url, ordner = aufbau(vorrechnen=True)
    ende = time.monotonic() + 15
    while len(list(ordner.iterdir())) < D.vorspann.MAX_IM_SPEICHER and time.monotonic() < ende:
        time.sleep(0.05)
    assert len(list(ordner.iterdir())) == D.vorspann.MAX_IM_SPEICHER and {f[2] for f in s.fragen()} == {"Hallo"}
    n = len(s.ablauf)
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    assert [a[0] for a in s.ablauf[n:]] == ["erase", "restore", "frage"], "schon die erste Frage ist warm"


def test_eine_echte_frage_wartet_nicht_auf_das_vorrechnen_und_es_geht_danach_weiter(aufbau):
    s, d, url, ordner = aufbau(vorrechnen=True, langsam_s=0.6)
    while not s.fragen():
        time.sleep(0.01)
    t0 = time.monotonic()
    frage(url, sitzung(url), "Schreib mir einen freundlichen Gruß.")
    assert time.monotonic() - t0 < 2.5, "Vorspann und Frage, nicht die ganze Liste"
    ende = time.monotonic() + 25
    while len(list(ordner.iterdir())) < D.vorspann.MAX_IM_SPEICHER and time.monotonic() < ende:
        time.sleep(0.1)
    assert len(list(ordner.iterdir())) >= D.vorspann.MAX_IM_SPEICHER


def test_das_vorrechnen_nimmt_keinem_ruhenden_gespraech_den_slot(aufbau, monkeypatch):
    monkeypatch.setattr(D.vorspann, "HAEUFIG", ())
    s, d, url, ordner = aufbau(vorrechnen=True)
    for _ in range(2):
        frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    monkeypatch.setattr(D.vorspann, "HAEUFIG", ((True, ("daten", "buerodatei")),))
    n = len(s.ablauf)
    time.sleep(6.5)
    assert s.ablauf[n:] == [] and d.broker.status()["owned"] == 2


def test_ohne_slot_ordner_bleibt_alles_wie_es_war(tmp_path):
    ordner = tmp_path / "slots"
    ordner.mkdir()
    s = Server(ordner)
    d = D.Dienst(LlamaServer(s.url, timeout=20), tmp_path / "daten", nativ=True)
    try:
        assert d.broker.vorspann is None
        d.antworten(d.neue_sitzung(), "Was ist die Hauptstadt von Australien?")
        assert [a[0] for a in s.ablauf] == ["erase", "frage"]
    finally:
        d.beenden()
        s.ende()


@pytest.mark.parametrize("mit_platte", [False, True])
def test_wer_mehr_platz_einstellt_behaelt_mehr_fassungen(tmp_path, monkeypatch, mit_platte):
    """Die Messsuite (tools/lab_vorspann.py) hebt `platz` auf 24, weil dort viele Fassungen vorkommen."""
    monkeypatch.setattr(D.vorspann, "RESERVE", 0)
    ordner = tmp_path / "slots"
    ordner.mkdir()
    s = Server(ordner)
    werkzeuge = [{"type": "function", "function": {"name": f"w{i}"}} for i in range(9)]
    try:
        v = D.vorspann.Vorspann(LlamaServer(s.url, timeout=20), ordner, lambda tag=None: (("System", werkzeuge),), platte=tmp_path / "platte" if mit_platte else None, stand=STAND)
        v.platz = 24
        for runde in range(2):
            for w in werkzeuge:
                assert v.bereite(0, True, lambda slot: True, [{"role": "system", "content": "System"}], [w])
            v.pflege()
        assert len(gerechnet(s)) == 9, "die zweite Runde lädt nur"
        assert not v.voll() and len(list(ordner.glob("vorspann-*"))) == 9
    finally:
        s.ende()


# ---- Kopien auf der Platte ----
def warte(bedingung, frist_s=20.0):
    ende = time.monotonic() + frist_s
    while not bedingung():
        assert time.monotonic() < ende, "Frist abgelaufen"
        time.sleep(0.03)


def kopien(platte):
    """Die vollständigen Kopien (jede mit ihrem Beleg)."""
    return sorted(p for p in platte.glob("*.bin") if p.with_suffix(".json").is_file()) if platte.is_dir() else []


def gerechnet(s):
    return [f for f in s.fragen() if f[2] == "Hallo"]


@pytest.fixture()
def platte(tmp_path, monkeypatch):
    """Ein Dienstag, eine Fassung statt vier (damit die Tests kurz bleiben) und keine Rücksicht auf den freien Platz des Testrechners."""
    monkeypatch.setattr(D, "heute", lambda: DIENSTAG)
    monkeypatch.setattr(D.vorspann, "HAEUFIG", D.vorspann.HAEUFIG[:1])
    monkeypatch.setattr(D.vorspann, "RESERVE", 0)
    return tmp_path / "platte"


def test_nach_einem_neustart_laeuft_keine_rechnung_mehr(aufbau, platte, monkeypatch):
    monkeypatch.undo()  # alle Fassungen
    monkeypatch.setattr(D, "heute", lambda: DIENSTAG)
    monkeypatch.setattr(D.vorspann, "RESERVE", 0)
    s, d, _, ordner = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2 * len(D.vorspann.HAEUFIG))  # heute und morgen
    warte(lambda: len(list(ordner.glob("*.platte"))) == len(D.vorspann.HAEUFIG) and not list(ordner.glob("*.bin")))  # im Arbeitsspeicher liegt keine Kopie mehr
    d.beenden()
    assert list(ordner.iterdir()) == [] and len(kopien(platte)) == 2 * len(D.vorspann.HAEUFIG)

    neu, d2, url, _ = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(list(ordner.glob("*.platte"))) == len(D.vorspann.HAEUFIG))
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    time.sleep(2.5)
    assert gerechnet(neu) == [] and [f[3] for f in neu.fragen()] == [True], "keine Rechnung, und schon die erste Frage ist warm"
    assert all(p.is_symlink() and p.resolve().parent == platte.resolve() for p in ordner.iterdir())


def test_rechte_des_ordners_und_der_dateien(aufbau, platte):
    platte.mkdir(mode=0o755)
    aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    assert nur_eigene_person(platte) and all(nur_eigene_person(p) for p in platte.iterdir())


def abbild(ordner):
    """Der ganze Ordner: jeder Name, jede Art, jedes Byte."""
    return {str(p.relative_to(ordner)): (stat.S_IFMT(p.lstat().st_mode), p.read_bytes() if p.is_file() else b"") for p in ordner.rglob("*")}


def _arbeitstag(aufbau, platte, wort):
    """Fragen, eine hochgeladene Datei, die das Modell liest, zwei Abbrüche, „Neues Gespräch“ und ein Neustart, alles mit `wort`; gibt das Abbild des Ordners nach jedem Schritt zurück."""
    def ruhe():
        warte(lambda: len(kopien(platte)) >= 2 and not [p for p in slots.glob("*.bin") if not p.is_symlink()])
        return abbild(platte)

    def abbrechen(sitz, text):  # der Ersatzserver merkt den Abbruch nicht: warten, bis er ausgerechnet hat
        s.langsam_s = 0.8
        nr = rufe(url, "/v1/auftrag", "POST", {"frage": text}, {D.SITZUNG_KOPF: sitz})[1]["auftrag"]
        time.sleep(0.3)
        assert rufe(url, f"/v1/auftrag/{nr}", "DELETE", None, {D.SITZUNG_KOPF: sitz})[1]["status"] == "abgebrochen"
        time.sleep(1.0)
        s.langsam_s = 0.0

    s, d, url, slots = aufbau(vorrechnen=True, platte=platte)
    stand = {"vor der ersten Frage": ruhe()}
    a, b = sitzung(url), sitzung(url)
    frage(url, a, f"Merke dir das Kennwort {wort}.")
    code, doc, _ = rufe(url, "/v1/hochladen", "POST", kopf={D.SITZUNG_KOPF: b, "X-Vyvy-Dateiname": f"{wort}.xml"}, roh=f"<Notiz><Inhalt>{wort} im Vertrag</Inhalt></Notiz>".encode())
    assert code == 200, doc
    s.skript = [{"content": "", "tool_calls": [{"function": {"name": "buerodatei", "arguments": json.dumps({"auftrag": json.dumps({"aktion": "lesen", "datei": f"{wort}.xml"})})}}]}]
    frage(url, b, f"Was steht in {wort}.xml?")
    assert wort in json.dumps(s.slots), "das Wort war wirklich im Zustand des Modellservers"
    stand["nach Frage und Datei"] = ruhe()
    abbrechen(a, f"Schreib einen Brief über {wort}.")
    abbrechen(a, f"Berechne 12 Prozent von 80 Euro für {wort} und sag mir das Datum in 14 Tagen.")  # hier trifft der Abbruch die Rechnung eines neuen Vorspanns
    stand["nach dem Abbruch"] = ruhe()
    for sitz in (a, b):  # „Neues Gespräch“ in der Oberfläche: das alte endet, ein neues beginnt
        assert rufe(url, "/v1/sitzung", "DELETE", None, {D.SITZUNG_KOPF: sitz})[1] == {"geloescht": True}
    c = sitzung(url)
    stand["nach Neues Gespräch"] = ruhe()
    frage(url, c, f"Berechne 12 Prozent von 80 Euro für {wort} und sag mir das Datum in 14 Tagen.")
    stand["mit einem dritten Vorspann"] = ruhe()
    d.beenden()
    s2, d2, url, slots = aufbau(vorrechnen=True, platte=platte)
    frage(url, sitzung(url), f"Noch einmal {wort}, bitte.")
    stand["nach dem Neustart"] = ruhe()
    d2.beenden()
    stand["nach dem Ende"] = abbild(platte)
    for srv in (s, s2):
        assert srv.link_als_ziel == [] and all(x[2].endswith(".bin") for x in srv.ablauf if x[0] == "save"), "gespeichert wird nie über einen Link"
    return stand


def test_der_ordner_auf_der_platte_ist_byte_fuer_byte_unabhaengig_von_person_und_datei(aufbau, platte, tmp_path):
    eins = _arbeitstag(aufbau, platte, "KANARIENVOGEL")
    zwei = _arbeitstag(aufbau, tmp_path / "platte2", "ZEISIG-Wohnungsbau")
    assert eins == zwei, "andere Worte, andere Datei, derselbe Ordner"
    assert eins["nach Frage und Datei"] == eins["nach dem Abbruch"] == eins["nach Neues Gespräch"], "weder Abbruch noch neues Gespräch ändern etwas"
    assert eins["mit einem dritten Vorspann"] == eins["nach dem Neustart"] == eins["nach dem Ende"]
    assert len(eins["nach dem Ende"]) > len(eins["nach Frage und Datei"]) >= len(eins["vor der ersten Frage"]) == 4
    for name, (art, roh) in eins["nach dem Ende"].items():
        assert art == stat.S_IFREG and re.fullmatch(r"vorspann(-[0-9a-f]{16}){3}\.(bin|json)", name)
        if name.endswith(".bin"):
            nachrichten = json.loads(json.loads(roh)[1])
            assert [m["role"] for m in nachrichten] == ["system", "user"] and nachrichten[1]["content"] == "Hallo" and nachrichten[0]["content"].endswith(("15.12.2026.", "16.12.2026."))


def test_ein_speichern_nach_dem_neustart_veraendert_keine_kopie(aufbau, platte):
    _, d, _, _ = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    d.beenden()
    vorher = {p.name: p.read_bytes() for p in platte.iterdir()}
    s, d2, url, ordner = aufbau(vorrechnen=True, platte=platte)
    for text in ("Was ist die Hauptstadt von Australien?", "Berechne 12 Prozent von 80 Euro und sag mir das Datum in 14 Tagen."):
        frage(url, sitzung(url), text)
    warte(lambda: len(kopien(platte)) == 3)
    assert s.link_als_ziel == [] and vorher.items() <= {p.name: p.read_bytes() for p in platte.iterdir()}.items()
    s.kann_laden = False  # der Link liegt da, das Laden misslingt: neu gerechnet und gespeichert wird trotzdem in eine eigene Datei
    frage(url, sitzung(url), "Was ist die Hauptstadt von Kanada?")
    assert s.ablauf[-2][0] == "save" and s.link_als_ziel == []


def _anderer_text(monkeypatch):
    echt = K.prompt
    monkeypatch.setattr(K, "prompt", lambda *a, **k: "Neue Regel. " + echt(*a, **k))


def _andere_werkzeuge(monkeypatch):
    echt = K.native_tools
    monkeypatch.setattr(K, "native_tools", lambda *a, **k: [{**t, "function": {**t["function"], "description": "anders"}} for t in echt(*a, **k)])


@pytest.mark.parametrize("was, aendere", [
    ("datum", lambda m: m.setattr(D, "heute", lambda: DIENSTAG + dt.timedelta(days=30))),
    ("systemtext", _anderer_text),
    ("werkzeuge", _andere_werkzeuge),
    ("modell", {"modell": "b" * 64}),
    ("server", {"server": "version: 1.0 (build 13066, commit abc1235)"}),
    ("kontext", {"kontext": 8192}),
    ("kv", {"kv": "q8_0"}),
])
def test_weicht_eine_bindung_ab_wird_neu_gerechnet_und_die_alte_kopie_geloescht(aufbau, platte, monkeypatch, was, aendere):
    _, d, _, _ = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    d.beenden()
    alt = {p.name for p in platte.iterdir()}
    if callable(aendere):
        aendere(monkeypatch)
    s, _, url, _ = aufbau(vorrechnen=True, platte=platte, stand={**STAND, **(aendere if isinstance(aendere, dict) else {})})
    warte(lambda: len(kopien(platte)) == 2 and alt.isdisjoint(p.name for p in platte.iterdir()))
    assert len(gerechnet(s)) == 2, was
    assert s.ablauf[0][0] == "erase" and s.ablauf[1][0] == "frage", "vor der ersten Rechnung wurde nichts geladen"


@pytest.mark.parametrize("schaden", ["inhalt", "abgeschnitten", "ohne_beleg", "beleg_kaputt", "beleg_eines_anderen_modells"])
def test_eine_beschaedigte_oder_abgeschnittene_kopie_wird_nie_geladen(aufbau, platte, schaden):
    s, d, _, _ = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    d.beenden()
    for p in kopien(platte):
        beleg, roh = p.with_suffix(".json"), p.read_bytes()
        if schaden == "inhalt":
            p.write_bytes(roh[:-1] + bytes([roh[-1] ^ 1]))
        elif schaden == "abgeschnitten":
            p.write_bytes(roh[: len(roh) // 2])
        elif schaden == "ohne_beleg":
            beleg.unlink()
        elif schaden == "beleg_kaputt":
            beleg.write_text("{")
        else:
            beleg.write_text(json.dumps({**json.loads(beleg.read_text()), "modell": "c" * 64}))
    s2, _, url, _ = aufbau(platte=platte)
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    assert [x[0] for x in s2.ablauf] == ["erase", "frage", "save", "frage"], "neu gerechnet, nicht geladen"


def test_ein_abbruch_mitten_im_schreiben_hinterlaesst_nichts_brauchbares(aufbau, platte, monkeypatch, capsys):
    echt = os.replace

    def bricht_ab(a, b):
        if str(b).endswith(".json"):
            raise OSError(5, "Eingabe-/Ausgabefehler")
        echt(a, b)

    monkeypatch.setattr(D.vorspann.os, "replace", bricht_ab)
    s, d, url, ordner = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: "ohne weitere Kopien" in capsys.readouterr().err)
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    assert s.fragen()[-1][3] is True and list(ordner.glob("*.bin")), "der Dienst läuft aus dem Arbeitsspeicher weiter"
    d.beenden()
    assert kopien(platte) == [] and not list(platte.glob("*.teil"))
    rest = next(platte.glob("*.bin"))  # umbenannt, aber ohne Beleg; dazu der Rest eines Stromausfalls
    rest.with_name(rest.name + ".teil").write_bytes(b"halb")
    monkeypatch.setattr(D.vorspann.os, "replace", echt)
    s2, _, _, _ = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    assert len(gerechnet(s2)) == 2 and not list(platte.glob("*.teil"))


def test_volle_platte_der_dienst_laeuft_ohne_kopie_weiter(aufbau, platte, monkeypatch, capsys):
    monkeypatch.setattr(D.vorspann, "RESERVE", 1024**3)
    monkeypatch.setattr(D.vorspann.shutil, "disk_usage", lambda p: type("U", (), {"free": 1024**3})())
    s, _, url, ordner = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: "zu wenig freier Platz" in capsys.readouterr().err)
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    time.sleep(1.5)
    assert list(platte.iterdir()) == [] and len(list(ordner.glob("*.bin"))) == 1 and s.fragen()[-1][3] is True and len(gerechnet(s)) == 1, "nichts für morgen, kein zweiter Versuch"


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root darf überall schreiben")
def test_schreibgeschuetzter_ordner_der_dienst_laeuft_ohne_kopie_weiter(aufbau, platte, capsys):
    platte.mkdir(mode=0o700)
    schreibschutz(platte, True)
    try:
        s, _, url, ordner = aufbau(vorrechnen=True, platte=platte)
        warte(lambda: "nicht beschreibbar" in capsys.readouterr().err)
        frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
        assert s.fragen()[-1][3] is True and list(platte.iterdir()) == []
    finally:
        schreibschutz(platte, False)


def test_der_slot_ordner_und_unvollstaendige_angaben_werden_abgelehnt(aufbau, platte, tmp_path, capsys):
    slots = tmp_path / "slots"
    slots.mkdir()
    (tmp_path / "umweg").symlink_to(slots)
    for ordner in (slots, slots / "vorspann", tmp_path / "umweg" / "vorspann", tmp_path):
        _, d, _, _ = aufbau(platte=ordner)
        assert d.broker.vorspann.platte is None and "Slot-Ordner" in capsys.readouterr().err
    for fehlt in STAND:
        _, d, _, _ = aufbau(platte=platte, stand={k: v for k, v in STAND.items() if k != fehlt})
        assert d.broker.vorspann.platte is None and "fehlen" in capsys.readouterr().err and not platte.exists()


def test_aufgeraeumt_wird_nur_was_nachweislich_vom_vorspann_stammt(aufbau, platte):
    platte.mkdir()
    fremd = ["notizen.txt", "vorspann-privat.bin", "vorspann-0123456789abcdef-0123456789abcdef.bin", "xvorspann-" + "-".join(["0" * 16] * 3) + ".bin"]
    eigen = ["vorspann-" + "-".join(["0" * 16] * 3) + e for e in (".bin", ".json", ".bin.teil")]
    for n in fremd + eigen:
        (platte / n).write_text("x")
    aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    namen = {p.name for p in platte.iterdir()}
    assert set(fremd) <= namen and namen.isdisjoint(eigen)


def test_auch_auf_der_platte_bleiben_je_tag_hoechstens_so_viele_wie_im_dienst(aufbau, platte, monkeypatch):
    monkeypatch.setattr(D.vorspann, "MAX_DATEIEN", 1)
    monkeypatch.setattr(D.vorspann, "MAX_IM_SPEICHER", 1)
    _, d, url, ordner = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    frage(url, sitzung(url), "Berechne 12 Prozent von 80 Euro und sag mir das Datum in 14 Tagen.")  # eine seltenere Fassung verdrängt die häufige, auch auf der Platte
    warte(lambda: len(kopien(platte)) == 2 and len(list(ordner.glob("*.platte"))) == 1)
    d.beenden()
    s, _, _, ordner = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(list(ordner.glob("*.platte"))) == 1)
    time.sleep(1.5)
    assert len(kopien(platte)) == 2 and s.fragen() == [], "nach dem Neustart gilt dieselbe Auswahl, ohne Rechnung"


def test_am_naechsten_morgen_ist_der_vorspann_schon_da(aufbau, platte, monkeypatch):
    s, d, _, _ = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    morgen = gerechnet(s)[1]
    assert "Mittwoch, 16.12.2026" in morgen[6] and "Dienstag, 15.12.2026" in morgen[5], "gerechnet wird ab der heutigen Fassung: der Modellserver liest nur den Schluss neu"
    d.beenden()
    monkeypatch.setattr(D, "heute", lambda: DIENSTAG + dt.timedelta(days=1))
    s2, _, url, _ = aufbau(vorrechnen=True, platte=platte)
    frage(url, sitzung(url), "Was ist die Hauptstadt von Australien?")
    assert [f[3] for f in s2.fragen() if f[2] != "Hallo"] == [True]
    warte(lambda: gerechnet(s2) and len(kopien(platte)) == 2)  # die Kopie von gestern ist weg, die für übermorgen da
    assert all("Donnerstag, 17.12.2026" in f[6] for f in gerechnet(s2)), "für heute wurde nichts gerechnet"


def test_laeuft_der_dienst_ueber_mitternacht_gilt_ohne_frage_der_neue_tag(aufbau, platte, monkeypatch):
    s, _, _, ordner = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 2)
    alt = {p.name for p in ordner.iterdir()}
    n = len(gerechnet(s))
    monkeypatch.setattr(D, "heute", lambda: DIENSTAG + dt.timedelta(days=1))
    warte(lambda: (neu := {p.name for p in ordner.glob("*.platte")}) and neu.isdisjoint(alt))
    warte(lambda: len(gerechnet(s)) == n + 1)
    assert "Donnerstag, 17.12.2026" in gerechnet(s)[-1][6], "der neue Tag kam von der Platte, gerechnet wird nur der nächste"


def test_am_freitag_entstehen_auch_montag_und_samstag(aufbau, platte, monkeypatch):
    v = D.vorspann.kommende_tage
    assert v(FREITAG) == [dt.date(2026, 12, 21), dt.date(2026, 12, 19)] and v(dt.date(2026, 12, 19)) == [dt.date(2026, 12, 21), dt.date(2026, 12, 20)]
    assert v(dt.date(2026, 12, 20)) == [dt.date(2026, 12, 21)] and v(DIENSTAG) == [dt.date(2026, 12, 16)]
    monkeypatch.setattr(D, "heute", lambda: FREITAG)
    s, _, _, _ = aufbau(vorrechnen=True, platte=platte)
    warte(lambda: len(kopien(platte)) == 3)
    assert [re.search(r"Heute ist (\w+)", f[6]).group(1) for f in gerechnet(s)] == ["Freitag", "Montag", "Samstag"]


def test_eine_echte_frage_geht_auch_dem_vorrechnen_fuer_morgen_vor(aufbau, platte):
    s, _, url, _ = aufbau(vorrechnen=True, platte=platte, langsam_s=0.8)
    warte(lambda: len(gerechnet(s)) == 2)  # die zweite Rechnung gilt schon morgen
    t0 = time.monotonic()
    frage(url, sitzung(url), "Schreib mir einen freundlichen Gruß.")
    assert time.monotonic() - t0 < 2.5
    warte(lambda: len(kopien(platte)) >= 2)


def test_im_systemtext_haengt_nur_das_datum_am_tag(aufbau):
    _, d, _, _ = aufbau()
    for tag in (DIENSTAG + dt.timedelta(days=1), FREITAG, dt.date(2027, 1, 1), dt.date(2028, 2, 29)):
        for (a, wa), (b, wb) in zip(d._neutraler_anfang(DIENSTAG), d._neutraler_anfang(tag)):
            assert a.endswith("Heute ist Dienstag, 15.12.2026.") and b.endswith(tag.strftime("%d.%m.%Y.")) and wa == wb
            assert a.rpartition("Heute ist ")[0] == b.rpartition("Heute ist ")[0]


@pytest.mark.parametrize("mit_dateien", [False, True])
def test_die_vorgerechneten_fassungen_decken_fast_alle_entwicklungsfragen_ab(mit_dateien):
    """Lauf 51044797366: Eine Dateifrage dauerte 140 s, weil ihre Werkzeugliste (Rechnen, Datum, Zeit und Dateien) nicht vorgerechnet war; mit Dateien deckten vier Fassungen nur 60 % der Fragen ab."""
    import sys
    from pathlib import Path

    from vyvy_core import kern as K

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import lab_suite

    alle = K.registry(False, False, True, mit_dateien)
    da = [set(namen) for mit, namen in D.vorspann.HAEUFIG if mit is mit_dateien]
    fragen = [a["frage"] for s in ("paare", "gespraech", "kontrast", "auswahl", "varianten", "varianten2") for a in lab_suite.aufgaben_satz(s)]
    treffer = sum({w.name for w in K.werkzeuge_fuer(alle, f)} in da for f in fragen)
    assert len(fragen) == 140 and treffer >= 0.9 * len(fragen), f"{treffer} von {len(fragen)}"


def test_ohne_platte_bleiben_hoechstens_vier_im_arbeitsspeicher_mit_platte_liegen_alle_bereit(tmp_path):
    """Eine Fassung hat beim 9B rund 250 MB: ohne Platten-Kopie wären acht gut 2 GB Arbeitsspeicher."""
    for platte, soll in ((None, 4), (tmp_path / "platte", len(D.vorspann.HAEUFIG))):
        ordner = tmp_path / ("slots-mit" if platte else "slots-ohne")
        ordner.mkdir()
        s = Server(ordner)
        d = D.Dienst(LlamaServer(s.url, timeout=20), tmp_path / f"daten-{soll}", nativ=True, slot_ordner=ordner, vorspann_ordner=platte, vorspann_stand={"modell": "m", "server": "s", "kontext": 4096, "kv": "f16"} if platte else None)
        try:
            ende = time.monotonic() + 60
            while (len(list(ordner.iterdir())) < soll or (platte and any(p.suffix == ".bin" for p in ordner.iterdir()))) and time.monotonic() < ende:
                time.sleep(0.1)
            time.sleep(1.5)
            da = list(ordner.iterdir())
            assert len(da) == soll and all(p.is_symlink() for p in da) is bool(platte), sorted(p.name for p in da)
        finally:
            d.beenden()
            s.ende()


def test_das_vorrechnen_macht_platz_waehrend_eine_datei_gelesen_wird(aufbau, monkeypatch):
    """Lauf 51054840366: Die Faktenkarte eines Scans brauchte 3,5 s, weil das Vorrechnen der Texterkennung die Rechenzeit nahm."""
    s, d, url, _ = aufbau(vorrechnen=True, langsam_s=1.5)
    while not s.fragen():
        time.sleep(0.01)
    liest, weiter = threading.Event(), threading.Event()
    monkeypatch.setattr(D.faktenkarte, "karte", lambda p: (liest.set(), weiter.wait(20), {"name": p.name, "art": "PDF", "felder": [], "pruefungen": [], "hinweise": []})[2])
    sitz = sitzung(url)
    from tests.test_vyvy_faktenkarte import RECHNUNG, pdf

    assert rufe(url, "/v1/hochladen", "POST", kopf={D.SITZUNG_KOPF: sitz, "X-Vyvy-Dateiname": "a.pdf"}, roh=pdf(*RECHNUNG))[0] == 200
    assert liest.is_set() and d._vor_abbruch.is_set(), "die laufende Rechnung wird abgebrochen"
    n = len(s.fragen())
    time.sleep(2.5)
    assert len(s.fragen()) == n, "und keine neue beginnt, solange gelesen wird"
    weiter.set()
    warte(lambda: len(s.fragen()) > n)


def test_das_einlesen_des_ordners_geht_dem_vorrechnen_vor(tmp_path):
    class Ordner:
        liest = True

        def indexiere_start(self):
            pass

        def liest_ein(self):
            return self.liest

        def abgleich(self):
            return False

        def halte(self):
            pass

    slots, ordner = tmp_path / "slots", Ordner()
    slots.mkdir()
    s = Server(slots)
    d = D.Dienst(LlamaServer(s.url, timeout=20), tmp_path / "daten", nativ=True, slot_ordner=slots, ordner=ordner)
    try:
        time.sleep(1.5)
        assert not s.fragen()
        ordner.liest = False
        ende = time.monotonic() + 15
        while not s.fragen() and time.monotonic() < ende:
            time.sleep(0.05)
        assert s.fragen()
    finally:
        d.beenden()
        s.ende()
