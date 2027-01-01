"""Feste Büroschreiben (vyvy_core/vorlagen.py) und die Kennzeichnung der Entwürfe ohne Datei (Kriterium 1.6). Das Modell ist ein Ersatzprogramm; echt sind HTTP und der ganze Antwortweg."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_vyvy_dienst import Modell, rufe, starte  # noqa: E402

from vyvy_core import schnellweg as SW  # noqa: E402
from vyvy_core import schreibpruefung  # noqa: E402
from vyvy_core import vorlagen as V  # noqa: E402

BRIEF = "Sehr geehrte Frau Beispiel,\n\n{}\n\nMit freundlichen Grüßen"


@pytest.mark.parametrize("art", sorted(V.NAMEN))
def test_ohne_angaben_steht_nichts_geratenes_im_text(art):
    text = V.fuelle(art, {})
    assert "[" in text and not re.search(r"\d", text), text  # keine Zahl, kein Tag, kein Betrag
    assert "ß" not in V.fuelle(art, {"land": "CH"})


def test_angaben_stehen_woertlich_und_tage_deutsch():
    text = V.fuelle("termin", {"name": "Frau Weber", "anliegen": "die Wartung", "datum": "2027-03-04", "uhrzeit": "14:30", "ort": "", "bis": ""})
    assert "Guten Tag Frau Weber," in text and "04.03.2027 um 14:30" in text and "Ort: [Ort]" in text and "bis zum [Datum]" in text, text
    assert "– erstens\n– zweitens" in V.fuelle("protokoll", {"punkte": "erstens\n- zweitens\n"})
    for doc in ({"datum": "gestern"}, {"name": "x" * 601}, {"name": ["a"]}):
        with pytest.raises(ValueError):
            V.fuelle("termin", doc)
    assert SW.fuehre_aus({"aktion": "reklamation", "nummer": "B-7"}).startswith("Betreff: Reklamation zu B-7")
    assert SW.als_frage({"aktion": "termin", "ort": "Büro"}) == "Termin abstimmen schreiben (ort: Büro)"


@pytest.mark.parametrize(("frage", "art", "name"), [
    ("Schreibe eine Zahlungserinnerung an Frau Beispiel.", "zahlungserinnerung", "Frau Beispiel"),
    ("Formuliere eine Reklamation an Herrn Maier.", "reklamation", "Herr Maier"),
    ("Bitte eine Mail zur Terminabstimmung", "termin", ""),
    ("Schreib ein Kurzprotokoll", "protokoll", ""),
    ("Entwirf eine Antwort auf die Anfrage des Kunden", "kundenantwort", ""),
    ("Schreibe ein Gedicht", "", ""),
])
def test_die_bitte_findet_ihre_vorlage(frage, art, name):
    assert (V.erkenne(frage), V.empfaenger(frage)) == (art, name)


def _antwort(tmp_path, text, frage, **kw):
    modell = Modell()
    modell.antwort_text = text
    dienst, httpd, url = starte(modell, tmp_path, **kw)
    try:
        kopf = {"X-Vyvy-Sitzung": rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]}
        return rufe(url, "/v1/antwort", "POST", {"frage": frage}, kopf)[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        dienst.beenden()
        modell.schliessen()


def test_ein_entwurf_ohne_datei_ist_gekennzeichnet(tmp_path):
    a = _antwort(tmp_path, BRIEF.format("bitte überweisen Sie den offenen Betrag in den nächsten Tagen."), "Schreibe eine Zahlungserinnerung an Frau Beispiel.", dateien_woertlich=True)
    assert a["entwurf"] is True and schreibpruefung.RECHT_UNGEPRUEFT not in a["hinweise"] and "Vorlage des Programms" not in a["text"], a


def test_eine_rechtsbehauptung_ohne_paragraf_bekommt_den_hinweis(tmp_path):
    a = _antwort(tmp_path, BRIEF.format("die Forderung verjährt bereits nach vier Wochen."), "Schreibe eine Zahlungserinnerung an Frau Beispiel.", dateien_woertlich=True)
    assert a["entwurf"] is True and schreibpruefung.RECHT_UNGEPRUEFT in a["hinweise"], a


def test_haelt_das_programm_den_brief_zurueck_steht_die_vorlage_darunter(tmp_path):
    a = _antwort(tmp_path, BRIEF.format("bitte überweisen Sie 5.000,00 EUR bis zum 14.03.2027."), "Schreibe eine Zahlungserinnerung an Frau Beispiel.", dateien_woertlich=True)
    assert a["entwurf"] is True and "Vorlage des Programms" in a["text"] and "Guten Tag Frau Beispiel," in a["text"] and "[Betrag]" in a["text"], a
    assert "5.000" not in a["text"] and "14.03" not in a["text"]


def test_eine_auskunft_ist_kein_entwurf_und_ohne_profil_bleibt_alles_wie_bisher(tmp_path):
    a = _antwort(tmp_path / "a", "Paris.", "Wie heißt die Hauptstadt von Frankreich?", dateien_woertlich=True)
    assert a["entwurf"] is False and a["text"].startswith("Paris"), a
    b = _antwort(tmp_path / "b", BRIEF.format("die Forderung verjährt bereits nach vier Wochen."), "Schreibe eine Zahlungserinnerung an Frau Beispiel.")
    assert b["entwurf"] is False and schreibpruefung.RECHT_UNGEPRUEFT not in b["hinweise"], b
