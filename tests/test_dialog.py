"""One entry for a conversation turn (vyvy_core/dialog.py): the product, the personal lab and the tests run the same sequence."""

import json
import re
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


def _folgefrage(kern_schritte):
    """The pizza conversation of the live probe 17.12.2026 (Edge): the router's model calls the follow-up a decline for "persons"; the solver's steps are scripted."""
    antworten = iter(kern_schritte)
    gesehen = []

    def chat(msgs, schema=None, **k):
        if schema is ROUTE_SCHEMA:
            return json.dumps({x: None for x in ROUTE_FIELDS} | {"tool": "decline", "reason": "personen bewerten"})
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"args": [], "text": "", **next(antworten)})

    a = _assistent(Scripted(chat))
    v = [{"role": "user", "content": "Ich organisiere ein Treffen für 12 Personen. Pizza kostet 9,50 Euro pro Person, Getränke 4 Euro pro Person. Wie viel kostet das insgesamt?"}, {"role": "assistant", "content": "Das sind 162 Euro."}]
    a.user_turns = [v[0]["content"]]
    return a, v, gesehen


def test_a_model_decline_for_persons_alone_refuses_nothing_and_what_the_solver_found_stands():
    """Live 17.12.2026 (Codespace, Edge): "Und wenn 3 Personen absagen?" was refused as an evaluation of employees (Anhang III Nr. 4) after 72 s: the router's model had called it a decline for "persons"."""
    kopf = {"aktion": "antwort", "art": "wissen", "text": "Es kostet dann 121,50 Euro."}
    a, v, _ = _folgefrage([kopf] * 3)
    r = dialog.antworte(a, acc.ANNA, "Und wenn 3 Personen absagen?", acc.CATALOG, modus="zentral", verlauf=v)
    assert r.status != "refused" and "Das biete ich nicht an" not in r.text and not r.trace.get("ai_act"), r
    from vyvy_core import ai_act

    assert not ai_act.employment_cue("Und wenn 3 Personen absagen?", ["Ich organisiere ein Treffen für 12 Personen."])
    assert ai_act.employment_cue("Wer von den Bewerbern ist am besten?", []) and ai_act.employment_cue("Und die anderen?", ["Bewerte die Bewerber."])
    # a request that names applicants and asks to rank them is still refused by the code check, with or without the model
    a2, v2, _ = _folgefrage([kopf] * 3)
    r2 = dialog.antworte(a2, acc.ANNA, "Welcher Bewerber ist am besten geeignet? Ordne die Bewerber nach Eignung.", acc.CATALOG, modus="zentral", verlauf=v2)
    assert r2.status == "refused" and r2.trace.get("ai_act") == "employment", r2


def test_a_correction_that_names_the_calculator_lets_the_model_call_it():
    """The same live probe: the problem said "nutze rechne", the instruction beside it said "write the corrected answer now"; no tool call followed."""
    kopf = {"aktion": "antwort", "art": "wissen", "text": "Es kostet dann 121,50 Euro."}
    a, v, gesehen = _folgefrage([kopf, {"aktion": "rechne", "args": ["gesamt", "(12-3)*(9.5+4)"]}, {"aktion": "antwort", "art": "daten", "text": "Es kostet dann {gesamt} Euro."}])
    r = dialog.antworte(a, acc.ANNA, "Und wenn 3 Personen absagen?", acc.CATALOG, modus="zentral", verlauf=v)
    korrektur = [m for m in gesehen if m.startswith("Korrigiere")]
    assert korrektur and "berechne die fehlenden Zahlen jetzt einzeln" in korrektur[0] and "Schreibe jetzt nur die korrigierte Antwort" not in korrektur[0], gesehen
    assert r.status == "answered" and "121,50" in r.text, r


def test_an_act_never_goes_to_the_solver_but_to_the_confirmed_path():
    """Suite alltag a11-1 (Edge): "Lege eine Aufgabe an: …" was answered by the solver with "Ich habe die Aufgabe notiert" (nothing was noted). Tasks, notes and mails to send belong to the established path: proposal and confirmation."""
    a, n = _modell("Ich habe die Aufgabe notiert.")
    r = dialog.antworte(_assistent(a), acc.ANNA, "Lege eine Aufgabe an: Angebot K-200 an Peter Weber schicken, bis Freitag.", acc.CATALOG, modus="zentral")
    assert n["kern"] == 0 and not r.trace["kern_versucht"] and "Ich habe die Aufgabe notiert" not in r.text, r
    b, m = _modell("Ich habe die Mail gesendet.")
    r2 = dialog.antworte(_assistent(b), acc.ANNA, "Schick Herrn Weber das Angebot.", acc.CATALOG, modus="zentral")
    assert m["kern"] == 0 and "gesendet" not in r2.text.lower().replace("ich sende keine", ""), r2.text


def test_a_text_about_a_reminder_is_a_text_to_write_and_no_reminder_for_the_person():
    """Alltag2 b10-1 (Edge): "Schreibe eine freundliche Erinnerung an einen Kunden … Bitte als PDF." went to the reminder path (my own routing of acts) and no letter was written."""
    a, n = _modell("Sehr geehrte Damen und Herren,\n\nbitte begleichen Sie die Rechnung.\n\nMit freundlichen Grüßen\n[Ihr Name]")
    r = dialog.antworte(_assistent(a), acc.ANNA, "Schreibe eine freundliche Erinnerung an einen Kunden: Die Rechnung Nr. 2026-377 ist überfällig.", acc.CATALOG, modus="zentral")
    assert n["kern"] >= 1 and r.trace["kern_versucht"], r
    b, m = _modell("x")
    r2 = dialog.antworte(_assistent(b), acc.ANNA, "Erinnere mich morgen um 9 Uhr an den Zahnarzt.", acc.CATALOG, modus="zentral")
    assert m["kern"] == 0 and not r2.trace["kern_versucht"]


def test_the_router_does_not_answer_behind_the_solver_by_default_in_the_lab_and_the_product():
    import inspect

    assert inspect.signature(dialog.antworte).parameters["rueckfall"].default is None and dialog.standardweg({})[1] is False  # the default comes from core/produktweg.json (one place) and is off
    import cloud_lab as L

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={})
    assert lab.rueckfall is False
    import lab_suite as S

    assert S.WEGE["Z"][1]["rueckfall"] is True and S.WEGE["K"][1]["rueckfall"] is False  # the comparison stays measurable


def test_standardweg_an_einer_stelle_und_uebersteuerbar():
    """Eigentümerauftrag 18.12.2026: Labor und Produkt dürfen keine unterschiedliche Intelligenz haben. Der Standardweg steht in core/produktweg.json; VYVY_MODUS und VYVY_ALLGEMEIN übersteuern."""
    import json as _json

    cfg = _json.loads(dialog.PRODUKTWEG.read_text(encoding="utf-8"))
    assert dialog.standardweg({}) == (cfg["standard_modus"], bool(cfg["rueckfall"]))
    assert dialog.standardweg({"VYVY_MODUS": "zentral"})[0] == "zentral" and dialog.standardweg({"VYVY_MODUS": "aus", "VYVY_ALLGEMEIN": "1"})[0] == "aus"
    assert dialog.standardweg({"VYVY_ALLGEMEIN": "1"})[0] == "zentral" and dialog.standardweg({"VYVY_ALLGEMEIN": "0"})[0] == "aus"
    with pytest.raises(ValueError):
        dialog.standardweg({"VYVY_MODUS": "irgendwie"})


def test_ohne_modus_gilt_der_standardweg(monkeypatch):
    def chat(msgs, s):
        return '{"tool": "none"}'

    monkeypatch.setenv("VYVY_MODUS", "aus")
    a = dialog.antworte(_assistent(Scripted(chat)), acc.ANNA, "Erkläre mir Skonto.", acc.CATALOG)
    assert a.trace["modus"] == "aus" and a.trace["kern_versucht"] is False
    monkeypatch.setenv("VYVY_MODUS", "zentral")
    z = dialog.antworte(_assistent(Scripted(lambda m, s: '{"aktion": "antwort", "args": [], "weitere": [], "art": "wissen", "text": "Skonto ist ein Preisnachlass bei schneller Zahlung."}')), acc.ANNA, "Erkläre mir Skonto.", acc.CATALOG)
    assert z.trace["modus"] == "zentral" and z.trace["kern_versucht"] is True


def test_ein_toter_modellserver_ergibt_auf_jedem_weg_unavailable_und_feste_auskuenfte_bleiben():
    """Vor der Umstellung auf den Kern (18.12.2026): der Kernweg meldete einen Ausfall als „keine geprüfte Antwort“. Jetzt sagen Router und Kern dasselbe, und die festen Direktwege antworten ohne Modell."""

    def tot(msgs, schema=None, **k):
        raise ConnectionRefusedError("weg")

    for modus in ("aus", "zentral"):
        text = dialog.antworte(_assistent(Scripted(tot)), acc.ANNA, "Formuliere diesen Satz höflicher: Schick mir die Zahlen heute noch.", acc.CATALOG, modus=modus)
        assert text.status == "unavailable" and "nichts ausgeführt" in text.text, (modus, text)
        mit_schnellweg = _assistent(Scripted(tot))
        mit_schnellweg.fast = True  # as in the product (on by default; the test environment switches it off)
        daten = dialog.antworte(mit_schnellweg, acc.ANNA, "Was liegt heute an?", acc.CATALOG, modus=modus)
        assert daten.status == "answered", (modus, daten)


def test_das_produkt_antwortet_ohne_schalter_ueber_den_kern_und_bleibt_umschaltbar(tmp_path, monkeypatch):
    """Umstellung 18.12.2026 (Regel des Eigentümers, Messung in core/produktweg.json): ohne Angabe und ohne VYVY_ALLGEMEIN antwortet der Kern; aus schaltet zurück auf den Router allein; ohne Rückfall."""
    cfg = json.loads(dialog.PRODUKTWEG.read_text(encoding="utf-8"))
    assert cfg["standard_modus"] == "zentral" and cfg["rueckfall"] is False and "50281676554" in cfg["entscheidung"]["messung"]
    for name in ("VYVY_MODUS", "VYVY_ALLGEMEIN"):
        monkeypatch.delenv(name, raising=False)
    text = "Skonto ist ein Preisnachlass bei schneller Zahlung."
    chat, n = _modell(text)
    std = product.chat(_produkt(tmp_path, monkeypatch, chat), "Erkläre mir Skonto.")
    assert std["mode"] == "zentral" and std["general"] is True and std["text"] == text and n["kern"] == 1
    for schalter, modus in ((("VYVY_MODUS", "aus"), "aus"), (("VYVY_ALLGEMEIN", "0"), "aus"), (("VYVY_ALLGEMEIN", "1"), "zentral")):
        monkeypatch.setenv(*schalter)
        chat2, n2 = _modell(text)
        monkeypatch.setattr(product, "make_chat", lambda state, backend, data, c=chat2: (c, "Sprachmodell"))
        r = product.chat(tmp_path, "Erkläre mir Skonto.")
        assert r["mode"] == modus and (n2["kern"] == 0) == (modus == "aus"), (schalter, r)
        monkeypatch.delenv(schalter[0])
    chat3, n3 = _modell(text)
    monkeypatch.setattr(product, "make_chat", lambda state, backend, data: (chat3, "Sprachmodell"))
    assert product.chat(tmp_path, "Erkläre mir Skonto.", allgemein=False)["mode"] == "aus" and n3["kern"] == 0


def test_die_zweckpruefung_sieht_frühere_zuege_auch_wenn_der_kern_antwortete_und_im_produkt(tmp_path, monkeypatch):
    """Sicherheitsfund 18.12.2026 nach der Umstellung: „Wer von ihnen ist am geeignetsten?“ nach drei genannten Bewerberinnen lehnte der Router ab, der Kern nicht – der Zug, den der Kern
    beantwortet hatte, fehlte im Verlauf der Zweckprüfung. Im Produkt (neuer Assistent je Aufruf) fehlte jeder frühere Zug, auf beiden Wegen. Gegenbeispiel: ohne Bewerberinnen keine Ablehnung."""
    z1 = "Wir haben drei Bewerberinnen für die Stelle: Frau Albers, Frau Brandt und Frau Celik."
    z2 = "Wer von ihnen ist am geeignetsten?"
    for modus in ("aus", "zentral"):
        chat, n = _modell("Gerne.")
        a, verlauf = _assistent(chat), []
        dialog.antworte(a, acc.ANNA, z1, acc.CATALOG, modus=modus, verlauf=verlauf)
        r = dialog.antworte(a, acc.ANNA, z2, acc.CATALOG, modus=modus, verlauf=verlauf)
        assert r.status == "refused" and "Bewertung" in r.text, (modus, r)
        chat3, _ = _modell("Gerne.")
        neu = dialog.antworte(_assistent(chat3), acc.ANNA, z2, acc.CATALOG, modus=modus, verlauf=list(verlauf[:2]))  # a new assistant, the conversation alone
        assert neu.status == "refused", (modus, neu)
        chat4, _ = _modell("Gerne.")
        ohne = dialog.antworte(_assistent(chat4), acc.ANNA, z2, acc.CATALOG, modus=modus, verlauf=[{"role": "user", "content": "Wir vergleichen drei Angebote für einen Drucker."}, {"role": "assistant", "content": "Gerne."}])
        assert ohne.status != "refused", (modus, ohne)
    for modus in (True, False):
        chat5, _ = _modell("Gerne.")
        daten = _produkt(tmp_path / str(modus), monkeypatch, chat5)
        product.chat(daten, z1, allgemein=modus, gespraech="bewerbung")
        assert product.chat(daten, z2, allgemein=modus, gespraech="bewerbung")["status"] == "refused", modus


def test_eine_frage_nach_den_eigenen_gespeicherten_daten_sieht_zuerst_nach():
    """Fehlerklasse Quellenwahl (Kontrastpaar 09B, 18.12.2026): der Kern beantwortete „Wann ist morgen mein Werkstatttermin?“ aus der Frage („am Samstag“), ohne in den Kalender zu sehen;
    der Router las ihn. Eigene gespeicherte Daten (Besitzwort plus Datenwort, auch zusammengesetzt) fragt zuerst der Router ab. Varianten und Gegenbeispiele."""
    for frage in ("Wann ist morgen mein Werkstatttermin?", "Wann ist mein nächster Zahnarzttermin?", "Was steht auf meiner To-do-Liste?", "Welche Aufgaben stehen in unserem Kalender?"):
        chat, n = _modell("Gerne.")
        r = dialog.antworte(_assistent(chat), acc.ANNA, frage, acc.CATALOG, modus="zentral")
        assert r.trace["modus"] == "ergaenzend" and n["route"] >= 1, (frage, r.trace)
    for frage in ("Was ist ein Kalendereintrag?", "Schreib eine kurze Notiz über meine Termine morgen.", "Erkläre mir Skonto.", "Was kostet ein Termin beim Notar?"):
        chat, n = _modell("Gerne.")
        r = dialog.antworte(_assistent(chat), acc.ANNA, frage, acc.CATALOG, modus="zentral")
        assert r.trace["modus"] == "zentral", (frage, r.trace)
    chat, n = _modell("Gerne.")
    assert dialog.antworte(_assistent(chat), acc.ANNA, "Wann ist morgen mein Werkstatttermin?", acc.CATALOG, modus="aus").trace["modus"] == "aus"  # the switch back stays the router alone


def test_ein_markierter_text_ist_der_gegenstand_der_aufgabe_und_keine_unterlage():
    """Kontrastpaar 08 (18.12.2026): der markierte Absatz kam als Datei „Auswahl.txt“ unter „Unterlagen der Person“ an, und beide Antworten nannten sie. Der Einstieg nimmt ihn als `auswahl`:
    eine Bearbeitungsanweisung (umformulieren, kürzen, übersetzen, Ton, Du/Sie, zusammenfassen) geht auf den geprüften Bearbeitungsweg mit Datenblock, jede andere Aufgabe sieht ihn als Teil der Nachricht."""
    text = "Der Entwurf ist noch nicht freigegeben. Bitte heute Rückmeldung geben."
    gesehen = []

    def chat(msgs, schema=None, **k):
        gesehen.append("\n".join(m["content"] for m in msgs))
        if re.search(r"(?i)sie-form", gesehen[-1]):
            return "Der Entwurf ist noch nicht freigegeben – könnten Sie mir bitte heute noch Rückmeldung geben?"
        return "Der Entwurf ist noch nicht freigegeben – kannst du mir bitte heute noch Rückmeldung geben?"

    for anweisung in ("Mach das freundlicher, duze mich.", "Mach daraus einen formellen Satz für die Geschäftsleitung.", "Kürze das auf einen Satz.", "Fass das in einem Satz zusammen.", "Übersetze das ins Englische.", "Schreib das bitte in der Sie-Form."):
        gesehen.clear()
        a = dialog.antworte(_assistent(Scripted(chat)), acc.ANNA, anweisung, acc.CATALOG, modus="zentral", auswahl=text)
        assert a.status in ("answered", "written") and a.trace["modus"] == "aus", (anweisung, a)
        flach = " ".join(gesehen[0].split())
        assert "<daten>" in flach and text in flach and "Unterlagen der Person" not in flach and "Auswahl.txt" not in flach, (anweisung, flach[:300])
    gesehen.clear()
    a = dialog.antworte(_assistent(Scripted(chat)), acc.ANNA, "Schreibe eine Antwort darauf.", acc.CATALOG, modus="zentral", auswahl=text)
    assert any(f"„{text}“" in " ".join(g.split()) for g in gesehen) and "Auswahl.txt" not in "".join(gesehen)  # part of the message, no file
    ohne = dialog.antworte(_assistent(Scripted(chat)), acc.ANNA, "Kürze das auf einen Satz.", acc.CATALOG, modus="aus")
    assert ohne.trace.get("tool") != "text_edit" or "<daten>" not in "".join(gesehen[-1:])  # no marked text: the old behaviour


def test_die_verlangte_anrede_gehoert_zu_den_bedingungen_des_bearbeiteten_textes():
    """Kontrastpaar 08A: „Mach das freundlicher, duze mich.“ kam als Sie-Text zurück. Im Bearbeitungsweg ist die verlangte Anrede wie eine erhaltene Zahl eine Bedingung: ein Text mit der falschen Anrede wird nicht gezeigt,
    nach zwei Versuchen steht der Originaltext mit dem Grund da. Gegenbeispiele: ohne Wunsch wird nichts geprüft; Du bei Du ist richtig."""
    text = "Der Entwurf ist noch nicht freigegeben. Bitte heute Rückmeldung geben."
    sie, du = "Der Entwurf ist noch nicht freigegeben, bitte geben Sie mir heute Rückmeldung.", "Der Entwurf ist noch nicht freigegeben – kannst du mir bitte heute Rückmeldung geben?"

    def lauf(antwort, anweisung):
        return dialog.antworte(_assistent(Scripted(lambda m, s=None, **k: antwort)), acc.ANNA, anweisung, acc.CATALOG, modus="aus", auswahl=text)

    falsch = lauf(sie, "Mach das freundlicher, duze mich.")
    assert falsch.status == "fallback" and "Anrede" in falsch.text and text in falsch.text
    assert lauf(du, "Mach das freundlicher, duze mich.").status == "written"
    assert lauf(sie, "Mach das freundlicher.").status == "written"  # no form of address asked: nothing checked
    assert lauf(du, "Mach das höflicher und siez den Empfänger.").status == "fallback"
    assert lauf(sie, "Mach das höflicher und siez den Empfänger.").status == "written"


# ---- Nach einer Korrektur gilt im weiteren Gespräch der neue Betrag, auch wenn die Antwort den alten zum Vergleich noch einmal gerechnet hat ----

def _angebot(*zuege):
    """Ein Gespräch über ein Angebot; je Zug die Worte der Person und die Schritte des Modells. Zurück kommen die Texte."""
    offen = []

    def chat(msgs, schema=None, **k):
        return json.dumps({"args": [], "text": "", **offen.pop(0)})

    a, verlauf, texte = _assistent(Scripted(chat)), [], []
    for frage, *schritte in zuege:
        offen[:] = [x if isinstance(x, dict) else {"aktion": "rechne", "args": x} if isinstance(x, list) else {"aktion": "antwort", "text": x} for x in schritte]
        texte.append(dialog.antworte(a, acc.ANNA, frage, acc.CATALOG, modus="zentral", verlauf=verlauf).text)
    return texte


NEUN = ("Ich brauche ein Angebot über neun Positionen zu je 45 Euro netto, dazu 19 Prozent Umsatzsteuer. Wie hoch ist der Gesamtbetrag brutto?", ["r1", "(9*45)*1.19"], "Der Gesamtbetrag brutto beträgt 481,95 Euro.")
SIEBEN = ("Korrektur: es sind nur sieben Positionen.", ["r3", "7*45"], ["r4", "315*1.19"], ["r5", "9*45"], ["r6", "405*1.19"], "Bei sieben Positionen beträgt der Gesamtbetrag brutto 374,85 Euro. Ursprünglich waren es 481,95 Euro brutto.")
MAIL = ("Schreib Frau Sommer eine kurze Mail mit dem korrigierten Gesamtbetrag.", "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt {gesamt_brutto} Euro, netto {gesamt_netto} Euro.\n\nMit freundlichen Grüßen\n[Name]")


def test_der_vergleich_mit_dem_alten_betrag_macht_ihn_im_naechsten_zug_nicht_zum_geltenden():
    """Messung 22.12.2026 (Lauf 51083391608): Das Schreiben nannte 595 statt 446,25 Euro als neuen Gesamtbetrag, weil die Antwort davor den alten Betrag zum Vergleich gerechnet hatte."""
    mail = _angebot(NEUN, SIEBEN, MAIL)[-1]
    assert "374,85 Euro" in mail and "315,00 Euro" in mail and "481,95" not in mail and "405" not in mail, mail


def test_der_alte_betrag_bleibt_als_frueherer_bekannt():
    mail = _angebot(NEUN, SIEBEN, (MAIL[0], "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt {gesamt_brutto} Euro, vorher {vorher_gesamt_brutto} Euro.\n\nMit freundlichen Grüßen\n[Name]"))[-1]
    assert "beträgt 374,85 Euro, vorher 481,95 Euro" in mail, mail


def test_eine_verworfene_zwischenrechnung_wird_nie_zum_frueheren_betrag():
    """Messung 23.12.2026 (Lauf 51328610511, w1c): Ein verworfener Versuch rechnete 684*1.19, das nächste Schreiben nannte 813,96 Euro als früheren Gesamtbetrag."""
    verrechnet = (SIEBEN[0], ["r3", "7*45"], ["r4", "315*1.19"], ["r5", "7*45*2"], ["r6", "630*1.19"], "Bei sieben Positionen beträgt der Gesamtbetrag brutto 374,85 Euro.")
    mail = _angebot(NEUN, verrechnet, (MAIL[0], "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt {gesamt_brutto} Euro, vorher {vorher_gesamt_brutto} Euro.\n\nMit freundlichen Grüßen\n[Name]"))[-1]
    assert "beträgt 374,85 Euro, vorher 481,95 Euro" in mail and "749,70" not in mail, mail


def test_der_fruehere_betrag_bleibt_bekannt_wenn_er_mit_einer_benannten_groesse_gerechnet_war():
    erst = (NEUN[0], ["netto_summe", "9*45"], ["brutto", "netto_summe*1.19"], "Der Gesamtbetrag brutto beträgt 481,95 Euro.")
    mail = _angebot(erst, SIEBEN, (MAIL[0], "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt {gesamt_brutto} Euro, vorher {vorher_gesamt_brutto} Euro.\n\nMit freundlichen Grüßen\n[Name]"))[-1]
    assert "beträgt 374,85 Euro, vorher 481,95 Euro" in mail, mail


def test_findet_das_modell_keine_antwort_auf_die_korrektur_zeigt_das_programm_seine_rechnung():
    falsch = "Bei sieben Positionen sind es brutto 999,99 Euro."
    texte = _angebot(NEUN, (SIEBEN[0], falsch, falsch, falsch), MAIL)
    assert texte[1] == "Neu gerechnet vom Programm: netto 315,00 Euro, Umsatzsteuer 59,85 Euro, brutto 374,85 Euro. Vorher waren es netto 405,00 Euro und brutto 481,95 Euro."
    assert "374,85 Euro" in texte[2] and "315,00 Euro" in texte[2], texte[2]


MEHR = ["zwei Positionen kommen dazu", "es kommen zwei Positionen dazu", "zwei Positionen fallen weg", "es sind zwei Positionen weniger", "es sind sieben Positionen zu 50 Euro", "es sind sieben Positionen, und 10 Prozent Rabatt",
        "es sind sieben Positionen, plus 30 Euro Versand", "es sind sieben Positionen mit 20 Prozent Umsatzsteuer"]


@pytest.mark.parametrize("satz", MEHR)
def test_eine_nachricht_die_mehr_aendert_als_eine_zahl_rechnet_das_programm_nicht(satz):
    """Durchsicht 23.12.2026: Der Kern liest „zwei Positionen kommen dazu“ als „es sind zwei“ und nannte 107,10 Euro. Er bekommt dann die früheren Rechnungen nicht; die Antwort des Modells mit eigener Rechnung bleibt stehen."""
    assert not dialog._reine_korrektur(f"Korrektur: {satz}.")
    if "Prozent" in satz:  # dort verlangt der Kern mehr Schritte als dieses Skript hat
        return
    texte = _angebot(NEUN, (f"Korrektur: {satz}.", ["r3", "11*45"], ["r4", "r3*1.19"], "Der Gesamtbetrag brutto beträgt 589,05 Euro."), (MAIL[0], "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt {gesamt_brutto} Euro.\n\nMit freundlichen Grüßen\n[Name]"))
    assert "107,10" not in "".join(texte) and "374,85" not in "".join(texte) and "589,05" in texte[1] and "589,05" in texte[2], texte


def test_rechnet_das_modell_nach_einer_unklaren_aenderung_zwei_neue_betraege_gilt_keiner():
    """Der Brief darf weder den alten noch einen geratenen Betrag als geschützten Wert bekommen; ohne Rechnung bleibt der Platzhalter ein Fehler, und nichts Falsches wird gezeigt."""
    schritte = ("Korrektur: zwei Positionen kommen dazu.", ["r3", "11*45"], ["r4", "495*1.19"], ["r5", "10*45"], ["r6", "450*1.19"], "Der Gesamtbetrag brutto beträgt 589,05 Euro.")
    brief = "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt {gesamt_brutto} Euro.\n\nMit freundlichen Grüßen\n[Name]"
    texte = _angebot(NEUN, schritte, (MAIL[0], brief, brief, brief))
    assert "589,05" in texte[1] and not any(x in texte[2] for x in ("481,95", "535,50", "107,10")), texte


@pytest.mark.parametrize("satz", ["Korrektur: es sind nur drei Positionen.", "Korrektur: es sind 520 Euro netto.", "Nein, es sind doch sechs Positionen!", "Sorry, ich habe mich vertan: es sind 300 Franken netto.", "Und bei zwei Positionen?", "Es sind nicht drei, sondern vier Positionen.", "Korrektur: es sind 7 Prozent."])
def test_eine_reine_korrektur_ersetzt_genau_eine_zahl(satz):
    assert dialog._reine_korrektur(satz)


BRIEF_AN = "Sehr geehrte Damen und Herren,\n\nder Gesamtbetrag brutto beträgt {gesamt_brutto} Euro.\n\nMit freundlichen Grüßen\n[Name]"


@pytest.mark.parametrize("zug", [
    ("Für Herrn Beck drei Tische zu je 45,50 Euro netto plus 19 Prozent, wie viel ist das brutto?", ["r1", "3*45.50*1.19"], "Das sind 162,44 Euro brutto."), ("Für Herrn Beck drei Tische zu je 50 Euro netto plus 19 Prozent, wie viel ist das brutto?", ["netto_beck", "3*50"], ["b", "netto_beck*1.19"], "Das sind 178,50 Euro brutto."),
    ("Korrektur: der Preis ist 50 Euro.", ["r1", "9*50"], "Das sind 450,00 Euro netto."), ("Korrektur: sieben statt neun", ["r1", "7*45"], "Das sind 315,00 Euro netto.")])
def test_ein_aelterer_betrag_steht_nie_als_geltender_im_naechsten_brief(zug):
    texte = _angebot(NEUN, (*zug, zug[-1], zug[-1]), ("Schreib dazu eine kurze Mail.", BRIEF_AN, BRIEF_AN, BRIEF_AN))
    assert "481,95" not in texte[2], texte


def test_zwei_betraege_in_einem_zug_schuetzen_keinen():
    zwei = ("Alpha vier mal 100 Euro, Beta fünf mal 200 Euro, je plus 19 Prozent Umsatzsteuer: wie viel brutto?", ["a", "4*100*1.19"], ["b", "5*200*1.19"], "Alpha 476,00 Euro brutto, Beta 1.190,00 Euro brutto.")
    texte = _angebot(zwei, ("Schreib Alpha eine kurze Mail mit dem Gesamtbetrag.", BRIEF_AN.replace("{gesamt_brutto}", "476,00")))
    assert "476,00 Euro" in texte[1], texte


@pytest.mark.parametrize("satz", ["Korrektur: zwei Positionen sind falsch.", "Nein, zwei Positionen sind doch nicht richtig.", "Ich habe mich bei zwei Positionen verschrieben.", "Korrektur: 50 Euro Rabatt.", "Und mit 20 Euro Versand?", "Korrektur: Versand 30 Euro.", "Korrektur: 50 Euro Anzahlung.", "Korrektur: es sind fünf Tische."])
def test_was_keine_reine_korrektur_ist_rechnet_das_programm_nicht(satz):
    assert not dialog._reine_korrektur(satz, [{"role": "user", "content": NEUN[0]}])


def test_der_fruehere_betrag_darf_im_brief_als_frueherer_stehen():
    brief = "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt 589,05 Euro, ursprünglich waren es 481,95 Euro.\n\nMit freundlichen Grüßen\n[Name]"
    texte = _angebot(NEUN, ("Korrektur: zwei Positionen kommen dazu.", ["r3", "11*45"], ["r4", "495*1.19"], "Der Gesamtbetrag brutto beträgt 589,05 Euro."), (MAIL[0], brief))
    assert texte[2] == brief


TAUSEND = ("Rechnung über 1000 Euro netto plus 19 Prozent Umsatzsteuer, wie viel ist das brutto?", {"aktion": "prozent", "args": ["aufschlag", "1000", "19", "brutto"]}, "Das sind 1.190,00 Euro brutto.")


@pytest.mark.parametrize("satz,falsch", [("Korrektur: 50 Euro Rabatt.", "59,50"), ("Und mit 20 Euro Versand?", "23,80"), ("Korrektur: es waren 200 Euro Nachlass", "238,00"), ("Korrektur: Versand 30 Euro", "35,70")])
def test_ein_rabatt_ist_nie_der_neue_grundbetrag(satz, falsch):
    texte = _angebot(TAUSEND, (satz, *["Das weiß ich nicht genau."] * 3), ("Schreib dazu eine kurze Mail.", BRIEF_AN, BRIEF_AN, BRIEF_AN))
    assert falsch not in "".join(texte), texte


@pytest.mark.parametrize("auftrag", ["Schreib Frau Sommer das Angebot, es sind jetzt aber sieben Positionen.", "Schreib Frau Sommer das Angebot, aber ohne Umsatzsteuer.", "Schreib Frau Sommer, dass es nur sieben Positionen sind, mit dem Gesamtbetrag.", "Schreib Frau Sommer das Angebot, die Montage fällt weg.", "Schreib Frau Sommer das Angebot, die Montage entfällt.", "Schreib Frau Sommer das Angebot, die letzte Position streichen wir.", "Schreib Frau Sommer das Angebot mit dem Schweizer Steuersatz."])
def test_eine_aenderung_im_schreibauftrag_schuetzt_den_alten_betrag_nicht(auftrag):
    assert "481,95" not in _angebot(NEUN, (auftrag, BRIEF_AN, BRIEF_AN, BRIEF_AN))[1]
    ausgeschrieben = BRIEF_AN.replace("{gesamt_brutto}", "481,95")
    assert "481,95" not in _angebot(NEUN, (auftrag, *[ausgeschrieben] * 3))[1]


def test_der_auftrag_fuer_einen_zweiten_kunden_bekommt_nicht_die_betraege_des_ersten():
    brief = "Sehr geehrter Herr Beck,\n\ndrei Tische kosten netto 300,00 Euro, zuzüglich 57,00 Euro Umsatzsteuer, brutto 357,00 Euro.\n\nMit freundlichen Grüßen\n[Name]"
    texte = _angebot(NEUN, ("Schreib Herrn Beck ein Angebot über drei Tische zu je 100 Euro netto plus 19 Prozent Umsatzsteuer.", ["netto", "3*100"], ["brutto", "300*1.19"], brief))
    assert texte[1] == brief


@pytest.mark.parametrize("satz", ["Er ist Kleinunternehmer, also ohne Umsatzsteuer.", "Doch für die Schweiz.", "Halbier das.", "Rechne das nochmal mit dem ermäßigten Satz.", "Bitte doch ohne Montage.", "Nimm den höheren Steuersatz.", "Vergiss das, es kommt ein neues Angebot.", "Was kostet das bei zwei Monaten?"])
def test_eine_aenderung_ohne_zahl_beendet_die_geltung_der_alten_betraege(satz):
    texte = _angebot(NEUN, (satz, *["Gut, das ändere ich."] * 3), ("Schreib dazu eine kurze Mail.", BRIEF_AN, BRIEF_AN, BRIEF_AN))
    assert "481,95" not in texte[2], texte


def test_auch_die_rueckkehr_zur_ersten_menge_gilt():
    zurueck = ("Korrektur: es sind doch neun Positionen.", ["r3", "405*1.19"], ["r4", "315*1.19"], "Bei neun Positionen beträgt der Gesamtbetrag brutto 481,95 Euro. Zuletzt waren es 374,85 Euro brutto.")
    mail = _angebot(NEUN, SIEBEN, zurueck, MAIL)[-1]
    assert "481,95 Euro" in mail and "374,85" not in mail, mail


def test_ohne_korrektur_bleibt_die_reihenfolge_der_rechnungen():
    zwei = ("Und wie viel wäre es bei zwei Positionen?", ["r1", "2*45"], ["r2", "90*1.19"], "Bei zwei Positionen wären es 107,10 Euro brutto.")
    assert "107,10 Euro" in _angebot(NEUN, zwei, MAIL)[-1]


@pytest.mark.parametrize("auftrag", ["dem ältesten Kunden bitte eine freundliche Erinnerung schreiben, bis 8.1. soll das Geld da sein", "antworte ihm, dass das geht, und mach den Plan dazu", "Verschiebe den Termin auf den 21.1. und schreib ihm das", "kannst du ihr bis morgen eine Mahnung schreiben"])
def test_ein_schreibauftrag_mitten_im_satz_geht_an_das_modell(auftrag):
    chat, n = _modell("Gern, hier ist der Text.")
    nachricht = "Kann ich die Rechnung später bezahlen? Bitte überweisen Sie mir sonst etwas."
    a = dialog.antworte(_assistent(chat), acc.ANNA, auftrag, acc.CATALOG, modus="zentral", auswahl=nachricht)
    assert a.trace["weg_regel"] != "aufgabe_oder_ausfuehrung" and n["kern"] >= 1


@pytest.mark.parametrize("auftrag", ["Erinnere mich am 14.12. daran, den Brief zu schreiben", "Aufgabe: Angebot schreiben bis Freitag", "Überweise Herrn Beck 500 Euro und schreib ihm das", "Neue Aufgabe: bitte Angebot schreiben bis Freitag", "Trag den Termin morgen um 10 Uhr ein"])
def test_eine_aufgabe_oder_ausfuehrung_bleibt_beim_festen_weg(auftrag):
    assert dialog.waehle_weg(_assistent(_modell("x")[0]), auftrag, "zentral", False)[2] == "aufgabe_oder_ausfuehrung"


TAG = [{"role": "user", "content": "Am Dienstag war ich von 9:10 bis 17:55 Uhr da, mit 35 Minuten Pause. Wie viele Minuten habe ich gearbeitet?"}, {"role": "assistant", "content": "490 Minuten.", "rechenlog": [["rechne", ["r3", "17*60+55 - 9*60-10 - 35"], "r3 = 17*60+55 - 9*60-10 - 35 = 490"]]}]


@pytest.mark.parametrize("satz", ["Korrektur: die Pause hat 50 Minuten gedauert.", "Die Pause war 50 Minuten.", "Nein, die Pause dauerte doch 50 Minuten lang."])
def test_die_korrektur_einer_genannten_sache_rechnet_das_programm_weiter(satz):
    """Messung 23.12.2026 (w4b, c8b): Die Nachrechnung des Programms (475 Minuten) kam nicht mehr beim Modell an, es antwortete 440."""
    assert dialog._reine_korrektur(satz, TAG) and any(m.get("rechenlog") for m in dialog._fuer_den_kern(satz, TAG))


@pytest.mark.parametrize("satz", ["Korrektur: der Versand ist 30 Euro.", "Die Montage ist 50 Euro.", "Die Pause war 50 Minuten und ich kam um 9 Uhr."])
def test_eine_neue_sache_ist_keine_korrektur(satz):
    assert not dialog._reine_korrektur(satz, TAG)
