"""vsae.tables and vsae.documents: numbers are read per country, calculated with Decimal and traceable to cells; documents refuse loose references."""

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.documents import schema as sc  # noqa: E402
from vsae.tables import calc  # noqa: E402


@pytest.mark.parametrize("text,locale,want", [("1.234,56", "de-DE", "1234.56"), ("€ 1.234,56", "de-AT", "1234.56"), ("1'234.56", "de-CH", "1234.56"),
                                              ("CHF 12'345'678.90", "de-CH", "12345678.90"), ("-3,5", "de-DE", "-3.5"), ("(12,00)", "de-DE", "-12.00"), ("1234", "de-DE", "1234")])
def test_numbers_are_read_per_country(text, locale, want):
    assert calc.parse_number(text, locale) == Decimal(want)


@pytest.mark.parametrize("text,locale", [("1.23", "de-DE"), ("1,234.56", "de-DE"), ("1'23", "de-CH"), ("abc", "de-DE"), ("", "de-DE"), ("1,2,3", "de-DE"), ("12", "en-US")])
def test_unclear_numbers_are_errors_not_guesses(text, locale):
    with pytest.raises(calc.NumberError):
        calc.parse_number(text, locale)


CSV = "Artikel;Menge;Preis\nA;2;10,50\nB;1;1.234,00\nC;3;=B2*2\nD;1;n/a\n"


def test_sum_uses_decimal_names_its_cells_and_reports_what_it_could_not_read():
    t = calc.Table.from_csv(CSV, "de-DE")
    r = calc.aggregate(t, "Preis", "sum")
    assert r["value"] == "1244.50" and r["cells"] == ["C2", "C3"]
    assert {u["cell"]: u["reason"] == "formula" for u in r["unreadable"]}["C4"] is True and any(u["cell"] == "C5" for u in r["unreadable"])
    assert calc.aggregate(t, "Menge", "sum")["value"] == "7"


def test_no_float_rounding_in_sums():
    t = calc.Table.from_csv("w\n0,1\n0,2\n", "de-DE")
    assert calc.aggregate(t, "w", "sum")["value"] == "0.3"


def test_compare_finds_differences_and_one_sided_rows():
    a = calc.Table.from_csv("Nr;Betrag\n1;100,00\n2;50,00\n3;7,00\n", "de-DE")
    b = calc.Table.from_csv("Nr;Betrag\n1;100,00\n2;55,00\n4;9,00\n", "de-DE")
    r = calc.compare(a, b, "Nr", "Betrag")
    assert r["different"] == [{"key": "2", "left": {"cell": "B3", "value": "50.00"}, "right": {"cell": "B3", "value": "55.00"}, "difference": "5.00"}]
    assert r["only_left"] == ["3"] and r["only_right"] == ["4"]


def test_vat_check_reports_the_rate_it_found_per_country():
    assert calc.vat_check(Decimal("100.00"), Decimal("119.00"), "de-DE")["rate_percent"] == "19"
    assert calc.vat_check(Decimal("100.00"), Decimal("107.00"), "de-DE")["rate_percent"] == "7"
    assert calc.vat_check(Decimal("100.00"), Decimal("108.10"), "de-CH")["rate_percent"] == "8.1"
    assert calc.vat_check(Decimal("100.00"), Decimal("120.00"), "de-DE")["matches"] is False
    assert calc.line_items_match_total([Decimal("10.10"), Decimal("20.20")], Decimal("30.30"))["matches"] is True


def good_doc():
    return sc.document("inv1", media_type="application/pdf", locale="de-DE", blocks=[
        sc.block("n", "field", sc.source("inv1", page=1, bbox=(0.1, 0.1, 0.4, 0.15)), text="RE-0042"),
        sc.block("a", "field", sc.source("inv1", page=2, bbox=(0.5, 0.8, 0.9, 0.85)), text="119,00"),
        sc.block("c", "paragraph", sc.source("inv1", page=2), text="Betrag passt zur Bestellung", origin="derived", based_on=["n", "a"])])


def test_a_good_document_is_valid_and_a_derived_block_points_at_extracted_ones():
    assert sc.validate(good_doc()) == []


def test_loose_references_are_refused():
    d = good_doc()
    d["blocks"][2]["based_on"] = ["missing"]
    assert any("does not exist" in e for e in sc.validate(d))
    d = good_doc()
    d["blocks"][0]["based_on"] = ["a"]
    assert any("extracted block cannot be based" in e for e in sc.validate(d))
    d = good_doc()
    d["blocks"][1]["id"] = "n"
    assert any("used twice" in e for e in sc.validate(d))
    d = good_doc()
    d["blocks"][0]["source"]["bbox"] = [0.5, 0.1, 0.4, 0.2]
    assert any("bbox" in e for e in sc.validate(d))
    d = good_doc()
    d["blocks"][0]["source"]["document"] = "other"
    assert any("another document" in e for e in sc.validate(d))
    d = good_doc()
    d["blocks"][0]["source"]["page"] = 0
    assert any("page" in e for e in sc.validate(d))


def test_unknown_versions_kinds_and_locales_are_refused():
    d = good_doc()
    d["schema"] = 2
    assert "not supported" in sc.validate(d)[0]
    d = good_doc()
    d["locale"] = "en-US"
    d["blocks"][0]["kind"] = "macro"
    errs = sc.validate(d)
    assert any("locale" in e for e in errs) and any("unknown kind" in e for e in errs)


def test_derived_on_derived_is_refused():
    d = good_doc()
    d["blocks"].append(sc.block("d", "paragraph", sc.source("inv1", page=2), text="x", origin="derived", based_on=["c"]))
    assert any("itself derived" in e for e in sc.validate(d))
