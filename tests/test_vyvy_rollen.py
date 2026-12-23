"""Wer an wen schreibt (antwortpruefung.rollenzeile, rollen_vertauscht): eigene Nachrichten und Namen."""

import pytest

from vyvy_core import antwortpruefung as P
from vyvy_core import kern as K

NACHRICHT = "Sehr geehrter Herr Lohse,\n\nkönnen Sie am 14.01. um 10 Uhr zur Abnahme kommen?\n\nFreundliche Grüße\nTheres Imhof\nBauleitung Seefeld"
ZEILE = "(Die mitgeschickte Nachricht hat Theres Imhof an Herr Lohse gerichtet."


@pytest.mark.parametrize("frage,nachricht", [
    ("sag ihr bitte zu", NACHRICHT), ("Antworte, dass 11 Uhr besser passt.", NACHRICHT), ("bestätige das", NACHRICHT.replace("\n\n", " ").replace("\n", ", ")), ("Schreib Frau Imhof zurück, dass es klappt.", NACHRICHT),
    ("Absage an Frau Imhof bitte", NACHRICHT), ("ich bin der Lohse, sag zu", NACHRICHT)])
def test_die_rollen_stehen_als_zeile_an_der_frage(frage, nachricht):
    assert P.rollenzeile(frage, nachricht).startswith(ZEILE)


@pytest.mark.parametrize("frage,nachricht", [
    ("Fass das zusammen.", NACHRICHT), ("Schreib eine Absage an den Elektriker Brandl.", NACHRICHT), ("ich bin Theres Imhof, antworte für mich kürzer", NACHRICHT), ("sag bitte ab", "Guten Tag,\nkommen Sie?\nGrüße\nTheres Imhof"),
    ("sag bitte ab", "Sehr geehrte Damen und Herren,\nkommen Sie?\nGrüße\nTheres Imhof"), ("sag bitte ab", "Lieber Herr Lohse,\nkommen Sie?"), ("sag bitte ab", "Liebe Frau Imhof,\nkommst du?\nGrüße\nTheres Imhof")])
def test_ohne_klare_rollen_keine_zeile(frage, nachricht):
    assert P.rollenzeile(frage, nachricht) == ""


def _lauf(anfrage="sag ihr zu", kontext=""):
    return K.Lauf(f"{anfrage}\n\n{P.rollenzeile(anfrage, NACHRICHT)}\n\n„{NACHRICHT}“", "2026-12-23", kontext=kontext)


def test_ein_brief_an_die_person_selbst_wird_beanstandet():
    falsch = "Sehr geehrter Herr Lohse,\n\nder Termin passt.\n\nFreundliche Grüße\nTheres Imhof"
    richtig = "Sehr geehrte Frau Imhof,\n\nder Termin passt.\n\nFreundliche Grüße\nLohse"
    assert len(P.rollen_vertauscht(falsch, _lauf())) == 2 and P.rollen_vertauscht(richtig, _lauf()) == [] and P.rollen_vertauscht("Der Termin passt, 10 Uhr ist frei.", _lauf()) == []
    spaeter = K.Lauf("doch lieber absagen", "2026-12-23", kontext=_lauf().anfrage)
    assert len(P.rollen_vertauscht(falsch, spaeter)) == 2 and P.rollen_vertauscht(richtig, spaeter) == []
