"""Last- und Browsertest (tools/live/lasttest.py): Urteile und Ablauf gegen ein Ersatzmodell. Nachweisstand: Attrappe; Zeiten entstehen nur im Lauf mit dem echten Modell (last-und-browser.yml)."""

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live"), str(ROOT / "tools" / "benchmark")]
import lasttest as L  # noqa: E402

from tests.test_vyvy_dienst import starte  # noqa: E402


def test_jede_sitzung_hat_andere_werte_und_fremde_fallen_auf():
    alle = [L.beleg(i) for i in range(5)]
    assert len({b["nummer"] for b in alle}) == len({b["brutto"] for b in alle}) == 5 and alle[0]["brutto"] == "1.190,00"
    gut = f"Rechnung {alle[1]['nummer']}, Gesamtbetrag {alle[1]['brutto']} Euro"
    assert L.urteil(gut, alle[1], alle[:1]) == "richtig" and L.urteil("Ich finde nichts.", alle[1], alle[:1]) == "falsch"
    assert L.urteil(gut + f" (nicht {alle[0]['nummer']})", alle[1], alle[:1]) == "vermischt"


def test_reste_falsche_antworten_und_http_fehler_sind_maengel_langsamkeit_nicht(monkeypatch):
    r = {"sitzung": 1, "antwort": "richtig", "schnell": "richtig", "http": [200, 202], "dateifrage_s": 400.0, "karte_s": 9.0, "schnell_s": 0.1, "gewartet_s": 0.0}
    ab, rest = {"http": 200, "lief": True, "abbruch_s": 9.9}, {"sitzungsordner": 0, "dateien": 0, "fremde_slot_dateien": 0}
    assert L.maengel({1: [r]}, ab, rest) == []
    monkeypatch.setattr(L.live, "prozessor", lambda: ("AMD", set()))
    t = L.tabelle({1: [r]}, ab, rest, 2)
    assert "400 s (verfehlt, Ziel 60 s)" in t and "0,1 s (erreicht, Ziel 1 s)" in t and "9,9 s (verfehlt" in t
    for stoerung in ({"antwort": "vermischt"}, {"http": [200, 202, 504]}, {"fehler": "TimeoutError"}, {"schnell": "falsch"}):
        assert L.maengel({1: [{**r, **stoerung}]}, ab, rest), stoerung
    assert L.maengel({1: [r]}, ab, {**rest, "dateien": 1}) and L.maengel({1: [r]}, ab, {**rest, "vorspann_ok": False}) and L.maengel({1: [r]}, {**ab, "http": 404}, rest)


def test_die_ziele_kommen_aus_den_kriterien_und_die_dateifrage_richtet_sich_nach_dem_prozessor(monkeypatch):
    for befehle, soll in ((set(), 60), (L.live.BEFEHLE["avx2"], 60), (L.live.BEFEHLE["avx512"], 35), (L.live.BEFEHLE["amx"], 35)):
        monkeypatch.setattr(L.live, "prozessor", lambda b=befehle: ("CPU", b))
        assert L.ziele() == {"karte_s": 3, "schnell_s": 1, "dateifrage_s": soll, "abbruch_s": 3}


class Modell:
    """Antwortet auf die Frage nach beleg-i.pdf mit den Werten dieses Belegs; `verwechselt` gibt allen die Werte der ersten Sitzung. Meldet wie llama-server, ob gerade gerechnet wird."""

    def __init__(self, verwechselt=False, plaetze=2):
        self.laeuft = 0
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
                self._send([{"id": i, "is_processing": i < outer.laeuft} for i in range(plaetze)] if self.path == "/slots" else {"status": "ok"})

            def do_POST(self):
                import select

                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if not self.path.endswith("/chat/completions"):
                    return self._send({"n_erased": 1})
                frage = json.dumps(body["messages"])
                outer.laeuft += 1
                try:
                    dauer = 200 if "guten Ablage" in frage else 12
                    for _ in range(dauer):
                        if select.select([self.connection], [], [], 0.1)[0]:
                            return
                finally:
                    outer.laeuft -= 1
                i = int(re.findall(r"beleg-(\d+)", frage)[-1])
                b = L.beleg(0 if verwechselt else i)
                if not any(x["role"] == "tool" for x in body["messages"]):  # erst lesen, dann antworten: der Kern lässt keine Zahl ohne Beleg durch
                    aufruf = {"name": "buerodatei", "arguments": json.dumps({"auftrag": json.dumps({"aktion": "pdf_lesen", "datei": f"beleg-{i}.pdf"})})}
                    return self._send({"choices": [{"message": {"content": None, "tool_calls": [{"id": "x", "type": "function", "function": aufruf}]}, "finish_reason": "tool_calls"}], "usage": {}})
                self._send({"choices": [{"message": {"content": f"Rechnungsnummer {b['nummer']}, Gesamtbetrag {b['brutto']} Euro."}, "finish_reason": "stop"}], "usage": {}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.mark.skipif(not L.live.ocr_bereit(), reason="tesseract mit deu fehlt: der Kern lässt ohne gelesenen Beleg keine Zahl durch")
@pytest.mark.parametrize("verwechselt", [False, True])
def test_der_ganze_lauf_gegen_den_echten_dienst(tmp_path, monkeypatch, capsys, verwechselt):
    """Auch wenn das Modell Zahlen einer anderen Sitzung nennt, kommt die eigene Datei an: der Kern lässt keine Zahl durch, die nicht im Gelesenen steht."""
    m = Modell(verwechselt)
    d, httpd, url = starte(m, tmp_path, nativ=True)
    monkeypatch.setattr(L.live, "HOME", tmp_path)
    monkeypatch.setattr(L.live, "slot_ordner", lambda: tmp_path / "slots")
    monkeypatch.setitem(L.INNEN, "bereit", lambda: {"fassungen": 8, "gewartet_s": 0.0})
    (tmp_path / "temp").mkdir()
    (tmp_path / "modell.pid").write_text("0")
    monkeypatch.setattr(L.tempfile, "gettempdir", lambda: str(tmp_path / "temp"))  # hierhin schreibt auch die Texterkennung
    monkeypatch.setitem(L.live.CFG["ports"], "modell", int(m.url.rsplit(":", 1)[1]))
    try:
        rc, aus = L.last(url, [1, 3], L.Innen()), capsys.readouterr().out
        assert rc == 0, aus
        zeilen = [json.loads(z) for z in aus.splitlines() if z.startswith('{"art": "last"')]
        assert len(zeilen) == 4 and all(z["http"] == [200, 202] and z["schnell"] == "richtig" for z in zeilen), aus
        assert "vermischt" not in aus and "2 Modellplätzen" in aus
        if not verwechselt:
            assert sorted(z["gewartet_s"] > 0 for z in zeilen if z["zugleich"] == 3) == [False, False, True], "bei zwei Plätzen wartet genau die dritte Sitzung"
    finally:
        d.beenden()
        httpd.shutdown()
        httpd.server_close()
        m.httpd.shutdown()


def test_im_container_betrieb_fragt_der_test_den_container_und_meldet_einen_fehler_im_klartext(monkeypatch):
    aufrufe = []

    def run(argv, **kw):
        aufrufe.append(argv)
        return L.subprocess.CompletedProcess(argv, 0 if argv[-1] == "reste" else 1, 'Hinweis\n{"dateien": 0}\n' if argv[-1] == "reste" else "", "kein Container")

    monkeypatch.setattr(L.subprocess, "run", run)
    innen = L.Innen(Path("tools/service/compose.yaml"))
    assert innen("reste") == {"dateien": 0} and aufrufe[0][:2] == ["docker", "compose"] and aufrufe[0][-2:] == ["tools/live/lasttest.py", "reste"]
    with pytest.raises(RuntimeError, match="kein Container"):
        innen("frei")


def test_inhalt_aus_hochgeladenen_dateien_wird_in_protokollen_daten_slots_und_temp_gefunden(monkeypatch, tmp_path):
    """Zero-Retention mit Dateien: gesucht wird nach dem, was im Scan steht, nicht nur nach der Zahl der Dateien."""
    orte = {n: tmp_path / n for n in ("logs", "daten", "slots", "temp", "cache")}
    for o in orte.values():
        o.mkdir()
    monkeypatch.setattr(L.live, "HOME", tmp_path)
    monkeypatch.setattr(L.live, "slot_ordner", lambda: orte["slots"])
    monkeypatch.setattr(L.tempfile, "gettempdir", lambda: str(orte["temp"]))
    monkeypatch.setenv("VYVY_VORSPANN_ORDNER", str(orte["cache"]))
    worte = L.kennworte([L.beleg(3)])
    assert worte == ["Rechnungsnummer: 4837", "1.547,00", "beleg-3.pdf"]
    (orte["logs"] / "dienst.log").write_text("GET /v1/auftrag/… 200 0,1 s\n")
    (tmp_path / "lasttest").mkdir()
    (tmp_path / "lasttest" / "beleg-3.pdf").write_text("beleg-3.pdf")  # die Vorlagen des Prüfers liegen außerhalb der gesuchten Orte
    (tmp_path / "modell.pid").write_text("4711")
    fremd = orte["temp"] / "anderes-programm.txt"
    fremd.write_text("1.547,00")
    L.os.utime(fremd, (1, 1))  # lag schon vor dem Start da
    assert L.inhalt_gefunden(worte) == []
    for name, o in orte.items():
        rest = o / "unter" / "rest.txt"
        rest.parent.mkdir()
        rest.write_bytes(b"x" * 100 + "Gesamtbetrag 1.547,00 Euro".encode())
        assert L.inhalt_gefunden(worte) == [str(rest)], name
        assert L.maengel({}, {"http": 200, "lief": True}, {"sitzungsordner": 0, "dateien": 0, "fremde_slot_dateien": 0, "inhalt_gefunden": [str(rest)]})
        rest.unlink()


def test_im_container_wird_auch_das_protokoll_von_docker_durchsucht(monkeypatch):
    def run(argv, **kw):
        if "logs" in argv:
            return L.subprocess.CompletedProcess(argv, 0, "dienst-1 | gelesen: 1.547,00\n", "")
        assert argv[-2:] == ["1.547,00", "beleg-3.pdf"]
        return L.subprocess.CompletedProcess(argv, 0, '{"dateien": 0, "inhalt_gefunden": []}\n', "")

    monkeypatch.setattr(L.subprocess, "run", run)
    assert L.Innen(Path("compose.yaml"))("reste", "1.547,00", "beleg-3.pdf")["inhalt_gefunden"] == ["docker compose logs"]


def test_die_testdateien_sind_lesbar_und_die_kaputten_werden_abgelehnt(tmp_path):
    from vyvy_core import bueroweg as BW
    from vyvy_core import belegabgleich as A
    from vyvy_core import faktenkarte as F

    b = L.beleg(7)
    d = L.schreibe_dateien(tmp_path, b)
    assert b["brutto"] in json.dumps(F.karte(d["erechnung-7.xml"]), ensure_ascii=False) and "Blatt „Sheet“" in json.dumps(F.karte(d["zahlen.xlsx"]), ensure_ascii=False)
    brutto = next(z for z in A.vergleiche([d["angebot-12.pdf"], d["erechnung-7.xml"]])["zeilen"] if z["angabe"] == "Brutto")
    assert brutto["urteil"] == "abweichend" and "1.785,00" in brutto["werte"][0] and b["brutto"] in brutto["werte"][1]
    for name, p in d.items():
        if name in ("kaputt.pdf", "geschuetzt.pdf"):
            with pytest.raises(ValueError):
                BW.untersuche(name, p.read_bytes())
        else:
            BW.untersuche(name, p.read_bytes())


def test_die_textstellen_gelten_nur_als_auszug_mit_wortlaut_und_lesehinweis():
    gut = (["Gefundene Textstellen (Auszug)"], ["Gesamtbetrag 2.023,00 Euro"], ["beleg.pdf, Seite 1: per Texterkennung gelesen, bitte am Original prüfen."], "Wörtlich aus Ihren Dateien, keine Antwort der KI · 3 s")
    assert L.textstellen_urteil(*gut, "2.023,00") == "richtig"
    for i, leer in enumerate(([], ["Gesamtbetrag 1,00 Euro"], [], "3 s")):
        assert L.textstellen_urteil(*gut[:i], leer, *gut[i + 1:], "2.023,00").startswith("fehlt: ")


def test_maengel_der_seite_werden_benannt():
    gut = {"textstellen": "richtig", "antwort": "richtig","abgleich": "richtig", "scan_hinweis": True, "sternchen": False, "konsolenfehler": [], "fremde_adressen": [], "dateien_nach_neuem_gespraech": 0, "alter_text_nach_neuem_gespraech": 0, "dateien_im_gespraech": 5, "schnell": {"steuer": "richtig"}, "breite_mobil": 375,
           "reste": {"sitzungsordner": 0, "dateien": 0, "fremde_slot_dateien": 0}}
    assert L.browser_maengel(gut) == []
    for stoerung in ({"antwort": "falsch"}, {"fremde_adressen": ["https://example.org"]}, {"schnell": {"steuer": "x"}}, {"breite_mobil": 420}, {"dateien_im_gespraech": 6}, {"alter_text_nach_neuem_gespraech": 32}, {"reste": {**gut["reste"], "dateien": 1}}):
        assert L.browser_maengel({**gut, **stoerung}), stoerung


def test_das_modellpaket_kommt_vom_laufenden_server_auch_mit_dem_profilnamen_des_containers(monkeypatch, tmp_path):
    """Lauf 51054840366: „referenz“ kennt nur der Einstieg des Containers, live.modell_cfg() bricht damit ab."""
    monkeypatch.setenv("VYVY_PROFIL", "referenz")
    monkeypatch.setattr(L.live, "HOME", tmp_path)
    assert L._paket() == "qwen3.5-4b"
    (tmp_path / "modell.pid").write_text("4711")
    echt = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: "llama-server\0-m\0/modelle/Qwen3.5-9B-Q6_K.gguf\0" if self.as_posix() == "/proc/4711/cmdline" else echt(self, *a, **k))
    assert L._paket() == "qwen3.5-9b"
