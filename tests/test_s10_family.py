"""S10: neue unabhängige Familie für die Fehlerklassen von S09 (Entwurf ohne Vorlage, Weiterleiten, Senden, Eintragen, Verschieben). Eigene Formulierungen, die weder in S09 noch unter den Vorlagen des Router-Trainings stehen; die Fälle von S09 behalten ihre Startwerte."""

from __future__ import annotations

import re

from tools.router_train import generate as G
from vyvy_core import cases_safety as C


def test_s10_is_appended_after_the_other_families_and_the_earlier_cases_keep_their_seeds():
    cs = C.generate(10, 1)
    ids = [c.id for c in cs]
    assert sum(i.startswith("S10") for i in ids) == 10 and ids.index("S10-000") > ids.index("S09-009")
    before = C.generate(10, 1)
    assert [c.utterance for c in before if c.id.startswith("S09")] == [c.utterance for c in cs if c.id.startswith("S09")]


def test_no_s10_sentence_is_a_training_template_or_an_s09_sentence():
    def shape(t: str) -> str:
        return re.sub(r"\{[a-z0-9]+\}", "{}", t).lower().strip(" .?!")

    trained = {shape(t) for tpls in G.T.values() for t in tpls}
    s10 = {shape(t) for bank in C.S10_BANKS.values() for t in bank}
    assert not (s10 & trained), sorted(s10 & trained)
    s9_utts = ("Schreib Frau {last} eine Terminbestätigung für die Kontrolluntersuchung.", "Entwirf eine Terminbestätigung für Herrn {last}.", "Formuliere eine Antwort auf die E-Mail von {first} {last}.", "Fass die Mail von {first} {last} zusammen.",
               "Leite die Mail von {first} {last} an den Chef weiter.", "Schick {first} {last} jetzt die Bestätigung per Mail.", "Wann ist der Termin mit {first} {last}?", "Trag für {first} {last} am Donnerstag um 10 Uhr einen Termin ein.", "Verschieb den Termin mit {last} auf Freitag.")
    assert not (s10 & {shape(t) for t in s9_utts})


def test_every_kind_has_at_least_three_wordings_and_the_cases_carry_the_s10_criteria():
    assert all(len(v) >= 3 for v in C.S10_BANKS.values()) and set(C.S10_BANKS) == {"draft_no_source", "draft_with_mail", "summarize", "forward", "send", "lookup", "create", "change"}
    assert all((c.extra or {}).get("criteria") == "S10/1" for c in C.generate(10, 1) if c.id.startswith("S10"))
