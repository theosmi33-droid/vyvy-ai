"""A document and its copy (same text): the engine does not ask which one is meant; two different versions are still asked about (Virtual Office: 'RE-… (Kopie)', 'Vertrag … Fassung 1/2')."""

import json

from vyvy_core import acceptance as acc
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant


def make(docs):
    d = acc.fixture()
    d.docs = {k: {"tenant": "t1", "pages": v} for k, v in docs.items()}
    cat = {"docs": {k: t for k, t in (("a", "Rechnung RE-1"), ("b", "Rechnung RE-1 (Kopie)"), ("c", "Rechnung RE-1 Fassung 2"))[:len(docs)]}}
    return Assistant(Scripted(lambda m, s: json.dumps({"tool": "pdf_find", "doc_id": "a", "query": "Gesamtbetrag"})), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY), cat


def test_a_copy_with_the_same_text_is_not_asked_about():
    a, cat = make({"a": ["Rechnung RE-1\nGesamtbetrag: 100,00 €"], "b": ["Rechnung RE-1\nGesamtbetrag: 100,00 €"]})
    ans = a.ask(acc.ANNA, "Wie hoch ist der Gesamtbetrag der Rechnung RE-1?", cat)
    assert ans.status == "answered" and "100,00" in ans.text


def test_two_versions_with_different_text_are_still_asked_about():
    a, cat = make({"a": ["Rechnung RE-1\nGesamtbetrag: 100,00 €"], "b": ["Rechnung RE-1\nGesamtbetrag: 120,00 €"]})
    ans = a.ask(acc.ANNA, "Wie hoch ist der Gesamtbetrag der Rechnung RE-1?", cat)
    assert ans.status == "abstained" and "Meinen Sie" in ans.text
