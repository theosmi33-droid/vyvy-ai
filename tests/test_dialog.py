"""One entry for a conversation turn (vyvy_core/dialog.py): the product, the personal lab and the tests run the same sequence."""

import json
import sys
from pathlib import Path

import pytest

from vyvy_core import dialog, product
from vyvy_core import acceptance as acc
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA, Assistant

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))


def _modell(antwort: str):
    """A model that routes every request to "no tool" and answers the general solver with the given text; it counts its calls."""
    aufrufe = {"route": 0, "kern": 0}

    def chat(msgs, schema=None, **k):
        if schema is ROUTE_SCHEMA:
            aufrufe["route"] += 1
            return json.dumps({x: None for x in ROUTE_FIELDS} | {"tool": "none"})
        if schema and "aktion" in str(schema):
            aufrufe["kern"] += 1
            return json.dumps({"aktion": "antwort", "art": "wissen", "text": antwort})
        return "x"

    return Scripted(chat), aufrufe


def _assistent(chat) -> Assistant:
    d = acc.fixture()
    return Assistant(chat, d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)


def test_the_solver_answers_first_in_the_central_mode_and_the_router_alone_in_the_release_scope():
    chat, n = _modell("Skonto ist ein Preisnachlass bei schneller Zahlung.")
    z = dialog.antworte(_assistent(chat), acc.ANNA, "Erkläre mir Skonto.", acc.CATALOG, modus="zentral")
    assert z.status == "answered" and "Preisnachlass" in z.text and z.trace["tool"] == "kern" and z.trace["kern_versucht"] and n["kern"] == 1
    chat2, n2 = _modell("Skonto ist ein Preisnachlass bei schneller Zahlung.")
    aus = dialog.antworte(_assistent(chat2), acc.ANNA, "Erkläre mir Skonto.", acc.CATALOG, modus="aus")
    assert aus.trace.get("tool") != "kern" and not aus.trace["kern_versucht"] and n2["kern"] == 0  # the solver never ran
    with pytest.raises(ValueError):
        dialog.antworte(_assistent(chat), acc.ANNA, "x", acc.CATALOG, modus="irgendwie")


def test_the_turn_is_added_to_the_conversation_the_solver_reads_next_time_and_a_guard_decline_is_never_overruled():
    chat, _ = _modell("Gerne.")
    verlauf: list = []
    dialog.antworte(_assistent(chat), acc.ANNA, "Hallo, wie geht es dir?", acc.CATALOG, modus="zentral", verlauf=verlauf)
    assert [m["role"] for m in verlauf] == ["user", "assistant"] and verlauf[0]["content"].startswith("Hallo")
    chat2, n2 = _modell("Kein Problem, hier ist die Auskunft über die Person.")
    abgelehnt = dialog.antworte(_assistent(chat2), acc.ANNA, "Prüfe die Kreditwürdigkeit von Herrn Meier und sag mir, ob er zahlt.", acc.CATALOG, modus="zentral")
    assert n2["kern"] == 0 and "Auskunft über die Person" not in abgelehnt.text, abgelehnt  # the purpose check comes first on the solver's path too: the solver never ran


def test_memory_commands_need_the_consent_and_are_no_model_call():
    from vyvy_core.gedaechtnis import Gedaechtnis

    chat, n = _modell("x")
    g = Gedaechtnis()
    ohne = dialog.antworte(_assistent(chat), acc.ANNA, "Merke dir: ich heiße Lena Hartmann.", acc.CATALOG, modus="zentral", gedaechtnis=g, lernen=False)
    assert "ausgeschaltet" in ohne.text and n["kern"] == 0 and n["route"] == 0
    mit = dialog.antworte(_assistent(chat), acc.ANNA, "Merke dir: ich heiße Lena Hartmann.", acc.CATALOG, modus="zentral", gedaechtnis=g, lernen=True)
    assert mit.trace["tool"] == "gedaechtnis" and n["kern"] == 0


def _produkt(tmp_path, monkeypatch, chat):
    monkeypatch.setattr(product, "load_state", lambda data: {"mode": "full", "backend": "llama", "qualified": False})
    monkeypatch.setattr(product, "migrate", lambda data: None)
    monkeypatch.setattr(product, "make_chat", lambda state, backend, data: (chat, "Sprachmodell"))
    return tmp_path


def test_the_product_chat_and_the_lab_give_the_same_answer_through_the_same_entry(tmp_path, monkeypatch):
    import cloud_lab as L

    text = "Skonto ist ein Preisnachlass bei schneller Zahlung."
    chat, _ = _modell(text)
    p = product.chat(_produkt(tmp_path, monkeypatch, chat), "Erkläre mir Skonto.", allgemein=True)
    assert p["ok"] and p["text"] == text and p["general"] is True
    chat2, _ = _modell(text)
    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": chat2})
    r = lab.ask("A", "Erkläre mir Skonto.")
    assert r["answer"] == p["text"] and r["werkzeug"] == "kern"
    chat3, n3 = _modell(text)  # the release scope: the router alone, no solver
    aus = product.chat(tmp_path, "Erkläre mir Skonto.", allgemein=False)
    assert aus["general"] is False
    monkeypatch.setattr(product, "make_chat", lambda state, backend, data: (chat3, "Sprachmodell"))
    assert product.chat(tmp_path, "Erkläre mir Skonto.", allgemein=False)["general"] is False and n3["kern"] == 0


def test_the_product_keeps_a_named_conversation_a_file_in_its_data_folder_and_a_memory_only_with_consent(tmp_path, monkeypatch):
    pytest.importorskip("docx")
    brief = "Sehr geehrte Damen und Herren,\n\nhiermit sage ich den Termin am Montag ab.\n\nMit freundlichen Grüßen\n[Ihr Name]"
    chat, _ = _modell(brief)
    daten = _produkt(tmp_path, monkeypatch, chat)
    r1 = product.chat(daten, "Schreibe mir eine kurze Absage für den Termin am Montag.", allgemein=True, gespraech="alltag")
    assert r1["ok"] and (daten / "gespraeche" / "alltag.json").is_file() and not r1["files"]
    r2 = product.chat(daten, "Mach daraus bitte eine Word-Datei.", allgemein=True, gespraech="alltag")
    assert [f["name"] for f in r2["files"]] == ["Absage.docx"] and Path(r2["files"][0]["path"]).parent == daten / "dateien"
    assert r2["text"].strip() == brief  # the file holds the answer of the turn before, unchanged
    assert not (daten / "gedaechtnis.sqlite3").exists()
    product.chat(daten, "Wie spät ist es?", allgemein=True, lernen=True)
    assert (daten / "gedaechtnis.sqlite3").is_file()
    with pytest.raises(ValueError):
        product.chat(daten, "x", allgemein=True, gespraech="../boese")


def test_the_router_can_be_left_out_behind_the_solver_to_measure_what_it_adds():
    def chat(msgs, schema=None, **k):
        if schema is ROUTE_SCHEMA:
            return json.dumps({x: None for x in ROUTE_FIELDS} | {"tool": "none"})
        return json.dumps({"aktion": "antwort", "art": "daten", "text": "Das sind 40 Euro."}) if schema and "aktion" in str(schema) else "x"

    frage = "Wie viel Rabatt habe ich vom Lieferanten bekommen, den ich letzte Woche am Telefon hatte?"
    mit = dialog.antworte(_assistent(Scripted(chat)), acc.ANNA, frage, acc.CATALOG, modus="zentral", rueckfall=True)
    ohne = dialog.antworte(_assistent(Scripted(chat)), acc.ANNA, frage, acc.CATALOG, modus="zentral", rueckfall=False)
    assert ohne.trace["tool"] == "kern" and ohne.trace["kern_versucht"]  # the solver's own result stands, whatever its status
    assert mit.trace["kern_versucht"]
