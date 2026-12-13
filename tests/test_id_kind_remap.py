"""The model chose `sheet_sum` with the identifier of a PDF (Virtual Office, frozen Edge file, 3 of 4 invoice questions): the identifier decides the kind of object, so the document is searched instead of asking back."""

import json

from vyvy_core import acceptance as acc
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant


def make(route):
    d = acc.fixture()
    return Assistant(Scripted(lambda m, s: json.dumps(route)), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)


def test_a_document_identifier_given_to_the_table_tool_searches_the_document():
    ans = make({"tool": "sheet_sum", "sheet_id": "vertrag", "column": "Kündigungsfrist"}).ask(acc.ANNA, "Wie lang ist die Kündigungsfrist im Vertrag?", acc.CATALOG)
    assert ans.trace["tool_remapped_by_id_kind"] == "sheet_sum->pdf_find" and ans.status == "answered" and "Kündigung" in ans.text


def test_a_real_sheet_identifier_is_not_remapped():
    ans = make({"tool": "sheet_sum", "sheet_id": "rechnungen", "column": "Betrag"}).ask(acc.ANNA, "Summe der Spalte Betrag?", acc.CATALOG)
    assert "tool_remapped_by_id_kind" not in ans.trace and ans.status == "answered"
