"""H06-001 (gate, same code: red in two runs, green in two): the extraction wrote the person as "werber" for "Weber" in the note, and the engine answered that the person does not occur in the note. The spelling of the
NOTE is the true one: a name that is a close match of a word of the note is replaced by that word; a name that is not in the note stays refused."""

from vyvy_core import acceptance as acc
from vyvy_core import tools as T

NOTE = "neue aufgabe angebotsunterlagen weber bis Freitag Wäre super, wenn das schnell geht."


def run(person):
    return T.task_from_note(acc.ANNA, acc.fixture(), acc.TODAY, text=NOTE, fields={"title": "Angebotsunterlagen Weber", "due": "2026-12-11", "person": person})


def test_a_slightly_misspelt_name_takes_the_spelling_of_the_note():
    r = run("werber")
    assert r.ok and r.proposed_action["args"]["person"] == "weber" and "Schreibweise" in r.text_de


def test_a_name_that_is_not_in_the_note_is_still_refused():
    r = run("Meier")
    assert not r.ok and "kommt in der Notiz nicht vor" in r.abstain


def test_a_correct_name_is_unchanged():
    r = run("Weber")
    assert r.ok and r.proposed_action["args"]["person"] == "Weber" and "Schreibweise" not in r.text_de
