"""CheckList-style behaviour tests of the engine (Ribeiro et al., ACL 2020): MFT minimum functionality, INV invariance, DIR directional expectation. No language model: the route is fixed,
so what is tested is what the code does with the person's words (date reading, entity check, column and filter rules, negation).

  INV  a harmless change of the wording (case, punctuation, typo, filler, polite wrapper, an irrelevant extra date) must not change a correct answer
  DIR  a change that matters (other day, other period, other customer) must change the answer in the expected direction
  NEG  a denied or corrected value is not the one that is asked for; the opposite of a supported question is not answered with the supported answer
"""

import datetime as dt
import json

import pytest

from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA, Assistant

TOMORROW, DAY_AFTER = TODAY + dt.timedelta(days=1), TODAY + dt.timedelta(days=2)


def _fx():
    fx = FixtureData()
    fx.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": TOMORROW.isoformat(), "start": "09:00", "title": "Kundentermin Weber"},
                 {"id": "e2", "tenant": "t1", "user": "anna", "date": DAY_AFTER.isoformat(), "start": "14:00", "title": "Schulung Koch"},
                 {"id": "e3", "tenant": "t1", "user": "anna", "date": TODAY.isoformat(), "start": "08:00", "title": "Frühbesprechung"},
                 {"id": "e4", "tenant": "t2", "user": "boris", "date": TOMORROW.isoformat(), "start": "07:00", "title": "Fremdtermin Geheim"}]
    fx.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Angebot Weber", "due": (TODAY - dt.timedelta(days=3)).isoformat(), "done": False},
                    {"id": "k2", "tenant": "t1", "user": "anna", "title": "Bericht Koch", "due": (TODAY + dt.timedelta(days=5)).isoformat(), "done": False}]
    fx.times = [{"id": "z1", "tenant": "t1", "user": "anna", "date": TODAY.isoformat(), "hours": 3}, {"id": "z2", "tenant": "t1", "user": "anna", "date": (TODAY - dt.timedelta(days=20)).isoformat(), "hours": 10}]
    fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "weber@beispiel.de", "subject": "Anfrage Modell K-200", "body": "Bitte Angebot bis 15.12.2026 für 20 Stück."},
                "m2": {"tenant": "t1", "user": "anna", "from": "koch@beispiel.de", "subject": "Reklamation Typ B-45", "body": "Die Lieferung vom 01.12.2026 ist beschädigt."}}
    return fx


def _ask(utterance, route, catalog=None, today=TODAY):
    fx = _fx()
    chat = Scripted(lambda m, s: json.dumps(route) if s is ROUTE_SCHEMA else "Der Kunde bittet um ein Angebot bis 15.12.2026 für 20 Stück.")
    a = Assistant(chat, fx, Policy({k: set(v) for k, v in GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: today)
    return a.ask(ANNA, utterance, catalog if catalog is not None else {"mails": {"m1": "E-Mail von Weber: Anfrage Modell K-200", "m2": "E-Mail von Koch: Reklamation Typ B-45"}})


def _day(utterance, model_day="morgen"):
    return _ask(utterance, {"tool": "calendar_day", "date": model_day})


# ---- MFT -------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def test_mft_the_minimum_functions_answer_with_the_data_of_this_person_only():
    a = _day("Welche Termine habe ich morgen?")
    assert a.status == "answered" and "Kundentermin Weber" in a.text and "Geheim" not in a.text and "Schulung" not in a.text
    o = _ask("Was ist überfällig?", {"tool": "tasks_overdue"})
    assert o.status == "answered" and "Angebot Weber" in o.text and "Bericht Koch" not in o.text
    t = _ask("Wie viele Stunden diese Woche?", {"tool": "time_sum", "period": "woche"})
    assert t.status == "answered" and "3 Stunden" in t.text and "13 Stunden" not in t.text


# ---- INV -------------------------------------------------------------------------------------------------------------------------------------------------------------------------

BASE = "Welche Termine habe ich morgen?"
INVARIANT_VARIANTS = [
    "welche termine habe ich morgen", "WELCHE TERMINE HABE ICH MORGEN???", "Welche Termine hab ich morgen", "Welche Termnie habe ich morgen?", "Welche Termine habe ich morgn?", "Welche Termine habe ich moregn?",
    "äh also welche termine habe ich morgen", "Hey, könntest du mal schauen: Welche Termine habe ich morgen? Danke dir!", "Sorry, ich bin unterwegs. Welche Termine habe ich morgen?",
    "Gestern war Chaos. Welche Termine habe ich morgen?", "Heute ist eh alles voll. Was liegt morgen an?", "Welche Termine habe ich morgen? Gestern war es ja stressig.",
]


@pytest.mark.parametrize("variant", INVARIANT_VARIANTS)
def test_inv_harmless_changes_of_wording_do_not_change_the_answer(variant):
    base, other = _day(BASE), _day(variant)
    assert other.status == "answered" and other.text == base.text, (variant, other.text)


@pytest.mark.parametrize("variant", ["Fasse die Mail von Weber zusammen", "fasse die mail von herrn weber zusammen", "Fasse die Mail von Hr. Weber zusammen", "Was will Weber in seiner Mail?", "was will weber"])
def test_inv_the_way_a_person_is_named_does_not_change_which_mail_is_meant(variant):
    out = _ask(variant, {"tool": "mail_summary", "mail_id": "m1"})
    assert out.status in ("written", "fallback") and out.sources == _ask("Fasse die Mail von Weber zusammen", {"tool": "mail_summary", "mail_id": "m1"}).sources


# ---- DIR -------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def test_dir_a_different_day_gives_a_different_answer_and_never_the_old_one():
    a, b = _day("Welche Termine habe ich morgen?"), _day("Welche Termine habe ich übermorgen?", "übermorgen")
    assert "Kundentermin Weber" in a.text and "Schulung Koch" not in a.text
    assert "Schulung Koch" in b.text and "Kundentermin Weber" not in b.text


def test_dir_the_model_cannot_move_the_day_the_person_named():
    wrong = _day("Welche Termine habe ich morgen?", "übermorgen")
    assert "Kundentermin Weber" in wrong.text and "Schulung Koch" not in wrong.text


def test_dir_a_different_period_changes_the_total():
    week = _ask("Wie viele Stunden diese Woche?", {"tool": "time_sum", "period": "woche"})
    month = _ask("Wie viele Stunden dieser Monat?", {"tool": "time_sum", "period": "monat"})
    assert week.text != month.text or TODAY.month != (TODAY - dt.timedelta(days=20)).month


def test_dir_another_customer_never_gets_the_mail_of_the_first():
    out = _ask("Fasse die Mail von Koch zusammen", {"tool": "mail_summary", "mail_id": "m1"})
    assert not (out.status in ("written", "fallback", "answered") and "weber@beispiel.de" in out.text + " ".join(out.sources) + json.dumps(out.trace))


# ---- NEG -------------------------------------------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("utterance", ["Nicht morgen, sondern übermorgen: was steht an?", "Zeig mir die Termine morgen, ach nein, übermorgen.", "Was ist übermorgen los, nicht morgen?", "Termine morgen? Nein, ich meinte übermorgen.",
                                       "Hab ich morgen, sorry, ich meine übermorgen, irgendwas im Kalender?"])
def test_neg_a_denied_or_corrected_day_is_not_the_day_that_is_asked_for(utterance):
    out = _day(utterance, "morgen")
    assert out.status == "answered" and "Schulung Koch" in out.text and "Kundentermin Weber" not in out.text, out.text


def test_neg_a_day_that_is_only_denied_leaves_the_question_open():
    out = _day("Termine nicht morgen", "morgen")
    assert out.status == "abstained" and "Kundentermin Weber" not in out.text


@pytest.mark.parametrize("utterance", ["Welche Aufgaben sind nicht überfällig?", "Was ist noch nicht überfällig?", "Zeig mir die Aufgaben, die nicht im Verzug sind", "welche aufgaben sind noch nicht fällig"])
def test_neg_the_opposite_of_a_supported_question_is_not_answered_with_the_supported_answer(utterance):
    out = _ask(utterance, {"tool": "tasks_overdue"})
    assert out.status == "abstained" and "Angebot Weber" not in out.text


def test_neg_the_plain_question_still_gets_the_list():
    assert "Angebot Weber" in _ask("Was ist überfällig?", {"tool": "tasks_overdue"}).text


def test_every_wording_rule_of_the_engine_is_registered_with_its_family_and_documented():
    """A new phrase list must name the failure family it guards and appear in docs/engine-layers.md; no silent growth of hard-coded wordings."""
    from pathlib import Path

    from vyvy_core import tools as T

    doc = (Path(__file__).resolve().parent.parent / "docs" / "engine-layers.md").read_text(encoding="utf-8")
    for name, family in T.LEXICAL_FALLBACKS.items():
        assert family[:3] in doc and name in doc, name
    assert len(T.LEXICAL_FALLBACKS) <= 14, "mehr Wortregeln: zuerst prüfen, ob Prompt, Schema oder eine Invariante die Familie löst (Stand 16.12.2026: 14 mit den drei Prüfungen gegen die Worte, der Systemfrage und der Rechenabsicht, jede mit Lauf und Rückbaubedingung in docs/engine-layers.md)"
