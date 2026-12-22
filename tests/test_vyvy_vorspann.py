"""Vorgerechneter Vorspann (vyvy_core/vorspann.py): der immer gleiche Anfang (Anweisungen und Werkzeugliste) wird einmal gerechnet, als Slot-Datei abgelegt und jeder neuen Sitzung mitgegeben. Entscheidend ist, was
NIE in so einer Datei stehen kann: Worte einer Person. Nachweisstand: Attrappe mit Slot-Zuständen; Tempo und Wirkung am echten Modell stehen in research/DECISIONS.md."""

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.test_vyvy_dienst import rufe, sitzung
from vyvy_core import dienst as D
from vyvy_core.llm import LlamaServer


class Server:
    """Ersatz für llama-server mit Slot-Zustand: merkt sich je Slot die Nachrichten, speichert und lädt sie wie eine Slot-Datei, und zählt, wie viel eines Aufrufs neu gelesen werden musste."""

    def __init__(self, ordner, slots=2, langsam_s=0.0, kann_laden=True, kann_speichern=True):
        self.kann_speichern = kann_speichern  # True, False oder wie viele Dateien in den Ordner passen
        self.ordner, self.slots, self.langsam_s, self.kann_laden = ordner, {i: None for i in range(slots)}, langsam_s, kann_laden
        self.ablauf, self.dateien = [], {}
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
                        (outer.ordner / name).write_bytes(b"zustand")
                        return self._send(200, {"n_saved": 10, "n_written": 7})
                    if not outer.kann_laden or not (outer.ordner / name).is_file():
                        outer.slots[slot] = None
                        return self._send(400, {"error": "kaputt"})
                    outer.slots[slot] = outer.dateien[name]
                    return self._send(200, {"n_restored": 10})
                anfang = json.dumps([body.get("tools"), body["messages"][0]], sort_keys=True)
                slot = body["id_slot"]
                warm = outer.slots[slot] is not None and outer.slots[slot][0] == anfang
                outer.ablauf.append(("frage", slot, body["messages"][-1]["content"], warm, body["max_tokens"]))
                time.sleep(outer.langsam_s)
                outer.slots[slot] = (anfang, json.dumps(body["messages"]))
                text = json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Antwort des Ersatzmodells."})
                self._send(200, {"choices": [{"message": {"content": text if not body.get("tools") else "Antwort des Ersatzmodells."}, "finish_reason": "stop"}], "usage": {}})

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

    def baue(vorrechnen=False, **kw):
        ordner = tmp_path / "slots"
        ordner.mkdir(exist_ok=True)
        s = Server(ordner, **kw)
        d = D.Dienst(LlamaServer(s.url, timeout=20), tmp_path / "daten", nativ=True, slot_ordner=ordner, vorrechnen=vorrechnen, rate_je_minute=6000, stoss=100)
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
    while len(list(ordner.iterdir())) < len(D.vorspann.HAEUFIG) and time.monotonic() < ende:
        time.sleep(0.05)
    assert len(list(ordner.iterdir())) == len(D.vorspann.HAEUFIG) and {f[2] for f in s.fragen()} == {"Hallo"}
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
    while len(list(ordner.iterdir())) < len(D.vorspann.HAEUFIG) and time.monotonic() < ende:
        time.sleep(0.1)
    assert len(list(ordner.iterdir())) >= len(D.vorspann.HAEUFIG)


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
