"""Fristen aus üblichen Vertragssätzen und Ratenpläne rechnet das Programm (vyvy_core/unterlagen_pruefung.py). Eigene Verträge und Beträge."""

import pytest

from vyvy_core import kern as K
from vyvy_core import unterlagen_pruefung as U

HEUTE = "2026-12-23"


@pytest.mark.parametrize("vertrag,tag", [
    ("Der Vertrag beginnt am 1. März 2025 und läuft bis zum 29. Februar 2028. Er verlängert sich um ein Jahr, wenn er nicht mit einer Frist von drei Monaten zum Ende der Laufzeit gekündigt wird.", "30.11.2027"),
    ("Mietdauer: fest bis 30.06.2029. Der Vertrag verlängert sich, wenn er nicht sechs Monate vor Ablauf schriftlich gekündigt wird.", "31.12.2028"),
    ("Dieser Wartungsvertrag ist befristet bis zum 15.09.2027. Kündigungsfrist vier Wochen.", "18.08.2027"),
    ("Die Vereinbarung gilt bis 31. Jänner 2028; Kündigung mit einer Frist von zwei Monaten.", "30.11.2027")])
def test_letzter_tag_der_kuendigung_aus_dem_vertragsende(vertrag, tag):
    b = U.befunde("Bis wann müssen wir spätestens kündigen?", f"[Vertrag]\n{vertrag}", HEUTE)
    assert len(b) == 1 and "spätestens am" in b[0] and "Annahme" not in b[0] and tag in b[0], b


@pytest.mark.parametrize("frage,teile", [
    ("Ich zahle 3.000 Euro in 4 gleichen Monatsraten ab dem 15.01.2027. Wann ist was fällig?", ["4 Raten, zusammen 3.000,00 Euro", "15.01.2027: 750,00 Euro", "15.04.2027: 750,00 Euro"]),
    ("Die 1.000 Euro sollen in drei Raten bezahlt werden, die erste am 31. Januar 2027.", ["31.01.2027: 333,33 Euro", "28.02.2027: 333,33 Euro", "31.03.2027: 333,34 Euro", "gleicht die Rundung aus"]),
    ("Fünf Monatsraten zu je 120 Franken, erste Rate am 01.03.2027: Mach mir den Ratenplan.", ["5 Raten, zusammen 600,00 Franken", "01.07.2027: 120,00 Franken"]),
    ("Vierteljährliche Teilzahlungen: 8.000 Euro in 4 Teilzahlungen, Beginn 01.02.2027.", ["01.02.2027", "01.05.2027", "01.11.2027: 2.000,00 Euro"]),
    ("Wir treffen uns wöchentlich, erster Termin 11.01.2027, insgesamt 3 Termine. Welche Tage sind das?", ["3 Termine", "11.01.2027; 18.01.2027; 25.01.2027"])])
def test_ratenplan_und_terminreihe(frage, teile):
    b = U.ratenplan(frage)
    assert len(b) == 1 and all(t in b[0] for t in teile), b


@pytest.mark.parametrize("frage", ["Können wir in Raten zahlen?", "2.000 Euro in Raten ab 01.02.2027.", "4 Raten, Rechnung vom 01.12.2026 über 900 Euro, fällig am 15.12.2026.", "In 3 Raten: 500 Euro oder 600 Euro, ab 01.02.2027?", "Wie ist die Zinsrate?"])
def test_ohne_eindeutige_angaben_wird_nichts_gerechnet(frage):
    assert U.ratenplan(frage) == []


def test_der_kern_laesst_die_gerechneten_termine_zu():
    from test_kern import skript

    text = "Der Ratenplan: 15.01.2027: 750,00 Euro, 15.02.2027: 750,00 Euro, 15.03.2027: 750,00 Euro, 15.04.2027: 750,00 Euro."
    r = K.loese(skript({"aktion": "antwort", "art": "daten", "text": text}), "Ich zahle 3.000 Euro in 4 gleichen Monatsraten ab dem 15.01.2027. Liste alle Termine mit Beträgen auf.", HEUTE)
    assert r["status"] == "answered" and "15.04.2027" in r["text"], r
