"""Der Weg zu den Bürodateien (vyvy_core/bueroweg.py, Dienst, Kern): ein Auftragsschema, eine Ausführung. Anfrage → Datei bearbeiten → Datei zurücklesen, für DE, AT und CH in EUR und CHF.

Nachweisstand: echte HTTP-Schicht, echter Kern und echte Dateien (python-docx, openpyxl, reportlab, drafthorse); das Sprachmodell ist eine Attrappe, die einen festen Werkzeugaufruf schreibt. Ob ein echtes
Modell den Auftrag richtig schreibt, ist damit nicht gemessen (Live-Rauchtest tools/live/smoke.py nutzt den modellfreien Weg POST /v1/buero)."""

import hashlib
import io
import json
import threading
from datetime import date
from decimal import Decimal as D
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from vyvy_core import buerodatei as B
from vyvy_core import bueroweg as BW
from vyvy_core import dienst as DI
from vyvy_core import kern as K
from vyvy_core.llm import LlamaServer
from tests.test_vyvy_dienst import rufe


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def docx_bytes() -> bytes:
    from docx import Document

    d = Document()
    d.add_paragraph("Angebot 2026-017 für Frau Meier")
    d.add_paragraph("Gesamtbetrag: 630,50 Euro netto")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Rechnung"
    ws.append(["Position", "Betrag"])
    ws.append(["Fliesen", 510])
    ws.append(["Material", "120.50"])
    ws["B2"], ws["B3"] = 510, 120.5
    ws["B4"] = "=SUM(B2:B3)"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def pdf_bytes() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    c.drawString(72, 780, "Mahnung Nummer 7")
    c.showPage()
    c.drawString(72, 780, "Zweite Seite")
    c.save()
    return b.getvalue()


def rechnung_doc(land: str, waehrung: str, satz, ziel="re.xml") -> dict:
    partei = lambda n, st, plz, o, land_, u: {"name": n, "strasse": st, "plz": plz, "ort": o, "land": land_, "ust_id": u}  # noqa: E731
    return {"aktion": "erechnung_bauen", "nummer": "RE-2026-018", "datum": "2026-12-19", "waehrung": waehrung,
            "verkaeufer": partei("Muster Bau GmbH", "Hauptstraße 1", "10115", "Berlin", "DE", "DE136695976"),
            "kaeufer": partei("Käufer " + land, "Ring 2", "1010", "Ort", land, ""), "positionen": [{"bezeichnung": "Fliesen", "menge": "6", "einzelpreis": "85,00", "satz": satz},
                                                                                              {"bezeichnung": "Material", "menge": 1, "einzelpreis": 120.5, "satz": satz}], "iban": "DE02120300000000202051", "ziel": ziel}


# ---------------------------------------------------------------- Schema
@pytest.mark.parametrize("doc", [
    {"aktion": "docx_lesen", "datei": "../geheim.docx"},
    {"aktion": "docx_lesen", "datei": "a/b.docx"},
    {"aktion": "docx_lesen", "datei": "a.xlsx"},
    {"aktion": "docx_lesen", "datei": "a.docx", "extra": 1},
    {"aktion": "gibt_es_nicht", "datei": "a.docx"},
    {"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {}, "ziel": "b.docx"},
    {"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [{"blatt": "B", "zelle": "7B", "wert": 1}], "ziel": "b.xlsx"},
    {"aktion": "pdf_aendern", "datei": "a.pdf", "entferne_seiten": [0], "ziel": "b.pdf"},
    {"aktion": "erechnung_aendern", "datei": "a.xml", "position": 1, "menge": "viele", "ziel": "b.xml"},
    {"aktion": "erechnung_bauen", **{k: v for k, v in rechnung_doc("DE", "EUR", 19).items() if k != "aktion"}, "waehrung": "USD"},
    {**rechnung_doc("DE", "EUR", 19), "positionen": []},
    {**rechnung_doc("DE", "EUR", 45)},
    {**rechnung_doc("FR", "EUR", 19)},
])
def test_ein_ungueltiger_auftrag_wird_vom_schema_abgelehnt_und_die_meldung_wiederholt_die_eingabe_nicht(doc):
    with pytest.raises(BW.ValidationError) as e:
        BW.pruefe(doc)
    text = BW.fehlertext(e.value)
    assert text.startswith("Der Auftrag ist nicht gültig") and "geheim" not in text and "viele" not in text


def test_das_schema_nennt_alle_zehn_aktionen_und_die_werkzeugbeschreibung_dieselben():
    aktionen = {d["properties"]["aktion"]["const"] for d in BW.auftrag_schema().values() if "aktion" in d.get("properties", {})}
    assert len(aktionen) == 10 and all(a in BW.WERKZEUG_BESCHREIBUNG for a in aktionen)


def test_betraege_in_der_schreibweise_des_buero_werden_gelesen():
    a = BW.pruefe({"aktion": "erechnung_aendern", "datei": "a.xml", "position": 2, "einzelpreis": "CHF 1'234.50", "satz": "8,1", "ziel": "b.xml"})
    assert (a.einzelpreis, a.satz) == (D("1234.50"), D("8.1"))


# ---------------------------------------------------------------- Ausführung auf Dateien
def test_jeder_weg_liest_aendert_in_eine_neue_datei_und_liest_zurueck_und_die_quelle_bleibt(tmp_path):
    (tmp_path / "a.docx").write_bytes(docx_bytes())
    (tmp_path / "t.xlsx").write_bytes(xlsx_bytes())
    (tmp_path / "m.pdf").write_bytes(pdf_bytes())
    vorher = {n: sha(tmp_path / n) for n in ("a.docx", "t.xlsx", "m.pdf")}

    assert "Frau Meier" in BW.fuehre_aus_dict({"aktion": "docx_lesen", "datei": "a.docx"}, tmp_path).text
    r = BW.fuehre_aus_dict({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"630,50": "700,00", "Frau Meier": "Herrn Huber"}, "ziel": "b.docx"}, tmp_path)
    assert r.dateien == ["b.docx"] and "„630,50“ 1-mal" in r.text
    neu = BW.fuehre_aus_dict({"aktion": "docx_lesen", "datei": "b.docx"}, tmp_path).text
    assert "Herrn Huber" in neu and "700,00" in neu and "630,50" not in neu and "Frau Meier" not in neu

    assert "B4 =SUM(B2:B3)" in BW.fuehre_aus_dict({"aktion": "xlsx_lesen", "datei": "t.xlsx"}, tmp_path).text
    assert "Rechnung!B4 = 630,50" in BW.fuehre_aus_dict({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path).text
    BW.fuehre_aus_dict({"aktion": "xlsx_aendern", "datei": "t.xlsx", "aenderungen": [{"blatt": "Rechnung", "zelle": "b3", "wert": 200}], "ziel": "t2.xlsx"}, tmp_path)
    assert "Rechnung!B4 = 710,00" in BW.fuehre_aus_dict({"aktion": "xlsx_berechnen", "datei": "t2.xlsx"}, tmp_path).text

    assert "Mahnung Nummer 7" in BW.fuehre_aus_dict({"aktion": "pdf_lesen", "datei": "m.pdf"}, tmp_path).text
    BW.fuehre_aus_dict({"aktion": "pdf_aendern", "datei": "m.pdf", "entferne_seiten": [2], "stempel": "Kopie", "ziel": "m2.pdf"}, tmp_path)
    p = BW.fuehre_aus_dict({"aktion": "pdf_lesen", "datei": "m2.pdf"}, tmp_path).text
    assert "Mahnung Nummer 7" in p and "Kopie" in p and "Zweite Seite" not in p

    assert {n: sha(tmp_path / n) for n in vorher} == vorher


@pytest.mark.parametrize("land,waehrung,satz,netto,steuer,brutto", [("DE", "EUR", 19, "630,50", "119,80", "750,30"), ("AT", "EUR", 20, "630,50", "126,10", "756,60"), ("CH", "CHF", "8,1", "630,50", "51,07", "681,57")])
def test_e_rechnung_wird_gebaut_zurueckgelesen_geaendert_und_die_summen_sind_geschuetzte_werte(tmp_path, land, waehrung, satz, netto, steuer, brutto):
    r = BW.fuehre_aus_dict(rechnung_doc(land, waehrung, satz), tmp_path)
    assert r.dateien == ["re.xml"] and f"Netto {netto} {waehrung}" in r.text and f"Umsatzsteuer {steuer} {waehrung}" in r.text and f"Brutto {brutto} {waehrung}" in r.text
    assert {w.schluessel for w in r.werte} == {"gesamt_netto", "steuer", "gesamt_brutto"} and all(w.waehrung == waehrung for w in r.werte)
    gelesen = BW.fuehre_aus_dict({"aktion": "erechnung_lesen", "datei": "re.xml"}, tmp_path)
    assert f"Brutto {brutto} {waehrung}" in gelesen.text and "RE-2026-018" in gelesen.text and "19.12.2026" in gelesen.text
    quelle = sha(tmp_path / "re.xml")
    g = BW.fuehre_aus_dict({"aktion": "erechnung_aendern", "datei": "re.xml", "position": 2, "menge": 2, "ziel": "re2.xml"}, tmp_path)
    assert "Position 2 geändert" in g.text and sha(tmp_path / "re.xml") == quelle
    neu = B.lies_rechnung((tmp_path / "re2.xml").read_bytes())
    assert neu.positionen[1].menge == D(2) and neu.positionen[0].menge == D(6) and neu.summen()["gesamt_netto"].betrag == D("751.00")


def test_eine_vorhandene_datei_wird_nie_ueberschrieben_und_fehlendes_ist_eine_meldung(tmp_path):
    (tmp_path / "a.docx").write_bytes(docx_bytes())
    (tmp_path / "b.docx").write_bytes(b"vorhanden")
    with pytest.raises(ValueError, match="gibt es schon"):
        BW.fuehre_aus_dict({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"Meier": "Huber"}, "ziel": "b.docx"}, tmp_path)
    assert (tmp_path / "b.docx").read_bytes() == b"vorhanden"
    with pytest.raises(LookupError, match="gibt es in diesem Gespräch nicht"):
        BW.fuehre_aus_dict({"aktion": "docx_lesen", "datei": "fehlt.docx"}, tmp_path)
    with pytest.raises(LookupError):
        BW.fuehre_aus_dict({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"gibt es nicht": "x"}, "ziel": "c.docx"}, tmp_path)
    assert not (tmp_path / "c.docx").exists()


def test_der_aufruf_aus_dem_kern_macht_aus_jedem_fehler_einen_satz():
    ordner = Path("/nicht/da")
    for text, teil in (("kein json", "kein JSON"), ("[1]", "kein JSON"), (json.dumps({"aktion": "docx_lesen", "datei": "../x.docx"}), "nicht gültig"), (json.dumps({"aktion": "docx_lesen", "datei": "x.docx"}), "gibt es in diesem Gespräch nicht")):
        with pytest.raises(ValueError, match=teil):
            BW.werkzeug_aufruf(ordner, text)


def test_hochladen_prueft_endung_kopf_groesse_und_anzahl(tmp_path):
    assert BW.speichere(tmp_path, "a.docx", docx_bytes()) == "a.docx"
    for name, inhalt, teil in (("a.docx", docx_bytes(), "gibt es schon"), ("x.exe", b"MZ", "Zulässig"), ("b.docx", b"%PDF-1.4", "passt nicht"), ("c.pdf", b"", "leer"),
                               ("../d.docx", docx_bytes(), "nicht zulässig"), ("d.pdf", b"%PDF" + b"0" * BW.MAX_BYTES, "größer")):
        with pytest.raises(ValueError, match=teil):
            BW.speichere(tmp_path, name, inhalt)
    for i in range(BW.MAX_DATEIEN - 1):
        BW.speichere(tmp_path, f"f{i}.pdf", pdf_bytes())
    with pytest.raises(ValueError, match="Mehr als"):
        BW.speichere(tmp_path, "zu_viel.pdf", pdf_bytes())


# ---------------------------------------------------------------- Dienst: Anfrage → Datei → zurücklesen
class Skript:
    """Ersatz für llama-server: Slots, Löschen und eine Liste fester Schritte, die der Reihe nach als Antwort kommen."""

    def __init__(self, schritte):
        self.schritte, self.erased = list(schritte), []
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
                self._send(200, {"status": "ok"} if self.path == "/health" else [{"id": 0}, {"id": 1}])

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if "action=erase" in self.path:
                    return self._send(200, {"n_erased": 1})
                schritt = outer.schritte.pop(0) if len(outer.schritte) > 1 else outer.schritte[0]
                self._send(200, {"choices": [{"message": {"content": json.dumps(schritt)}, "finish_reason": "stop"}], "usage": {"completion_tokens": 5, "prompt_tokens": 50}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture()
def dienst(tmp_path):
    modell = Skript([{"aktion": "antwort", "args": [], "art": "wissen", "text": "Das ist die Antwort des Ersatzmodells."}])
    d = DI.Dienst(LlamaServer(modell.url, timeout=20), tmp_path / "daten", rate_je_minute=600, stoss=50)
    httpd = DI.baue(d, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield d, f"http://127.0.0.1:{httpd.server_address[1]}", modell
    httpd.shutdown()
    httpd.server_close()
    modell.httpd.shutdown()


def hoch(url, sitzung, name, inhalt):
    import urllib.error
    import urllib.parse
    import urllib.request

    req = urllib.request.Request(url + "/v1/hochladen", data=inhalt, method="POST", headers={"X-Vyvy-Sitzung": sitzung, "X-Vyvy-Dateiname": urllib.parse.quote(name), "Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def neue(url):
    return rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]


def test_hochladen_auftrag_abrufen_und_zuruecklesen_ueber_http(dienst):
    _, url, _ = dienst
    s = neue(url)
    k = {"X-Vyvy-Sitzung": s}
    assert hoch(url, s, "Angebot 17.docx", docx_bytes())[0] == 200
    assert [f["name"] for f in rufe(url, "/v1/dateien", kopf=k)[1]["dateien"]] == ["Angebot 17.docx"]
    code, d, _ = rufe(url, "/v1/buero", "POST", {"aktion": "docx_ersetzen", "datei": "Angebot 17.docx", "ersetzungen": {"630,50": "700,00"}, "ziel": "Angebot 18.docx"}, k)
    assert code == 200 and d["dateien"] == [{"name": "Angebot 18.docx"}]
    code, roh, kopf = rufe(url, "/v1/datei/Angebot%2018.docx", kopf=k)
    assert code == 200 and "attachment" in kopf["Content-Disposition"]
    from docx import Document

    assert "700,00 Euro netto" in "\n".join(p.text for p in Document(io.BytesIO(roh)).paragraphs)
    code, d, _ = rufe(url, "/v1/buero", "POST", {"aktion": "docx_lesen", "datei": "Angebot 18.docx"}, k)
    assert code == 200 and "700,00" in d["text"] and "630,50" not in d["text"]


def test_fehler_haben_die_richtigen_codes_und_eine_andere_sitzung_sieht_die_datei_nicht(dienst):
    _, url, _ = dienst
    a, b = neue(url), neue(url)
    ka, kb = {"X-Vyvy-Sitzung": a}, {"X-Vyvy-Sitzung": b}
    hoch(url, a, "t.xlsx", xlsx_bytes())
    assert rufe(url, "/v1/buero", "POST", {"aktion": "xlsx_lesen", "datei": "t.xlsx"}, kb)[0] == 404  # in B gibt es sie nicht
    assert rufe(url, "/v1/datei/t.xlsx", kopf=kb)[0] == 404 and rufe(url, "/v1/dateien", kopf=kb)[1]["dateien"] == []
    assert rufe(url, "/v1/buero", "POST", {"aktion": "xlsx_lesen", "datei": "../t.xlsx"}, ka)[0] == 400
    assert rufe(url, "/v1/datei/..%2F..%2Fetc%2Fpasswd", kopf=ka)[0] == 404 and rufe(url, "/v1/datei/t.xlsx", kopf=ka)[0] == 200
    assert rufe(url, "/v1/buero", "POST", {"aktion": "xlsx_aendern", "datei": "t.xlsx", "aenderungen": [{"blatt": "Gibt es nicht", "zelle": "A1", "wert": 1}], "ziel": "n.xlsx"}, ka)[0] == 404
    assert rufe(url, "/v1/buero", "POST", {"aktion": "xlsx_aendern", "datei": "t.xlsx", "aenderungen": [{"blatt": "Rechnung", "zelle": "A1", "wert": 1}], "ziel": "t.xlsx"}, ka)[0] == 422
    assert rufe(url, "/v1/buero", "POST", {"aktion": "xlsx_lesen", "datei": "t.xlsx"}, {"X-Vyvy-Sitzung": "unbekannt"})[0] == 404
    assert hoch(url, a, "bild.exe", b"MZ")[0] == 422 and hoch(url, "unbekannt", "x.pdf", pdf_bytes())[0] == 404
    assert rufe(url, "/v1/hochladen", "POST", roh=b"", kopf=ka)[0] == 400


def test_nach_dem_ende_der_sitzung_sind_die_dateien_geloescht(dienst, tmp_path):
    d, url, _ = dienst
    s = neue(url)
    hoch(url, s, "m.pdf", pdf_bytes())
    ordner = d.daten / "dateien" / s
    assert (ordner / "m.pdf").is_file()
    assert rufe(url, "/v1/sitzung", "DELETE", kopf={"X-Vyvy-Sitzung": s})[0] == 200
    assert not ordner.exists()


def test_das_token_schuetzt_auch_hochladen_auftrag_und_liste(tmp_path):
    modell = Skript([{"aktion": "antwort", "args": [], "art": "wissen", "text": "x"}])
    d = DI.Dienst(LlamaServer(modell.url, timeout=20), tmp_path / "daten", token="geheim")
    httpd = DI.baue(d, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        s = rufe(url, "/v1/sitzung", "POST", {}, {"Authorization": "Bearer geheim"})[1]["sitzung"]
        assert hoch(url, s, "m.pdf", pdf_bytes())[0] == 401
        assert rufe(url, "/v1/buero", "POST", {"aktion": "pdf_lesen", "datei": "m.pdf"}, {"X-Vyvy-Sitzung": s})[0] == 401
        assert rufe(url, "/v1/dateien", kopf={"X-Vyvy-Sitzung": s})[0] == 401
    finally:
        httpd.shutdown()
        httpd.server_close()
        modell.httpd.shutdown()


def test_das_protokoll_nennt_weder_dateinamen_noch_inhalt(dienst, capfd):
    _, url, _ = dienst
    s = neue(url)
    hoch(url, s, "Vertrag Müller 4711.docx", docx_bytes())
    rufe(url, "/v1/buero", "POST", {"aktion": "docx_lesen", "datei": "Vertrag Müller 4711.docx"}, {"X-Vyvy-Sitzung": s})
    protokoll = capfd.readouterr().err
    assert "POST /v1/hochladen 200" in protokoll and "POST /v1/buero 200" in protokoll and "Müller" not in protokoll and "4711" not in protokoll and "Meier" not in protokoll


# ---------------------------------------------------------------- Werkzeug im Kern und im Dialog
def test_das_werkzeug_gibt_es_nur_mit_dateien_und_der_prompt_ohne_dateien_bleibt_unveraendert():
    ohne, mit = K.registry(False, False, False), K.registry(False, False, False, True)
    assert [w.name for w in mit] == [w.name for w in ohne] + ["buerodatei"] and "buerodatei" not in K.schema(ohne)["properties"]["aktion"]["enum"]
    assert "buerodatei" in K.schema(mit)["properties"]["aktion"]["enum"]


def test_der_kern_fuehrt_den_auftrag_aus_und_nennt_die_summen_des_programms(tmp_path):
    aufrufe = []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        aufrufe.append(1)
        if len(aufrufe) == 1:
            return json.dumps({"aktion": "buerodatei", "args": [json.dumps(rechnung_doc("DE", "EUR", 19))]})
        return json.dumps({"aktion": "antwort", "args": [], "art": "daten", "text": "Die E-Rechnung ist gebaut: netto 630,50 Euro, Umsatzsteuer 119,80 Euro, brutto 750,30 Euro."})

    r = K.loese(chat, "Baue mir daraus eine E-Rechnung.", "2026-12-19", buero=lambda t: BW.werkzeug_aufruf(tmp_path, t))
    assert (tmp_path / "re.xml").is_file() and "750,30" in r["text"] and r["status"] == "answered"


def test_der_kern_haelt_eine_erfundene_summe_gegen_die_zahlen_des_programms_nicht_durch(tmp_path):
    aufrufe = []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        aufrufe.append(1)
        if len(aufrufe) == 1:
            return json.dumps({"aktion": "buerodatei", "args": [json.dumps(rechnung_doc("DE", "EUR", 19))]})
        return json.dumps({"aktion": "antwort", "args": [], "art": "daten", "text": "Die E-Rechnung ist gebaut: brutto 751,30 Euro."})

    r = K.loese(chat, "Baue mir daraus eine E-Rechnung.", "2026-12-19", buero=lambda t: BW.werkzeug_aufruf(tmp_path, t))
    assert "751,30" not in r["text"] or r["status"] != "answered"


def test_ein_abgelehnter_auftrag_geht_als_satz_an_das_modell_zurueck(tmp_path):
    gesehen = []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append("\n".join(str(m.get("content", "")) for m in msgs))
        if len(gesehen) == 1:
            return json.dumps({"aktion": "buerodatei", "args": [json.dumps({"aktion": "docx_lesen", "datei": "../x.docx"})]})
        return json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Das konnte ich nicht lesen."})

    K.loese(chat, "Lies die Datei.", "2026-12-19", buero=lambda t: BW.werkzeug_aufruf(tmp_path, t))
    assert "Der Auftrag ist nicht gültig" in gesehen[1]


def test_im_dialog_ruft_das_modell_das_werkzeug_und_die_neue_datei_steht_in_der_antwort(tmp_path):
    modell = Skript([{"aktion": "buerodatei", "args": [json.dumps({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"Frau Meier": "Herrn Huber"}, "ziel": "b.docx"})]},
                     {"aktion": "antwort", "args": [], "art": "daten", "text": "Erledigt: In der neuen Datei b.docx steht jetzt Herrn Huber statt Frau Meier."}])
    d = DI.Dienst(LlamaServer(modell.url, timeout=20), tmp_path / "daten", rate_je_minute=600, stoss=50)
    httpd = DI.baue(d, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        s = neue(url)
        k = {"X-Vyvy-Sitzung": s}
        assert hoch(url, s, "a.docx", docx_bytes())[0] == 200
        code, ant, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Ersetze in a.docx den Namen Frau Meier durch Herrn Huber und speichere es als b.docx."}, k)
        assert code == 200, ant
        assert {"name": "b.docx"} in ant["dateien"] and "b.docx" in ant["text"]
        code, roh, _ = rufe(url, "/v1/datei/b.docx", kopf=k)
        from docx import Document

        assert "Herrn Huber" in "\n".join(p.text for p in Document(io.BytesIO(roh)).paragraphs)
        a = [f for f in rufe(url, "/v1/dateien", kopf=k)[1]["dateien"]]
        assert [f["name"] for f in a] == ["a.docx", "b.docx"]
    finally:
        httpd.shutdown()
        httpd.server_close()
        modell.httpd.shutdown()


def test_die_summenzeile_stimmt_mit_dem_buero_tool_ueberein_ein_zahlenstand_aus_dem_programm():
    s = B.summen([B.Position("A", D(1), D("100.00"), D(19))], "EUR")
    assert BW._summen_text(s) == "Netto 100,00 EUR, Umsatzsteuer 19,00 EUR, Brutto 119,00 EUR" and date(2026, 12, 19).year == 2026


def test_auftraege_verbrauchen_die_fragen_der_sitzung_nicht(tmp_path):
    modell = Skript([{"aktion": "antwort", "args": [], "art": "wissen", "text": "ok"}])
    d = DI.Dienst(LlamaServer(modell.url, timeout=20), tmp_path / "daten", rate_je_minute=20, stoss=5)
    httpd = DI.baue(d, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        s = neue(url)
        k = {"X-Vyvy-Sitzung": s}
        for i in range(8):
            assert rufe(url, "/v1/buero", "POST", {**rechnung_doc("DE", "EUR", 19), "ziel": f"r{i}.xml"}, k)[0] == 200
        assert rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, k)[0] == 200
    finally:
        httpd.shutdown()
        httpd.server_close()
        modell.httpd.shutdown()
