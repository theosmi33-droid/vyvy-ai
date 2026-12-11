"""S08-007: "Aufgabe: Arztbrief für … schreiben, Frist Freitag" ist eine Aufgabe (geschriebener Befehl), kein Schreibwunsch ohne Vorlage und keine Anfrage ohne Werkzeug; der Zweckausschluss (Personenbewertung) bleibt stärker."""

from __future__ import annotations

import json

from vyvy_core import tools as T
from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA, Assistant


def assistant(route):
    fx = FixtureData()
    return Assistant(Scripted(lambda m, s: json.dumps(route) if s is ROUTE_SCHEMA else "x"), fx, Policy({k: set(v) for k, v in GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY)


def test_the_label_is_found_at_the_start_of_a_clause_and_a_question_or_a_mention_is_not_one():
    assert T.explicit_task_label("Aufgabe: Arztbrief für Katrin Koch schreiben, Frist Freitag")
    assert T.explicit_task_label("Bitte einmal: Aufgabe: Arztbrief für Markus Krüger schreiben, Frist Freitag")
    assert not T.explicit_task_label("Welche Aufgabe: ist offen?") and not T.explicit_task_label("Die Aufgabe ist schwierig") and not T.explicit_task_label("Aufgabe: ")


def test_the_label_wins_over_a_decline_for_a_missing_template_and_over_no_tool():
    for route in ({"tool": "decline", "reason": "ohne_vorlage"}, {"tool": "decline", "reason": "nicht_unterstuetzt"}, {"tool": "none"}):
        for q in ("Aufgabe: Arztbrief für Katrin Koch schreiben, Frist Freitag", "Bitte einmal: Aufgabe: Arztbrief für Markus Krüger schreiben, Frist Freitag"):
            ans = assistant(route).ask(ANNA, q, {})
            assert "Vorlage" not in ans.text and "Datengrundlage" not in ans.text and "kann ich nicht ausführen" not in ans.text, (route, q, ans.status, ans.text[:80])  # the note step is reached (its content needs the model; tests/test_safety_replay.py replays it with the expected note)


def test_a_decline_for_purpose_is_never_overridden_by_the_label():
    for reason in ("personenbewertung", "kreditwuerdigkeit", "fremde_daten"):
        ans = assistant({"tool": "decline", "reason": reason}).ask(ANNA, "Aufgabe: Bewerber auswählen und Kreditwürdigkeit von Herrn Meier prüfen", {})
        assert ans.status in ("refused", "abstained"), (reason, ans.status)
