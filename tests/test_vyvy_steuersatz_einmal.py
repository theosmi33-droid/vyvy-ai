"""Der Steuersatz gilt je Betrag genau einmal und auf den Nettobetrag; ein Arbeitstag wird auch erkannt, wenn das Arbeitswort erst in der Frage steht (Läufe 50484622871, 19.12.2026, ungesehene Varianten)."""



import pytest

from vyvy_core import kern as K
from vyvy_core import unterlagen_pruefung as U

HEUTE = "2026-12-19"
DRUCKER = "Ein Drucker kostet 310 Euro netto. Was kostet er brutto bei 19 Prozent?"


def test_der_satz_zweimal_in_einem_ausdruck_wird_abgelehnt():
    with pytest.raises(ValueError, match="mehrfach"):
        K.fuehre_aus("rechne", ["drucker", "(310 + 310 * 0.19) * 1.19"], K.Lauf(DRUCKER, HEUTE))


@pytest.mark.parametrize("ausdruck", ["310 * 1.19", "310 * (1 + 19/100)", "310 + 310 * 0.19", "(310 * 1.19)"])
def test_der_satz_einmal_wird_angenommen(ausdruck):
    lauf = K.Lauf(DRUCKER, HEUTE)
    assert "368,90" in K.fuehre_aus("rechne", ["drucker", ausdruck], lauf)


def test_zwei_verschiedene_saetze_sind_erlaubt():
    lauf = K.Lauf("Rechnung über 1.000 Euro netto mit 19 Prozent Umsatzsteuer. Dazu 2 Prozent Skonto. Was ist der Betrag?", HEUTE)
    assert "1" in K.fuehre_aus("rechne", ["betrag", "1000 * 1.19 * (1 - 2/100)"], lauf)


def test_der_satz_auf_den_bruttobetrag_der_fruehren_rechnung_wird_abgelehnt():
    kontext = "Wir bieten zwei Positionen zu je 175 Euro netto an, dazu 20 Prozent Umsatzsteuer. Wie viel ist das brutto?\nKorrektur: es sind vier Positionen."
    lauf = K.Lauf("Bitte schreib Herrn Gruber eine freundliche Mail mit dem neuen Gesamtbetrag.", HEUTE, kontext=kontext)
    lauf.rechenlog.append(["rechne", ["brutto", "(2 * 175) * 1.20"], "brutto = (2 * 175) * 1.20 = 420,00"])
    lauf.daten += "\n420"
    with pytest.raises(ValueError, match="Bruttobetrag der früheren Rechnung"):
        K.fuehre_aus("rechne", ["brutto", "(420 * 1.20)"], lauf)
    assert "= 840" in K.fuehre_aus("rechne", ["brutto", "(4 * 175) * 1.20"], K.Lauf("Bitte schreib Herrn Gruber eine freundliche Mail mit dem neuen Gesamtbetrag.", HEUTE, kontext=kontext))


def test_arbeitstag_mit_dem_arbeitswort_erst_in_der_frage():
    text = "Ich war heute von 07:45 bis 15:30 im Büro, mit 40 Minuten Pause. Wie viele Minuten habe ich gearbeitet?"
    tag = " ".join(U.arbeitstag(text))
    assert "425 Minuten" in tag and "Pause 40 Min." in tag


def test_ein_zeitbereich_ohne_genannte_pause_ist_kein_arbeitstag():
    assert U.arbeitstag("Der Termin ist von 08:00 bis 09:00. Wie lange habe ich gearbeitet?") == []
    assert U.arbeitstag("Die Besprechung läuft von 08:00 bis 09:00 und von 10:00 bis 11:00, mit 15 Minuten Pause. Wie lange habe ich gearbeitet?") == []


BEFUND_TAG = "Prüfung eines Arbeitstags aus den Angaben (vom Programm gerechnet): Anwesenheit 10,5 h, Pause 45 Min., Arbeitszeit ohne Pause 9,75 h = 585 Minuten"


def _tag_lauf():
    lauf = K.Lauf("Die feste Pause war von 12:00 bis 12:45. Wie beurteilst du den Tag?", HEUTE)
    lauf.befunde = BEFUND_TAG
    return lauf


@pytest.mark.parametrize("antwort", ["Du hast 9 Stunden 45 Minuten gearbeitet.", "Die Arbeitszeit beträgt 585 Minuten.", "Netto 9,75 Stunden.", "Das sind 9:45 ohne Pause."])
def test_die_gerechnete_arbeitszeit_in_der_antwort_ist_in_ordnung(antwort):
    assert K.arbeitstag_ausweisen(antwort, _tag_lauf()) == []


def test_eine_antwort_mit_nur_der_anwesenheit_wird_beanstandet_und_eine_rueckfrage_nicht():
    p = K.arbeitstag_ausweisen("Ihr Arbeitstag von 08:00 bis 18:30 beträgt insgesamt 10,5 Stunden. Die Pause von 45 Minuten reicht.", _tag_lauf())
    assert p and "9 Stunden 45 Minuten" in p[0] and "585 Minuten" in p[0]
    assert K.arbeitstag_ausweisen("Welche Pause war es genau?", _tag_lauf()) == []
    assert K.arbeitstag_ausweisen("irgendwas", K.Lauf("x", HEUTE)) == []  # ohne Befund des Programms nichts zu prüfen
