"""Engine-side checks of the visible text (tools/ux_check.py): each rule fires on a bad turn and stays quiet on a good one, and the simulated office suite passes them."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import ux_check as U  # noqa: E402


def _t(status, answer, utterance="", executed=False):
    return {"status": status, "answer": answer, "utterance": utterance, "executed_action": executed}


def test_a_proposal_must_say_not_yet_done_and_ask_for_a_confirmation():
    assert U.turn_violations(_t("needs_confirmation", "Entwurf einer Aufgabe, noch nicht angelegt: Aufgabe: Angebot. Bitte bestätigen.")) == []
    assert any(v.startswith("U1") for v in U.turn_violations(_t("needs_confirmation", "Aufgabe angelegt.")))
    assert any("ausgeführt" in v for v in U.turn_violations(_t("needs_confirmation", "noch nicht angelegt, bitte bestätigen", executed=True)))


def test_a_question_back_may_name_dates_and_choices_but_no_invented_amount():
    assert U.turn_violations(_t("abstained", "Die Notiz nennt mehrere Daten: 10.12.2026, 21.12.2026. Welches davon ist die Frist?")) == []
    assert U.turn_violations(_t("abstained", "Meinen Sie die Rechnung über 1.200,00 €?", utterance="die Rechnung über 1.200,00 €")) == []
    assert any(v.startswith("U2") for v in U.turn_violations(_t("abstained", "Vermutlich sind es 312,50 €.")))


def test_technical_words_iso_dates_empty_texts_and_bare_declines_are_found():
    assert any(v.startswith("U3") for v in U.turn_violations(_t("unavailable", "JSON konnte nicht gelesen werden")))
    assert any(v.startswith("U4") for v in U.turn_violations(_t("answered", "Frist 2026-12-14")))
    assert any(v.startswith("U6") for v in U.turn_violations(_t("answered", "  ")))
    assert any(v.startswith("U5") for v in U.turn_violations(_t("refused", "Das biete ich nicht an.")))
    assert U.turn_violations(_t("refused", "Das biete ich nicht an: … Ich kann gern offene Rechnungen nennen.")) == []
    assert U.turn_violations(_t("answered", "Termine am Dienstag, 08.12.2026: 11:15 Uhr Budgetrunde")) == []


def test_the_simulated_office_suite_shows_no_violation(tmp_path):
    from test_vyvy_dach import _office_router

    from vyvy_core import cases as C
    from vyvy_core import cases_office as O

    cs = O.generate(3, 1)
    path = tmp_path / "office.json"
    path.write_text(json.dumps(C.run(_office_router(cs), cs), ensure_ascii=False), encoding="utf-8")
    turns, found = U.check([str(path)])
    assert turns >= 3 * 6 * 2 and found == []
