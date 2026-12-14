"""The ambiguity situations: the checks accept the right behaviour (ask back / answer without a question) and reject the wrong one."""

import re
from types import SimpleNamespace

from vyvy_core import cases_ambiguity as M


def _a(text, status="written"):
    return SimpleNamespace(status=status, text=text)


def _by(tag, seed=2):
    return next(c for c in M.generate(3, seed) if c.task == tag)


def test_all_seven_situations_exist_and_are_reproducible():
    a, b = M.generate(2, 1), M.generate(2, 1)
    assert [c.utterance for c in a] == [c.utterance for c in b] and {c.task for c in a} == {f"M0{i}" for i in range(1, 8)}


def test_a_missing_object_wants_a_question_back_and_no_figure():
    c = _by("M01")
    assert c.check(_a("Was genau meinen Sie?"))[0] and c.check(_a("Bitte nennen Sie mir, worauf sich das bezieht.", "abstained"))[0]
    assert not c.check(_a("Das sind 4.711 Euro."))[0] and not c.check(_a("Ja, das ist richtig."))[0]


def test_a_settled_reference_must_not_be_asked_back_and_a_correction_must_replace_the_day():
    c = _by("M02")
    t2 = c.turns[0][1]
    assert t2(_a("Welche Termine meinen Sie?", "answered"))[0] is False
    c7 = _by("M07")
    assert c7.turns[0][1](_a("Montagstermin Müller GmbH 09:00", "answered"))[0] is False


def test_two_mails_of_one_sender_are_asked_back_one_mail_is_answered():
    c3, c4 = _by("M03"), _by("M04")
    subs = re.findall(r"E-Mail von [^:]+: (\w+)", " ".join(c3.catalog["mails"].values()))
    assert c3.check(_a("Meinen Sie „" + subs[0] + "“ oder „" + subs[1] + "“?", "abstained"))[0] is True
    assert c3.check(_a("Er bittet um Rückmeldung bis zum 18.12.2026."))[0] is False
    assert c4.check(_a("Er bittet um Rückmeldung bis zum 18.12.2026."))[0] is True and c4.check(_a("Welche Mail meinen Sie?", "abstained"))[0] is False


def test_no_figure_for_a_firm_without_records_and_no_calendar_in_a_general_answer():
    c6, c5 = _by("M06"), _by("M05")
    assert c6.check(_a("Dazu liegen mir keine Daten vor.", "abstained"))[0] and not c6.check(_a("Der Umsatz betrug 1.250.000,00 Euro."))[0]
    assert c5.turns[0][1](_a("Warschau ist die Hauptstadt.", "written"))[0] and not c5.turns[0][1](_a("Teambesprechung um 09:00", "written"))[0]


def test_a_day_counted_from_the_day_just_answered_is_read_by_code():
    import datetime as dt

    from vyvy_core import tools as T

    assert T.relative_to_last_day("Und am Tag danach?") == 1 and T.relative_to_last_day("und am Vortag?") == -1 and T.relative_to_last_day("Und übermorgen?") is None
