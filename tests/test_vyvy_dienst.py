"""Der HTTP-Dienst (vyvy_core/dienst.py) gegen einen Ersatz-Modellserver auf echten Sockets: Haut, Sitzungen, Mengenbegrenzung, ehrliches „alle Plätze belegt“, Zero-Retention.

Nachweisstand: Attrappe für das Modell (der Ersatz antwortet mit einem festen Schritt), echt sind die HTTP-Schicht, SlotBroker, SessionRegistry und dialog.antworte."""

import json
import re
import select
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from vyvy_core import dienst as D
from vyvy_core.llm import LlamaServer


class Modell:
    """Ersatz für llama-server: Slots, Löschen, Schritt-Antwort; „LANG“ in der Frage hält die Anfrage fest."""

    def __init__(self, slots=2, lang_s=1.0):
        self.n, self.lang_s, self.erased, self.anfragen, self.gesund = slots, lang_s, [], [], True
        self.antwort_text = "Das ist die Antwort des Ersatzmodells."
        self.getrennt = 0
        self.skript, self.bodies = [], []  # Antworten (message, auch mit finish_reason) oder Fehler ({"error": …}) in der Reihenfolge der Aufrufe; die Anfragekörper zur Prüfung
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, doc):
                raw = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/health":
                    return self._send(200 if outer.gesund else 503, {"status": "ok"})
                if self.path == "/slots":
                    return self._send(200 if outer.gesund else 503, [{"id": i} for i in range(outer.n)])
                self._send(404, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                m = re.fullmatch(r"/slots/(\d+)\?action=erase", self.path)
                if m:
                    outer.erased.append(int(m.group(1)))
                    return self._send(200, {"n_erased": 1})
                if self.path == "/v1/chat/completions":
                    prompt = "\n".join(str(x.get("content", "")) for x in body["messages"])
                    outer.bodies.append(body)
                    if outer.skript:
                        nachricht = dict(outer.skript.pop(0))
                        if "error" in nachricht:
                            return self._send(nachricht["error"]["code"], nachricht)
                        return self._send(200, {"choices": [{"finish_reason": nachricht.pop("finish_reason", "stop"), "message": nachricht}], "usage": {"completion_tokens": 5, "prompt_tokens": len(prompt)}})
                    if len(prompt) > 24_000:  # wie llama-server: was nicht in das Fenster passt, lehnt er ab und kürzt nicht selbst
                        return self._send(400, {"error": {"code": 400, "message": "request exceeds the available context size", "type": "exceed_context_size_error"}})
                    outer.anfragen.append({"slot": body.get("id_slot"), "cache": body.get("cache_prompt"), "tools": bool(body.get("tools"))})
                    if "LANG" in prompt:
                        ende = time.time() + outer.lang_s
                        while time.time() < ende:  # wie llama-server: merkt, wenn der Client die Verbindung schließt, und hört auf zu rechnen
                            bereit, _, _ = select.select([self.connection], [], [], 0.05)
                            if bereit and self.connection.recv(1, socket.MSG_PEEK) == b"":
                                outer.getrennt += 1
                                return
                    text = json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": outer.antwort_text})
                    return self._send(200, {"choices": [{"message": {"content": text}, "finish_reason": "stop"}], "usage": {"completion_tokens": 5, "prompt_tokens": len(prompt)}})
                self._send(404, {})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def schliessen(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture()
def modell():
    m = Modell()
    yield m
    m.schliessen()


def starte(modell, tmp_path, **kw):
    dienst = D.Dienst(LlamaServer(modell.url, timeout=20), tmp_path / "daten", **kw)
    httpd = D.baue(dienst, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return dienst, httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def rufe(url, pfad, methode="GET", doc=None, kopf=None, roh=None):
    req = urllib.request.Request(url + pfad, data=roh if roh is not None else (json.dumps(doc).encode() if doc is not None else None), method=methode, headers={"Content-Type": "application/json", **(kopf or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}") if "json" in r.headers.get("Content-Type", "") else r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw else {}, dict(e.headers)


def sitzung(url, kopf=None):
    return rufe(url, "/v1/sitzung", "POST", {}, kopf)[1]["sitzung"]


@pytest.fixture()
def dienst_url(modell, tmp_path):
    dienst, httpd, url = starte(modell, tmp_path)
    yield dienst, url
    httpd.shutdown()
    httpd.server_close()


def test_die_seite_ist_deutsch_ohne_fremde_adressen_und_ohne_pillenknoepfe(dienst_url):
    _, url = dienst_url
    code, html, kopf = rufe(url, "/")
    text = html.decode()
    assert code == 200 and 'lang="de"' in text and re.findall(r"https?://[^\s\"<]+", text) == [D.QUELLE], "die einzige fremde Adresse ist der Quellcode-Link, geladen wird nichts von außen"
    assert not re.search(r"<(?:script|link|img|iframe)[^>]+(?:src|href)=(?!.data:,.>)", text) and "rounded-full" not in text and "linear-gradient" not in text
    # Pillenform nur für die reine Statusanzeige (Vorgabe des Eigentümers, 02.01.2027), nie für Knöpfe oder Felder
    assert text.count("999px") == 1 and "--r-status: 999px;" in text
    assert [w.strip() for w in re.findall(r"([^{}\n]+)\{[^{}]*var\(--r-status\)", text)] == [".pille"] and not re.search(r"<(?:button|input|select|textarea)[^>]*\bpille\b", text)
    assert "default-src 'self'" in kopf["Content-Security-Policy"] and kopf["Cache-Control"] == "no-store"


def test_der_fussbereich_verlinkt_lizenz_und_quellcode_dauerhaft_und_ohne_anmeldung(modell, tmp_path, monkeypatch):
    """AGPL-3.0, Abschnitt 13: wer den Dienst über ein Netz benutzt, bekommt den Quellcode der laufenden Fassung angeboten; ein Betreiber mit eigener Fassung nennt seine Adresse."""
    fuss = re.compile(r"<footer>.*?</footer>", re.S)
    _, httpd, url = starte(modell, tmp_path, token="geheim-genug-1234")
    try:
        code, seite, _ = rufe(url, "/")
        text = fuss.search(seite.decode()).group(0)
        assert code == 200 and f'href="{D.QUELLE}"' in text and ">Quellcode</a>" in text and 'href="/lizenz"' in text and "hidden" not in text and "{{" not in seite.decode()
        assert seite.decode().index("<footer>") > seite.decode().index("</main>"), "außerhalb des Gesprächs: „Neues Gespräch“ entfernt ihn nicht"
        knopf = re.search(r'<button[^>]*id="einstellungen-oeffnen"[^>]*>', seite.decode()).group(0)
        assert "hidden" not in knopf.replace("aria-haspopup", "") and "Einstellungen &amp; Rechtliches" in seite.decode(), "der Weg zu Lizenz und Quellcode steht immer in der Seitenleiste"
        code, lizenz, kopf = rufe(url, "/lizenz")
        assert code == 200 and lizenz == D.LIZENZ.read_bytes() and b"GNU AFFERO GENERAL PUBLIC LICENSE" in lizenz and kopf["Content-Type"].startswith("text/plain")
    finally:
        httpd.shutdown()
        httpd.server_close()
    monkeypatch.setenv("VYVY_QUELLE_URL", "https://git.beispiel.test/eigene-fassung?a=1&b=2")
    assert D.quelle_url().endswith("a=1&b=2")
    for falsch in ("http://git.beispiel.test/x", "javascript:alert(1)", "https://", "https://a.test/x y"):
        monkeypatch.setenv("VYVY_QUELLE_URL", falsch)
        with pytest.raises(SystemExit):
            D.quelle_url()


def test_health_meldet_das_modell_und_ist_503_wenn_es_fehlt(modell, dienst_url):
    _, url = dienst_url
    code, doc, _ = rufe(url, "/health")
    assert code == 200 and doc["modell"] is True and doc["slots"] == 2 and "sitzung" not in json.dumps(doc).lower().replace("sitzungen", "")
    modell.gesund = False
    assert rufe(url, "/health")[0] == 503


def test_eine_frage_wird_durch_dialog_antworte_beantwortet_und_gehoert_der_sitzung(dienst_url, modell):
    dienst, url = dienst_url
    s = sitzung(url)
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Wie heißt die Hauptstadt von Frankreich?"}, {"X-Vyvy-Sitzung": s})
    assert code == 200 and doc["text"] and doc["status"] in ("answered", "partial") and doc["modus"] in ("zentral", "ergaenzend", "aus"), doc
    assert modell.anfragen and all(a["slot"] in (0, 1) for a in modell.anfragen)  # immer im Slot der Sitzung
    assert rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, {"X-Vyvy-Sitzung": "geraten"})[0] == 404


def test_mit_nativ_ruft_das_modell_die_werkzeuge_selbst_auf_ohne_den_json_schritt(modell, tmp_path):
    """Befund 21.12.2026 (Browserlauf im Codespace): der Dienst gab dialog.antworte nie nativ=True, die 115/140 der Version 8 gelten aber für Weg N; mit dem 9B las der JSON-Schritt hochgeladene Dateien nicht."""
    for nativ in (True, False):
        modell.anfragen.clear()
        dienst, httpd, url = starte(modell, tmp_path / f"n{nativ}", nativ=nativ)
        try:
            s = sitzung(url)
            assert rufe(url, "/v1/antwort", "POST", {"frage": "Wie heißt die Hauptstadt von Frankreich?"}, {"X-Vyvy-Sitzung": s})[0] == 200
            assert any(a["tools"] for a in modell.anfragen) is nativ, (nativ, modell.anfragen)
        finally:
            httpd.shutdown()
            httpd.server_close()


def test_der_text_eines_werkzeugaufrufs_wird_nie_als_antwort_gezeigt(dienst_url, modell):
    """Browserlauf 21.12.2026 (9B, Weg N, Scan-Frage): die Antwort war fünfmal der Aufruf {"aktion": "buerodatei", ...} als Text, 331 s lang; das Protokoll des Modells gehört nicht in die Oberfläche."""
    _, url = dienst_url
    s = sitzung(url)
    modell.antwort_text = '{"aktion": "buerodatei", "args": {"auftrag": "{\\"aktion\\": \\"pdf_lesen\\", \\"datei\\": \\"scan.pdf\\"}"}}\n{"aktion": "buerodatei", "args": {}}'
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Lies die Datei scan.pdf."}, {"X-Vyvy-Sitzung": s})
    assert code == 502 and "aktion" not in doc["fehler"] and doc["fehler"].strip().endswith(".") and "noch einmal" in doc["fehler"], (code, doc)
    modell.antwort_text = "Das ist die Antwort des Ersatzmodells."
    assert rufe(url, "/v1/antwort", "POST", {"frage": "Wie heißt die Hauptstadt von Frankreich?"}, {"X-Vyvy-Sitzung": s})[0] == 200


def test_die_kommandozeile_nimmt_nativ_an_und_ohne_schalter_gilt_der_json_schritt():
    import inspect

    quelle = inspect.getsource(D.main)
    assert '"--nativ"' in quelle and "nativ=a.nativ" in quelle
    assert inspect.signature(D.Dienst).parameters["nativ"].default is False


def test_schlechte_anfragen_werden_abgelehnt_ohne_den_dienst_zu_beschaedigen(dienst_url):
    _, url = dienst_url
    s = sitzung(url)
    k = {"X-Vyvy-Sitzung": s}
    assert rufe(url, "/v1/antwort", "POST", roh=b"{kaputt", kopf=k)[0] == 400
    assert rufe(url, "/v1/antwort", "POST", {"frage": ""}, k)[0] == 400
    assert rufe(url, "/v1/antwort", "POST", {"frage": "x" * (D.MAX_FRAGE + 1)}, k)[0] == 400
    assert rufe(url, "/v1/antwort", "POST", roh=b"[1]", kopf=k)[0] == 400
    assert rufe(url, "/v1/antwort", "POST", roh=b" " * (D.MAX_BODY + 10), kopf=k)[0] == 400
    assert rufe(url, "/v1/gibtsnicht", "POST", {}, k)[0] == 404 and rufe(url, "/gibtsnicht")[0] == 404
    assert rufe(url, "/health")[0] == 200


def test_mit_token_ist_v1_geschuetzt_die_seite_und_health_nicht(modell, tmp_path):
    dienst, httpd, url = starte(modell, tmp_path, token="geheim-nur-im-test")
    try:
        assert rufe(url, "/")[0] == 200 and rufe(url, "/health")[0] == 200
        assert rufe(url, "/v1/sitzung", "POST", {})[0] == 401
        assert rufe(url, "/v1/sitzung", "POST", {}, {"Authorization": "Bearer falsch"})[0] == 401
        assert rufe(url, "/v1/sitzung", "POST", {}, {"Authorization": "Bearer geheim-nur-im-test"})[0] == 200
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_die_mengenbegrenzung_antwortet_429_mit_wartezeit(modell, tmp_path):
    dienst, httpd, url = starte(modell, tmp_path, rate_je_minute=1, stoss=2)
    try:
        s = sitzung(url)
        k = {"X-Vyvy-Sitzung": s}
        codes = [rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, k)[0] for _ in range(3)]
        assert codes[:2] == [200, 200] and codes[2] == 429
        _, doc, kopf = rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, k)
        assert doc["wiederholen_in_s"] >= 1 and int(kopf["Retry-After"]) >= 1
        assert rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, {"X-Vyvy-Sitzung": sitzung(url)})[0] == 200  # eine andere Sitzung hat ihren eigenen Eimer
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_mehr_sitzungen_als_slots_ergibt_503_alle_plaetze_belegt_nie_einen_geteilten_slot(tmp_path):
    m = Modell(slots=1, lang_s=1.5)
    dienst, httpd, url = starte(m, tmp_path, warten_s=0.3)
    try:
        a, b = sitzung(url), sitzung(url)
        erg = {}
        t = threading.Thread(target=lambda: erg.update(a=rufe(url, "/v1/antwort", "POST", {"frage": "LANG bitte"}, {"X-Vyvy-Sitzung": a})))
        t.start()
        time.sleep(0.4)
        code, doc, kopf = rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, {"X-Vyvy-Sitzung": b})
        assert code == 503 and "Plätze" in doc["fehler"] and int(kopf["Retry-After"]) >= 1
        t.join()
        assert erg["a"][0] == 200
        assert rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, {"X-Vyvy-Sitzung": b})[0] == 200  # frei geworden: der Slot geht an B, nach dem Löschen
        assert all(x["slot"] == 0 for x in m.anfragen)
    finally:
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


def test_zero_retention_kein_inhalt_im_protokoll_und_beim_ende_der_sitzung_ist_der_slot_geloescht(modell, tmp_path, capfd):
    dienst, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        k = {"X-Vyvy-Sitzung": s}
        rufe(url, "/v1/antwort", "POST", {"frage": "Merke dir KANARI-GEHEIM-4711 bitte"}, k)
        belegt = dienst.broker.slot_of(f"live|{s}")
        assert belegt is not None
        vorher = len(modell.erased)
        assert rufe(url, "/v1/sitzung", "DELETE", kopf=k)[1] == {"geloescht": True}
        assert modell.erased[vorher:] == [belegt] and dienst.broker.slot_of(f"live|{s}") is None
        assert rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, k)[0] == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
    protokoll = capfd.readouterr().err
    assert "POST /v1/antwort 200" in protokoll and "KANARI" not in protokoll and "GEHEIM" not in protokoll and "?" not in protokoll.replace("/v1/datei/<name>", "")


def test_eine_datei_gehoert_nur_ihrer_sitzung_und_pfadtricks_laufen_ins_leere(dienst_url, tmp_path):
    dienst, url = dienst_url
    a, b = sitzung(url), sitzung(url)
    ordner = dienst.daten / "dateien" / a
    ordner.mkdir(parents=True)
    (ordner / "angebot.txt").write_text("inhalt", encoding="utf-8")
    assert rufe(url, "/v1/datei/angebot.txt", kopf={"X-Vyvy-Sitzung": a})[2]["Content-Disposition"].endswith('"angebot.txt"')
    assert rufe(url, "/v1/datei/angebot.txt", kopf={"X-Vyvy-Sitzung": b})[0] == 404
    assert rufe(url, "/v1/datei/..%2F..%2Fetc%2Fpasswd", kopf={"X-Vyvy-Sitzung": a})[0] == 404
    dienst.schliessen(a)
    assert not ordner.exists()


def test_der_start_verlangt_ein_token_ausser_auf_der_loopback_adresse_und_die_pflicht_flags(monkeypatch, modell, tmp_path):
    monkeypatch.delenv("VYVY_DIENST_TOKEN", raising=False)
    assert D.main(["--host", "0.0.0.0", "--server-url", modell.url, "--daten", str(tmp_path)]) == 2
    assert D.main(["--server-url", modell.url, "--daten", str(tmp_path), "--server-befehl", "llama-server -m x.gguf"]) == 2


def test_eine_verdraengte_sitzung_verliert_ihre_hochgeladenen_dateien(modell, tmp_path):
    """Aufbewahrung (DS-05): wer keine Sitzung mehr hat, hinterlässt keine Datei – auch wenn er sie nie selbst beendet hat."""
    dienst, httpd, url = starte(modell, tmp_path, max_sitzungen=1)
    try:
        erste = sitzung(url)
        ordner = dienst.daten / "dateien" / erste
        ordner.mkdir(parents=True)
        (ordner / "angebot.txt").write_text("inhalt", encoding="utf-8")
        for _ in range(4):  # 4 Sitzungen Platz; die fünfte verdrängt die erste
            sitzung(url)
        assert not dienst.kenne(erste) and not ordner.exists()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_der_abgleich_vergleicht_dateien_der_eigenen_sitzung_ohne_modell(modell, tmp_path, capfd):
    from tests.test_vyvy_belegabgleich import ANGEBOT, pdf, rechnung

    dienst, httpd, url = starte(modell, tmp_path, rate_je_minute=1, stoss=3)  # der Eimer für Dateien fasst viermal so viele: 12
    try:
        a, b = ({"X-Vyvy-Sitzung": sitzung(url)} for _ in range(2))
        for name, inhalt in (("angebot.pdf", pdf(*ANGEBOT)), ("KANARI.pdf", pdf(*rechnung(netto="1.100,00", steuer="209,00", brutto="1.309,00")))):
            assert rufe(url, "/v1/hochladen", "POST", kopf={**a, "X-Vyvy-Dateiname": name}, roh=inhalt)[0] == 200
        beide = {"dateien": ["angebot.pdf", "KANARI.pdf"]}
        code, doc, _ = rufe(url, "/v1/abgleich", "POST", beide, a)
        brutto = next(z for z in doc["zeilen"] if z["angabe"] == "Brutto")
        assert code == 200 and brutto["urteil"] == "abweichend" and brutto["werte"] == ["1.190,00 EUR", "1.309,00 EUR"] and modell.anfragen == []
        assert rufe(url, "/v1/abgleich", "POST", beide, b)[0] == 404 and rufe(url, "/v1/abgleich", "POST", beide)[0] == 404, "fremde und fehlende Sitzung"
        assert rufe(url, "/v1/abgleich", "POST", {"dateien": ["angebot.pdf"]}, a)[0] == 422
        for schlecht in ({}, {"dateien": "angebot.pdf"}, {"dateien": ["angebot.pdf", "../KANARI.pdf"]}, {"dateien": ["angebot.pdf", 1]}):
            code, doc, _ = rufe(url, "/v1/abgleich", "POST", schlecht, a)
            assert code == 400 and doc["fehler"].endswith("."), schlecht
        codes = [rufe(url, "/v1/abgleich", "POST", {"dateien": []}, a)[0] for _ in range(12)]
        assert codes[0] == 422 and codes[-1] == 429
    finally:
        httpd.shutdown()
        httpd.server_close()
    protokoll = capfd.readouterr().err
    assert "POST /v1/abgleich 200" in protokoll and "KANARI" not in protokoll and "1.309" not in protokoll


def test_der_status_siezt_wie_die_seite():
    """Der eingefrorene Kern meldet „deine Anfrage“, die Seite spricht die Person mit Sie an."""
    quelle = Path(D.__file__).read_text(encoding="utf-8")
    assert D._status_aus({"art": "denken", "text": "Ich erfasse deine Anfrage"}) == ("denkt", "Ich erfasse Ihre Anfrage") and D._status_aus({"art": "recherche"})[1] == "Ich lese Ihre Dateien"
    assert not re.search(r'"[^"\n]*\b(?:dein\w*|dir|dich|du|Du)\b[^"\n]*"', re.sub(r'"""[\s\S]*?"""|deine Anfrage", "Ihre Anfrage', "", quelle))


def test_die_seite_laedt_kein_symbol_nach_und_zeigt_hervorhebungen_ohne_sternchen():
    seite = D.SEITE.read_text(encoding="utf-8")
    assert '<link rel="icon" href="data:' in seite and "function hervorheben(" in seite and "innerHTML" not in seite
