"""Was die Person sieht, solange das Modell schreibt (vyvy_core/vorschau.py, llm._Mitleser): Zahlen bleiben verdeckt, ein abgerissener Text gilt nie als Antwort, die fertige Antwort ist dieselbe wie ohne Mitlesen."""

import datetime as dt
import gc
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from test_vyvy_dienst import rufe, sitzung, starte
from test_vyvy_programmwissen import _lade
from test_vyvy_termine_im_dienst import BESTELLUNG, RECHNUNG

from vyvy_core import dienst as D
from vyvy_core import vorschau
from vyvy_core.llm import Abgebrochen, EingabeZuLang, LlamaServer


@pytest.mark.parametrize("text", [
    "Bitte überweisen Sie 1.785,00 Euro bis zum 15.01.2027 an uns. ", "Die Frist endet am Freitag, 15. Januar 2027. ", "Sie haben vierzehn Tage Zeit, also zwei Wochen. ", "Es gelten 19 % und CHF 1’200.50. ",
    "Das macht {{4 * 297}} Euro. ", "Das macht {gesamt_brutto} Euro. ", "1. 250 Stück\n2. 40 Stück ", "Am einunddreißigsten Mai, spätestens im dritten Monat. ",
])
def test_keine_zahl_und_kein_datum_ist_lesbar(text):
    gezeigt = vorschau.verdeckt(text)
    assert gezeigt and not re.search(r"\d|[{}]", gezeigt)
    assert not re.search(r"(?i)freitag|januar|\bmai\b|vierzehn|zwei|einunddreißig|dritten|brutto", gezeigt)


def test_ein_werkzeugaufruf_und_ein_halbes_wort_erscheinen_nie():
    ganz = "Ich rechne das aus.\n<tool_call>\n<function=rechne>\n<parameter=ausdruck>\n4 * 297\n</parameter></function></tool_call>"
    for n in range(len(ganz) + 1):
        assert re.fullmatch(r"(?:Ich(?: rechne(?: das(?: aus\.)?)?)?)?", vorschau.verdeckt(ganz[:n])), ganz[:n]
    assert vorschau.verdeckt('{"aktion": "rechne", "args": ["4 * 297"]} ') == ""


def _stueck(delta, grund=None, **mehr):
    return b"data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": grund}], **mehr}).encode() + b"\n\n"


class Fortlaufend:
    """Ersatz für llama-server, der stückweise antwortet. `skript`: je Aufruf eine Liste aus Stücken (bytes) und Pausen (float)."""

    def __init__(self, *skript):
        self.skript, self.bodies, self.getrennt = list(skript), [], threading.Event()
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, doc):
                roh = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            def do_GET(self):
                self._json(200, [{"id": 0}, {"id": 1}] if self.path == "/slots" else {"status": "ok"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self.path != "/v1/chat/completions":
                    return self._json(200, {"n_erased": 1})
                outer.bodies.append(body)
                teile = outer.skript.pop(0) if len(outer.skript) > 1 else outer.skript[0]
                if isinstance(teile, dict):
                    return self._json(teile["code"], teile["doc"])
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    for t in teile:
                        if isinstance(t, float):
                            time.sleep(t)
                        else:
                            self.wfile.write(t)
                            self.wfile.flush()
                except OSError:
                    outer.getrennt.set()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


ENDE = [_stueck({}, "stop"), b'data: {"choices": [], "usage": {"completion_tokens": 7, "prompt_tokens": 70}, "timings": {"prompt_n": 70, "predicted_n": 7, "predicted_ms": 1000.0}}\n\n', b"data: [DONE]\n\n"]


def _frage(modell, **kw):
    gesehen = []
    return LlamaServer(modell.url, timeout=20).complete([{"role": "user", "content": "x"}], bei_text=gesehen.append, **kw), gesehen


def test_text_zeiten_und_werkzeugaufruf_kommen_vollstaendig_an():
    aus, gesehen = _frage(Fortlaufend([b": lebt\n\n", _stueck({"role": "assistant", "content": None}), _stueck({"content": "Guten "}), _stueck({"content": "Tag"}), *ENDE]))
    assert (aus.text, aus.finish_reason, aus.completion_tokens, aus.timings["prompt_n"], gesehen) == ("Guten Tag", "stop", 7, 70, ["Guten ", "Guten Tag"])
    ruf = [_stueck({"tool_calls": [{"index": 0, "id": "a", "function": {"name": "rechne", "arguments": ""}}]}), _stueck({"tool_calls": [{"index": 0, "function": {"arguments": '{"ausdruck": "4 '}}]}),
           _stueck({"tool_calls": [{"index": 0, "function": {"arguments": '* 297"}'}}]}), _stueck({"tool_calls": [{"index": 1, "function": {"name": "datum", "arguments": '{"tag": "heute"}'}}]})]
    aus, gesehen = _frage(Fortlaufend([*ruf, _stueck({}, "tool_calls"), b"data: [DONE]\n\n"]))
    assert aus.tool_calls == [("rechne", {"ausdruck": "4 * 297"}), ("datum", {"tag": "heute"})] and not gesehen


def test_wie_weit_der_server_die_eingabe_gelesen_hat_kommt_mit():
    stand = lambda n: _stueck({}, prompt_progress={"total": 900, "cache": 100, "processed": n, "time_ms": 1})  # noqa: E731
    m, gelesen = Fortlaufend([stand(100), stand(500), stand(900), _stueck({"content": "Ja"}), *ENDE]), []
    aus = LlamaServer(m.url, timeout=20).complete([{"role": "user", "content": "x"}], bei_fortschritt=lambda g, t: gelesen.append((g, t)))
    assert aus.text == "Ja" and gelesen == [(100, 900), (500, 900), (900, 900)]
    assert m.bodies[-1]["return_progress"] is True and m.bodies[-1]["stream"] is True
    _frage(m)
    assert "return_progress" not in m.bodies[-1]  # ohne Abnehmer wird nicht danach gefragt


def test_ein_abgerissener_text_ist_keine_antwort():
    for teile in ([_stueck({"content": "Der Betrag ist "})], [_stueck({"content": "Der Betrag "}), _stueck({}, "stop")], [_stueck({"content": "Der "}), b'data: {"error": {"message": "x"}}\n\n', *ENDE], [_stueck({"content": "Der "}), b"data: {kaputt\n\n", *ENDE]):
        with pytest.raises(OSError):
            _frage(Fortlaufend(teile))
    with pytest.raises(EingabeZuLang):
        _frage(Fortlaufend({"code": 400, "doc": {"error": {"code": 400, "type": "exceed_context_size_error"}}}))


def test_frist_und_abbruch_gelten_auch_mitten_im_text():
    tropfen = [x for _ in range(100) for x in (_stueck({"content": "noch ein Wort "}), 0.1)]
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        _frage(Fortlaufend(tropfen), timeout=0.8)
    assert time.monotonic() - t0 < 3
    halt, m = threading.Event(), Fortlaufend(tropfen)
    threading.Timer(0.5, halt.set).start()
    t0 = time.monotonic()
    with pytest.raises(Abgebrochen):
        _frage(m, abbruch=halt)
    assert time.monotonic() - t0 < 3 and m.getrennt.wait(3), "der Modellserver sieht das Ende der Verbindung und hört auf zu rechnen"


def _stand(url, sid, frage, bis=15.0):
    """Alle Zwischenstände eines Auftrags und sein Ergebnis."""
    kopf = {"X-Vyvy-Sitzung": sid}
    kennung, staende, ende = rufe(url, "/v1/auftrag", "POST", {"frage": frage}, kopf)[1]["auftrag"], [], time.monotonic() + bis
    while time.monotonic() < ende:
        doc = rufe(url, "/v1/auftrag/" + kennung, kopf=kopf)[1]
        if doc["status"] in ("fertig", "fehler", "abgebrochen"):
            return staende, doc
        staende.append(doc)
        time.sleep(0.05)
    raise AssertionError("nicht fertig geworden")


SCHREIBEN = [x for s in ("Sehr geehrte Frau Kern,\n\n", "vielen Dank für Ihre Geduld. ", "Wir melden uns ", "am 15.01.2027 ", "wieder.\n\n", "Mit freundlichen Grüßen") for x in (_stueck({"content": s}), 0.15)]


def test_der_entwurf_laeuft_mit_ohne_zahlen_und_endet_mit_der_antwort(tmp_path):
    m = Fortlaufend([*SCHREIBEN, *ENDE])
    dienst, httpd, url = starte(m, tmp_path, nativ=True)
    try:
        sid = sitzung(url)
        staende, doc = _stand(url, sid, "Schreib Frau Kern, dass wir uns am 15.01.2027 wieder melden.")
        entwuerfe = [s["vorab"]["entwurf"] for s in staende if "entwurf" in s.get("vorab", {})]
        assert len(set(entwuerfe)) >= 3 and all(b.startswith(a) for a, b in zip(entwuerfe, entwuerfe[1:])) and not any(re.search(r"\d", e) for e in entwuerfe)
        assert any(s["text"] == "Ich schreibe die Antwort" for s in staende) and m.bodies[0]["stream"] is True
        assert doc["status"] == "fertig" and "15.01.2027" in doc["ergebnis"]["text"] and "vorab" not in doc and vorschau.BALKEN not in doc["ergebnis"]["text"]
        assert not dienst._auftraege, "abgeholt ist vergessen"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_zu_einer_rechtsfrage_gibt_es_keinen_ungeprueften_entwurf(tmp_path):
    m = Fortlaufend([*SCHREIBEN, *ENDE])
    _, httpd, url = starte(m, tmp_path, nativ=True)
    try:
        for _ in range(2):  # beim zweiten Mal liegen die Rechtsdaten bereit: Die Antwort ist oft vor der ersten Abfrage fertig, einen Zwischenstand muss es nicht geben
            staende, doc = _stand(url, sitzung(url), "Wie lange ist in Deutschland die Kündigungsfrist in der Probezeit?", bis=30)
            assert doc["status"] == "fertig" and "§ 622" in doc["ergebnis"]["text"]
            assert not any("entwurf" in s.get("vorab", {}) for s in staende) and not m.bodies, "der Wortlaut antwortet, das Modell schreibt nicht mit"
        staende, _ = _stand(url, sitzung(url), "Anna hat 9 Stunden gearbeitet und 30 Minuten Pause gemacht. Ist die Arbeitszeit in Ordnung?", bis=30)
        assert m.bodies and not any("entwurf" in s.get("vorab", {}) for s in staende) and "stream" not in m.bodies[0], "berührt eine Frage das Recht nur, bleibt der Entwurf ebenfalls verdeckt"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_was_das_programm_rechnet_steht_da_bevor_das_modell_schreibt(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "heute", lambda: dt.date(2026, 12, 23))
    m = Fortlaufend([1.0, *SCHREIBEN, *ENDE])
    _, httpd, url = starte(m, tmp_path, nativ=True)
    try:
        s = sitzung(url)
        _lade(url, s, "rechnung.docx", RECHNUNG)
        _lade(url, s, "bestellung.docx", BESTELLUNG)
        staende, _ = _stand(url, s, "Bis wann müssen wir das zahlen?", bis=30)
        erster = next(x for x in staende if "gerechnet" in x.get("vorab", {}))
        assert "Mittwoch, 23.12.2026" in " ".join(erster["vorab"]["gerechnet"]) and "entwurf" not in erster["vorab"]
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.parametrize("abbrechbar", [True, False])
def test_nach_ablauf_der_frist_legt_der_aufruf_auf(abbrechbar):
    """llama-server rechnet weiter, solange die Verbindung offen ist: Nach der Frist muss sie sofort zu sein, nicht erst beim Aufräumen des Speichers."""
    zu = threading.Event()

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.connection.settimeout(10)
            try:
                if not self.connection.recv(1):
                    zu.set()
            except OSError:
                pass
            self.close_connection = True

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        modell = LlamaServer(f"http://127.0.0.1:{s.server_address[1]}", 30)
        grenzen = {"abbruch": threading.Event()} if abbrechbar else {}
        gc.disable()
        try:
            with pytest.raises(OSError) as info:
                modell.complete([{"role": "user", "content": "x"}], timeout=0.5, **grenzen)
            assert zu.wait(3), "Verbindung nach der Frist noch offen"
            assert info.value
        finally:
            gc.enable()
    finally:
        s.shutdown()
        s.server_close()
