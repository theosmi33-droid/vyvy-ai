"""vsae.search: nothing confidential leaves, no provider means no query, official sources of the asked country come first."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.search.gateway import Result, Search, official, rank, screen  # noqa: E402


@pytest.mark.parametrize("q,reason", [
    ("Rechnung an max.mustermann@firma.de prüfen", "email address"),
    ("Überweisung DE89 3704 0044 0532 0130 00 Fehler", "IBAN"),
    ("Anruf +49 170 1234567 zurückrufen", "phone number"),
    ("token: sk-abcdefghijklmnopqrstuvwx", "secret or key"),
    ("passwort=Geheim123 vergessen", "credential word with a value"),
    ("Datei /Users/anna/Kunden/Müller.xlsx öffnen", "internal file path"),
    ("Kreditkarte 4111 1111 1111 1111 sperren", "card number"),
    ("Kunde Projekt Phoenix Preise", "internal name from the tenant's list"),
    ("Mahnung Rechnungsnummer 20260412345", "long number (customer, invoice or account number?)"),
])
def test_confidential_content_is_blocked(q, reason):
    s = screen(q, internal_terms=("Projekt Phoenix",))
    assert not s.allowed and reason in s.reasons


@pytest.mark.parametrize("q", ["Mehrwertsteuersatz Gastronomie 2026 Österreich", "Frist Umsatzsteuervoranmeldung Schweiz", "Wie lange gilt ein Mahnbescheid"])
def test_ordinary_questions_pass(q):
    assert screen(q).allowed


def test_a_suggestion_is_offered_but_never_sent():
    s = screen("Rechnung für anna@firma.de Mahnung Frist")
    assert not s.allowed and "[entfernt]" in s.suggestion and "anna@firma.de" not in s.suggestion


def test_a_card_number_that_fails_the_check_digit_is_not_flagged_as_a_card():
    assert "card number" not in screen("Bestellnummer 4111 1111 1111 1112").reasons


def test_empty_and_pasted_documents_are_refused():
    assert not screen("   ").allowed
    assert not screen("lorem " * 80).allowed


class Fake:
    name = "fake"

    def __init__(self):
        self.calls = []

    def search(self, query, *, country, language, limit):
        self.calls.append(query)
        return [Result("https://blog.example.com/a", "Blog", "x"), Result("https://www.ris.bka.gv.at/x", "RIS", "y"),
                Result("https://news.example.com/b", "News", "z", published="2026-11-01")]


def test_no_provider_and_offline_mean_no_call():
    assert Search(None).run("Mehrwertsteuer")[0].reasons == ["no search provider configured"]
    p = Fake()
    assert Search(p, offline=True).run("Mehrwertsteuer")[0].reasons == ["offline mode"] and p.calls == []


def test_a_blocked_query_never_reaches_the_provider():
    p = Fake()
    s = Search(p)
    s.run("Rechnung an a@b.de")
    assert p.calls == [] and s.sent == []
    s.run("Mehrwertsteuer Gastronomie")
    assert p.calls == ["Mehrwertsteuer Gastronomie"]


def test_results_are_untrusted_and_ranked_official_first_for_the_asked_country():
    _, res = Search(Fake()).run("Mehrwertsteuer", country="AT")
    assert [r.url for r in res][0].startswith("https://www.ris.bka.gv.at") and res[1].published == "2026-11-01"
    assert all(r.origin == "untrusted_content" for r in res)
    assert not official("https://www.ris.bka.gv.at.evil.test/", "AT") and official("https://fedlex.admin.ch/x", "CH") and not official("https://ris.bka.gv.at/", "CH")


def test_unknown_country_is_refused():
    with pytest.raises(ValueError):
        Search(Fake()).run("x", country="US")
