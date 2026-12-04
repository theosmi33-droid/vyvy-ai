import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.locale import dach  # noqa: E402

DE = "Bitte prüfen Sie die Rechnung und senden Sie uns die Angaben für den Termin, der im Kalender eingetragen ist, wir sind auch am Freitag erreichbar."
EN = "Please check the invoice and send us the details for the appointment that is in the calendar, we will also be available on Friday for this."
FR = "Veuillez vérifier la facture et nous envoyer les détails pour le rendez-vous qui est dans le calendrier, nous sommes aussi disponibles vendredi pour vous."


def test_language_detection_by_stop_words_and_short_texts_are_not_judged():
    assert dach.detect_language(DE)[0] == "de" and dach.detect_language(EN)[0] == "en" and dach.detect_language(FR)[0] == "fr"
    assert dach.detect_language("Guten Tag")[0] is None
    assert dach.detect_language("xyz " * 20)[0] == "other"


def test_a_german_text_passes_and_an_english_answer_is_flagged():
    assert dach.validate_output(DE, "de-DE") == []
    kinds = [i["kind"] for i in dach.validate_output(EN, "de-AT")]
    assert kinds == ["language"]


def test_swiss_spelling_and_number_styles():
    assert [i["kind"] for i in dach.validate_output("Die Straße kostet 1'190.00 CHF.", "de-CH")] == ["spelling"]
    assert dach.validate_output("Die Strasse kostet 1'190.00 CHF.", "de-CH") == []
    assert [i["text"] for i in dach.validate_output("Summe 1.190,00 CHF", "de-CH") if i["kind"] == "number"] == ["1.190,00"]
    assert [i["text"] for i in dach.validate_output("Summe 1,190.00 EUR", "de-DE") if i["kind"] == "number"] == ["1,190.00"]
    assert dach.validate_output("Summe 1.190,00 EUR", "de-AT") == []


def test_dates_and_clock_times_in_foreign_style():
    kinds = {i["kind"] for i in dach.validate_output("Termin am 12/04/2026 um 2 PM", "de-DE")}
    assert kinds == {"date", "time"}
    assert dach.validate_output("Termin am 04.12.2026 um 14:30 Uhr", "de-DE") == []


def test_quotes_must_stay_verbatim():
    quote = "Veuillez agréer, Madame, nos salutations distinguées."
    assert dach.validate_output(f"Der Brief endet mit: „{quote}“", "de-CH", quotes=[quote]) == []
    broken = dach.validate_output("Der Brief endet mit einer Grussformel.", "de-CH", quotes=[quote])
    assert [i["kind"] for i in broken] == ["quote"]


@pytest.mark.parametrize("value,locale,text", [(1190, "de-DE", "1.190,00"), (1190, "de-AT", "1.190,00"), (1190, "de-CH", "1'190.00"), ("-5.5", "de-DE", "-5,50"), (1234567.891, "de-CH", "1'234'567.89"),
                                               (0.5, "de-DE", "0,50")])
def test_number_formats(value, locale, text):
    assert dach.format_number(value, locale) == text


def test_money_and_dates():
    assert dach.format_money(1190, "de-DE") == "1.190,00 EUR" and dach.format_money(1190, "de-CH") == "CHF 1'190.00"
    assert dach.format_date(date(2026, 3, 4)) == "04.03.2026"


def test_local_time_names_the_zone_and_refuses_a_naive_time():
    zoneinfo = pytest.importorskip("zoneinfo")
    try:
        zoneinfo.ZoneInfo("Europe/Zurich")
    except Exception:  # noqa: BLE001
        pytest.skip("no time zone data on this system")
    assert dach.local_time(dach.utc(2026, 12, 4, 13, 5), "de-CH") == "04.12.2026, 14:05 Uhr (MEZ)"
    assert dach.local_time(dach.utc(2026, 7, 1, 12, 0), "de-AT") == "01.07.2026, 14:00 Uhr (MESZ)"
    from datetime import datetime

    with pytest.raises(ValueError):
        dach.local_time(datetime(2026, 1, 1, 12, 0), "de-DE")
