"""Mehr Fragen als Modellplätze (Büro-Box, vyvy_core/dienst.py): eine Frage wartet der Reihe nach, statt nach acht Sekunden mit „alle Plätze belegt“ zurückzukommen, und behält ihren Platz, bis sie fertig ist.
Nachweisstand: Attrappe für das Modell; Zeiten am echten Modell misst tools/live/lasttest.py."""

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.test_vyvy_auftrag import abfragen, auftrag, warte_auf
from tests.test_vyvy_dienst import rufe, sitzung, starte
from vyvy_core import dienst as D
from vyvy_core.slot_broker import SlotChat


class Rechner:
    """Ersatz für llama-server: jede Frage braucht zwei Modellaufrufe (rechnen, antworten) von je `takt` Sekunden; hält Slot und Löschungen in ihrer Reihenfolge fest."""

    def __init__(self, slots=2, takt=0.3):
        self.ablauf, self.lock = [], threading.Lock()
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, doc):
                raw = json.dumps(doc).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self._send([{"id": i} for i in range(slots)] if self.path == "/slots" else {"status": "ok"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if m := re.fullmatch(r"/slots/(\d+)\?action=erase", self.path):
                    with outer.lock:
                        outer.ablauf.append(("leeren", int(m[1]), None))
                    return self._send({"n_erased": 1})
                frage = re.findall(r"Aufgabe (\w+)", json.dumps(body["messages"], ensure_ascii=False))[-1]
                with outer.lock:
                    outer.ablauf.append(("frage", body["id_slot"], frage))
                time.sleep(takt)
                if any(x["role"] == "tool" for x in body["messages"]):
                    return self._send({"choices": [{"message": {"content": "Das sind 2.856,00 Euro."}, "finish_reason": "stop"}], "usage": {}})
                self._send({"choices": [{"message": {"content": None, "tool_calls": [{"id": "x", "type": "function", "function": {"name": "rechne", "arguments": json.dumps({"name": "r", "ausdruck": "2400*1.19"})}}]},
                                         "finish_reason": "tool_calls"}], "usage": {}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def schliessen(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture()
def box(tmp_path):
    offen = []

    def baue(slots=2, takt=0.3, **kw):
        m = Rechner(slots, takt)
        d, httpd, url = starte(m, tmp_path, nativ=True, rate_je_minute=6000, stoss=100, **{"warten_s": 0.5, "verwaist_s": 60.0, **kw})
        offen.append((m, d, httpd))
        return m, d, url

    yield baue
    for m, d, httpd in offen:
        d.beenden()
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


def stelle(url, name):
    s = sitzung(url)
    code, doc, _ = auftrag(url, s, f"Aufgabe {name}: Was kosten 2400 Euro netto brutto bei 19 Prozent?")
    assert code == 202, doc
    return s, doc["auftrag"]


def test_vier_gleichzeitige_fragen_auf_zwei_plaetzen_kommen_alle_an(box):
    m, _, url = box()
    fragen = [stelle(url, f"q{i}") for i in range(4)]
    assert [warte_auf(url, s, k)["status"] for s, k in fragen] == ["fertig"] * 4


def test_eine_frage_behaelt_ihren_platz_bis_sie_fertig_ist(box, monkeypatch):
    """Zwischen zwei Modellaufrufen einer Frage arbeitet das Programm (Excel, Texterkennung), und ihr Slot ist frei; nähme ihn eine andere Sitzung, läse das Modell alles noch einmal."""
    echt = SlotChat.complete

    def mit_pause(self, *a, **kw):
        try:
            return echt(self, *a, **kw)
        finally:
            time.sleep(0.15)

    monkeypatch.setattr(SlotChat, "complete", mit_pause)
    m, _, url = box(takt=0.1, warten_s=5.0)
    for runde in range(2):
        fragen = [stelle(url, f"r{runde}q{i}") for i in range(4)]
        assert all(warte_auf(url, s, k)["status"] == "fertig" for s, k in fragen)
    for name in {f for art, _, f in m.ablauf if art == "frage"}:
        stellen = [i for i, x in enumerate(m.ablauf) if x[2] == name]
        slots = {m.ablauf[i][1] for i in stellen}
        assert len(stellen) == 2 and len(slots) == 1, (name, [m.ablauf[i] for i in stellen])
        assert ("leeren", *slots, None) not in m.ablauf[stellen[0]:stellen[-1]], name


def test_wer_wartet_sieht_seine_stelle_und_kommt_der_reihe_nach_dran(box):
    m, _, url = box(slots=1, takt=0.6)
    fragen = []
    for name in "abc":
        fragen.append(stelle(url, name))
        time.sleep(0.25)
    stand = [abfragen(url, s, k)[1] for s, k in fragen]
    assert [x["status"] for x in stand[1:]] == ["wartet", "wartet"], stand
    assert "Sie sind als Nächstes dran" in stand[1]["text"] and "1 Frage" in stand[2]["text"], stand
    assert all(warte_auf(url, s, k)["status"] == "fertig" for s, k in fragen)
    assert [f for i, (art, _, f) in enumerate(m.ablauf) if art == "frage"] == ["a", "a", "b", "b", "c", "c"]


def test_abbrechen_und_neues_gespraech_gehen_auch_beim_warten_und_geben_die_stelle_frei(box):
    m, d, url = box(slots=1, takt=1.0)
    a, b, c, e = (stelle(url, n) for n in ("a", "b", "c", "e"))
    time.sleep(0.2)
    t0 = time.monotonic()
    assert rufe(url, f"/v1/auftrag/{b[1]}", "DELETE", kopf={D.SITZUNG_KOPF: b[0]})[1] == {"status": "abgebrochen"}
    assert rufe(url, "/v1/sitzung", "DELETE", kopf={D.SITZUNG_KOPF: c[0]})[0] == 200
    assert time.monotonic() - t0 < 2.0
    assert warte_auf(url, *a)["status"] == warte_auf(url, *e)["status"] == "fertig"
    assert {f for art, _, f in m.ablauf if art == "frage"} == {"a", "e"}, "abgebrochene Fragen erreichen das Modell nie"


def test_nach_der_hoechsten_wartezeit_kommt_die_ehrliche_antwort_statt_endlos_zu_warten(box):
    _, _, url = box(slots=1, takt=2.0, warten_auftrag_s=0.5)
    a, b = stelle(url, "a"), stelle(url, "b")
    doc = warte_auf(url, *b)
    assert doc["status"] == "fehler" and doc["code"] == 503 and "belegt" in doc["fehler"]
    assert warte_auf(url, *a)["status"] == "fertig"


def test_der_synchrone_weg_wartet_weiter_nur_kurz(box):
    _, _, url = box(slots=1, takt=1.5)
    a = stelle(url, "a")
    time.sleep(0.2)
    t0 = time.monotonic()
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Aufgabe z: rechne"}, {D.SITZUNG_KOPF: sitzung(url)})
    assert code == 503 and doc["wiederholen_in_s"] and time.monotonic() - t0 < 1.4
    assert warte_auf(url, *a)["status"] == "fertig"


def test_schnellaktion_und_hochladen_warten_nie_auf_einen_platz(box):
    _, _, url = box(slots=1, takt=1.5)
    a = stelle(url, "a")
    time.sleep(0.1)
    t0 = time.monotonic()
    code, doc, _ = rufe(url, "/v1/schnell", "POST", {"aktion": "steuer", "betrag": "100", "satz": "19", "richtung": "netto"}, {D.SITZUNG_KOPF: sitzung(url)})
    assert code == 200 and "119,00" in doc["text"] and time.monotonic() - t0 < 0.5
    assert warte_auf(url, *a)["status"] == "fertig"
