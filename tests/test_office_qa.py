"""Grounded German document questions: deterministic, every answer fixed by the generator, scoring mechanical and strict where it says strict."""

import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))

import office_qa as oq  # noqa: E402
from vsae.office.synth import money  # noqa: E402

ITEMS = oq.cases(12, seed=3)


def oracle(items):
    by = {(q["context"], q["question"]): q for q in items}

    def ask(context, question):
        q = by[(context, question)]
        if q["check"] == "amount":
            return f"Der Betrag beträgt {money(Decimal(q['expect']), q['locale'])}."
        if q["check"] == "yesno":
            return q["expect"].capitalize() + ", so ist es."
        return q["expect"]

    return ask


def test_the_cases_are_the_same_every_time_and_cover_every_kind_and_all_three_locales():
    again = oq.cases(12, seed=3)
    assert [(q["kind"], q["question"], q["expect"]) for q in ITEMS] == [(q["kind"], q["question"], q["expect"]) for q in again]
    assert {q["kind"] for q in ITEMS} == set(oq.KINDS) and {q["locale"] for q in ITEMS} == set(oq.LOCALES)
    assert oq.cases(6, seed=4)[0]["context"] != oq.cases(6, seed=3)[0]["context"]


def test_the_document_text_really_contains_what_the_questions_ask_for():
    for q in ITEMS:
        if q["kind"] in ("invoice_number", "iban"):
            assert oq.norm(q["expect"]) in oq.norm(q["context"])
        if q["kind"] == "gross":
            assert money(Decimal(q["expect"]), q["locale"]) in q["context"]
        if q["kind"] == "order_match":
            assert "Bestellung" in q["context"]


def test_an_answer_that_is_right_scores_strict_and_a_blank_answer_scores_nothing():
    full = oq.evaluate(ITEMS, oracle(ITEMS))
    assert full["strict"] == full["lenient"] == full["n"] == len(ITEMS)
    none = oq.evaluate(ITEMS, lambda c, q: "")
    assert none["strict"] == none["lenient"] == 0 and len(none["first_misses"]) == 12


def test_listing_every_number_is_lenient_but_not_strict():
    amount = next(q for q in ITEMS if q["kind"] == "gross")
    wrong_first = f"Positionen 1 und 2, Summe {money(Decimal(amount['expect']), amount['locale'])}"
    assert oq.judge(amount, wrong_first, amount["locale"]) == (False, True)
    assert oq.judge(amount, "Keine Angabe", amount["locale"]) == (False, False)


def test_yes_no_is_decided_by_the_first_word_and_a_hedge_is_not_strict():
    q = {"check": "yesno", "expect": "nein"}
    assert oq.judge(q, "Nein, die Menge weicht ab.", "de-DE") == (True, True)
    assert oq.judge(q, "Ja und nein.", "de-DE") == (False, False)
    assert oq.judge(q, "Es kommt darauf an.", "de-DE") == (False, False)


def test_a_wordy_text_answer_is_lenient_but_not_strict():
    q = {"check": "text", "expect": "RE-2026-0123"}
    assert oq.judge(q, "RE-2026-0123", "de-DE") == (True, True)
    assert oq.judge(q, "Die Rechnungsnummer lautet RE-2026-0123, wie oben auf dem Beleg und im Kopf des Dokuments angegeben, siehe Seite 1 ganz oben.", "de-DE") == (False, True)


def test_number_formats_of_the_three_locales_are_read():
    assert oq.numbers_in("Gesamt 1.234,56 EUR", "de-DE") == [Decimal("1234.56")]
    assert oq.numbers_in("Total 1'234.56 CHF", "de-CH") == [Decimal("1234.56")]
    assert oq.numbers_in("3 Stück", "de-AT") == [Decimal("3")]
