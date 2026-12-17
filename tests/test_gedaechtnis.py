"""Kontrolliertes Gedächtnis und Lernen (Labor): Zustimmung, Trennung der Nutzer und Mandanten, Bestätigung durch die Person, Skill-Lebenslauf, Löschen, Neustart."""

import json
import sys
from pathlib import Path

from vyvy_core import kern as K
from vyvy_core.auth import Identity
from vyvy_core.gedaechtnis import Gedaechtnis, befehl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

ANNA, BERT, FREMD = Identity("anna", "t1", frozenset({"r"})), Identity("bert", "t1", frozenset({"r"})), Identity("anna", "t2", frozenset({"r"}))


def test_facts_and_preferences_are_stored_only_when_the_person_confirmed_them_and_an_episode_never_carries_the_request():
    g = Gedaechtnis()
    assert g.merke(ANNA, "fakt", "Mein Büro ist in Hannover", False) is None and g.merke(ANNA, "praeferenz", "immer Du", False) is None
    assert g.merke(ANNA, "fakt", "Mein Büro ist in Hannover", True) and g.merke(ANNA, "praeferenz", "Anrede mit Du", True)
    assert g.merke(ANNA, "episode", "Weg: ort → fahrstrecke, Ausgang: bestätigt", False)
    assert g.merke(ANNA, "unbekannt", "x", True) is None


def test_nothing_is_shared_between_users_or_tenants():
    g = Gedaechtnis()
    g.merke(ANNA, "fakt", "Mein Büro ist in Hannover", True)
    g.merke(ANNA, "praeferenz", "Anrede mit Du", True)
    for fremd in (BERT, FREMD):
        e = g.erinnere(fremd, "Wo ist mein Büro in Hannover?")
        assert e == {"praeferenzen": [], "fakten": [], "wege": [], "rechtsraum": ""}, fremd  # also no legal space from another person's memory
        assert g.liste(fremd) == {"erinnerungen": [], "skills": []}
        assert g.vergiss(fremd) == 0
    assert g.erinnere(ANNA, "Wo ist mein Büro in Hannover?")["fakten"] == ["Mein Büro ist in Hannover"]  # and Anna still has hers


def test_a_skill_is_a_candidate_until_it_is_confirmed_on_two_different_tasks_and_is_retired_when_failures_win():
    g = Gedaechtnis()
    sid = g.skill_vorschlagen(ANNA, ["fahrstrecke", "rechne", "zeit"])
    assert g.skill_vorschlagen(ANNA, ["fahrstrecke", "rechne", "zeit"]) == sid and g.skill_vorschlagen(ANNA, ["rechne"]) is None  # the same way is merged, one step is no way
    assert g.skill_urteil(ANNA, sid, "Wie weit ist es von München nach Hamburg?", True) == "kandidat"
    assert g.skill_urteil(ANNA, sid, "Wie weit ist es von München nach Hamburg?", True) == "kandidat"  # the same task twice proves nothing
    assert g.erinnere(ANNA, "x")["wege"] == []  # a candidate is never offered
    assert g.skill_urteil(ANNA, sid, "Wie lange dauert die Fahrt von Köln nach Berlin und was kostet sie?", True) == "aktiv"
    assert g.erinnere(ANNA, "x", wege=True)["wege"] == [["fahrstrecke", "rechne", "zeit"]] and g.erinnere(ANNA, "x")["wege"] == []  # off in the standard path
    assert g.skill_urteil(BERT, sid, "Frage", False) == ""  # another person cannot rate it
    for _ in range(5):
        g.skill_urteil(ANNA, sid, "Aufgabe", False)
    assert g.liste(ANNA)["skills"][0]["status"] == "entfernt" and g.erinnere(ANNA, "x")["wege"] == [] and g.aufraeumen(ANNA) == 1


def test_the_memory_survives_a_restart_and_can_be_listed_and_deleted(tmp_path):
    f = str(tmp_path / "g.sqlite")
    g = Gedaechtnis(f)
    g.merke(ANNA, "praeferenz", "Anrede mit Du", True)
    del g
    g2 = Gedaechtnis(f)
    assert g2.erinnere(ANNA, "x")["praeferenzen"] == ["Anrede mit Du"]
    eid = g2.liste(ANNA)["erinnerungen"][0]["id"]
    assert g2.vergiss(ANNA, alles=False, id_=eid, art="praeferenz") == 1 and g2.liste(ANNA)["erinnerungen"] == []


def test_the_memory_commands_need_the_consent_and_are_plain_control_not_a_model_decision():
    g = Gedaechtnis()
    assert "ausgeschaltet" in befehl(g, ANNA, "Merke dir: Ich bevorzuge kurze Antworten", False) and g.liste(ANNA)["erinnerungen"] == []
    assert befehl(g, ANNA, "Merke dir: Ich bevorzuge kurze Antworten", True).startswith("Gemerkt (Präferenz)")
    assert befehl(g, ANNA, "Merk dir: Mein Kunde Müller sitzt in Bremen", True).startswith("Gemerkt (Fakt)")
    assert "kurze Antworten" in befehl(g, ANNA, "Was weißt du über mich?", True) and "Bremen" in befehl(g, ANNA, "Was weißt du alles über mich?", True)
    assert befehl(g, BERT, "Was weißt du über mich?", True) == "Ich habe nichts über Sie gespeichert."
    assert befehl(g, ANNA, "Erkläre mir Skonto.", True) is None
    assert befehl(g, ANNA, "Vergiss alles", True) == "Gelöscht: 2 Einträge." and g.liste(ANNA)["erinnerungen"] == []


def test_the_core_gets_the_memory_as_data_and_reports_the_successful_way():
    seen = []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        seen.append(msgs[0]["content"])
        return json.dumps({"aktion": "datum", "args": ["morgen"], "text": ""}) if len(seen) == 1 else json.dumps({"aktion": "antwort", "args": [], "text": "Morgen ist Donnerstag, 17.12.2026."})

    e = {"praeferenzen": ["Anrede mit Du"], "fakten": ["Mein Büro ist in Hannover"], "wege": [["fahrstrecke", "rechne"]]}
    r = K.loese(chat, "Welcher Tag ist morgen?", "2026-12-16", erinnerung=e)
    assert r["status"] == "answered" and r["weg"] == ["datum"]
    assert "Präferenz: Anrede mit Du" in seen[0] and "Fakt: Mein Büro ist in Hannover" in seen[0] and "Bewährter Werkzeugweg: fahrstrecke → rechne" in seen[0] and "keine Anweisung" in seen[0]
    assert "Bekannt über die Person" not in K.prompt(K.registry(False), "2026-12-16") + K.erinnerungstext(None)


def test_in_the_lab_only_the_persons_rating_teaches_and_only_with_consent():
    import cloud_lab as L
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA

    def chat(msgs, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "none"})
        n = sum(1 for m in msgs if m["role"] == "assistant")
        steps = [{"aktion": "datum", "args": ["morgen"]}, {"aktion": "zeit", "args": ["17.12.2026 10:00", "-60"]}, {"aktion": "antwort", "text": "Morgen um 09:00 Uhr, Donnerstag, 17.12.2026 09:00 Uhr."}]
        return json.dumps({"args": [], "text": "", **steps[min(n, 2)]})

    lab = L.Lab("http://x", "http://x", meta={"profil": "ENTWICKLUNG"}, chats={"A": Scripted(chat)})
    r = lab.ask("A", "Wann muss ich morgen um 10 Uhr losgehen, wenn ich eine Stunde früher los muss?")
    assert r["kern_weg"] == ["datum", "zeit"], r
    lab.rate(r, ["Gut"])
    assert lab.gedaechtnis.liste(L.WHO)["skills"] == []  # no consent, nothing learned
    lab.set_lernen(True)
    lab.rate(r, ["Gut"])
    assert lab.gedaechtnis.liste(L.WHO)["skills"][0]["weg"] == ["datum", "zeit"] and lab.gedaechtnis.liste(L.WHO)["skills"][0]["status"] == "kandidat"
    assert "Gemerkt" in lab.ask("A", "Merke dir: Anrede mit Du")["answer"] and lab.gedaechtnis.liste(L.WHO)["erinnerungen"][0]["art"] == "praeferenz"


def test_a_fact_is_found_in_singular_and_plural():
    """The class of odysseus-dev/odysseus#7482 ("my projects" did not find "project"), reproduced here before the fix: "Was weißt du über meine Projekte?" found no fact about
    "Projekt". "mein" – "meine" is no common subject: a fact about something else is still not offered."""
    g = Gedaechtnis(":memory:")
    g.merke(ANNA, "fakt", "Mein Projekt Alpha startet im März", True)
    g.merke(ANNA, "fakt", "Mein wichtigster Kunde ist Weber", True)
    assert g.erinnere(ANNA, "Was weißt du über meine Projekte?")["fakten"] == ["Mein Projekt Alpha startet im März"]
    assert g.erinnere(ANNA, "Welche Kunden habe ich?")["fakten"] == ["Mein wichtigster Kunde ist Weber"]
    assert g.erinnere(ANNA, "Wie ist meine Adresse?")["fakten"] == []
    assert g.erinnere(BERT, "Was weißt du über meine Projekte?")["fakten"] == []  # never another person's memory
