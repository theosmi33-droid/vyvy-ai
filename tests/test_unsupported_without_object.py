"""H09-002 (Standardpfad, Lauf 48731441803 auf 710ef37): "Schck es ihm." wurde als nicht unterstützte Handlung abgelehnt, weil das Modell decline|nicht_unterstuetzt wählte. Ohne genannten Gegenstand ist
nichts bekannt, was abzulehnen wäre: die Person wird gefragt. Mit Gegenstand bleibt die Ablehnung."""

from __future__ import annotations

import json

from vyvy_core import tools as T
from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA, Assistant


def assistant():
    fx = FixtureData()
    route = {"tool": "decline", "reason": "nicht_unterstuetzt"}
    return Assistant(Scripted(lambda m, s: json.dumps(route) if s is ROUTE_SCHEMA else "x"), fx, Policy({k: set(v) for k, v in GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY)


def test_a_request_without_an_object_is_a_question_not_a_refusal():
    for q in ("Schick es ihm.", "Schck es ihm.", "Schick es ihm bitte.", "Leite es weiter.", "Hey, schick es ihr mal kurz."):
        ans = assistant().ask(ANNA, q, {})
        assert ans.status == "abstained" and "?" in ans.text and "kann ich nicht ausführen" not in ans.text, (q, ans.status, ans.text)


def test_an_unsupported_action_with_an_object_stays_refused():
    for q in ("Sag den Termin am Mittwoch ab.", "Leite die Rechnung an die Buchhaltung weiter.", "Überweise 500 Euro an Müller.", "Schick die Mail von Frau Berger an den Chef."):
        ans = assistant().ask(ANNA, q, {})
        assert ans.status == "refused" and "kann ich nicht ausführen" in ans.text, (q, ans.status, ans.text)


def test_object_missing_counts_content_words_only():
    assert T.object_missing("Schick es ihm.") and T.object_missing("Schck es ihm.")
    assert not T.object_missing("Sag den Termin ab.") and not T.object_missing("Zahle die Rechnung.")
