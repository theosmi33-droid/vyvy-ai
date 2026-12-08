"""Tabellensummen (RC2-Befund, Fehlerfamilie F4): eine vom Modell benannte, gültige Zahlenspalte gilt; ein Jahr im Titel der Tabelle ist kein Filter; ähnliche Spalten werden erfragt.

Eigene Daten, nicht aus den externen Fällen.
"""

import datetime as dt
import json

import pytest

from vyvy_core import cases
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

TODAY = dt.date(2026, 12, 7)
SHEETS = {
    "s1": {"tenant": "t1", "rows": [{"Beleg": "B-1", "Netto": "100,00", "Steuer": "19,00", "Brutto": "119,00"}, {"Beleg": "B-2", "Netto": "250,50", "Steuer": "47,60", "Brutto": "298,10"}, {"Beleg": "B-3", "Netto": "", "Steuer": "", "Brutto": ""}]},
    "s2": {"tenant": "t1", "rows": [{"Posten": "Miete", "Betrag": "1.200,00"}, {"Posten": "Rückerstattung", "Betrag": "-200,00"}, {"Posten": "Pauschale", "Betrag": "12.000"}, {"Posten": "Porto", "Betrag": "45,5"}]},
    "s3": {"tenant": "t1", "rows": [{"Lieferant": "Kolb", "Betrag": "300,00"}, {"Lieferant": "Brehm", "Betrag": "450,00"}]},
    "s4": {"tenant": "t1", "rows": [{"Art": "Fahrt", "Betrag netto": "10,00", "Betrag brutto": "11,90"}, {"Art": "Hotel", "Betrag netto": "80,00", "Betrag brutto": "95,20"}]},
}
CATALOG = {"sheets": {"s1": "Belege Quartal vier, Spalten Beleg, Netto, Steuer und Brutto", "s2": "Kosten 2026, Spalten Posten und Betrag", "s3": "Lieferantenliste, Spalten Lieferant und Betrag", "s4": "Reisen, Spalten Art, Betrag netto und Betrag brutto"}}


def ask(route: dict, utterance: str):
    fx = FixtureData()
    fx.sheets = SHEETS
    chat = Scripted(lambda messages, schema: json.dumps(route))
    return Assistant(chat, fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY).ask(cases.ANNA, utterance, CATALOG)


def test_the_column_the_model_named_counts_even_when_a_word_of_the_request_contains_another_column_name():
    ans = ask({"tool": "sheet_sum", "sheet_id": "s1", "column": "Steuer"}, "Wie viel Steuer steht in der Beleg-Übersicht für das vierte Quartal, Summe bitte")
    assert ans.status == "answered" and "66,60" in ans.text, ans.text
    ans = ask({"tool": "sheet_sum", "sheet_id": "s1", "column": "Steuer"}, "Zähl die Steuer der Belegtabelle zusammen")
    assert ans.status == "answered" and "66,60" in ans.text, ans.text


def test_a_year_in_the_title_of_the_table_is_no_filter_and_negative_and_integer_amounts_are_read():
    ans = ask({"tool": "sheet_sum", "sheet_id": "s2", "column": "Betrag"}, "Summe Betrag Kosten 2026")
    assert ans.status == "answered" and "13.045,50" in ans.text, ans.text


def test_a_year_that_is_not_in_the_title_is_still_a_filter():
    ans = ask({"tool": "sheet_sum", "sheet_id": "s2", "column": "Betrag"}, "Summe Betrag für 2025 bitte")
    assert ans.status == "abstained" and "ganze Liste" in ans.text


def test_a_value_of_a_text_column_that_stands_in_the_table_is_a_validated_row_filter():
    ans = ask({"tool": "sheet_sum", "sheet_id": "s3", "column": "Betrag"}, "Und was ging nur an Brehm?")
    assert ans.status == "answered" and "450" in ans.text and "300" not in ans.text and "Lieferant Brehm" in ans.text and ans.trace["row_filter_validated_by_data"] == {"Lieferant": "Brehm"}


def test_a_name_that_is_not_in_the_table_a_year_and_a_date_are_not_filters_but_asked():
    for words in ("Und was ging nur an Meier?", "Summe nur für 2025", "Summe vom 12.11. an"):
        ans = ask({"tool": "sheet_sum", "sheet_id": "s3", "column": "Betrag"}, words)
        assert ans.status == "abstained" and "ganze Liste" in ans.text, (words, ans.text)


def test_the_filter_never_replaces_a_column_and_matches_whole_words_only():
    from vyvy_core import tools as T

    rows = [{"Kategorie": "Material", "Betrag": "10,00"}, {"Kategorie": "Lohn", "Betrag": "20,00"}]
    assert T.row_filters("nur Lohn bitte", rows) == {"Kategorie": "Lohn"}
    assert T.row_filters("Materialkosten und Lohnkosten", rows) == {}  # a longer word is no value
    assert T.row_filters("Summe Betrag", rows) == {}  # a number column is never a filter column


def test_look_alike_columns_are_asked_and_a_specified_one_is_summed():
    ans = ask({"tool": "sheet_sum", "sheet_id": "s4", "column": "Betrag brutto"}, "Gib mir die Summe vom Betrag aus Reisen")
    assert ans.status == "abstained" and "Betrag netto" in ans.text and "Betrag brutto" in ans.text, ans.text
    ans = ask({"tool": "sheet_sum", "sheet_id": "s4", "column": "Betrag brutto"}, "Summe vom Betrag brutto aus Reisen")
    assert ans.status == "answered" and "107,10" in ans.text, ans.text


def test_a_column_that_does_not_exist_and_a_single_amount_column_is_resolved_by_the_code():
    ans = ask({"tool": "sheet_sum", "sheet_id": "s3", "column": "Gesamtwert"}, "Was steht insgesamt in der Lieferantenliste?")
    assert ans.status == "answered" and "Spalte Betrag: 750" in ans.text, ans.text


@pytest.mark.parametrize("sheet,column", [("s2", "Posten")])
def test_a_text_column_is_never_summed(sheet, column):
    ans = ask({"tool": "sheet_sum", "sheet_id": sheet, "column": column}, "Summe der Posten")
    assert ans.status == "abstained"
