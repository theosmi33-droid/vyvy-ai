"""Monats- und Jahresrechnung (dateutil) und gesetzliche Feiertage (holidays) im Datumwerkzeug des Kerns."""

import datetime as dt

from vyvy_core import feiertage as F
from vyvy_core import kern as K
from vyvy_core import unterlagen_pruefung as U

HEUTE = "2026-12-19"


def datum(frage: str, arg: str) -> str:
    return K.fuehre_aus("datum", [arg], K.Lauf(frage, HEUTE))


def test_ein_monat_nach_dem_monatsende_wird_gekuerzt_und_schaltjahre_stimmen():
    assert "Sonntag, 28.02.2027" in datum("Wann ist 1 Monat nach dem 31.01.2027?", "1 Monat nach 31.01.2027")
    assert "Montag, 28.02.2033" in datum("Fünf Jahre nach dem 29.02.2028?", "5 Jahre nach 29.02.2028")
    assert U._plus_monate(dt.date(2026, 11, 30), 3) == dt.date(2027, 2, 28) and U._plus_monate(dt.date(2026, 3, 31), -1) == dt.date(2026, 2, 28)
    assert U._plus_monate(dt.date(2026, 12, 15), 14) == dt.date(2028, 2, 15)


def test_landesweite_feiertage_der_drei_laender_und_nie_ein_geratenes_land():
    assert F.feiertag(dt.date(2026, 10, 3), "DE") == "Tag der Deutschen Einheit"
    assert F.feiertag(dt.date(2026, 10, 26), "AT") == "Nationalfeiertag" and F.feiertag(dt.date(2026, 8, 1), "CH") == "Nationalfeiertag"
    assert F.feiertag(dt.date(2026, 10, 3), "") == "" and F.feiertag(dt.date(2026, 10, 3), "FR") == "" and F.feiertag(dt.date(2026, 12, 19), "DE") == ""
    assert F.hinweis(dt.date(2026, 12, 19), "DE") == "" and "nicht geprüft" in F.hinweis(dt.date(2026, 12, 25), "DE")


def test_das_datumwerkzeug_nennt_den_feiertag_nur_wenn_das_land_feststeht():
    assert "gesetzlicher Feiertag in Österreich (landesweit): Nationalfeiertag" in datum("In Österreich: was ist am 26.10.2026?", "26.10.2026")
    assert "Feiertag" not in datum("Was ist am 26.10.2026?", "26.10.2026")  # kein Land genannt: nichts angenommen
    assert "Feiertag" not in datum("Deutschland, was ist am 19.12.2026?", "19.12.2026")
    assert "Feiertag" not in datum("Österreich: 3 Tage nach dem 20.10.2026?", "3 Tage nach 20.10.2026")  # 23.10.2026 ist kein Feiertag
    assert "Nationalfeiertag" in datum("Österreich: 6 Tage nach dem 20.10.2026?", "6 Tage nach 20.10.2026")
