"""Angekündigter Text statt Text, vertauschter Abzug, fremde Unterschrift (Blindsatz 24.12.2026)."""

from types import SimpleNamespace

from vyvy_core import antwortpruefung as P
from vyvy_core import dialog


def _lauf(frage: str) -> SimpleNamespace:
    return SimpleNamespace(anfrage=frage, kontext="", menschlich=frage, daten="")


def test_eine_ankuendigung_ist_kein_text() -> None:
    lauf = _lauf("Absage an Frau Koch, wir haben uns für jemand anderen entschieden.")
    assert P.nur_angekuendigt("Ich schreibe die Absage für Frau Koch.", lauf)
    assert not P.nur_angekuendigt("Sehr geehrte Frau Koch,\n\nleider müssen wir Ihnen absagen.", lauf)
    assert not P.nur_angekuendigt("Ich erstelle die Datei absage.docx.", lauf)


def test_skonto_und_zahlbetrag_sind_nicht_vertauscht() -> None:
    """In 4 von 22 gespeicherten Läufen der Aufgabe k10 standen beide verkehrt herum, und die Zählung wertete sie als richtig."""
    lauf = _lauf("rechnung 2.480 euro brutto, 3 % skonto wenn wir innerhalb 10 tagen zahlen. was überweisen wir dann?")
    assert P.abzug_und_rest("Die Skonto-Betrag beträgt 2.405,60 Euro. Der zu überweisende Betrag ist 74,40 Euro.", lauf)
    for gut in ("Sie überweisen 2.405,60 Euro. Der Skontobetrag ist 74,40 Euro.", "Der Rechnungsbetrag nach Abzug von 3 % Skonto beträgt 2.405,60 Euro.", "Sie sparen 74,40 Euro und zahlen 2.405,60 Euro."):
        assert not P.abzug_und_rest(gut, lauf), gut


def test_der_wortlaut_von_k10_wird_dauerhaft_abgefangen() -> None:
    """Der Satz stand so in vier gespeicherten Läufen und galt als richtig, weil die gesuchte Zahl darin vorkommt. Geprüft über den ganzen Weg der Antwortprüfung."""
    frage = "Eine Rechnung über 2.380 Euro brutto erlaubt 2 % Skonto bei Zahlung innerhalb von 10 Tagen. Wie viel überweise ich?"
    lauf = SimpleNamespace(anfrage=frage, kontext="", menschlich=frage, daten="", heute="2026-12-24", rechnungen={}, rechenlog=[["rechne", ["r1", "2380*0.98"], "r1 = 2380*0.98 = 2332,40"]], cache={}, prozente=[], genutzt=set(), zeiten={})
    funde = P.beanstande("Die Skonto-Betrag beträgt 2.332,40 Euro. Der zu überweisende Betrag ist 47,60 Euro.", {}, lauf)
    assert any("vertauscht" in f for f in funde), funde


def test_der_absender_der_nachricht_unterschreibt_nicht_die_antwort() -> None:
    nachricht = "Sehr geehrte Damen und Herren,\n\nwir möchten die Preise anheben.\n\nMit freundlichen Grüßen\nVolker Tschirner"
    antwort = "Sehr geehrter Herr Tschirner,\n\nwir bestätigen den Eingang.\n\nMit freundlichen Grüßen\nVolker Tschirner"
    assert P.unterschrift(antwort, "bestätig bitte nur den eingang", nachricht).endswith("[Ihr Name]")


def test_einen_kunden_freundlich_erinnern_ist_ein_schreiben() -> None:
    assert dialog._will_text("der herr severin hat die rechnung R-7742 wohl übersehen. bitte ganz freundlich dran erinnern")
    assert not dialog._will_text("Erinnere mich morgen an Herrn Severin")
