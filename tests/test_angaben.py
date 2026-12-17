"""What the figures of a request mean, read at one place (vyvy_core/angaben.py): number words, rates, months (also the Austrian names), dates without a year, durations."""

from decimal import Decimal

from vyvy_core import angaben as A
from vyvy_core import kern as K
from vyvy_core import tools as T


def test_one_table_of_months_with_the_austrian_and_swiss_forms():
    assert A.monat_nr("Jänner") == 1 and A.monat_nr("Feber") == 2 and A.monat_nr("Maerz") == 3 and A.monat_nr("dez.") == 12
    assert T._MONTH is A.MONAT_NR and T.WEEKDAYS == list(A.WOCHENTAGE)  # the router reads the same table


def test_a_date_without_a_year_is_the_nearest_occurrence_everywhere():
    assert A.datum(15, 1, None, "2026-12-17").isoformat() == "2027-01-15" and A.datum(3, 10, None, "2026-12-17").isoformat() == "2026-10-03"
    assert K._zeitpunkt("15.01. 19:00", "2026-12-17").date().isoformat() == "2027-01-15"  # the time tool reads it the same way as the weekday check
    lauf = K.Lauf(anfrage="Wie viele Tage hat der Februar?", heute="2026-12-17")
    assert "Februar 2027" in K.fuehre_aus("datum", ["Februar"], lauf)  # in December, "Februar" is the next one
    lauf = K.Lauf(anfrage="Treffen am Freitag, 15. Jänner.", heute="2026-12-17")
    assert not K.bedeutung("Wir treffen uns am Freitag, 15. Jänner.", lauf)  # 15.01.2027 is a Friday, also written the Austrian way


def test_durations_in_every_unit_and_as_words():
    assert A.dauern("3 Stunden 20 Minuten, dazu 30 Minuten Puffer") == [Decimal(200), Decimal(30)]
    assert A.dauern("Phase 1 dauert drei Wochen, Phase 2 6 Wochen") == [Decimal(30240), Decimal(60480)]
    assert A.dauer_minuten("1,5 Stunden") == 90 and A.dauer_minuten("3:20") == 200 and A.dauer_minuten("vor 30 Minuten") == -30 and A.dauer_minuten("3 Wochen + 6 Wochen") == 90720


def test_number_words_and_rates():
    assert A.zahlwoerter("Hotel zwei Nächte, drei Wochen, eine Tasse") == "zwei = 2; drei = 3"
    assert A.saetze("19 Prozent Mehrwertsteuer und 2,5 % Skonto") == {Decimal(19), Decimal("2.5")}
