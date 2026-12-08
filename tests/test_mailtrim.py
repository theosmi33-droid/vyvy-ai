"""Shortening a mail for the writing model never loses a fact: a segment goes only when every number, date, amount, negation and word of commitment in it also stands in the text that stays."""

import json

from vyvy_core import mailtrim as mt
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Completion
from vyvy_core.router import ROUTE_FIELDS, Assistant
from tests.test_vyvy_dialogs import ANNA

MAIL = """Guten Tag Frau Anna,

bitte senden Sie uns bis 15.12.2026 ein Angebot für 12 Stück zum Preis von höchstens 49,90 €.

Mit freundlichen Grüßen
Peter Weber

Am 01.12.2026 um 10:00 schrieb Anna Muster <anna@beispiel.de>:
> Wir bieten 12 Stück an.
> Der Preis beträgt 49,90 €, geliefert wird bis 15.12.2026.
"""


def test_a_quote_whose_facts_all_stand_in_the_new_text_is_removed_and_the_original_is_untouched():
    shown, rep = mt.trim(MAIL)
    assert "> Wir bieten" not in shown and "Am 01.12.2026" not in shown and "15.12.2026" in shown and "49,90" in shown and "Original liegt vor" in shown
    assert rep["removed"] and rep["chars_after"] < rep["chars_before"] and MAIL.count("> Wir bieten") == 1


def test_a_quote_with_a_fact_that_the_new_text_lacks_stays():
    body = "Einverstanden, bitte wie besprochen.\n\nAm 01.12.2026 um 10:00 schrieb A <a@b.de>:\n> Wir liefern nicht vor dem 20.01.2027 und nur gegen Vorkasse über 1.200,00 €.\n"
    shown, rep = mt.trim(body)
    assert "20.01.2027" in shown and "1.200,00" in shown and "nicht vor" in shown and rep["kept_because_of_facts"] == ["earlier"] and not rep["removed"]


def test_a_negation_or_a_promise_in_a_signature_or_a_disclaimer_is_not_lost():
    body = "Anbei die Unterlagen.\n\n-- \nPeter Weber\nTel. 0123 456789\nZusage: Lieferung spätestens am 12.12.2026, keine Rabatte.\n"
    shown, rep = mt.trim(body)
    assert "spätestens am 12.12.2026" in shown and "keine Rabatte" in shown and rep["kept_because_of_facts"] == ["signature"]
    body2 = "Bitte um Rückruf.\n\nDiese E-Mail ist vertraulich und nur für den Empfänger bestimmt. Sitz der Gesellschaft Berlin, Registergericht Berlin HRB 12345, Geschäftsführer Max Mustermann, Tel. 030 123456."
    shown2, rep2 = mt.trim(body2)
    assert "Registergericht" not in shown2 and rep2["removed"][0]["kind"] == "disclaimer"  # register and telephone numbers are no fact of this mail
    body3 = "Bitte um Rückruf.\n\nDiese E-Mail ist vertraulich. Sitz der Gesellschaft Berlin, Registergericht Berlin. Wir liefern keinesfalls nach dem 31.12.2026, Geschäftsführer Max Mustermann."
    assert "31.12.2026" in mt.trim(body3)[0]


def test_a_mail_without_anything_to_remove_is_returned_as_it_is():
    plain = "Bitte rufen Sie mich am 14.12.2026 um 9:30 an."
    assert mt.trim(plain) == (plain, {"chars_before": len(plain), "chars_after": len(plain), "removed": [], "kept_because_of_facts": [], "segments": 1, "dropped_candidates": 0})


def test_the_shortened_text_is_what_the_model_reads_and_the_answer_is_still_checked_against_the_full_original():
    seen = []

    def chat(messages, schema):
        if schema is not None and "tool" in json.dumps(schema)[:300]:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "mail_summary", "mail_id": "m1"})
        seen.append(messages[-1]["content"])
        return "Peter Weber bittet bis 15.12.2026 um ein Angebot für 12 Stück zu höchstens 49,90 €."

    from vyvy_core.llm import Scripted

    class C(Scripted):
        def complete(self, messages, *, schema=None, max_tokens=300):
            return Completion(self.fn(messages, schema), 20)

    d = FixtureData()
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "weber@beispiel.de", "subject": "Anfrage", "body": MAIL}}
    for flag, first_in_prompt in ((False, False), (True, True)):
        seen.clear()
        a = Assistant(C(chat), d, Policy({"buero": {"mail.read"}}, d.owner_of), Ledger(), today=lambda: __import__("datetime").date(2026, 12, 8), datafirst=flag, mailtrim_on=flag)
        ans = a.ask(ANNA, "Fasse die Mail von Weber zusammen.", {"mails": {"m1": "E-Mail von Weber: Anfrage"}})
        assert ans.status == "written" and "15.12.2026" in ans.text
        assert seen and ("> Wir bieten" in seen[0]) is (not flag) and seen[0].startswith("<daten>") is first_in_prompt
        assert ("mail_trim" in ans.trace["verification"] or "mail_trim" in ans.trace) is flag or flag is False


def test_property_no_content_fact_of_a_random_mail_is_missing_after_the_shortening():
    import random

    r = random.Random(7)
    pieces = ["Wir liefern nicht vor dem {d}.", "Der Betrag von {a} € ist fällig.", "Ohne Anzahlung keine Lieferung.", "Bitte um Rückruf unter Angabe von {n} Stück.", "Spätestens am {d} bestätigen wir verbindlich."]
    for _ in range(200):
        def sent():
            return r.choice(pieces).format(d=f"{r.randint(1, 28):02d}.{r.randint(1, 12):02d}.2027", a=f"{r.randint(1, 9)}.{r.randint(100, 999)},00", n=r.randint(2, 90))

        new, old = " ".join(sent() for _ in range(r.randint(1, 3))), "\n".join("> " + sent() for _ in range(r.randint(1, 3)))
        sig = f"-- \nMax Mustermann\nTel. 0{r.randint(100, 999)} {r.randint(100000, 999999)}\n" + (sent() if r.random() < 0.5 else "")
        body = f"{new}\n\nAm 01.01.2027 um 10:00 schrieb X <x@y.de>:\n{old}\n" if r.random() < 0.5 else f"{new}\n{sig}"
        shown, _ = mt.trim(body)
        lost = mt.facts("\n".join(line for line in body.split("\n") if not line.startswith(("Am 01.01.2027", "Tel.")))) - mt.facts(shown)
        assert not lost, (body, lost)


def test_a_quoted_thread_and_the_legal_footer_after_it_are_judged_apart():
    body = ("Wir nehmen an.\n\nAm 01.12.2026 um 10:00 schrieb A <a@b.de>:\n> Angebot über 100,00 € bis 15.12.2026, Zahlung innerhalb von 14 Tagen.\n\n"
            "Diese E-Mail ist vertraulich. Sitz der Gesellschaft Berlin, Registergericht Berlin HRB 12345, Geschäftsführer Max Mustermann.")
    shown, rep = mt.trim(body)
    assert "Registergericht" not in shown and rep["removed"][0]["kind"] == "disclaimer"  # the footer goes
    assert "Zahlung innerhalb von 14 Tagen" in shown and rep["kept_because_of_facts"] == ["earlier"]  # the quote carries a fact (14) that the new text lacks: it stays
