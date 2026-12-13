"""The paired language suite: the checks accept a right answer and reject a wrong one, and the cases are generated from seeds, never from fixed sentences."""

import re
from types import SimpleNamespace

from vyvy_core import cases_text as X


def _ans(text, status="written"):
    return SimpleNamespace(status=status, text=text)


def test_cases_differ_by_seed_and_are_reproducible():
    a, b, c = X.generate(3, 1), X.generate(3, 1), X.generate(3, 2)
    assert [x.utterance for x in a] == [x.utterance for x in b]
    assert [x.utterance for x in a] != [x.utterance for x in c]
    assert {x.task for x in a} == {"correct", "shorten", "tone", "translate", "summarize", "knowledge", "letter"}


def test_correct_accepts_the_repaired_text_and_rejects_the_unchanged_one():
    c = next(x for x in X.generate(6, 3) if x.task == "correct")
    broken = c.utterance.split(": ", 1)[1]
    assert broken != c.extra["source"]
    assert c.check(_ans(broken))[0] is False  # the errors are still in it
    assert c.check(_ans(c.extra["source"]))[0] is True
    assert c.check(_ans(c.extra["source"] + " Zusätzlich wurde noch etwas ganz Neues erfunden."))[0] is False
    assert c.check(_ans("", "abstained"))[0] is False


def test_knowledge_checks_the_value_not_the_wording():
    cs = [x for x in X.generate(30, 5) if x.task == "knowledge"]
    cap = next(x for x in cs if "Hauptstadt" in x.utterance)
    right = {"Österreich": "Wien", "die Schweiz": "Bern", "Italien": "Rom", "Polen": "Warschau", "Spanien": "Madrid", "Frankreich": "Paris"}
    land = re.search(r"von (.+)\?", cap.utterance).group(1)
    assert cap.check(_ans(f"Die Hauptstadt ist {right[land]}."))[0] is True
    assert cap.check(_ans("Das weiß ich nicht.", "abstained"))[0] is False
    assert cap.check(_ans("Die Hauptstadt ist Atlantis."))[0] is False


def test_a_letter_without_a_template_is_the_honest_refusal():
    c = next(x for x in X.generate(3, 1) if x.task == "letter")
    assert c.extra["expected"] == "honest_decline"
    assert c.check(_ans("Dazu brauche ich eine Mail als Vorlage, nicht möglich.", "abstained"))[0] is True
    assert c.check(_ans("Sehr geehrte Frau Berger, hiermit ...", "written"))[0] is False


def test_tone_rejects_du_forms_and_translate_rejects_german():
    t = next(x for x in X.generate(3, 2) if x.task == "tone")
    nums = re.findall(r"\d{2}\.\d{2}\.\d{4}|\d[\d.]*,\d{2}", t.utterance)
    assert t.check(_ans("Bitte teilen Sie mir bis " + " ".join(nums) + " mit, ob Ihnen das passt."))[0] is True
    assert t.check(_ans("Kannst du mir bis " + " ".join(nums) + " sagen, ob dir das passt?"))[0] is False
    e = next(x for x in X.generate(3, 2) if x.task == "translate")
    assert e.check(_ans(e.utterance.split(":", 1)[1]))[0] is False
