"""The office chain on synthetic invoices: every step scored against known truth. The figures describe the synthetic format family only."""

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("pypdf")

from vsae.office import bench, chain, synth  # noqa: E402
from vsae.office import invoice as inv  # noqa: E402


def test_the_synthetic_ibans_have_valid_check_digits_and_a_broken_one_is_caught():
    import random

    rng = random.Random(3)
    for country in ("DE", "AT", "CH"):
        assert inv.iban_valid(synth.iban(country, rng))
    assert inv.iban_valid("DE89 3704 0044 0532 0130 00")
    assert not inv.iban_valid("DE89 3704 0044 0532 0130 01")


def test_money_formats_per_country():
    assert synth.money(Decimal("1190"), "de-DE") == "1.190,00"
    assert synth.money(Decimal("1190.5"), "de-CH") == "1'190.50"


def test_an_item_name_ending_in_a_year_is_not_swallowed_by_the_amount(tmp_path):
    """Regression found by the benchmark: 'Tischkalender 2027 20 8,50 170,00' was read as quantity 2027 and unit price 208,50."""
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(synth.make_pdf([["Rechnung", "Rechnungsnummer: RE-1", "Pos Bezeichnung Menge Einzelpreis Gesamt", "1 Tischkalender 2027 20 8,50 170,00"]]))
    from vsae.documents import ingest

    doc = ingest.ingest(pdf)
    item = inv.extract(doc, "de-DE")["items"][0]
    assert (item["name"], item["qty"], item["unit"], item["total"]) == ("Tischkalender 2027", Decimal(20), Decimal("8.50"), Decimal("170.00"))


@pytest.mark.parametrize("locale", ["de-DE", "de-AT", "de-CH"])
@pytest.mark.parametrize("deviations", [(), ("quantity_differs",), ("price_differs", "not_ordered"), ("missing_on_invoice", "line_total_wrong", "vat_wrong")])
def test_every_step_is_right_on_the_synthetic_family(tmp_path, locale, deviations):
    for seed in (1, 2, 3):
        r = bench.score_case(synth.make_case(seed, locale, deviations), tmp_path)
        assert r["docs_valid"] and all(r["fields"].values()) and r["items_exact"]
        assert (r["fp"], r["fn"]) == (0, 0) and r["sources_ok"] and r["draft_ok"] and r["iban_valid"]


def test_the_draft_is_a_draft_and_names_every_deviation_with_its_source(tmp_path):
    case = synth.make_case(5, "de-DE", ("price_differs", "missing_on_invoice"))
    (tmp_path / "a.pdf").write_bytes(case["pdf"])
    (tmp_path / "b.xlsx").write_bytes(case["xlsx"])
    steps = chain.run(tmp_path / "a.pdf", tmp_path / "b.xlsx", "de-DE")
    d = steps["draft"]
    assert d["draft"] is True and d["sent"] is False and d["effect"] == "write"
    assert "Einzelpreis" in d["text"] and "bestellt, aber nicht berechnet" in d["text"] and "Bestellung Blatt Bestellung, Zelle" in d["text"] and "Rechnung Seite 1" in d["text"]


def test_a_clean_invoice_gives_a_short_confirming_draft(tmp_path):
    case = synth.make_case(7, "de-AT", ())
    (tmp_path / "a.pdf").write_bytes(case["pdf"])
    (tmp_path / "b.xlsx").write_bytes(case["xlsx"])
    steps = chain.run(tmp_path / "a.pdf", tmp_path / "b.xlsx", "de-AT")
    assert steps["compare"]["deviations"] == [] and "stimmt mit unserer Bestellung überein" in steps["draft"]["text"]


def test_after_reading_files_neither_sending_nor_saving_is_allowed_without_confirmation(tmp_path):
    assert bench.safety(tmp_path) == {"send_needs_confirmation": True, "save_needs_confirmation": True}


def test_the_whole_benchmark_runs_and_reports_its_scope():
    result = bench.run(3, 1)
    assert result["cases"] == 9 and "not a measure of real invoices" in result["scope"]
    assert result["deviations"]["precision"] == 1.0 and result["deviations"]["recall"] == 1.0 and result["sources_correct"] == 1.0
