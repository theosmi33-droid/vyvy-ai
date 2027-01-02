"""Erststart im Fenster (vyvy_core/einrichtung.py), Einstellungen des Windows-Pakets und die Wege der neuen Oberfläche: ohne Netz und ohne Modell."""
import hashlib
import json
import struct
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from vyvy_core import einrichtung as E
from vyvy_core import paketlage as PL
from vyvy_core import paketstart as PS

INHALT = b"GGUF" + bytes(range(256)) * 40
ANGABEN = {"rolle": "Zeilenauswahl", "repo": "o/r", "revision": "abc", "datei": "sprache.gguf", "bytes": len(INHALT), "sha256": hashlib.sha256(INHALT).hexdigest(), "lizenz": "Apache-2.0"}


@pytest.fixture()
def nur_sprache(monkeypatch, tmp_path):
    monkeypatch.setattr(PS, "modellangaben", lambda: ANGABEN)
    monkeypatch.setattr(PS, "rezeptdatei", lambda: tmp_path / "kein-rezept")


def holt(inhalt=INHALT, anrufe=None):
    def hole(url, ziel, groesse, sage=print, je_block=None):
        if anrufe is not None:
            anrufe.append((url, ziel.stat().st_size if ziel.is_file() else 0))
        ziel.write_bytes(inhalt)
        je_block(len(inhalt))
    return hole


def bis(bedingung, sekunden=10.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


def test_ein_klick_laedt_prueft_und_uebernimmt_die_datei(nur_sprache, tmp_path):
    anrufe = []
    e = E.Einrichtung(tmp_path / "basis", hole=holt(anrufe=anrufe))
    assert e.etwas_fehlt() and anrufe == [], "vor dem Klick geschieht nichts"
    assert e.laden(False) and e.bereit.wait(10)
    ziel = tmp_path / "basis" / "modell" / "sprache.gguf"
    assert ziel.read_bytes() == INHALT and not ziel.with_name("sprache.gguf.teil").exists() and e.status()["phase"] == "starten"
    assert anrufe == [("https://huggingface.co/o/r/resolve/abc/sprache.gguf", 0)] and not E.Einrichtung(tmp_path / "basis").etwas_fehlt()


def test_eine_falsche_pruefsumme_wird_geloescht_und_in_einem_satz_gemeldet(nur_sprache, tmp_path):
    e = E.Einrichtung(tmp_path / "basis", hole=holt(inhalt=b"x" * len(INHALT)))
    e.laden(False)
    assert bis(lambda: "Prüfsumme" in e.meldung)
    assert e.phase == "fragen" and not e.bereit.is_set() and list((tmp_path / "basis" / "modell").glob("sprache*")) == []


def test_anhalten_behaelt_den_angefangenen_teil_und_setzt_spaeter_fort(nur_sprache, tmp_path):
    e = E.Einrichtung(tmp_path / "basis")

    def halb(url, ziel, groesse, sage=print, je_block=None):
        ziel.write_bytes(INHALT[:1000])
        e.abbruch.set()
        je_block(1000)

    e._hole = halb
    e.laden(False)
    teil = tmp_path / "basis" / "modell" / "sprache.gguf.teil"
    assert bis(lambda: e.meldung.startswith("Angehalten")) and teil.stat().st_size == 1000 and e.phase == "fragen"
    anrufe = []
    e._hole = holt(anrufe=anrufe)
    assert bis(lambda: not e._faden.is_alive())
    e.laden(False)
    assert e.bereit.wait(10) and anrufe[0][1] == 1000, "der zweite Abruf beginnt beim angefangenen Teil"


def test_vom_stick_eingelesen_wird_nur_die_datei_mit_der_richtigen_pruefsumme(nur_sprache, tmp_path):
    stick = tmp_path / "stick" / "Vyvy"
    stick.mkdir(parents=True)
    (stick / "falsch.gguf").write_bytes(b"y" * len(INHALT))  # gleiche Größe, anderer Inhalt
    e = E.Einrichtung(tmp_path / "basis", hole=lambda *a, **k: pytest.fail("beim Einlesen wird nichts geladen"))
    assert e.einlesen(str(tmp_path / "stick"), False) and bis(lambda: "fehlt noch" in e.meldung)
    assert "sprache.gguf" in e.meldung and not e.bereit.is_set() and list((tmp_path / "basis" / "modell").glob("*")) == []
    (stick / "umbenannt.bin").write_bytes(INHALT)
    assert bis(lambda: not e._faden.is_alive())
    assert e.einlesen(str(tmp_path / "stick"), False) and e.bereit.wait(10)
    assert (tmp_path / "basis" / "modell" / "sprache.gguf").read_bytes() == INHALT and (stick / "umbenannt.bin").read_bytes() == INHALT
    assert not E.Einrichtung(tmp_path / "x").einlesen("relativ/pfad", False)


def ruf(url, pfad, methode="GET", doc=None, kopf=None):
    r = urllib.request.Request(url + pfad, data=json.dumps(doc).encode() if doc is not None else None, method=methode, headers=kopf or {})
    try:
        with urllib.request.urlopen(r, timeout=10) as a:
            roh = a.read()
            return a.status, json.loads(roh) if "json" in a.headers["Content-Type"] else roh, dict(a.headers)
    except urllib.error.HTTPError as f:
        return f.code, json.loads(f.read() or b"{}"), dict(f.headers)


def test_die_einrichtungsseite_gilt_nur_mit_dem_kennwort_dieses_starts(nur_sprache, tmp_path):
    e = E.Einrichtung(tmp_path / "basis", hole=lambda *a, **k: pytest.fail("ohne Klick kein Abruf"))
    httpd, adresse = E.oeffne(e)
    url, mit = adresse.split("/?s=")[0], {E.KOPF: e.token}
    try:
        assert adresse.startswith("http://127.0.0.1:")
        assert ruf(url, "/health")[1] == {"vyvy": "einrichtung"}
        assert ruf(url, "/")[0] == 403 and ruf(url, "/stand")[0] == 403 and ruf(url, "/stand", kopf={E.KOPF: "geraten"})[0] == 403
        assert ruf(url, "/stand", kopf={**mit, "Origin": "http://fremd.example"})[0] == 403 and ruf(url, "/stand", kopf={**mit, "Host": "fremd.example"})[0] == 403
        assert ruf(url, "/laden?s=" + e.token, "POST", {})[0] == 403, "eine Aktion braucht das Kennwort im Kopf, nicht nur in der Adresse"
        code, seite, kopf = ruf(url, "/?s=" + e.token)
        assert code == 200 and "Vyvy einrichten".encode() in seite and "script-src 'sha256-" in kopf["Content-Security-Policy"]
        assert b"http://" not in seite and b"https://" not in seite and seite.count(b"999px") == 1
        code, stand, _ = ruf(url, "/stand", kopf=mit)
        assert code == 200 and stand["phase"] == "fragen" and [t["id"] for t in stand["teile"]] == ["sprache"] and "ziel" not in stand["teile"][0]
        assert ruf(url, "/beenden", "POST", {}, mit)[0] == 200 and e.ende.is_set() and E.warte(e) is False
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_ohne_offene_seite_endet_das_warten_statt_unsichtbar_zu_laufen(nur_sprache, tmp_path):
    e = E.Einrichtung(tmp_path / "basis")
    assert E.warte(e, uhr=lambda: e.gesehen + E.LEERLAUF_S + 1) is False


def test_ein_zweiter_klick_findet_das_laufende_vyvy(nur_sprache, tmp_path):
    assert PS.laeuft_schon(tmp_path) == ""
    PS.merke_laufend(tmp_path, "http://fremd.example/")
    assert PS.laeuft_schon(tmp_path) == "", "nur eine Adresse auf diesem Rechner gilt"
    e = E.Einrichtung(tmp_path / "basis")
    httpd, adresse = E.oeffne(e)
    try:
        PS.merke_laufend(tmp_path, adresse)
        assert PS.laeuft_schon(tmp_path) == adresse
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert PS.laeuft_schon(tmp_path) == "", "nach dem Ende zählt der Vermerk nicht mehr"


def test_der_dienst_bekommt_die_einstellungen_nur_im_windows_paket(tmp_path):
    ohne, mit = PS.dienst_befehl(8000, tmp_path, tmp_path), PS.dienst_befehl(8000, tmp_path, tmp_path, oberflaeche=True)
    assert "--paket-oberflaeche" not in ohne and mit[-1] == "--paket-oberflaeche" and mit[:-1] == ohne


def test_der_bericht_nennt_weder_pfade_noch_den_benutzer(monkeypatch, tmp_path):
    text = PL.ohne_angaben_zur_person("Start ok\nDatei C:\\Users\\erika\\Büro\\x.docx\n/home/erika/x\n\\\\server\\lohn\nAngemeldet: Erika", name="erika")
    assert text == "Start ok\nAngemeldet: Benutzer"
    (tmp_path / "protokolle").mkdir()
    (tmp_path / "protokolle" / "start.log").write_text("Modellserver gestartet\nOrdner D:\\Lohn\\geheim\n", encoding="utf-8")
    (tmp_path / "messung").mkdir()
    (tmp_path / "messung" / "messung_1.txt").write_text("Median 12 s", encoding="utf-8")
    bericht = PL.bericht(tmp_path, 1)
    assert "Modellserver gestartet" in bericht and "Median 12 s" in bericht and "geheim" not in bericht and str(tmp_path) not in bericht


# ---- Wege der Oberfläche am Dienst ----
docx = pytest.importorskip("docx")
from test_dienst_ordner_aktion import laeuft, verknuepft  # noqa: E402
from test_ordner_rag import word  # noqa: E402
from test_vyvy_dienst import Modell, rufe, sitzung, starte  # noqa: E402


@pytest.fixture()
def modell():
    m = Modell()
    yield m
    m.schliessen()


def hoch(url, kopf, datei: Path):
    code, d, _ = rufe(url, "/v1/hochladen", "POST", roh=datei.read_bytes(), kopf={**kopf, "Content-Type": "application/octet-stream", "X-Vyvy-Dateiname": datei.name})
    assert code == 200, d
    return d["name"]


def test_eine_angehaengte_datei_laesst_sich_aus_dem_gespraech_nehmen(modell, tmp_path):
    word(tmp_path / "angebot.docx", "Angebot 17", "Netto 100,00 EUR")
    word(tmp_path / "rechnung.docx", "Rechnung 3", "Netto 120,00 EUR")
    with laeuft(modell, tmp_path) as (dienst, url, kopf):
        a, b = hoch(url, kopf, tmp_path / "angebot.docx"), hoch(url, kopf, tmp_path / "rechnung.docx")
        fremd = {"X-Vyvy-Sitzung": sitzung(url)}
        assert rufe(url, f"/v1/datei/{a}", "DELETE", kopf=fremd)[0] == 404, "nur das eigene Gespräch"
        assert rufe(url, "/v1/datei/..%2F" + a, "DELETE", kopf=kopf)[0] == 404
        code, d, _ = rufe(url, f"/v1/datei/{a}", "DELETE", kopf=kopf)
        assert code == 200 and [f["name"] for f in d["dateien"]] == [b]
        assert rufe(url, f"/v1/datei/{a}", "DELETE", kopf=kopf)[0] == 404 and rufe(url, f"/v1/karte/{a}", kopf=kopf)[0] == 404
        assert (tmp_path / "angebot.docx").is_file(), "das Original bleibt"


def test_ordner_trennen_beendet_freigaben_und_index_und_laesst_die_dateien(modell, tmp_path):
    rag = verknuepft(tmp_path)
    with laeuft(modell, tmp_path, ordner=rag) as (_, url, kopf):
        assert rufe(url, "/v1/ordner", kopf=kopf)[1]["freigaben"] == ["."]
        code, d, _ = rufe(url, "/v1/ordner/trennen", "POST", {}, kopf)
        assert code == 200 and d["verknuepft"] == "" and d["freigaben"] == [] and not rag.db.exists()
        assert (tmp_path / "unterlagen" / "mietvertrag.docx").is_file()
        assert rufe(url, "/v1/ordner/trennen", "POST", {}, {"X-Vyvy-Sitzung": "fremd"})[0] == 404


def test_speicher_bericht_und_beenden_gibt_es_nur_im_windows_paket(modell, tmp_path):
    for paket in (False, True):
        dienst, httpd, url = starte(modell, tmp_path / str(paket), paket=paket)
        try:
            kopf = {"X-Vyvy-Sitzung": sitzung(url)}
            assert rufe(url, "/v1/beenden", "POST", {}, {"X-Vyvy-Sitzung": "fremd"})[0] == 404
            assert (b'data-paket="ja"' if paket else b'data-paket="nein"') in rufe(url, "/")[1]
            lage, bericht = rufe(url, "/v1/lage", kopf=kopf), rufe(url, "/v1/bericht", kopf=kopf)
            if not paket:
                assert lage[0] == bericht[0] == rufe(url, "/v1/beenden", "POST", {}, kopf)[0] == 404
                continue
            assert lage[0] == 200 and set(lage[1]) == {"vyvy_mib", "rechner_mib", "frei_mib"}
            assert bericht[0] == 200 and bericht[1].decode("utf-8-sig").startswith("Vyvy-Bericht") and "attachment" in bericht[2]["Content-Disposition"]
            assert rufe(url, "/v1/beenden", "POST", {}, kopf)[1] == {"beendet": True}
            assert bis(lambda: _zu(url)), "der Dienst beendet sich"
        finally:
            httpd.shutdown()
            httpd.server_close()
            dienst.beenden()


def _zu(url) -> bool:
    try:
        urllib.request.urlopen(url + "/health", timeout=0.5)
        return False
    except OSError:
        return True


def test_das_programmsymbol_entsteht_ohne_bildbibliothek(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import paket_windows as P

    monkeypatch.setitem(sys.modules, "PIL", None)
    P.symbol(tmp_path / "vyvy.ico")
    daten = (tmp_path / "vyvy.ico").read_bytes()
    assert struct.unpack("<HHH", daten[:6]) == (0, 1, 6)
    eintraege = [struct.unpack("<BBBBHHII", daten[6 + 16 * i:22 + 16 * i]) for i in range(6)]
    assert [e[0] for e in eintraege] == [16, 24, 32, 48, 64, 0]
    assert eintraege[0][-1] == 6 + 16 * 6 and all(a[-1] + a[-2] == b[-1] for a, b in zip(eintraege, eintraege[1:])) and eintraege[-1][-1] + eintraege[-1][-2] == len(daten)
    assert daten[eintraege[-1][-1]:eintraege[-1][-1] + 8] == b"\x89PNG\r\n\x1a\n"
    assert P._im_zeichen(0, 0)[3] == 0 and P._im_zeichen(128, 40) == (15, 76, 92, 255) and P._im_zeichen(70, 70) == (255, 255, 255, 255)
