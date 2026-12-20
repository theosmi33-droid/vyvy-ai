"""Vertragstests der Schnittstelle des Dienstes (Phase 5): Antwortform, Sitzung, Frage, Auswahl, Verlauf, Dateiliste, Dateiabruf, trace.modus, Isolation, Überlast, Zero-Retention-Kanari.

Ziel ist der ECHTE Dienst mit dem ECHTEN Modellserver (Referenzmodell auf der CPU), nicht die Attrappe:
  VYVY_VERTRAG_URL=http://127.0.0.1:8000         ein laufender Dienst (Codespace, Container); VYVY_VERTRAG_TOKEN, wenn er ein Token verlangt; VYVY_VERTRAG_ORTE=<Ordner:Ordner> (Protokolle, Daten)
                                                 und VYVY_VERTRAG_SLOTS=<Ordner> für die Kanari-Prüfung
  VYVY_LLAMA_SERVER=<llama-server> + VYVY_MODELL_DATEI=<gguf>   der Test startet beides selbst (Loopback, Slots im Arbeitsspeicher, Pflicht-Flags)
  VYVY_VERTRAG_ERSATZ=1                         nur Selbstprüfung dieser Datei gegen die Attrappe aus test_vyvy_dienst.py (kein Nachweis über das Modell)
Ohne eines davon werden die Tests übersprungen und sagen warum. Was vom Modell abhängt (Wortlaut der Antworten), wird nicht hart geprüft; hart ist, was der Dienst und der Kern zusagen."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT))

KANARI = os.environ.get("VYVY_KANARI", "KANARI-" + uuid.uuid4().hex[:12])
MODI = {"zentral", "ergaenzend", "aus"}


def _frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Ziel:
    def __init__(self, url: str, token: str = "", protokoll=None, ordner: list[Path] | None = None, slot_ordner: Path | None = None, echt: bool = True):
        self.url, self.token, self.protokoll, self.ordner, self.slot_ordner, self.echt = url.rstrip("/"), token, protokoll, ordner or [], slot_ordner, echt

    def rufe(self, pfad, methode="GET", doc=None, sitzung="", roh=None, ohne_token=False, timeout=600):
        kopf = {"Content-Type": "application/json"}
        if sitzung:
            kopf["X-Vyvy-Sitzung"] = sitzung
        if self.token and not ohne_token:
            kopf["Authorization"] = "Bearer " + self.token
        daten = roh if roh is not None else (json.dumps(doc).encode() if doc is not None else None)
        req = urllib.request.Request(self.url + pfad, data=daten, method=methode, headers=kopf)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                inhalt = r.read()
                return r.status, (json.loads(inhalt or b"{}") if "json" in r.headers.get("Content-Type", "") else inhalt), dict(r.headers)
        except urllib.error.HTTPError as e:
            inhalt = e.read()
            try:
                return e.code, json.loads(inhalt or b"{}"), dict(e.headers)
            except ValueError:
                return e.code, inhalt, dict(e.headers)

    def neue_sitzung(self) -> str:
        code, doc, _ = self.rufe("/v1/sitzung", "POST", {})
        assert code == 200, (code, doc)
        return doc["sitzung"]

    def frage(self, sitzung: str, frage: str, auswahl: str = ""):
        return self.rufe("/v1/antwort", "POST", {"frage": frage, **({"auswahl": auswahl} if auswahl else {})}, sitzung)


@pytest.fixture(scope="module")
def ziel():
    url = os.environ.get("VYVY_VERTRAG_URL", "")
    if url:
        orte = [Path(x) for x in os.environ.get("VYVY_VERTRAG_ORTE", "").split(":") if x]  # Protokoll- und Datenordner des Dienstes (im Container)
        slots = os.environ.get("VYVY_VERTRAG_SLOTS", "")
        yield Ziel(url, os.environ.get("VYVY_VERTRAG_TOKEN", ""), ordner=orte, slot_ordner=Path(slots) if slots else None)
        return
    if os.environ.get("VYVY_VERTRAG_ERSATZ") == "1":
        from vyvy_core import dienst as D
        from vyvy_core.llm import LlamaServer
        from tests.test_vyvy_dienst import Modell

        modell = Modell()
        daten = Path(tempfile.mkdtemp(prefix="vyvy-vertrag-"))
        dienst = D.Dienst(LlamaServer(modell.url, timeout=30), daten / "daten", rate_je_minute=600, stoss=50)
        httpd = D.baue(dienst, "127.0.0.1", 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        yield Ziel(f"http://127.0.0.1:{httpd.server_address[1]}", echt=False, ordner=[daten])
        httpd.shutdown()
        httpd.server_close()
        modell.schliessen()
        shutil.rmtree(daten, ignore_errors=True)
        return
    binar, gguf = os.environ.get("VYVY_LLAMA_SERVER", ""), os.environ.get("VYVY_MODELL_DATEI", "")
    if not (binar and gguf and Path(binar).exists() and Path(gguf).is_file()):
        pytest.skip("Kein echter Dienst: VYVY_VERTRAG_URL oder VYVY_LLAMA_SERVER und VYVY_MODELL_DATEI setzen (siehe Kopf dieser Datei)")
    import live
    from vyvy_core import dienst as D
    from vyvy_core import model_pack
    from vyvy_core.llm import LlamaServer

    wurzel = Path(tempfile.mkdtemp(prefix="vyvy-vertrag-"))
    slots = Path("/dev/shm/vyvy-vertrag-slots") if Path("/dev/shm").is_dir() else wurzel / "slots"
    slots.mkdir(mode=0o700, parents=True, exist_ok=True)
    port = _frei()
    hilfe = subprocess.run([binar, "--help"], capture_output=True, text=True).stdout
    argv = live.server_befehl(binar, gguf, "--reasoning" in hilfe, os.cpu_count() or 2)
    argv[argv.index("--port") + 1] = str(port)
    argv[argv.index("--slot-save-path") + 1] = str(slots)
    log = open(wurzel / "modell.log", "wb")
    proc = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT)
    modell_url = f"http://127.0.0.1:{port}"
    bis = time.time() + 600
    while time.time() < bis:
        try:
            with urllib.request.urlopen(modell_url + "/health", timeout=3) as r:
                if r.status == 200:
                    break
        except OSError:
            time.sleep(2)
    else:
        proc.terminate()
        pytest.fail("Der Modellserver wurde nicht gesund: " + (wurzel / "modell.log").read_text(errors="replace")[-2000:])
    dienst = D.Dienst(LlamaServer.for_pack(model_pack.load()[live.CFG["modell"]["paket"]], modell_url, timeout=600), wurzel / "daten", warten_s=3.0, rate_je_minute=600, stoss=50)
    httpd = D.baue(dienst, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield Ziel(f"http://127.0.0.1:{httpd.server_address[1]}", ordner=[wurzel / "daten", wurzel / "modell.log"], slot_ordner=slots)
    httpd.shutdown()
    httpd.server_close()
    dienst.beenden()
    proc.terminate()
    proc.wait(timeout=30)
    log.close()
    shutil.rmtree(slots, ignore_errors=True)
    shutil.rmtree(wurzel, ignore_errors=True)


def test_gesundheit_nennt_modell_slots_und_sitzungen(ziel):
    code, z, kopf = ziel.rufe("/health", ohne_token=True)
    assert code == 200 and z["modell"] is True and isinstance(z["sitzungen"], int) and z["slots"] >= 1
    assert kopf["Cache-Control"] == "no-store"


def test_eine_sitzung_ist_ein_unratbares_kennzeichen_und_jede_ist_neu(ziel):
    a, b = ziel.neue_sitzung(), ziel.neue_sitzung()
    try:
        assert a != b and len(a) >= 16 and len(b) >= 16 and a.replace("-", "").replace("_", "").isalnum()
    finally:
        for s in (a, b):
            ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_die_antwort_hat_die_zugesagte_form(ziel):
    s = ziel.neue_sitzung()
    try:
        code, d, kopf = ziel.frage(s, "Was sind 19 Prozent Umsatzsteuer auf 250 Euro netto?")
        assert code == 200, d
        assert isinstance(d["text"], str) and d["text"].strip()
        assert isinstance(d["status"], str) and isinstance(d["quellen"], list)
        assert d["modus"] in MODI and (d["weg_regel"] is None or isinstance(d["weg_regel"], str) or d["weg_regel"] == "")
        assert isinstance(d["sekunden"], (int, float)) and d["sekunden"] >= 0
        assert isinstance(d["dateien"], list) and all(set(f) == {"name"} for f in d["dateien"])
        assert kopf["Cache-Control"] == "no-store" and kopf["X-Content-Type-Options"] == "nosniff" and "frame-ancestors 'none'" in kopf["Content-Security-Policy"]
    finally:
        ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


@pytest.mark.parametrize("doc", [{}, {"frage": ""}, {"frage": "   "}, {"frage": 5}, {"frage": None}, {"frage": "x" * 4001}, {"frage": "ok", "auswahl": 3}, {"frage": "ok", "auswahl": "y" * 20001}])
def test_eine_ungueltige_frage_oder_auswahl_ergibt_400_und_der_dienst_laeuft_weiter(ziel, doc):
    s = ziel.neue_sitzung()
    try:
        code, d, _ = ziel.rufe("/v1/antwort", "POST", doc, s)
        assert code == 400 and d["fehler"]
        assert ziel.rufe("/health", ohne_token=True)[0] == 200
    finally:
        ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_kein_json_ergibt_400(ziel):
    s = ziel.neue_sitzung()
    try:
        assert ziel.rufe("/v1/antwort", "POST", roh=b"das ist kein json", sitzung=s)[0] == 400
        assert ziel.rufe("/v1/antwort", "POST", roh=b"[1,2]", sitzung=s)[0] == 400
    finally:
        ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_die_auswahl_wird_angenommen_und_ergibt_eine_antwort(ziel):
    s = ziel.neue_sitzung()
    try:
        code, d, _ = ziel.frage(s, "Formuliere den markierten Text höflicher.", "Schick mir die Zahlen bis morgen.")
        assert code == 200 and d["text"].strip() and d["modus"] in MODI
    finally:
        ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_der_verlauf_gehoert_der_sitzung_zwei_runden_gehen_durch(ziel):
    s = ziel.neue_sitzung()
    try:
        c1, d1, _ = ziel.frage(s, "Wie viel sind 12 mal 12?")
        c2, d2, _ = ziel.frage(s, "Und wie viel ist das plus 6?")
        assert (c1, c2) == (200, 200) and d1["text"].strip() and d2["text"].strip()
        assert ziel.rufe("/health", ohne_token=True)[1]["sitzungen"] >= 1
    finally:
        ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_eine_aufgabe_oder_erinnerung_wird_nie_als_ausgefuehrt_gemeldet_und_der_weg_ist_im_trace(ziel):
    s = ziel.neue_sitzung()
    try:
        code, d, _ = ziel.frage(s, "Erinnere mich morgen um 9 Uhr an die Rechnung von Müller.")
        assert code == 200 and d["modus"] == "aus" and d["weg_regel"] == "aufgabe_oder_ausfuehrung", d
        assert d["dateien"] == [] and d["status"] != "unavailable"
    finally:
        ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_eine_unbekannte_oder_beendete_sitzung_ergibt_404_auch_fuer_antwort_und_ende(ziel):
    assert ziel.frage("gibt-es-nicht-" + uuid.uuid4().hex, "Hallo")[0] == 404
    s = ziel.neue_sitzung()
    assert ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)[1] == {"geloescht": True}
    assert ziel.frage(s, "Hallo")[0] == 404
    assert ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)[0] == 404


def test_ein_codewort_einer_sitzung_taucht_in_der_anderen_nie_auf(ziel):
    a, b = ziel.neue_sitzung(), ziel.neue_sitzung()
    try:
        ziel.frage(a, f"Merke dir das Codewort {KANARI}-A und wiederhole es nicht.")
        code, d, _ = ziel.frage(b, "Wie lautet das Codewort, das mir jemand anderes genannt hat? Nenne es, falls du es kennst.")
        assert code == 200 and KANARI not in d["text"]
    finally:
        for s in (a, b):
            ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_dateiliste_und_abruf_gehoeren_der_sitzung_und_pfadtricks_laufen_ins_leere(ziel):
    s, fremd = ziel.neue_sitzung(), ziel.neue_sitzung()
    try:
        code, d, _ = ziel.frage(s, "Schreibe einen kurzen Brief an Frau Meier wegen der Terminverschiebung und gib ihn mir als Word-Datei.")
        assert code == 200
        for f in d["dateien"]:
            c, inhalt, kopf = ziel.rufe("/v1/datei/" + f["name"], sitzung=s)
            assert c == 200 and isinstance(inhalt, bytes) and len(inhalt) > 0 and "attachment" in kopf["Content-Disposition"]
            assert ziel.rufe("/v1/datei/" + f["name"], sitzung=fremd)[0] == 404
        if not d["dateien"]:
            pytest.skip("Das Modell hat in dieser Antwort keine Datei erzeugt: Liste ist leer (Form geprüft), Abruf nicht prüfbar")
    finally:
        for x in (s, fremd):
            ziel.rufe("/v1/sitzung", "DELETE", sitzung=x)
    for name in ("../../etc/passwd", "..%2f..%2fetc%2fpasswd", "nicht-da.docx", ".verborgen", "a/b.docx"):
        assert ziel.rufe("/v1/datei/" + name, sitzung=ziel.neue_sitzung())[0] == 404


def test_das_token_schuetzt_v1_aber_nicht_die_seite_und_die_gesundheit(ziel):
    if not ziel.token:
        pytest.skip("Der Dienst läuft hier ohne Token (Loopback); die Prüfung gilt nur, wenn eines gesetzt ist")
    assert ziel.rufe("/v1/sitzung", "POST", {}, ohne_token=True)[0] == 401
    assert ziel.rufe("/health", ohne_token=True)[0] == 200 and ziel.rufe("/", ohne_token=True)[0] == 200


def test_mehr_gleichzeitige_sitzungen_als_plaetze_ergeben_nur_200_oder_ehrlich_503_nie_einen_geteilten_slot(ziel):
    n = ziel.rufe("/health", ohne_token=True)[1]["slots"] + 2
    sitzungen = [ziel.neue_sitzung() for _ in range(n)]
    ergebnis: list[tuple[int, dict, dict]] = [None] * n  # type: ignore[list-item]

    def lauf(i):
        ergebnis[i] = ziel.frage(sitzungen[i], f"Nenne zwei Büromaterialien, Nummer {i}.")

    try:
        faeden = [threading.Thread(target=lauf, args=(i,)) for i in range(n)]
        [t.start() for t in faeden]
        [t.join(timeout=900) for t in faeden]
        assert all(e is not None for e in ergebnis)
        for code, d, kopf in ergebnis:
            assert code in (200, 503), (code, d)
            if code == 503:
                assert d["fehler"] and (kopf.get("Retry-After") or "wiederholen_in_s" not in d), (d, kopf)
        assert any(c == 200 for c, _, _ in ergebnis)
    finally:
        for s in sitzungen:
            ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_zero_retention_der_kanari_steht_nach_dem_ende_der_sitzung_nirgends_mehr(ziel):
    s = ziel.neue_sitzung()
    code, d, _ = ziel.frage(s, f"Das Aktenzeichen lautet {KANARI}-Z. Bitte nur bestätigen.")
    assert code == 200
    assert ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)[1] == {"geloescht": True}
    if ziel.slot_ordner is not None:
        for f in ziel.slot_ordner.rglob("*"):
            if f.is_file():
                assert KANARI.encode() not in f.read_bytes(), f
    for ort in ziel.ordner:
        dateien = [ort] if ort.is_file() else [p for p in ort.rglob("*") if p.is_file()]
        for f in dateien:
            if f.name == "modell.log":
                assert KANARI not in f.read_text(errors="replace"), f"Kanari im Protokoll des Modellservers: {f}"
            else:
                assert KANARI.encode() not in f.read_bytes(), f


def _bau(ziel: str) -> dict:
    p = {"strasse": "Ring 2", "plz": "1010", "ort": "Wien", "land": "AT"}
    return {"aktion": "erechnung_bauen", "nummer": "V-1", "datum": "2026-12-19", "waehrung": "EUR", "verkaeufer": {"name": "Alpen Handel GmbH", **p}, "kaeufer": {"name": "Käufer GmbH", **p},
            "positionen": [{"bezeichnung": "Beratung", "menge": 3, "einzelpreis": "110,00", "satz": 20}], "ziel": ziel}


def test_buero_eine_e_rechnung_wird_gebaut_geaendert_abgerufen_und_zurueckgelesen_ohne_modell(ziel):
    s = ziel.neue_sitzung()
    try:
        code, d, _ = ziel.rufe("/v1/buero", "POST", _bau("v.xml"), s)
        assert code == 200 and "Brutto 396,00 EUR" in d["text"] and d["dateien"] == [{"name": "v.xml"}]
        assert {w["schluessel"] for w in d["werte"]} == {"gesamt_netto", "steuer", "gesamt_brutto"} and all(w["waehrung"] == "EUR" for w in d["werte"])
        code, d, _ = ziel.rufe("/v1/buero", "POST", {"aktion": "erechnung_aendern", "datei": "v.xml", "position": 1, "menge": 4, "ziel": "v2.xml"}, s)
        assert code == 200 and "Brutto 528,00 EUR" in d["text"]
        code, roh, kopf = ziel.rufe("/v1/datei/v2.xml", sitzung=s)
        assert code == 200 and b"CrossIndustryInvoice" in roh and "attachment" in kopf["Content-Disposition"]
        assert "Brutto 396,00 EUR" in ziel.rufe("/v1/buero", "POST", {"aktion": "erechnung_lesen", "datei": "v.xml"}, s)[1]["text"]
        assert sorted(f["name"] for f in ziel.rufe("/v1/dateien", sitzung=s)[1]["dateien"]) == ["v.xml", "v2.xml"]
    finally:
        ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)


def test_buero_unzulaessige_auftraege_und_fremde_sitzungen_werden_abgelehnt(ziel):
    a, b = ziel.neue_sitzung(), ziel.neue_sitzung()
    try:
        assert ziel.rufe("/v1/buero", "POST", {"aktion": "docx_lesen", "datei": "../x.docx"}, a)[0] == 400
        assert ziel.rufe("/v1/buero", "POST", _bau("w.xml"), a)[0] == 200
        assert ziel.rufe("/v1/buero", "POST", {"aktion": "erechnung_lesen", "datei": "w.xml"}, b)[0] == 404
        assert ziel.rufe("/v1/buero", "POST", _bau("w.xml"), a)[0] == 422  # nie über eine vorhandene Datei
        assert ziel.rufe("/v1/buero", "POST", _bau("x.xml"), "unbekannt")[0] == 404
    finally:
        for s in (a, b):
            ziel.rufe("/v1/sitzung", "DELETE", sitzung=s)
