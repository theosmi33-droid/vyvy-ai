"""Die Prüfungen für Schreiben aus Vorgaben (vyvy_core/schreibpruefung.py): beanstanden nur, was sich sicher sagen lässt."""

import pytest

from vyvy_core import antwortpruefung as A
from vyvy_core import kern as K
from vyvy_core import schreibpruefung as S


class Lauf:
    def __init__(self, anfrage):
        self.anfrage, self.kontext = anfrage, ""


ANFRAGE = "bitte absagen, die Stelle ist schon besetzt\n\n„Sehr geehrte Damen und Herren,\nich bewerbe mich auf Ihre Stelle als Lagerist.\nMit freundlichen Grüßen\nTilo Wernecke“"


def test_eine_antwort_an_damen_und_herren_statt_an_den_absender_wird_beanstandet():
    aus = S.beanstande("Sehr geehrte Damen und Herren,\n\ndie Stelle ist besetzt.", Lauf(ANFRAGE))
    assert any(p.startswith("Ein Brief an Tilo Wernecke") for p in aus)
    assert S.beanstande("Sehr geehrter Herr Wernecke,\n\ndie Stelle ist leider besetzt.", Lauf(ANFRAGE)) == []


def test_wer_die_saetze_des_anderen_als_eigene_uebernimmt_wird_beanstandet():
    assert any("aus Sicht der Person" in p for p in S.beanstande("Sehr geehrter Herr Wernecke,\n\nich bewerbe mich auf die Stelle als Lagerist.", Lauf(ANFRAGE)))


def test_ein_schreiben_ohne_anrede_wird_beanstandet_eine_notiz_nicht():
    assert any(p.startswith("Ein Brief braucht eine Anrede") for p in S.beanstande("Die Stelle ist leider schon besetzt, wir sagen ab.", Lauf("schreib ihr eine Absage")))
    assert S.beanstande("Ab Montag liegt der Schlüssel bei Petra.", Lauf("kurze Notiz fürs Team zum Schlüssel")) == []
    assert S.beanstande("Letzte Mahnung. Sehr geehrter Herr Petz, bitte zahlen Sie.", Lauf("letzte Mahnung an Herrn Petz")) == []


@pytest.mark.parametrize("vorgabe,text", [
    ("Karte: 14 Jahre zusammengearbeitet", "Vierzehn Jahre durften wir zusammenarbeiten."),
    ("Einladung, 90 min ab 13 Uhr", "von 13.00 bis 14.30 Uhr"),
    ("alle 2 wochen ab 12.1., insgesamt 3 mal", "12.01.2027, 26.01.2027, 09.02.2027"),
    ("Angebot 1480 euro bis 31.1.27, max 3 Sätze", "1.480,00 Euro, gültig bis 31. Jänner"),
    ("nicht dazuschreiben dass der andere nur 290 nimmt, ab 2027", "ab 2027"),
])
def test_dieselbe_angabe_in_anderer_schreibweise_gilt(vorgabe, text):
    assert S.fehlende_angaben(vorgabe, text) == []


def test_eine_fehlende_oder_verdrehte_angabe_faellt_auf():
    assert S.fehlende_angaben("Montage am 20. Jänner, Anfahrt 45 Euro, ab 9 Uhr", "Montage am 20. Jänner ab 9. Januar") == ["45"]
    assert S.fehlende_angaben("bis 8.1. Bescheid", "bitte Bescheid") == ["8.1."]


@pytest.mark.parametrize("frage,land,ja", [("schreib ihr, Schweizer Schreibweise bitte", "", True), ("schreib ihr", "CH", True), ("schreib ihr", "DE", False), ("schreib nach Zürich", "", False), ("Schweizer Schreibweise", "AT", False)])
def test_schweizer_schreibweise_nur_auf_wunsch_oder_bei_land_ch(frage, land, ja):
    assert S.schweizer(frage, land) is ja


def test_namen_mit_scharfem_s_bleiben():
    assert S.ohne_scharfes_s("Grüße an Frau Weiß, die Straße ist groß.", "schreib Frau Weiß") == "Grüsse an Frau Weiß, die Strasse ist gross."


def test_der_kern_zeigt_das_schreiben_auch_wenn_die_korrektur_nichts_aendert():
    for p in S.beanstande("Die Stelle ist leider schon besetzt, wir sagen ab.", Lauf(ANFRAGE.replace("absagen", "absagen bis 8.1."))):
        assert p.startswith(("Ein Brief", "Der Text lässt Angaben")), p
    assert hasattr(K, "brief_zeilen") and A.beanstande


def test_eine_rueckfrage_und_eine_rechenfrage_sind_kein_schreiben():
    assert S.beanstande("Gern, was soll in der Mail stehen?", Lauf("Schreib Herrn Meier eine kurze Mail.")) == []
    assert not S.ist_auftrag("Ich brauche ein Angebot über vier Positionen. Wie hoch ist der Gesamtbetrag brutto?")
    assert S.fehlende_angaben("es sind nur drei Positionen, schreib ihr kurz", "Sehr geehrte Frau Brandt, der Betrag sinkt.") == []
    assert not S.ist_auftrag("der will 226,50 kilometergeld. check mal bitte ob das stimmt, sonst sag mir den richtigen betrag")
    assert not S.ist_auftrag("bis wann könnten wir da noch gratis absagen")
    assert not S.ist_auftrag("wenn ich noch vor silvester kündige, wann ist dann mein letzter arbeitstag?")
    assert S.ist_auftrag("kündige unseren wartungsvertrag zum nächstmöglichen termin") and S.ist_auftrag("kannst du ihr schreiben dass wir absagen?")


def test_stueckpreis_und_steuersatz_muessen_nicht_wiederholt_werden():
    vorgabe = "drei Tische zu je 100 Euro netto plus 19 Prozent Umsatzsteuer"
    assert S.fehlende_angaben(vorgabe, "netto 300,00 Euro, zuzüglich 57,00 Euro Umsatzsteuer, brutto 357,00 Euro.") == []
    assert S.fehlende_angaben("Anfahrt 45 Euro berechnen wir nicht", "Die Anfahrt berechnen wir nicht.") == ["45"]
