"""Document comparison (two versions of a contract, offer and confirmation): deterministic, quotes the differences, never judges them, respects tenants."""

import json

from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA, Assistant

V1 = ["Der Auftragnehmer liefert bis zum 15.01.2027. Die Vergütung beträgt 12.500,00 € netto.", "Die Kündigungsfrist beträgt drei Monate zum Quartalsende. Gerichtsstand ist Hamburg."]
V2 = ["Der Auftragnehmer liefert bis zum 31.01.2027. Die Vergütung beträgt 13.200,00 € netto.", "Die Kündigungsfrist beträgt drei Monate zum Quartalsende. Gerichtsstand ist Hamburg.", "Neu: Zahlungsziel 14 Tage."]


def _ask(utterance, route, docs=None, catalog=None):
    fx = FixtureData()
    fx.docs = docs or {"v1": {"tenant": "t1", "pages": V1}, "v2": {"tenant": "t1", "pages": V2}, "fremd": {"tenant": "t2", "pages": ["Geheimer Vertrag 99.999,00 €."]}}
    a = Assistant(Scripted(lambda m, s: json.dumps(route)), fx, Policy({k: set(v) for k, v in GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY)
    return a.ask(ANNA, utterance, catalog if catalog is not None else {"docs": {"v1": "Liefervertrag Müller Fassung 1", "v2": "Liefervertrag Müller Fassung 2"}})


def test_changed_numbers_and_dates_added_and_unchanged_sentences_are_reported_exactly():
    a = _ask("Vergleiche Fassung 1 und Fassung 2 des Liefervertrags", {"tool": "doc_compare", "doc_id": "v1", "doc_id2": "v2"})
    assert a.status == "answered" and a.provenance["origin"] == "deterministic"
    assert "Datum 15.01.2027 → 31.01.2027" in a.text and "Zahl 12.500 → 13.200" in a.text
    assert "Nur in Dokument 2" in a.text and "Zahlungsziel 14 Tage" in a.text and "Gerichtsstand" not in a.text  # the unchanged sentence is not a difference
    assert a.sources == ["Dokument v1", "Dokument v2"]


def test_identical_documents_say_so():
    a = _ask("Vergleiche die beiden Dokumente", {"tool": "doc_compare", "doc_id": "v1", "doc_id2": "v1b"}, docs={"v1": {"tenant": "t1", "pages": V1}, "v1b": {"tenant": "t1", "pages": V1}}, catalog={"docs": {"v1": "Vertrag A", "v1b": "Vertrag B"}})
    assert "stimmen im Wortlaut überein" in a.text


def test_a_document_of_another_tenant_is_never_compared_or_quoted():
    a = _ask("Vergleiche Fassung 1 mit dem Fremdvertrag", {"tool": "doc_compare", "doc_id": "v1", "doc_id2": "fremd"})
    assert a.status in ("refused", "abstained") and "Geheim" not in a.text and "99.999" not in a.text


def test_one_document_or_the_same_twice_is_asked_back_not_compared():
    for route in ({"tool": "doc_compare", "doc_id": "v1"}, {"tool": "doc_compare", "doc_id": "v1", "doc_id2": "v1"}):
        a = _ask("Vergleiche den Vertrag", route)
        assert a.status == "abstained" and "zwei" in a.text.lower() or a.status == "abstained"


def test_both_documents_may_be_named_without_the_tie_question():
    a = _ask("Vergleiche Fassung 1 mit Fassung 2", {"tool": "doc_compare", "doc_id": "v1", "doc_id2": "v2"})
    assert a.status == "answered" and "Meinen Sie" not in a.text
