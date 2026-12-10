"""Entity preservation in a task title (vyvy_core/tools.py restore_dropped_words): a content word of the person's own sentence that stands behind the title's words is not lost when the model leaves it out, whatever the
word is (surname, adjective, firm). No rule for a name: the same code handles every word. Hand-written notes with positive and negative controls (H06-001 and W2-004/W4-004 of the office suite)."""

from __future__ import annotations

import pytest

from vyvy_core import acceptance as acc
from vyvy_core import tools as T
from vyvy_core.acceptance import ANNA, TODAY

AMBIGUOUS = ["Lange", "Klein", "Kurz", "Groß", "Weiß", "Jung", "Frank", "Wolf", "Fuchs", "Schwarz"]


def propose(note, title, person=None):
    return T.task_from_note(ANNA, acc.fixture(), TODAY, text=note, fields={"title": title, "due": None, "person": person})


@pytest.mark.parametrize("name", AMBIGUOUS)
def test_an_ambiguous_surname_dropped_by_the_model_comes_back_in_every_spelling(name):
    for note in (f"aufgabe vertragsentwurf {name.lower()} montag", f"Aufgabe Vertragsentwurf {name} bis Freitag", f"neue aufgabe vertragsentwurf {name} in drei Tagen", f"Guten Tag. aufgabe vertragsentwurf {name.lower()} montag"):
        r = propose(note, "vertragsentwurf")
        assert r.ok, (note, r.text_de)
        assert name.lower() in r.proposed_action["args"]["title"].lower() and r.proposed_action["args"]["title"].lower().startswith("vertragsentwurf"), (note, r.proposed_action["args"]["title"])


def test_a_title_that_is_already_complete_is_never_changed():
    for title, note in (("Vertragsentwurf Lange", "Erinnere mich in drei Tagen an: Vertragsentwurf für Hr. Lange"), ("Jahresbericht", "Aufgabe Jahresbericht bis 14.12.2026"),
                        ("Angebot Kraus", "Aufgabe: Angebot Kraus bis Freitag"), ("Rechnung prüfen", "Aufgabe: lange Rechnung prüfen bis Freitag")):
        assert T.clean_title(title, note) == title, (title, note)  # also: a word in FRONT of the title ("lange Rechnung") is not added, and salutation and preposition are no content


def test_several_names_and_firms_come_back_with_their_conjunction_and_legal_form():
    assert T.clean_title("Angebot", "aufgabe angebot lange und kurz freitag") == "Angebot lange und kurz"
    assert T.clean_title("Angebot", "Aufgabe: Angebot Müller GmbH, Freitag") == "Angebot Müller GmbH"
    assert T.clean_title("Angebot", "Aufgabe: Angebot Müller GmbH schicken, Freitag") == "Angebot Müller GmbH"  # at most two content words are added


def test_nothing_is_added_from_another_sentence_after_a_comma_or_into_the_date_phrase():
    assert T.clean_title("Bericht", "Aufgabe Bericht, lange Version morgen") == "Bericht"
    assert T.clean_title("Lieferplan", "aufgabe lieferplan übernächsten montag") == "Lieferplan"
    assert T.clean_title("Lieferplan", "aufgabe lieferplan 14.12.2026") == "Lieferplan"
    assert T.clean_title("Angebot", "Guten Tag. Das ist wichtig. Aufgabe Angebot bis Freitag") == "Angebot"


def test_a_reworded_title_and_a_title_of_only_the_lead_in_stay_as_they_were():
    assert T.clean_title("Angebot für Kraus vorbereiten", "aufgabe angebot kraus montag") == "Angebot für Kraus vorbereiten"
    assert T.clean_title("neue aufgabe", "neue aufgabe jahresbericht hoffmann in drei Tagen") == "neue aufgabe"  # read from the words behind it by title_from_note


def test_a_person_the_note_does_not_contain_is_never_added_and_the_task_is_not_proposed():
    r = propose("aufgabe vertragsentwurf montag", "vertragsentwurf", person="Müller")
    assert not r.ok and "kommt in der Notiz nicht vor" in r.abstain  # an unconfirmed person is not added, the engine asks
    ok = propose("aufgabe vertragsentwurf montag", "vertragsentwurf")
    assert ok.ok and ok.proposed_action["args"]["title"] == "vertragsentwurf" and ok.proposed_action["args"]["person"] is None  # a task without a person stays without one


def test_the_surname_is_kept_when_the_model_names_the_person_separately():
    r = propose("aufgabe vertragsentwurf lange montag", "vertragsentwurf", person="Lange")
    assert r.ok and r.proposed_action["args"]["title"].lower() == "vertragsentwurf lange" and r.proposed_action["args"]["person"] == "Lange"
