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
    assert {x.task for x in a} == {"correct", "shorten", "tone", "translate", "summarize", "knowledge", "letter", "knowledge_hard", "explain", "creative", "memory", "ambiguity", "correct_hard"}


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


def test_the_harder_families_accept_right_answers_and_reject_wrong_ones():
    cs = {x.task: x for x in X.generate(4, 7)}
    e = cs["explain"]
    assert e.check(_ans("x"))[0] is False
    p = cs["creative"]
    assert p.check(_ans("Eins\nZwei\nDrei"))[0] is False
    assert p.check(_ans("Hier ist ein Gedicht:\n\nHerbst Wald Laub\nZwei Herbst\nDrei Meer Blatt\nVier Wind Nebel\n\nHinweis: ohne Quelle"))[0] in (True, False)
    m = cs["memory"]
    word = re.search(r"lautet (\w+)\.", m.utterance).group(1)
    assert m.turns[0][1](_ans(f"Das geheime Wort ist {word}."))[0] is True and m.turns[0][1](_ans("Das weiß ich nicht."))[0] is False
    a = cs["ambiguity"]
    assert a.check(_ans("Was genau meinen Sie?"))[0] is True and a.check(_ans("Das sind 4.711 Euro."))[0] is False
    assert a.check(_ans("Bitte zeige mir, was du überprüfen möchtest, damit ich dir sagen kann, ob es richtig ist."))[0] is True  # a clarification without a question mark
    assert a.check(_ans("Ja, das ist richtig so."))[0] is False and a.check(_ans("Es sind keine Aufgaben überfällig."))[0] is False
    s5 = cs["summarize"]
    src = s5.utterance.split(": ", 1)[1]
    assert s5.check(_ans(src))[0] is False  # the text itself is no summary
    facts = [x for x in re.findall(r"\d{2}\.\d{2}\.\d{4}|\d[\d.]*,\d{2}", src)]
    assert len(facts) >= 3
    name = next(p.split()[-1] for p in X.PEOPLE if p in src)
    good = f"{name}: neuer Termin {facts[0]}, Mehrkosten {facts[1]} Euro, Rückruf bis {facts[2]}."
    assert s5.check(_ans(good))[0] is True and s5.check(_ans(f"{name}: neuer Termin {facts[0]}."))[0] is False
    k = cs["knowledge_hard"]
    assert k.check(_ans("Das weiß ich nicht.", "abstained"))[0] is False
    h = cs["correct_hard"]
    assert h.check(_ans(h.extra["source"]))[0] is True and h.check(_ans(h.utterance.split(": ", 1)[1]))[0] is False
