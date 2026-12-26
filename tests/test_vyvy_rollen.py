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
    ("Fass das zusammen.", NACHRICHT), ("Schreib eine Absage an den Elektriker Brandl.", NACHRICHT), ("ich bin Theres Imhof, antworte für mich kürzer", NACHRICHT), 
    ("Bestätige Herrn Lohse den Termin.", NACHRICHT), ("Herr Lohse hat mir zurückgeschrieben. Schreib ihm danke und bestätige.", NACHRICHT), ("ich bin die Theres, antworte mal für mich", NACHRICHT), ("Er hat nicht geantwortet, sag den Termin ab", NACHRICHT), ("Bestätige den Termin nochmal", NACHRICHT), ("Kann ich das so schicken? Bestätige kurz", NACHRICHT), ("Ich habe das geschickt und warte noch auf eine Antwort", NACHRICHT),
    ("Schreib dem Kunden Brandl eine Absage", NACHRICHT), ("Sag dem Hausmeister Brandl ab", NACHRICHT), ("antworte ihr", NACHRICHT + "\n\n-----Ursprüngliche Nachricht-----\nSehr geehrte Frau Imhof,\nja.\nGrüße\nJan Lohse"),
     ("sag bitte ab", "Lieber Herr Lohse,\nkommen Sie?"), ("sag bitte ab", "Liebe Frau Imhof,\nkommst du?\nGrüße\nTheres Imhof")])
def test_ohne_klare_rollen_keine_zeile(frage, nachricht):
    assert P.rollenzeile(frage, nachricht) == ""


@pytest.mark.parametrize("frage", ["sag bitte ab", "bitte so antworten, sachlich", "antwort bitte: freitag passt"])
@pytest.mark.parametrize("anrede", ["Sehr geehrte Damen und Herren,", "Guten Tag,", "Hallo zusammen,"])
def test_ohne_namentliche_anrede_steht_da_von_wem_die_nachricht_kommt(frage, anrede):
    zeile = P.rollenzeile(frage, f"{anrede}\ndie Rechnung kann ich nicht auf einmal zahlen.\nGrüße\nTheres Imhof")
    assert zeile.startswith("(Die mitgeschickte Nachricht kommt von Theres Imhof.") and "dein Text geht an Theres Imhof" in zeile


@pytest.mark.parametrize("frage", ["die antwort von ihr fehlt noch, fass das zusammen", "was soll ich antworten?", "sie soll bitte antworten, fass zusammen"])
def test_ein_blosses_wort_antwort_ist_noch_kein_antwortwunsch(frage):
    assert P.rollenzeile(frage, NACHRICHT) == ""


def _lauf(anfrage="sag ihr zu", kontext=""):
    return K.Lauf(f"{anfrage}\n\n{P.rollenzeile(anfrage, NACHRICHT)}\n\n„{NACHRICHT}“", "2026-12-23", kontext=kontext)


def test_ein_brief_an_die_person_selbst_wird_beanstandet():
    falsch = "Sehr geehrter Herr Lohse,\n\nder Termin passt.\n\nFreundliche Grüße\nTheres Imhof"
    richtig = "Sehr geehrte Frau Imhof,\n\nder Termin passt.\n\nFreundliche Grüße\nLohse"
    assert len(P.rollen_vertauscht(falsch, _lauf())) == 2 and P.rollen_vertauscht(richtig, _lauf()) == [] and P.rollen_vertauscht("Der Termin passt, 10 Uhr ist frei.", _lauf()) == []
    spaeter = K.Lauf("doch lieber absagen", "2026-12-23", kontext=_lauf().anfrage)
    zu_zweit = K.Lauf("halt, wir kommen zu zweit, der Herr Kofler und ich", "2026-12-23", kontext=_lauf().anfrage)
    assert len(P.rollen_vertauscht(falsch, zu_zweit)) == 2
    assert len(P.rollen_vertauscht(falsch, spaeter)) == 2 and P.rollen_vertauscht(richtig, spaeter) == []


def test_ein_richtiger_brief_wird_nie_beanstandet():
    assert P.rollen_vertauscht("Sehr geehrte Frau Imhof,\n\nvielen Dank, Frau Imhof, der Termin passt.\n\nFreundliche Grüße\n[Name]", _lauf()) == []
    andere = K.Lauf("Schreib jetzt Herrn Lohse eine Notiz dazu", "2026-12-23", kontext=_lauf().anfrage)
    assert P.rollen_vertauscht("Sehr geehrter Herr Lohse,\n\nder Termin steht.\n\nFreundliche Grüße\n[Name]", andere) == []
    neue = K.Lauf("Antworte darauf\n\n„Hallo Frau Imhof, passt Montag? Grüße Jan Lohse“", "2026-12-23", kontext=_lauf().anfrage)
    assert P.rollen_vertauscht("Hallo Herr Lohse,\n\nMontag passt.\n\nGrüße\nTheres Imhof", neue) == []
    einladung = K.Lauf("Schreib eine Einladung, unterschrieben von Theres Imhof", "2026-12-23", kontext=_lauf().anfrage)
    assert P.rollen_vertauscht("Hallo Frau Beck,\n\nkommen Sie am Montag.\n\nGrüße\nTheres Imhof", einladung) == []


def test_bei_mehrdeutigem_ihm_steht_nur_das_sichere_da():
    zeile = P.rollenzeile("Sag ihm ab", NACHRICHT)
    assert zeile == f"{ZEILE})"
    lauf = K.Lauf(f"Sag ihm ab\n\n{zeile}\n\n„{NACHRICHT}“", "2026-12-23")
    assert P.rollen_vertauscht("Sehr geehrter Herr Lohse,\n\nder Termin entfällt.\n\nFreundliche Grüße\nTheres Imhof", lauf) == []


def test_die_rollen_stehen_auch_an_der_folgefrage():
    erste = _lauf().anfrage
    verlauf = [{"role": "user", "content": erste}, {"role": "assistant", "content": "Sehr geehrte Frau Imhof, …"}]
    assert P.rolle_gilt_weiter("halt, doch nicht zusagen, der Herr Kofler und ich kommen später", verlauf).startswith(ZEILE)
    assert "Beide siezen sich" in erste
    for anderes in ("Schreib Frau Beck eine Einladung", "Wann war der Termin?", "Was kostet das?", "Halt, schreib das lieber an Frau Beck", "und jetzt für Herrn Beck", "Ach, und mahne Frau Lohr wegen der 480 Euro", "Und sag Brandl Bescheid", "Schreib Beck, dass die Abnahme steht", "Antworte lieber Karl", "Bitte rechne 19 % von 480 aus"):
        assert P.rolle_gilt_weiter(anderes, verlauf) == "", anderes
