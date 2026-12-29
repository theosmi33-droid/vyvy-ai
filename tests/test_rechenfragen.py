"""vyvy_core/rechenfragen.py: Tage zählt das Programm; freie Textrechnungen bekommen nur einen Hinweis."""

import pytest

from vyvy_core import dialog
from vyvy_core import rechenfragen as RF
from vyvy_core import schnellweg as SW


@pytest.mark.parametrize("text,ende", [
    ("Welches Datum ist 30 Tage nach dem 14.01.2027?", "13.02.2027"), ("Was ist zwei Wochen nach dem 24. Dezember 2026?", "07.01.2027"), ("Welcher Tag ist 3 Monate vor dem 31.05.2027", "28.02.2027"),
    ("14.01.2027 plus 45 Tage, welches Datum?", "28.02.2027"), ("Die Rechnung ist vom 20.12.2026 und 14 Tage später fällig. Wann ist das?", "03.01.2027"), ("Ab dem 3.2.2027 läuft eine Frist von 6 Wochen. Bis wann?", "17.03.2027"),
    ("Bis wann gilt das: 10 Tage ab Rechnungsdatum vom 28.12.2026?", "07.01.2027"), ("Wann sind acht Wochen ab dem 1.3.2027 um?", "26.04.2027"),
])
def test_eine_datumsfrage_beantwortet_das_programm(text, ende):
    doc = RF.datumsrechnung(text)
    assert doc is not None and RF.reine_datumsfrage(text)
    assert f"{ende} (KW" in SW.fuehre_aus(doc).split("\n")[0]


@pytest.mark.parametrize("text", ["Wann ist der 14.01.2027?", "30 Werktage nach dem 14.01.2027?", "Wann sind 30 Tage nach dem 14.01. um?", "14 Tage mit 2 % Skonto, sonst 30 Tage nach dem 3.1.2027: was gilt?",
                                  "Der Termin ist am 14.01.2027, wir brauchen 3 Tage Vorlauf.", "Zwischen dem 3.1.2027 und dem 9.1.2027 liegen wie viele Tage?"])
def test_ohne_eindeutige_rechnung_bleibt_es_beim_modell(text):
    assert RF.datumsrechnung(text) is None


def test_in_einer_schreibbitte_wird_gerechnet_aber_nicht_allein_geantwortet():
    text = "Schreib eine Mail an Huber: Bitte zahlen Sie bis 14 Tage nach dem 03.01.2027."
    assert RF.datumsrechnung(text)["datum"] == "2027-01-03" and not RF.reine_datumsfrage(text)


@pytest.mark.parametrize("text,ja", [("3 Maler brauchen für 4 Räume 8 Stunden. Wie lange brauchen 2 Maler für 4 Räume?", True), ("Wie viel Farbe reicht für 120 m² bei 8 m² je Liter?", True),
                                     ("Wie viel sind 2 % Skonto von 480 Euro?", False), ("Schreib Frau Muster, dass wir 3 Tage brauchen und 2 Leute kommen.", False), ("Wie lange gilt ein Angebot?", False)])
def test_freie_textrechnung(text, ja):
    assert RF.freie_textrechnung(text) is ja


@pytest.mark.parametrize("text,ja", [("Sortiere mir diese Notizen nach Dringlichkeit: Gerüst abbauen, Angebot Huber, Farbe bestellen", True), ("Kannst du das in eine sinnvolle Reihenfolge bringen:\nAbkleben\nSchleifen\nStreichen", True),
                                     ("Bitte ordne die Punkte für die Besprechung: Termine, Material, Urlaub", True), ("Erinnere mich, die Belege zu sortieren: bis Freitag", False), ("Neue Aufgabe: Lager ordnen", False), ("Sortiere meine Aufgaben", False)])
def test_eine_sortierbitte_ist_keine_aufgabe(text, ja):
    assert dialog._ordnet_text(text) is ja
    if ja:
        assert not dialog.WEGE[0].gilt(None, text, "zentral", False)
