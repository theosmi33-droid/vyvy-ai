"""Der Befehl für Prüfer: genau ein JSON mit allen Pflichtfeldern, auch bei Fehlern; Land als Feld; keine Anweisung an das Modell im sichtbaren Text."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_vyvy_dienst import modell, rufe, sitzung, starte  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live"), str(ROOT / "tools" / "kaggle"), str(ROOT / "tools")]
import blackbox as BB  # noqa: E402
import dateifragen as DF  # noqa: E402

from vyvy_core import beleghinweis, beweis, buerodatei, dialog  # noqa: E402
from vyvy_core import nachrechnung as NR  # noqa: E402

PFLICHT = {"schema", "commit", "volltext", "status", "codebefunde", "vergleich", "hinweise_12", "ungeprueft", "quellen", "rechtsquellen", "laufzeit_s", "fehler", "land"}
RECHNUNG = ["Beispiel GmbH", "RECHNUNG", "Rechnungsnummer: R-77", "Rechnungsdatum: 01.12.2026", "Montage      4 Std. x 50,00 EUR     210,00 EUR", "Summe netto     200,00 EUR", "19 % USt     38,00 EUR", "Rechnungsbetrag     238,00 EUR"]


@pytest.fixture()
def dienst(modell, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VYVY_STAND", "a" * 40)
    d, httpd, url = starte(modell, tmp_path, nativ=True, rate_je_minute=600, stoss=50)
    yield d, url, modell
    httpd.shutdown()
    httpd.server_close()


def _kaggle():
    spec = importlib.util.spec_from_file_location("kaggle_blackbox", ROOT / "tools/kaggle/blackbox.py")
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    return k


def _pdf(tmp_path, zeilen=RECHNUNG, name="rechnung 7.pdf"):
    (p := tmp_path / name).write_bytes(DF._pdf([zeilen]))
    return p


def test_ein_vorgang_ergibt_ein_json_mit_allen_feldern(dienst, tmp_path):
    d, url, m = dienst
    r = subprocess.run([sys.executable, str(ROOT / "tools/live/blackbox.py"), "--datei", str(_pdf(tmp_path)), "--frage", "Stimmt die Rechnung?", "--land", "AT", "--url", url], capture_output=True, text=True)
    aus = json.loads(r.stdout)
    assert r.returncode == 0 and PFLICHT <= set(aus) and aus["commit"] == "a" * 40 and aus["land"] == "AT" and aus["volltext"], aus
    c = aus["codebefunde"][0]
    assert c["gelesen"] and any("R-77" in f["wert"] for f in c["felder"]) and [b["urteil"] for b in c["befunde"] if "210,00" in b["text"]] == ["auffaellig"], c
    assert aus["laufzeit_s"]["gesamt"] >= aus["laufzeit_s"]["antwort"] > 0 and not d._ids, "die Sitzung ist danach beendet"
    assert "Österreich" in json.dumps(m.bodies[-1]["messages"], ensure_ascii=False)


def test_das_ergebnis_des_beweispruefers_hat_ein_eigenes_feld(dienst, tmp_path):
    d, url, _ = dienst
    s = sitzung(url)
    n = BB.hochladen(url, s, _pdf(tmp_path))["name_im_dienst"]
    d._beweise[s] = {frozenset([n]): beweis.Ergebnis("UNSICHER", (NR.Befund("Nachgerechnet in „x“, passt nicht: 4 mal 50,00 ist 200,00", False, "beleg"),))}
    a = rufe(url, "/v1/antwort", "POST", {"frage": "Stimmt die Rechnung?"}, {"X-Vyvy-Sitzung": s})[1]
    assert a["hinweise_12"]["geprueft"] and a["hinweise_12"]["dateien"] == [n] and a["hinweise_12"]["hinweise"] == ["Fällt auf in „x“: 4 mal 50,00 ist 200,00 Bitte am Beleg nachsehen."]


def test_auch_ein_fehler_ist_ein_json(tmp_path):
    for args in (["--datei", str(tmp_path / "fehlt.pdf")], ["--url", "http://127.0.0.1:9"]):
        r = subprocess.run([sys.executable, str(ROOT / "tools/live/blackbox.py"), "--frage", "Was steht da?", *args], capture_output=True, text=True)
        aus = json.loads(r.stdout)
        assert r.returncode == 1 and aus["status"] == "fehler" and aus["fehler"] and PFLICHT <= set(aus)


def test_eine_abgelehnte_datei_steht_im_eingang(dienst, tmp_path):
    (p := tmp_path / "liste.csv").write_text("a;b")
    aus = BB.frage(dienst[1], [p], "Was steht da?")
    assert not aus["eingang"][0]["angenommen"] and aus["eingang"][0]["fehler"] and aus["codebefunde"] == [] and aus["fehler"] is None


def test_das_land_des_aufrufers_gilt_fuer_rechtsfragen_und_ein_genanntes_geht_vor(dienst):
    _, url, m = dienst
    f = "Welche Kündigungsfrist gilt für Angestellte in der Probezeit?"
    assert "Art. 335b" in (a := BB.frage(url, [], f, "CH"))["volltext"] and a["rechtsquellen"]
    assert "Für welches Land" in BB.frage(url, [], f)["volltext"]
    assert "§ 622" in BB.frage(url, [], f.replace("Angestellte", "Angestellte in Deutschland"), "CH")["volltext"] and not m.bodies
    assert rufe(url, "/v1/antwort", "POST", {"frage": f, "land": "FR"}, {"X-Vyvy-Sitzung": sitzung(url)})[0] == 400


def test_markierte_stellen_stehen_einzeln_da(dienst, monkeypatch):
    from vyvy_core import dienst as D

    monkeypatch.setattr(D.Dienst, "_mit_rechtsquellen", staticmethod(lambda *a: "Bitte bis [nicht geprüft: 15.01.2027] zahlen."))
    assert BB.frage(dienst[1], [], "Schreib eine Erinnerung.")["ungeprueft"] == ["15.01.2027"]


def test_keine_anweisung_an_das_modell_im_sichtbaren_text(dienst, tmp_path):
    """Belegsatz vom 24.12.2026, t31: „Sag, dass eine vollständige Prüfung nicht möglich war.“ stand in der Antwort."""
    d, url, m = dienst
    s = sitzung(url)
    n = BB.hochladen(url, s, _pdf(tmp_path, [z.replace("210,00", "200,00") for z in RECHNUNG]))["name_im_dienst"]
    d._beweise[s] = {frozenset([n]): beweis.Ergebnis("UNSICHER")}
    m.antwort_text = ""
    a = rufe(url, "/v1/antwort", "POST", {"frage": "Stimmt die Rechnung?"}, {"X-Vyvy-Sitzung": s})[1]
    assert "Eine vollständige Prüfung war nicht möglich" in a["text"] and "Sag" not in a["text"], a
    assert not dialog._ANWEISUNG.match(beleghinweis.OFFEN.split(". ")[1])


def test_die_gruende_des_kerns_verlieren_ihre_anweisungen():
    t = "Dazu habe ich keine geprüfte Antwort. Nicht belegt: Angaben ohne Quelle; Nenne die vom Programm gerechnete Arbeitszeit ohne Pause. Gefunden habe ich:\n- 8 Stunden"
    assert dialog.ohne_anweisung(t) == "Dazu habe ich keine geprüfte Antwort. Nicht belegt: Angaben ohne Quelle. Gefunden habe ich:\n- 8 Stunden"
    assert dialog.ohne_anweisung("Dazu habe ich keine geprüfte Antwort. Nicht belegt: Nenne die Zahl.") == "Dazu habe ich keine geprüfte Antwort."
    assert dialog.ohne_anweisung("Nenne die Zahl. Das ist die Antwort.") == "Nenne die Zahl. Das ist die Antwort."


def test_eine_ungelesene_seite_gilt_nicht_als_gelesen(dienst, tmp_path, monkeypatch):
    """Kaggle Version 14: ohne eingerichtete Texterkennung stand im JSON „gelesen“, obwohl kein Wort gelesen war."""
    pytest.importorskip("PIL")
    monkeypatch.setattr(buerodatei, "ocr_verfuegbar", lambda: False)
    k = _kaggle()
    (p := tmp_path / "scan.pdf").write_bytes(k.scan(["RECHNUNG 1"], 0.5))
    c = BB.frage(dienst[1], [p], "Welche Nummer?")["codebefunde"][0]
    assert not c["gelesen"] and c["ungelesene_seiten"] == [1] and c["lesehinweise"], c
    with pytest.raises(SystemExit, match="pytesseract"):
        monkeypatch.setattr(k.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 1))
        k.texterkennung(sys.executable)


def test_die_probe_zaehlt_nur_wirklich_gelesene_angaben():
    k = _kaggle()
    d = {"codebefunde": [{"gelesen": True, "felder": [{"bezeichnung": "Brutto", "wert": "972,90"}]}], "volltext": "900,00 plus 72,90"}
    assert k.gelesen(d, ("972.90", "900")) and not k.gelesen(d, ("972.80",))
    assert not k.gelesen({**d, "codebefunde": [{**d["codebefunde"][0], "gelesen": False}]}, ("900",)) and not k.gelesen({**d, "codebefunde": []}, ("900",))


@pytest.mark.skipif(not buerodatei.ocr_verfuegbar(), reason="Scans brauchen die Texterkennung")
def test_die_drei_erfundenen_scans_werden_gelesen(dienst, tmp_path):
    k = _kaggle()
    assert all(p in (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8") for p in k.OCR)
    k.texterkennung(sys.executable)
    for name, land, grad, frage, erwartet, zeilen in k.PROBEN:
        (p := tmp_path / name).write_bytes(k.scan(zeilen, grad))
        aus = BB.frage(dienst[1], [p], frage, land)
        assert aus["codebefunde"][0]["gelesen"], aus
        texte = json.dumps([x["messages"] for x in dienst[2].bodies], ensure_ascii=False)
        assert all(e in texte for e in erwartet), (name, erwartet)
