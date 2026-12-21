"""Speichergrenzen der Büro-Dateien (vyvy_core/bueroweg.py, vyvy_core/dienst.py): Die Zahl der Dateien und ihre Gesamtgröße je Gespräch gelten für Uploads UND für Ergebnisse von Aufträgen, und der Dienst
hat eine Obergrenze für alle Gespräche zusammen (das flüchtige Laufwerk des Containers ist begrenzt). Befund 20.12.2026: die Grenze von 20 Dateien galt nur für Uploads; Aufträge konnten ohne Grenze Dateien
schreiben (Kopien bis 10 MB, 60 Aufträge je Minute) und das Laufwerk füllen. Nachweisstand: Grenzen mit kleinen Dateien und verkleinerten Werten geprüft; ein volles Laufwerk im Container ist nicht gemessen."""

import pytest

from tests.test_vyvy_bueroweg import Skript, docx_bytes, pdf_bytes, rechnung_doc
from vyvy_core import bueroweg as BW
from vyvy_core import dienst as DI
from vyvy_core.llm import LlamaServer


def bauen(i: int) -> dict:
    return {**rechnung_doc("DE", "EUR", 19), "ziel": f"r{i}.xml"}


def gross(n: int) -> bytes:
    """Eine lesbare PDF von genau n Byte, hinten mit Füllbytes aufgefüllt (der Dienst prüft beim Hochladen, ob die Datei zu öffnen ist)."""
    pdf = pdf_bytes()
    return pdf + b"\n%" + b"0" * (n - len(pdf) - 2)


# ---------------------------------------------------------------- je Gespräch
def test_auch_ergebnisse_von_auftraegen_zaehlen_zu_den_zwanzig_dateien(tmp_path):
    for i in range(BW.MAX_DATEIEN):
        BW.fuehre_aus_dict(bauen(i), tmp_path)
    with pytest.raises(ValueError, match="Mehr als 20 Dateien"):
        BW.fuehre_aus_dict(bauen(99), tmp_path)
    assert not (tmp_path / "r99.xml").exists() and len(BW.liste(tmp_path)) == BW.MAX_DATEIEN


def test_gemischt_upload_und_ergebnis_teilen_sich_dieselbe_grenze(tmp_path):
    for i in range(BW.MAX_DATEIEN - 1):
        BW.speichere(tmp_path, f"u{i}.pdf", pdf_bytes())
    BW.fuehre_aus_dict(bauen(0), tmp_path)
    with pytest.raises(ValueError, match="Mehr als 20 Dateien"):
        BW.speichere(tmp_path, "noch_eine.pdf", pdf_bytes())


def test_die_gesamtgroesse_je_gespraech_ist_begrenzt_fuer_uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(BW, "MAX_GESAMT", 100_000)
    BW.speichere(tmp_path, "a.pdf", gross(60_000))
    with pytest.raises(ValueError, match="dürfen zusammen höchstens"):
        BW.speichere(tmp_path, "b.pdf", gross(60_000))
    assert BW.liste(tmp_path) == ["a.pdf"] and BW.speichere(tmp_path, "c.pdf", gross(1_000)) == "c.pdf"


def test_ein_auftrag_der_eine_kopie_schreiben_will_braucht_platz_fuer_diese_kopie(tmp_path, monkeypatch):
    BW.speichere(tmp_path, "a.docx", docx_bytes())
    gr = (tmp_path / "a.docx").stat().st_size
    monkeypatch.setattr(BW, "MAX_GESAMT", gr + gr // 2)
    with pytest.raises(ValueError, match="höchstens"):
        BW.fuehre_aus_dict({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"Angebot": "Offerte"}, "ziel": "b.docx"}, tmp_path)
    assert BW.liste(tmp_path) == ["a.docx"]
    assert BW.fuehre_aus_dict({"aktion": "docx_lesen", "datei": "a.docx"}, tmp_path).text  # Lesen braucht keinen Platz und geht weiter


def test_ein_ergebnis_das_den_ordner_ueber_die_grenze_bringt_wird_geloescht_und_gemeldet(tmp_path, monkeypatch):
    BW.speichere(tmp_path, "a.docx", docx_bytes())
    gr = (tmp_path / "a.docx").stat().st_size
    monkeypatch.setattr(BW, "MAX_GESAMT", 2 * gr + 1000)

    def schreibt_viel(auftrag, ordner):
        (ordner / "b.docx").write_bytes(b"PK" + b"0" * (3 * gr))
        return BW.Ergebnis(text="fertig", dateien=["b.docx"])

    monkeypatch.setattr(BW, "_ausfuehren", schreibt_viel)
    with pytest.raises(ValueError, match="nicht gespeichert"):
        BW.fuehre_aus_dict({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"x": "y"}, "ziel": "b.docx"}, tmp_path)
    assert BW.liste(tmp_path) == ["a.docx"]


# ---------------------------------------------------------------- im Dienst: alle Gespräche zusammen
@pytest.fixture()
def dienst_mit(tmp_path):
    modelle = []

    def baue(speicher_max: int):
        modell = Skript([{"aktion": "antwort", "args": [], "art": "wissen", "text": "ok"}])
        modelle.append(modell)
        return DI.Dienst(LlamaServer(modell.url, timeout=20), tmp_path / "daten", rate_je_minute=600, stoss=50, speicher_max=speicher_max)

    yield baue
    for m in modelle:
        m.httpd.shutdown()


def test_der_dienst_nimmt_nichts_mehr_an_wenn_der_gesamtspeicher_voll_ist_und_sagt_es_in_einem_satz(dienst_mit):
    klein = dienst_mit(100_000)
    a, b = klein.neue_sitzung(), klein.neue_sitzung()
    assert klein.hochladen(a, "a.pdf", gross(60_000))[0] == 200
    assert klein.hochladen(b, "b.pdf", gross(30_000))[0] == 200
    code, antwort = klein.hochladen(a, "c.pdf", gross(20_000))
    assert code == 507 and antwort["fehler"] == DI.SPEICHER_VOLL and "daten" not in antwort["fehler"]
    assert klein.hochladen(b, "d.pdf", gross(5_000))[0] == 200  # was noch hineinpasst, geht weiter


def test_ein_auftrag_mit_neuer_datei_wird_bei_vollem_speicher_abgelehnt_lesen_geht_weiter(dienst_mit):
    klein = dienst_mit(BW.MAX_BYTES + 100_000)  # ein Ergebnis kann so groß sein wie ein Upload: darum bleibt MAX_BYTES frei
    s = klein.neue_sitzung()
    assert klein.hochladen(s, "a.pdf", gross(99_000))[0] == 200
    assert klein.hochladen(s, "p.pdf", pdf_bytes())[0] == 200
    code, antwort = klein.buero(s, bauen(1))
    assert code == 507 and antwort["fehler"] == DI.SPEICHER_VOLL
    code, antwort = klein.buero(s, {"aktion": "pdf_lesen", "datei": "p.pdf"})
    assert code == 200 and "Mahnung Nummer 7" in antwort["text"]


def test_ein_voller_datentraeger_ist_507_und_kein_absturz_ohne_pfad(dienst_mit, monkeypatch):
    klein = dienst_mit(DI.SPEICHER_MAX)
    s = klein.neue_sitzung()

    def voll(*a, **k):
        raise OSError(28, "No space left on device: /run/vyvy/daten/dateien/geheimer-pfad")

    monkeypatch.setattr(BW, "speichere", voll)
    code, antwort = klein.hochladen(s, "a.pdf", pdf_bytes())
    assert code == 507 and "geheimer-pfad" not in antwort["fehler"] and "No space" not in antwort["fehler"]
    monkeypatch.setattr(BW, "fuehre_aus", voll)
    code, antwort = klein.buero(s, bauen(1))
    assert code == 507 and "geheimer-pfad" not in antwort["fehler"]
