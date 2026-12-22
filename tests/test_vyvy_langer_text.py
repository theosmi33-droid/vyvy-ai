"""Zusammenfassen eines langen Textes: weglassen ist erlaubt, hinzufügen nicht, und was an Beträgen und Daten fehlt, nennt das Programm.

Anlass: Läufe 51173974320 und 51173982446 (22.12.2026): Nach sechs Minuten kam der Text unverändert zurück, weil jede Zahl, jedes Datum und jeder Name in zwei bis drei Sätzen stehen musste.
Nachweisstand: Modell als Attrappe."""

import pytest

from tests.test_vyvy_dienst import Modell, rufe, sitzung, starte
from vyvy_core import dienst as D

FUELLSATZ = "Besprochen wurde die Ordnung im Archiv, und alle waren mit dem Stand zufrieden. "
LANG = "Beschluss: Das Büro zieht am 12.04.2027 um. " + FUELLSATZ * 18 + "Für Bildschirme werden 4.800,00 Euro freigegeben. Frau Winter fragt am 03.02.2027 nach."
KURZ = "Frau Winter zieht am 12.04.2027 um. Die Kosten betragen 4.800,00 Euro, zahlbar am 03.02.2027."


@pytest.fixture()
def welt(tmp_path):
    m = Modell()
    _, httpd, url = starte(m, tmp_path, nativ=True)
    yield m, url, sitzung(url)
    httpd.shutdown()
    httpd.server_close()
    m.schliessen()


def frage(url, s, auswahl, text="Fasse das zusammen:"):
    return rufe(url, "/v1/antwort", "POST", {"frage": text, "auswahl": auswahl}, {D.SITZUNG_KOPF: s})[1]


def test_eine_kurze_fassung_wird_beim_ersten_mal_angenommen_und_nennt_was_fehlt(welt):
    m, url, s = welt
    m.skript = [{"content": "- Das Büro zieht am 12.04.2027 um."}]
    doc = frage(url, s, LANG)
    assert doc["status"] == "written" and doc["text"].startswith("- Das Büro zieht am 12.04.2027 um.") and len(m.bodies) == 1
    hinweis = doc["text"].split("\n\n")[-1]
    assert "4.800,00 Euro" in hinweis and "03.02.2027" in hinweis and "12.04.2027" not in hinweis


def test_was_nicht_im_text_steht_wird_weiter_abgelehnt(welt):
    m, url, s = welt
    m.skript = [{"content": "- Umzug am 12.05.2027, Kosten 5.900,00 Euro."}] * 2
    doc = frage(url, s, LANG)
    assert doc["status"] == "fallback" and "5.900" not in doc["text"] and len(m.bodies) == 2


def test_ein_kurzer_text_muss_wie_bisher_alles_behalten(welt):
    m, url, s = welt
    m.skript = [{"content": "Frau Winter zieht am 12.04.2027 um."}] * 2
    assert frage(url, s, KURZ)["status"] == "fallback" and len(m.bodies) == 2


def test_beim_kuerzen_eines_langen_textes_bleibt_jede_angabe_pflicht(welt):
    """Kürzen heißt: derselbe Text, knapper. Nur eine Zusammenfassung darf auswählen."""
    m, url, s = welt
    m.skript = [{"content": "Das Büro zieht am 12.04.2027 um."}] * 2
    assert frage(url, s, LANG, "Kürze das:")["status"] == "fallback"
