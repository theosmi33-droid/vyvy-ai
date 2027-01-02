"""Ordnersuche und Aktionsvorschlag im Dienst (POST /v1/ordner, POST /v1/aktion). Modell und Embedding sind Ersatzprogramme; echt sind HTTP, Slots, Einlesen, Sperren und Vertrag."""

import contextlib
import hashlib
import json
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("docx")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ordner_rag import ERSATZ, word  # noqa: E402
from test_vyvy_dienst import Modell, rufe, starte  # noqa: E402

from vyvy_core import ordner_index as I  # noqa: E402
from vyvy_core import ordner_rag as R  # noqa: E402


@pytest.fixture()
def modell():
    m = Modell()
    yield m
    m.schliessen()


@contextlib.contextmanager
def laeuft(modell, tmp_path, **kw):
    dienst, httpd, url = starte(modell, tmp_path, **kw)
    try:
        sitzung = rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
        yield dienst, url, {"X-Vyvy-Sitzung": sitzung}
    finally:
        httpd.shutdown()
        httpd.server_close()
        dienst.beenden()


def verknuepft(tmp_path) -> R.OrdnerRag:
    skript, gguf, merker, unterlagen = tmp_path / "ersatz.py", tmp_path / "modell.gguf", tmp_path / "pids", tmp_path / "unterlagen"
    skript.write_text(ERSATZ, encoding="utf-8")
    gguf.write_bytes(b"ersatz")
    merker.mkdir()
    word(unterlagen / "mietvertrag.docx", "Mietvertrag Gewerberaum", "Die Kündigungsfrist beträgt sechs Monate zum Quartalsende.")
    einbetter = I.Einbetter(befehl=(sys.executable, str(skript), str(merker), str(tmp_path / "dauer")), modell=str(gguf), sha256=hashlib.sha256(b"ersatz").hexdigest())
    rag = R.OrdnerRag(tmp_path / "ablage", einbetter, mandant="live", rollen=frozenset({"buero"}), halt_frist_s=30)
    rag.verknuepfe(unterlagen)
    rag.gib_frei(".")
    return rag


def test_ohne_schalter_gibt_es_beide_wege_nicht(modell, tmp_path):
    with laeuft(modell, tmp_path) as (_, url, kopf):
        assert rufe(url, "/v1/ordner", "POST", {"frage": "Wie lange?"}, kopf)[0] == 404
        assert rufe(url, "/v1/ordner/auftrag", "POST", {"frage": "Wie lange?"}, kopf)[0] == 404
        assert b'data-ordner="nein"' in rufe(url, "/")[1]
        assert rufe(url, "/v1/ordner", kopf=kopf)[0] == 404
        assert rufe(url, "/v1/aktion", "POST", {"bitte": "Lege eine Aufgabe an"}, kopf)[0] == 404
    assert not modell.bodies


def test_die_ordnerfrage_zeigt_woertliche_zeilen_und_haelt_das_einlesen_an(modell, tmp_path):
    rag = verknuepft(tmp_path)
    modell.skript = [{"content": json.dumps({"enthalten": True, "zeilen": [2]})}]
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        assert rag.warte(120), rag.fehler
        code, stand, _ = rufe(url, "/v1/ordner", kopf=kopf)
        assert code == 200 and not stand["liest_ein"] and not stand["fehler"], stand
        code, a, _ = rufe(url, "/v1/ordner", "POST", {"frage": "Welche Kündigungsfrist gilt?"}, kopf)
        assert code == 200 and a["status"] == "ok" and "Die Kündigungsfrist beträgt sechs Monate" in a["text"] and "mietvertrag.docx" in a["text"], a
        assert modell.bodies[-1]["id_slot"] is not None  # im Slot der Sitzung, nicht in irgendeinem
        assert rufe(url, "/v1/ordner", "POST", {"frage": ""}, kopf)[0] == 400
        assert rufe(url, "/v1/ordner", "POST", {"frage": "Wie?"}, {"X-Vyvy-Sitzung": "fremd"})[0] == 404
    assert (tmp_path / "ablage").is_dir() and rag.db.is_file()  # das Ende des Dienstes hält das Einlesen an, der Index bleibt


def _bis(url, kopf, kennung, fertig, frist=30.0) -> dict:
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        code, d, _ = rufe(url, f"/v1/auftrag/{kennung}", kopf=kopf)
        assert code == 200, d
        if fertig(d):
            return d
        time.sleep(0.05)
    raise AssertionError("der Auftrag kam nicht so weit")


def test_die_ordnerfrage_als_auftrag_zeigt_erst_die_vorschau_dann_das_ergebnis(modell, tmp_path):
    rag = verknuepft(tmp_path)
    modell.lang_s = 1.5
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        assert rag.warte(120), rag.fehler
        code, start, _ = rufe(url, "/v1/ordner/auftrag", "POST", {"frage": "LANG: Welche Kündigungsfrist gilt?"}, kopf)
        assert code == 202, start
        d = _bis(url, kopf, start["auftrag"], lambda d: "stellen" in d.get("vorab", {}) and d["status"] == "liest_dateien")
        assert any("sechs Monate" in z["text"] and "mietvertrag.docx" in z["stelle"] for z in d["vorab"]["stellen"]) and "ergebnis" not in d
        modell.skript = []
        d = _bis(url, kopf, start["auftrag"], lambda d: d["status"] == "fertig")
        assert "vorab" not in d and d["ergebnis"]["status"] == "ungueltig" and "sechs Monate" not in d["ergebnis"]["text"]  # die Vorschau ist nie das Ergebnis
        assert rufe(url, f"/v1/auftrag/{start['auftrag']}", kopf=kopf)[0] == 404  # einmal ausgeliefert, dann vergessen
        assert rufe(url, "/v1/ordner/auftrag", "POST", {"frage": " "}, kopf)[0] == 400
        assert b'data-ordner="ja"' in rufe(url, "/")[1]


def test_eine_ordnerfrage_laesst_sich_abbrechen_und_der_server_hoert_auf_zu_rechnen(modell, tmp_path):
    rag = verknuepft(tmp_path)
    modell.lang_s = 20
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        assert rag.warte(120), rag.fehler
        kennung = rufe(url, "/v1/ordner/auftrag", "POST", {"frage": "LANG: Welche Kündigungsfrist gilt?"}, kopf)[1]["auftrag"]
        _bis(url, kopf, kennung, lambda d: d["status"] == "liest_dateien")
        assert rufe(url, "/v1/ordner/auftrag", "POST", {"frage": "Noch eine?"}, kopf)[0] == 409
        assert rufe(url, f"/v1/auftrag/{kennung}", "DELETE", kopf=kopf)[1] == {"status": "abgebrochen"}
        ende = time.monotonic() + 10
        while (not modell.getrennt or rag._antworten) and time.monotonic() < ende:
            time.sleep(0.05)
        assert modell.getrennt == 1 and not rag._antworten and len(modell.bodies) == 1  # keine zweite Stufe nach dem Abbruch


def test_auch_eine_gewoehnliche_frage_haelt_das_einlesen_an(modell, tmp_path):
    rag = verknuepft(tmp_path)
    gezaehlt, echt = [], rag.antwortet

    def zaehle():
        gezaehlt.append(1)
        return echt()

    rag.antwortet = zaehle
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        assert rufe(url, "/v1/antwort", "POST", {"frage": "Was ist ein Protokoll?"}, kopf)[0] == 200
    assert gezaehlt


def test_der_dienst_gleicht_den_ordner_regelmaessig_ab(modell, tmp_path, monkeypatch):
    assert R.ABGLEICH_S <= 150  # Kriterium 2.2: höchstens 300 s, mindestens die Hälfte bleibt fürs Einlesen
    rag = verknuepft(tmp_path)
    jetzt = [1000.0]
    with laeuft(modell, tmp_path, ordner=rag, uhr=lambda: jetzt[0]) as (dienst, url, kopf):
        assert rag.warte(120), rag.fehler
        word(tmp_path / "unterlagen" / "neu.docx", "Angebot", "Der Pauschalpreis beträgt 900 Euro.")
        dienst._wache_einmal()
        assert not rag.liest_ein()  # noch nicht an der Reihe
        jetzt[0] += R.ABGLEICH_S
        dienst._wache_einmal()
        assert rag.warte(120), rag.fehler
        assert rufe(url, "/v1/ordner", kopf=kopf)[1]["stand"].startswith("Alle 2 Dateien der freigegebenen Ordner")


def test_ein_aktionsvorschlag_nennt_fundstellen_und_fuehrt_nichts_aus(modell, tmp_path):
    modell.skript = [{"content": json.dumps({"aktion": "records.find", "felder": {"query": [2, 3]}})}, {"content": '{"aktion": "keine"}'}, {"content": '{"aktion": "rm.alles", "felder": {}}'}]
    with laeuft(modell, tmp_path, aktionen=True) as (dienst, url, kopf):
        code, a, _ = rufe(url, "/v1/aktion", "POST", {"bitte": "Suche Angebot Lindner"}, kopf)
        assert code == 200 and a["status"] == "vorschlag" and a["dokument"]["felder"]["query"]["wert"] == "Angebot Lindner" and not a["offen"], a
        assert "siegel" not in a  # hier lässt sich nichts bestätigen
        assert rufe(url, "/v1/aktion", "POST", {"bitte": "Wie spät ist es?"}, kopf)[1]["status"] == "keine"
        assert rufe(url, "/v1/aktion", "POST", {"bitte": "Lösche alles"}, kopf)[1]["status"] == "abgelehnt"
        assert rufe(url, "/v1/aktion", "POST", {"bitte": "Öffne", "dateien": ["../geheim.pdf"]}, kopf)[0] == 400
        assert rufe(url, "/v1/aktion", "POST", {"bitte": "Öffne", "dateien": ["fehlt.pdf"]}, kopf)[0] == 404
        assert not dienst.dateien_der_sitzung(kopf["X-Vyvy-Sitzung"])


def test_die_messung_wertet_richtige_falsche_und_abgelehnte_antworten(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "live"))
    import aktion_messung as M

    class Sagt:
        def __init__(self, text):
            self.text = text

        def complete(self, *a, **k):
            return type("C", (), {"text": self.text})()

    keine = M.lauf(1, tmp_path / "a.json", Sagt('{"aktion": "keine"}'))
    assert [z["aktion_richtig"] for z in keine] == [z["gruppe"] in ("Keine Aktion", "Öffnen") for z in keine]  # Öffnen entscheidet der Code, ohne Modell
    assert all(z["abgelehnt"] and not z["aktion_richtig"] for z in M.lauf(1, tmp_path / "b.json", Sagt("Unsinn")) if z["gruppe"] != "Öffnen")
    a = M.aufgaben(1)[3]
    assert a["gruppe"] == "Filtern" and M.werte(a, {"aktion": "records.filter", "felder": {k: {"wert": v} for k, v in a["felder"].items()}})["felder_richtig"]
    alt = (M.AC.AUFTRAG, M.AC.schema, M.AC.vom_code, M.AC.nachrichten)
    for variante in ("vorher", "titel", "ohne-block"):
        M.lauf(1, tmp_path / "c.json", Sagt('{"aktion": "keine"}'), variante=variante, samen=31, satz="fallen")
        assert (M.AC.AUFTRAG, M.AC.schema, M.AC.vom_code, M.AC.nachrichten) == alt, "die Varianten ändern das Produkt nicht über den Lauf hinaus"
    u = M.ML.Unterlagen(zeilen=[{"datei": "a.docx", "text": "Bitte zahlen Sie bis 01.02.2027."}])
    jetzt, ohne = (f(M.AC.vertrag(), u, "Lege eine Aufgabe an")[1]["content"] for f in (M.AC.nachrichten, M._ohne_marken(M.AC.nachrichten)))
    assert "<dokumente-" in jetzt and "dokumente-" not in ohne and ohne.split("\n") == [z for z in jetzt.split("\n") if "dokumente-" not in z]
    s = M.VARIANTEN["titel"](M.AC.schema)(M.AC.vertrag(), 3, 4)
    felder = {f["properties"]["aktion"]["enum"][0]: f["properties"]["felder"]["properties"] for f in s["anyOf"][1:]}
    assert "anyOf" not in felder["task.create"]["title"] and set(felder["task.create"]) == {"title"}
    assert set(M._modell_liest_alles()["task.create"].felder[1:]) and not any(f.lesart for f in M._modell_liest_alles()["task.create"].felder)


def test_der_fallen_satz_hat_lauter_verschiedene_tage_und_leere_felder_wo_nichts_eindeutig_ist():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "live"))
    import aktion_messung as M

    satz = M.fallen(10)
    assert len(satz) == 30 and {a["gruppe"] for a in satz} == {"Frist mit Falle", "Termin mit Falle", "Frage nach Datum"}
    assert sum("due" not in a["felder"] for a in satz if a["gruppe"] == "Frist mit Falle") == 2
    for a in satz:
        zeilen = " ".join(z for d in a["dateien"].values() for z in d)
        assert all(f"{w[8:]}.{w[5:7]}.{w[:4]}" in zeilen for k, w in a["felder"].items() if k in ("due", "date")), a


def test_die_tempomessung_ordnet_die_gewaehlten_nummern_den_zeilen_der_anfrage_zu():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "live"))
    import ordner_tempo as T

    from vyvy_core import mikro_fundstelle as MF

    zeilen = [{"datei": "a.docx", "ort": {"absatz": 1}, "text": "Kopf: erste"}, {"datei": "b.docx", "ort": {"absatz": 1}, "text": "zweite"}]
    assert T.zeilen_der_anfrage(MF.nachrichten(zeilen, "Was?", [], "2026-12-28")) == [{"datei": "a.docx", "text": "Kopf: erste"}, {"datei": "b.docx", "text": "zweite"}]
    werte = [{"weg": "ein Durchgang", "eigen": e, "status": s, "da": e, "genannt": e and s == "ok", "gesamt_s": float(n), "vorschau_s": 0.5, "stufen": 1} for n, (e, s) in enumerate([(True, "ok"), (False, "ok"), (False, "keine")], 1)]
    assert "| ein Durchgang | alle | 3 | 1 | 1 | 1 | 1 | 0 | 2.0 | 3.0 | 3.0 | 3 |" in T.tabelle(werte)


def test_die_ordnerfrage_nennt_jede_stelle_einzeln_und_der_stand_die_undurchsuchten_dateien(modell, tmp_path):
    rag = verknuepft(tmp_path)
    (tmp_path / "unterlagen" / "notiz.txt").write_text("wird nicht gelesen", encoding="utf-8")
    modell.skript = [{"content": json.dumps({"enthalten": True, "zeilen": [2]})}]
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        assert rag.warte(120), rag.fehler
        _, stand, _ = rufe(url, "/v1/ordner", kopf=kopf)
        assert stand["nicht_zahl"] == 1 and stand["nicht"][0]["datei"] == "notiz.txt" and stand["nicht"][0]["grund"], stand
        _, a, _ = rufe(url, "/v1/ordner", "POST", {"frage": "Welche Kündigungsfrist gilt?"}, kopf)
        assert a["titel"] == "Gefundene Textstellen (Auszug)" and a["stellen"][0]["datei"] == "mietvertrag.docx" and "sechs Monate" in a["stellen"][0]["zeilen"][0], a
        assert a["text"].startswith(a["titel"]) and isinstance(a["hinweise"], list) and a["hinweise"]


def _lade_hoch(url, kopf, pfad: Path) -> str:
    import urllib.request

    anfrage = urllib.request.Request(url + "/v1/hochladen", data=pfad.read_bytes(), headers={**kopf, "X-Vyvy-Dateiname": pfad.name, "Content-Type": "application/octet-stream"}, method="POST")
    with urllib.request.urlopen(anfrage, timeout=30) as r:
        return json.loads(r.read())["name"]


def test_stellen_aus_hochgeladenen_dateien_sind_woertlich_und_ohne_modelltext(modell, tmp_path):
    word(tmp_path / "angebot.docx", "Angebot 17", "Die Lieferung erfolgt bis zum 03.02.2027.")
    modell.skript = [{"content": json.dumps({"enthalten": True, "zeilen": [2]})}]
    with laeuft(modell, tmp_path) as (_, url, kopf):
        name = _lade_hoch(url, kopf, tmp_path / "angebot.docx")
        code, start, _ = rufe(url, "/v1/fundstellen/auftrag", "POST", {"frage": "Bis wann erfolgt die Lieferung?", "dateien": [name]}, kopf)
        assert code == 202, start
        d = _bis(url, kopf, start["auftrag"], lambda d: d["status"] in ("fertig", "fehler"))
        assert d["status"] == "fertig", d
        e = d["ergebnis"]
        assert e["art"] == "fundstellen" and e["status"] == "ok" and e["titel"] == "Gefundene Textstellen (Auszug)"
        assert e["stellen"] == [{"datei": name, "ort": e["stellen"][0]["ort"], "zeilen": ["Die Lieferung erfolgt bis zum 03.02.2027."]}]
        assert rufe(url, "/v1/fundstellen/auftrag", "POST", {"frage": "Wie?", "dateien": []}, kopf)[0] == 400
        assert rufe(url, "/v1/fundstellen/auftrag", "POST", {"frage": "Wie?", "dateien": ["fehlt.docx"]}, kopf)[0] == 404
        assert rufe(url, "/v1/fundstellen/auftrag", "POST", {"frage": "Wie?", "dateien": ["../x.docx"]}, kopf)[0] == 400
        assert rufe(url, "/v1/fundstellen/auftrag", "POST", {"frage": "Wie?", "dateien": [name]}, {"X-Vyvy-Sitzung": "fremd"})[0] == 404


def test_ein_ordner_wird_auf_der_seite_verknuepft_und_dadurch_nichts_gelesen(modell, tmp_path):
    rag = verknuepft(tmp_path)
    anderer, merken = tmp_path / "anderer", tmp_path / "ordner.txt"
    anderer.mkdir()
    word(anderer / "Rechnungen" / "r.docx", "Rechnung 7")
    with laeuft(modell, tmp_path, ordner=rag, ordner_merken=merken) as (_, url, kopf):
        assert rag.warte(120), rag.fehler
        sende = lambda doc: rufe(url, "/v1/ordner/verknuepfen", "POST", doc, kopf)  # noqa: E731
        assert sende({"pfad": str(anderer)})[0] == 400  # ohne Bestätigung nichts
        assert sende({"pfad": "Rechnungen", "bestaetigt": True})[0] == 422
        assert sende({"pfad": str(Path(anderer.anchor)), "bestaetigt": True})[0] == 422
        assert sende({"pfad": str(tmp_path / "fehlt"), "bestaetigt": True})[0] == 422
        assert sende({"pfad": str(tmp_path), "bestaetigt": True})[0] == 422  # der Index läge darin
        code, stand, _ = sende({"pfad": f'"{anderer}"', "bestaetigt": True})
        assert code == 200 and stand["verknuepft"] == str(anderer.resolve()) and stand["freigaben"] == [] and "Rechnungen" in stand["ordner"], stand
        assert merken.read_text(encoding="utf-8") == str(anderer.resolve())
        assert rufe(url, "/v1/ordner/verknuepfen", "POST", {"pfad": str(anderer), "bestaetigt": True}, {"X-Vyvy-Sitzung": "fremd"})[0] == 404


def test_der_ordnerdialog_nennt_nur_den_pfad(modell, tmp_path, monkeypatch):
    from vyvy_core import ordnerwahl

    rag = verknuepft(tmp_path)
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        monkeypatch.setattr(ordnerwahl, "befehl", lambda *a: None)
        assert rufe(url, "/v1/ordner/waehlen", "POST", {}, kopf)[0] == 404
        monkeypatch.setattr(ordnerwahl, "befehl", lambda *a: [sys.executable, "-c", "print('C:/B\\u00fcro', end='')"])
        monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
        code, a, _ = rufe(url, "/v1/ordner/waehlen", "POST", {}, kopf)
        assert (code, a) == (200, {"pfad": "C:/Büro"})
        assert rag.ordner == (tmp_path / "unterlagen").resolve()  # der Dialog allein verknüpft nichts


def test_der_dialogbefehl_nimmt_windows_powershell_mit_vollem_pfad():
    from vyvy_core import ordnerwahl

    assert ordnerwahl.befehl("linux") is None and ordnerwahl.befehl("darwin") is None
    aufruf = ordnerwahl.befehl("win32")
    assert aufruf[0].endswith("powershell.exe") and "System32" in aufruf[0] and "-STA" in aufruf


def test_mit_eigenen_dateien_schreibt_die_ki_auf_kleinen_rechnern_nichts_frei(modell, tmp_path):
    word(tmp_path / "angebot.docx", "Angebot 17", "Die Lieferung erfolgt bis zum 03.02.2027.")
    wahl = {"content": json.dumps({"enthalten": True, "zeilen": [2]})}
    with laeuft(modell, tmp_path, dateien_woertlich=True) as (_, url, kopf):
        assert "die KI schreibt zu Ihren Dateien nichts frei" in rufe(url, "/")[1].decode()
        _lade_hoch(url, kopf, tmp_path / "angebot.docx")
        modell.skript = [wahl]
        code, a, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Bis wann erfolgt die Lieferung?"}, kopf)
        assert code == 200 and a["art"] == "fundstellen" and a["weg_regel"] == "woertlich", a
        assert a["stellen"][0]["zeilen"] == ["Die Lieferung erfolgt bis zum 03.02.2027."] and "Das ist die Antwort" not in a["text"]
        assert len(modell.bodies) == 1  # nur die Zeilenwahl, keine freie Antwort und keine Prüfung im Hintergrund
        code, a, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Schreibe eine E-Mail an den Lieferanten."}, kopf)
        assert code == 200 and a["status"] == "refused" and "nichts frei" in a["text"], a
        code, a, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Kürze das.", "auswahl": "Ein langer Satz."}, kopf)
        assert code == 200 and a["status"] == "refused", a
        assert len(modell.bodies) == 1
        modell.skript = [wahl]
        code, start, _ = rufe(url, "/v1/auftrag", "POST", {"frage": "Bis wann erfolgt die Lieferung?"}, kopf)
        assert code == 202, start
        d = _bis(url, kopf, start["auftrag"], lambda d: d["status"] in ("fertig", "fehler"))
        assert d["status"] == "fertig" and d["ergebnis"]["art"] == "fundstellen", d


def test_ohne_eigene_datei_antwortet_die_ki_wie_bisher(modell, tmp_path):
    with laeuft(modell, tmp_path, dateien_woertlich=True) as (_, url, kopf):
        code, a, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Wie heißt die Hauptstadt von Frankreich?"}, kopf)
        assert code == 200 and "Das ist die Antwort" in a["text"] and "art" not in a, a


def test_ein_abgebrochener_vorschlag_haelt_den_modellserver_wirklich_an(modell, tmp_path):
    modell.lang_s = 20
    with laeuft(modell, tmp_path, aktionen=True) as (_, url, kopf):
        code, start, _ = rufe(url, "/v1/aktion/auftrag", "POST", {"bitte": "LANG: Suche das Angebot von Lindner"}, kopf)
        assert code == 202, start
        ende = time.monotonic() + 10
        while not modell.anfragen and time.monotonic() < ende:
            time.sleep(0.05)
        assert modell.anfragen  # das Modell rechnet
        assert rufe(url, f"/v1/auftrag/{start['auftrag']}", "DELETE", kopf=kopf)[1] == {"status": "abgebrochen"}
        ende = time.monotonic() + 10
        while not modell.getrennt and time.monotonic() < ende:
            time.sleep(0.05)
        assert modell.getrennt == 1
        modell.skript = [{"content": json.dumps({"aktion": "records.find", "felder": {"query": [2, 3]}})}]
        t0 = time.monotonic()
        code, start, _ = rufe(url, "/v1/aktion/auftrag", "POST", {"bitte": "Suche Angebot Lindner"}, kopf)
        assert code == 202, start
        d = _bis(url, kopf, start["auftrag"], lambda d: d["status"] in ("fertig", "fehler"))
        assert d["status"] == "fertig" and d["ergebnis"]["art"] == "vorschlag" and d["ergebnis"]["status"] == "vorschlag", d
        assert time.monotonic() - t0 < 10  # der Platz war sofort wieder frei
        assert rufe(url, "/v1/aktion/auftrag", "POST", {"bitte": ""}, kopf)[0] == 400
        assert rufe(url, "/v1/aktion/auftrag", "POST", {"bitte": "Öffne", "dateien": ["fehlt.pdf"]}, kopf)[0] == 404


def test_ein_gesperrtes_dialogskript_ist_ein_fehler_und_kein_abbruch(modell, tmp_path, monkeypatch):
    from vyvy_core import ordnerwahl

    assert ordnerwahl._SKRIPT.strip().startswith("$ErrorActionPreference = 'Stop'")
    rag = verknuepft(tmp_path)
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        monkeypatch.setattr(ordnerwahl, "befehl", lambda *a: [sys.executable, "-c", "raise SystemExit(1)"])
        code, a, _ = rufe(url, "/v1/ordner/waehlen", "POST", {}, kopf)
        assert code == 503 and "Pfad eintragen" in a["fehler"], a
        monkeypatch.setattr(ordnerwahl, "befehl", lambda *a: [sys.executable, "-c", "import os; print(os.environ['VYVY_DIALOG_ORDNER'], end='')"])
        monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
        assert rufe(url, "/v1/ordner/waehlen", "POST", {}, kopf)[1] == {"pfad": str(rag.ordner)}  # der verknüpfte Ordner ist vorgewählt
