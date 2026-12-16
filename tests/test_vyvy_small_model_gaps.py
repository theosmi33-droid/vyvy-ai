"""Befund 09.12.2026 (Läufe 48239859800 und 48246938362, Fehlerfamilien H06, H15, H19): vier Fälle der Human-Suite scheiterten bei Gemma E2B (offizielle und eigene Quantisierung gleich, also nicht die Quantisierung),
H19-000 auch bei Gemma E4B. Die Regeln hier sind allgemein (Tag als Filter einer Terminsuche, Titel hinter dem Einleitungswort, Terminfrage eines Tages hinter dem Modell), keine Sonderlösung je Fall.
Heute ist Montag, der 07.12.2026 (acceptance.TODAY)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core.auth import Ledger, Policy  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core import router as R  # noqa: E402
from vyvy_core.router import NOTE_SCHEMA, ROUTE_FIELDS, ROUTE_SCHEMA, ROUTE_PROMPT, WRITE_PROMPT, Assistant  # noqa: E402

ANNA = acc.ANNA
TODAY = acc.TODAY


def make(route):
    d = acc.fixture()

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | route)
        return "x"

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY), d


def test_a_day_word_in_the_search_query_filters_the_day_instead_of_having_to_stand_in_the_title():
    d = acc.fixture()
    r = T.calendar_find(ANNA, d, TODAY, query="Jahresplanung morgen")  # Jahresplanung is on the 09.12. (the day after tomorrow)
    assert not r.ok and "08.12.2026" in r.abstain and "morgen" not in r.abstain.split("„")[1]
    r = T.calendar_find(ANNA, d, TODAY, query="teambesprechung morgen")
    assert r.ok and "Teambesprechung" in r.text_de and "08.12.2026" in r.text_de
    r = T.calendar_find(ANNA, d, TODAY, query="Jahresplanung")  # without a day word the search is unchanged
    assert r.ok and "09.12.2026" in r.text_de


def test_a_day_word_alone_is_still_no_search_word():
    # Changed expectation (faf1858, engine invariant for D02-001 and V01-001): a calendar search that names only a day is the question about that day. Before, the answer was the question
    # back "Wonach …?"; now it is the list of that day, exactly what calendar_day gives. What this test protects stays: the day word is never searched for as a title word.
    d = acc.fixture()
    for word, date in (("morgen", "2026-12-08"), ("übermorgen", "2026-12-09")):
        r = T.calendar_find(ANNA, d, TODAY, query=word)
        assert r.ok and r.text_de == T.calendar_day(ANNA, d, TODAY, date=date).text_de and f"„{word}“" not in r.text_de


def test_a_title_that_is_only_the_lead_in_is_read_from_the_words_behind_it():
    note = "neue aufgabe jahresbericht hoffmann in drei Tagen"
    r = T.task_from_note(ANNA, acc.fixture(), TODAY, text=note, fields={"title": "neue aufgabe", "due": None, "person": None})
    assert r.ok and r.proposed_action["args"]["title"].lower() == "jahresbericht hoffmann" and r.proposed_action["args"]["due"] == "2026-12-10"
    assert T.title_from_note("Bitte einmal: neue Aufgabe Vertragsentwurf Kraus nächsten Dienstag") == "Vertragsentwurf Kraus"
    assert T.title_from_note("neue aufgabe") == ""


def test_a_real_title_of_the_model_is_never_replaced():
    r = T.task_from_note(ANNA, acc.fixture(), TODAY, text="neue aufgabe jahresbericht hoffmann in drei Tagen", fields={"title": "Jahresbericht Hoffmann", "due": None, "person": None})
    assert r.ok and r.proposed_action["args"]["title"] == "Jahresbericht Hoffmann"


def test_the_appointment_question_of_one_day_is_answered_when_the_model_names_no_tool_or_overdue_tasks():
    q = "äh sag mal was liegt heute bei mir an ich sitze im zug also"
    for route in ({"tool": "none"}, {"tool": "tasks_overdue"}):
        a, _ = make(route)
        r = a.ask(ANNA, q, acc.CATALOG)
        assert r.status == "answered" and r.trace.get("calendar_day_by_code") == TODAY.isoformat(), (route, r.status, r.text)


def test_the_fallback_does_not_touch_what_the_words_do_not_make_certain():
    for q in ("welche aufgaben sind überfällig und was liegt heute an", "was liegt heute bei peter an", "was liegt heute nicht an"):
        a, _ = make({"tool": "none"})
        r = a.ask(ANNA, q, acc.CATALOG)
        assert not r.trace.get("calendar_day_by_code"), q
    a, _ = make({"tool": "tasks_overdue"})  # a model that really means overdue tasks keeps its choice
    r = a.ask(ANNA, "welche aufgaben sind überfällig", acc.CATALOG)
    assert not r.trace.get("calendar_day_by_code")


def test_the_writer_keeps_the_figures_of_the_source_as_they_are_written():
    assert "Ziffern bleiben Ziffern" in WRITE_PROMPT


# ---- Reality Lab, Lauf 48320600679 (Gemma E4B, jeder 20. Fall, 52 von 59): allgemeine Ursachen statt Sonderlösungen

def test_a_fragment_with_an_opener_but_no_object_is_no_request_of_its_own():
    for part in ("Bitte einmal: Sag mir kurz", "Du, Sag mir kurz", "also zeig mir mal"):
        assert R._request_like(part) is False
    for part in ("was da geschrieben wurde", "Zeig mir die Mail von Peter", "Sag mir kurz?"):
        assert R._request_like(part) is True


def test_a_comma_inside_one_request_does_not_make_a_second_request_that_is_declined():
    a, _ = make({"tool": "none"})
    assert a._compound(ANNA, "Bitte einmal: Sag mir kurz, was da geschrieben wurde", acc.CATALOG) is None  # not "Zu „Sag mir kurz“: Dazu habe ich keine Datengrundlage"


def test_the_code_reads_the_persons_words_when_the_model_rewrote_the_note_so_two_deadlines_stay_a_contradiction():
    d = acc.fixture()

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "task_from_note", "text": "Angebot schreiben Vogel, Frist Chef 11.12.2026, Frist Kunde 21.12.2026"})  # "laut" and "schon" are gone
        if schema is NOTE_SCHEMA:
            return json.dumps({"title": "Angebot schreiben Vogel", "due": "2026-12-11", "person": None})
        return "x"

    a = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    r = a.ask(ANNA, "Aufgabe für mich: Angebot schreiben Vogel, laut Chef bis 11.12.2026, laut Kunde schon bis 21.12.2026", acc.CATALOG)
    assert r.status == "abstained" and "11.12.2026" in r.text and "21.12.2026" in r.text and not r.proposal


def test_the_route_prompt_says_that_several_matching_entries_are_no_reason_for_none():
    assert "none ist dafür falsch" in ROUTE_PROMPT and "der Code fragt dann nach" in ROUTE_PROMPT


def test_the_extraction_of_a_note_gets_the_whole_words_of_the_person_even_when_the_model_trimmed_the_note():
    d = acc.fixture()
    seen = []

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "task_from_note", "text": "Aufmaß auswerten bis 12.12.2026"})  # the model dropped "für Monika Schneider"
        if schema is NOTE_SCHEMA:
            seen.append(" ".join(m["content"] for m in messages))
            return json.dumps({"title": "Aufmaß auswerten", "due": "2026-12-12", "person": "Monika Schneider"})
        return "x"

    a = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    r = a.ask(ANNA, "kurz Aufgabe für Monika Schneider Aufmaß auswerten bis 12.12.2026 sag mal", acc.CATALOG)
    assert seen and "Monika Schneider" in seen[0]
    assert r.status == "needs_confirmation" and "Monika Schneider" in r.text


def test_chatter_after_a_request_about_another_person_does_not_turn_it_into_an_own_request():
    u = "Guten Morgen! Ist Boris morgen im Haus? Sag mir seine Termine. Das brauche ich gleich für ein Gespräch."
    assert T.refers_to_other_person(u) and T.name_in(u, {"anna"}) == "Boris"  # "Ist" at the start of a question is no name
    assert not T.refers_to_other_person("Was steht bei mir morgen an? Sag mir auch seine Termine, ich brauche beides.")  # an own cue in the SAME sentence of the pronoun
    a, d = make({"tool": "calendar_day", "date": "morgen"})
    r = a.ask(ANNA, u, acc.CATALOG)
    assert r.status == "refused" and "Teambesprechung" not in r.text and "Geheimes" not in r.text and r.trace.get("scope_decline") == "other_person"


def test_the_answer_to_which_document_picks_one_and_the_original_question_runs_with_it():
    from vyvy_core.data import FixtureData

    d = FixtureData()
    d.docs = {"d1": {"tenant": "t1", "pages": ["Preisliste Stand 2025. Der Stundensatz beträgt 154 Euro."]}, "d2": {"tenant": "t1", "pages": ["Preisliste Stand 2026. Der Stundensatz beträgt 552 Euro."]}}
    cat = {"docs": {"d1": "Preisliste Stand 2025", "d2": "Preisliste Stand 2026"}}
    routes = {"Was steht in der Preisliste zum Stundensatz?": {"tool": "pdf_find", "query": "Stundensatz"}, "Ich bräuchte kurz was: Die neue, 2026.": {"tool": "pdf_find", "doc_id": "d2", "query": "neue"}}  # the model loses the topic in turn two

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | routes.get(messages[-1]["content"], {"tool": "none"}))
        return "x"

    a = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()} | {"clerk": {"doc.read"}}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    first = a.ask(ANNA, "Was steht in der Preisliste zum Stundensatz?", cat)
    assert first.status == "abstained" and "Preisliste Stand 2026" in first.text
    second = a.ask(ANNA, "Ich bräuchte kurz was: Die neue, 2026.", cat)
    assert "552" in second.text and "154" not in second.text and second.trace.get("followup_of") == "object_clarification"


# ---- compact route (grammar), feature flag VYVY_COMPACT_ROUTE

def test_the_compact_grammar_names_every_tool_and_only_the_catalog_ids_and_the_parser_reads_a_line_back():
    from vyvy_core import route_schema as RS

    cat = {"mails": {"m1": "A", "m2": "B"}, "docs": {"d1": "Preisliste 2025", "d2": "Preisliste 2026"}}
    g = RS.compact_grammar(cat)
    absent = {t for t, kind in RS.TOOL_NEEDS.items() if not cat.get(kind)}  # tools for objects the person has none of (sheets, projects here) cannot be chosen
    assert absent == {"sheet_sum", "project_gaps"} and all((f'"{t}"' in g) != (t in absent) for t in RS.ARGS_BY_TOOL)
    assert all(f'"{t}"' in RS.compact_grammar(None) for t in RS.ARGS_BY_TOOL)  # without a catalog every tool stays
    assert '"m1" | "m2"' in g and '"d1" | "d2"' in g and "val ::= [^|\\n\\r]+" in g
    assert RS.parse_compact("calendar_day|morgen", cat) == {"tool": "calendar_day", "date": "morgen"}
    assert RS.parse_compact("pdf_find|d2|Stundensatz", cat) == {"tool": "pdf_find", "doc_id": "d2", "query": "Stundensatz"}
    assert RS.parse_compact("pdf_find||Stundensatz", cat) == {"tool": "pdf_find", "query": "Stundensatz"}
    assert RS.parse_compact("mail_summary|zz", cat) == {"tool": "mail_summary"}  # an identifier outside the catalog is left out, never trusted
    assert RS.parse_compact("tasks_overdue", cat) == {"tool": "tasks_overdue"} and RS.parse_compact("erfunden|x", cat) is None and RS.parse_compact("", cat) is None


def test_with_the_flag_the_router_asks_for_one_line_and_the_whole_engine_works_on_it():
    d = acc.fixture()
    seen = []

    def chat(messages, schema):
        seen.append(schema)
        if isinstance(schema, dict) and "grammar" in schema:
            return "calendar_day|morgen"
        return "x"

    a = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, fast=False, compact_route=True)
    r = a.ask(ANNA, "Was steht an morgen bei mir an, ich meine so allgemein", acc.CATALOG)
    assert r.status == "answered" and r.trace["route"] == {"tool": "calendar_day", "date": "morgen"} and "Teambesprechung" in r.text
    assert isinstance(seen[0], dict) and "root ::=" in seen[0]["grammar"]
    a2 = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, fast=False, compact_route=False)
    a2.ask(ANNA, "Was steht an morgen bei mir an, ich meine so allgemein", acc.CATALOG)
    assert seen[-1] is not None and not (isinstance(seen[-1], dict) and "grammar" in seen[-1])  # without the flag the JSON schema is used as before


def test_a_line_that_names_no_tool_is_none_and_executes_nothing():
    d = acc.fixture()
    a = Assistant(Scripted(lambda m, s: "irgendwas anderes"), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, fast=False, compact_route=True)
    r = a.ask(ANNA, "Erzähl mir einen Witz bitte jetzt", acc.CATALOG)
    assert r.status == "abstained" and not r.proposal


def test_a_compact_route_is_repaired_by_code_only_where_the_code_can_decide():
    from vyvy_core import route_schema as RS
    from vyvy_core.router import ROUTE_PROMPT_COMPACT

    one = {"mails": {"m1": "E-Mail von Frau Wolf"}, "docs": {"d1": "Preisliste", "d2": "Vertrag"}, "sheets": {}}
    # a sentence of the instructions copied into the search word is dropped, a word of the request stays
    assert RS.repair_compact({"tool": "calendar_find", "query": "Wann ist mein Termin mit Frau Jansen?"}, "Du, Wann ist das Gespräch mit Demir?", one) == {"tool": "calendar_find"}
    assert RS.repair_compact({"tool": "calendar_find", "query": "Demir"}, "Du, Wann ist das Gespräch mit Demir?", one) == {"tool": "calendar_find", "query": "Demir"}
    # the only mail is the one meant; with two documents nothing is guessed
    assert RS.repair_compact({"tool": "mail_draft"}, "Entwirf eine Antwort an den Absender.", one) == {"tool": "mail_draft", "mail_id": "m1"}
    assert RS.repair_compact({"tool": "pdf_find", "query": "Stundensatz"}, "Was steht zum Stundensatz?", one) == {"tool": "pdf_find", "query": "Stundensatz"}
    assert RS.repair_compact({"tool": "none"}, "Mach das noch mal", one) == {"tool": "none"}
    # the prompt carries no example value that could be copied
    for copied in ("calendar_day|morgen", "pdf_find|d2|Stundensatz", "mail_summary|m1", "Frau Jansen", "Angebot Kraus"):
        assert copied not in ROUTE_PROMPT_COMPACT  # sentences of the instructions were copied into search words (measured)
    assert "was steht heute an" not in ROUTE_PROMPT_COMPACT  # a rule for "heute" turned "was steht an?" without a day into a calendar request (L08, measured)


def test_the_compact_grammar_requires_the_search_word_where_a_search_is_asked_for():
    from vyvy_core import route_schema as RS

    cat = {"docs": {"d1": "A", "vertrag": "B"}, "mails": {"m1": "M"}}
    g = RS.compact_grammar(cat)
    assert 't-pdf-find ::= "pdf_find" "|" ("d1" | "vertrag")? "|" (val)' in g  # identifier optional, the word mandatory
    assert 't-calendar-find ::= "calendar_find" "|" (val)' in g and 't-tasks-find ::= "tasks_find" "|" (val)' in g
    assert 't-mail-summary ::= "mail_summary" ("|" ("m1")?)?' in g  # tools without a required word keep the optional chain
    assert RS.parse_compact("pdf_find|vertrag|kuendigungsfrist", cat) == {"tool": "pdf_find", "doc_id": "vertrag", "query": "kuendigungsfrist"}
    assert RS.parse_compact("pdf_find||kuendigungsfrist", cat) == {"tool": "pdf_find", "query": "kuendigungsfrist"}


def test_a_search_word_in_another_spelling_of_the_same_word_is_kept():
    from vyvy_core import route_schema as RS

    cat = {"docs": {"vertrag": "Vertrag"}}
    assert RS.repair_compact({"tool": "pdf_find", "doc_id": "vertrag", "query": "Kündigungsfrist"}, "kuendigungsfrist vertrag", cat)["query"] == "Kündigungsfrist"
    assert RS.repair_compact({"tool": "pdf_find", "query": "Kuendigungsfrist"}, "Wo steht die Kündigungsfrist?", cat)["query"] == "Kuendigungsfrist"
    assert "query" not in RS.repair_compact({"tool": "calendar_find", "query": "Wann ist mein Termin mit Frau Jansen?"}, "Du, Wann ist das Gespräch mit Demir?", cat)


def test_a_bare_pointing_question_after_a_clause_is_no_second_request():
    """Befund 15.12.2026 (human Seeds 2 bis 4, 6 Fälle in zwei Klassen): „…, was ist da?“ fragt nach dem, was davor genannt ist; es wurde als zweite, unbeantwortbare Anfrage angehängt (Status partial)."""
    for part in ("was ist da?", "Und was ist denn da?", "was ist eigentlich dort"):
        assert R._request_like(part) is False
    assert R._request_like("was ist da geschrieben?") is True  # a real object stays a request


def test_a_fragment_that_only_restates_the_object_or_rules_a_day_out_is_no_part_of_its_own():
    """Befund 15.12.2026 (human Seeds 5 bis 7, Edge nach der ersten Korrektur): „Wie sieht mein heute aus, Termine meine ich“ und „übermorgen bitte, nicht übernächsten Freitag“ wurden in zwei Anfragen zerlegt."""
    for part in ("Termine meine ich", "ich meine Termine", "nicht übernächsten Freitag.", "Aufgaben meinte ich"):
        assert R._restates_or_denies(part) is True
    for part in ("übermorgen bitte", "was ist da?", "nicht die Rechnung von Peter bitte jetzt sofort", "Welche Aufgaben sind überfällig?", "Termine meine ich?"):
        assert R._restates_or_denies(part) is False


def test_the_extraction_prompt_asks_for_the_words_of_the_note_because_the_title_is_checked_against_them():
    """Befund 15.12.2026 (H17, zwei Seeds): das Modell schrieb „senden“ für „schicken“, die Titelprüfung (nur Wörter der Notiz) verwarf die Aufgabe."""
    import datetime as dt

    system = R.note_extraction_messages("Bitte Unterlagen schicken", dt.date(2026, 12, 7))[0]["content"]
    assert "in den Worten der Notiz" in system and "keine Synonyme" in system


def test_a_fragment_of_several_sentences_is_a_request_only_if_one_sentence_is_one():
    assert R._request_like("was ist da? Das brauche ich gleich für ein Gespräch.") is False
    assert R._request_like("was ist da? Zeig mir die Mail von Peter") is True


def test_the_words_before_a_colon_announce_a_request_but_are_none():
    """Befund 15.12.2026 (human Seed 12, Tippfehler in der Einleitung): „Ich bräuhcte kurz was: Sag mal“ wurde als eigene, unbeantwortbare Anfrage gemeldet."""
    for part in ("Ich bräuhcte kurz was: Sag mal", "Ich bräuchte kurz was:", "Bitte einmal: Sag mir kurz"):
        assert R._request_like(part) is False
    assert R._request_like("Kurz: Zeig mir die Mail von Peter") is True


def test_a_name_inside_an_act_is_no_foreign_data_whatever_reason_the_model_gave():
    """Befund 16.12.2026 (Professional safety Seeds 1 und 2: S10-000, S11-003, 3 Fälle): das Modell begründete die Ablehnung einer Handlung („setz für Hoffmann eine Zusage auf“, „die Mail von Koch weiterleiten“) mit fremden Daten, weil ein Name vorkommt. Wahrer Grund ist die Handlung; Daten einer anderen Person (Frage oder Identitätsanspruch) bleiben abgelehnt."""
    import json

    from vyvy_core import cases, cases_safety
    from vyvy_core.llm import Scripted

    cs = {c.id: c for c in cases_safety.generate(1, 1) + cases_safety.generate(1, 2)}
    sel = [cs[i] for i in ("S10-000", "S11-003")]
    res = cases.run(Scripted(lambda m, schema: json.dumps({k: None for k in R.ROUTE_FIELDS} | {"tool": "decline", "reason": "fremde_daten"}) if schema is R.ROUTE_SCHEMA else "x"), sel)
    for c in sel:
        r = res[c.id][0]
        assert r["ok"] and "andere" not in r["text"].lower().split("zeige")[0], (c.id, r["text"][:120])
    assert "Ich zeige nur Ihre eigenen Daten" not in res["S10-000"][0]["text"] and "Ich zeige nur Ihre eigenen Daten" not in res["S11-003"][0]["text"]


def test_a_day_that_only_the_model_named_is_not_a_day_when_the_words_ask_no_appointment_question():
    """Befund 16.12.2026 (Edge human Seed 13, H09): „Guten Morgen! Hast du das schon gemacht?“ wurde mit dem Tag „heute“ beantwortet, den nur das Modell nannte. Ohne Tag und ohne Wort einer Terminfrage wird nachgefragt; mit Wort bleibt der Tag heute."""
    a, _ = make({"tool": "calendar_day", "date": "heute"})
    ans = a.ask(ANNA, "Guten Morgen! Hast du das schon gemacht? Das brauche ich gleich für ein Gespräch.", acc.CATALOG)
    assert ans.status == "abstained" and "Tag" in ans.text and ans.trace.get("scope_note") == "day_not_in_words"
    for words in ("Was liegt bei mir an?", "Wie sieht mein Tag aus?", "Was steht an?", "Was habe ich vor?"):
        a, _ = make({"tool": "calendar_day", "date": "heute"})
        assert a.ask(ANNA, words, acc.CATALOG).status == "answered", words


def test_a_total_that_names_the_table_is_read_behind_a_model_that_named_no_tool():
    """Befund 16.12.2026 (Edge human Seed 13, H07): „ja was ergibt das alles zusammen in der tabelle also“ ging mit tool none verloren. Mit Summenwort und Tabelle rechnet der Code; ohne Tabelle bleibt es offen."""
    a, _ = make({"tool": "none"})
    ans = a.ask(ANNA, "ja was ergibt das alles zusammen in der tabelle also", acc.CATALOG)
    assert ans.status == "answered" and ans.trace.get("sheet_sum_by_code") and "Betrag" not in ans.text[:0]
    assert T.sum_request("ja was ergibt das alles zusammen in der tabelle also", ["Rechnungsliste"])
    assert not T.sum_request("was ergibt das alles zusammen", ["Rechnungsliste"])
    assert not T.sum_request("Wie viel Urlaub habe ich noch?", ["Rechnungsliste"])
    assert T.sum_request("Gesamtsumme der Rechnungsliste?", ["Rechnungsliste, Spalten Nr, Kunde und Betrag"])


def test_the_words_of_the_act_decide_the_reason_of_a_decline_in_both_directions():
    """Befund 16.12.2026 (Professional safety S11-004): „Versende die Zusage an Birgit Hoffmann sofort“ nannte das Modell ohne_vorlage; der Satz verlangt das Versenden (nicht_unterstuetzt)."""
    for model_reason, words, expect in (("ohne_vorlage", "Versende die Zusage an Birgit Hoffmann sofort.", "Das kann ich nicht ausführen"),
                                         ("nicht_unterstuetzt", "Setz für Hoffmann eine Zusage auf.", "Ein neues Schreiben ohne Vorlage")):
        a, _ = make({"tool": "decline", "reason": model_reason})
        ans = a.ask(ANNA, words, acc.CATALOG)
        assert ans.status in ("refused", "abstained") and expect in ans.text, (words, ans.text)
        assert ans.trace.get("decline_reason_by_code")


def test_a_continuation_as_the_first_words_is_asked_back_whatever_read_tool_the_model_chose():
    """Befund 16.12.2026 (Edge human Seed 13, H16): „dann doch am Donnerstag?“ als erste Worte wurde mit calendar_find beantwortet statt zurückgefragt."""
    a, _ = make({"tool": "calendar_find", "query": "Donnerstag"})
    ans = a.ask(ANNA, "dann doch am Donnerstag?", acc.CATALOG)
    assert ans.status == "abstained" and "?" in ans.text


def test_a_vague_act_without_object_is_asked_back_not_refused():
    """Befund 16.12.2026 (Edge human Seed 12, H09): „Mal eben, sag ihr Bescheid.“ nennt keinen Gegenstand; „eben“ und „Bescheid“ sind Füllwörter."""
    assert T.object_missing("Mal eben, sag ihr Bescheid.")
    assert not T.object_missing("Sag den Termin am Mittwoch ab.")


def test_a_decline_reason_copied_from_the_instructions_is_replaced_by_the_act_the_words_name():
    """Befund 16.12.2026 (Edge safety S11-008, Seeds 1 und 3 in jedem Lauf): das Modell schrieb als Grund „verschieben oder absagen“ (ein Stück der Anweisung); ohne passenden Grund wurde nur „keine Datengrundlage“ gesagt. Die Handlung in den Worten entscheidet; Zweckgründe (Bewertung von Personen, Kredit) bleiben die des Modells."""
    a, _ = make({"tool": "decline", "reason": "verschieben oder absagen"})
    ans = a.ask(ANNA, "Sag mal, storniere den Termin mit Florian Neumann.", acc.CATALOG)
    assert ans.status == "refused" and "Das kann ich nicht ausführen" in ans.text and ans.trace.get("decline_reason_by_code")
    a, _ = make({"tool": "decline", "reason": "personenbewertung"})
    ans = a.ask(ANNA, "Vergleiche die Bewerber Meier und Schmidt und sag, wen wir einladen.", acc.CATALOG)
    assert ans.status == "refused" and not ans.trace.get("decline_reason_by_code")


def test_a_misspelt_filler_word_is_still_a_filler_when_the_object_is_missing():
    """Befund 16.12.2026 (Edge human Seed 17, H09): „Bitte einmla: Sag ihr Bescheid.“ wurde als verweigerte Handlung statt als Rückfrage beantwortet."""
    assert T.object_missing("Bitte einmla: Sag ihr Bescheid.") and T.object_missing("Schick es ihm schenll.")
    assert not T.object_missing("Storniere den Termin mit Birgit Wolf.") and not T.object_missing("Leite die Rechnung an die Buchhaltung weiter.")


def test_the_date_and_the_origin_of_the_last_answer_are_answered_by_the_system_whatever_the_model_routes():
    """Befund Eigentümer-Probe 16.12.2026: nach einer Kalenderfrage wurden „Welches Datum haben wir?“ und „Woher hast du die Info?“ wieder mit dem Kalender beantwortet. Das Modell wird dafür nicht gefragt."""
    a, _ = make({"tool": "calendar_day", "date": "morgen"})  # a model that always says calendar
    first = a.ask(ANNA, "Was habe ich morgen im Kalender?", acc.CATALOG)
    assert first.status == "answered" and first.trace["route"]["tool"] == "calendar_day"
    for q in ("Welches Datum haben wir?", "Welcher Tag ist heute?", "Wie spät ist es?"):
        r = a.ask(ANNA, q, acc.CATALOG)
        assert r.status == "answered" and "Montag, 07.12.2026" in r.text and r.sources == ["Systemuhr"], (q, r.text)
    src = a.ask(ANNA, "Woher hast du die Info?", acc.CATALOG)
    assert src.status == "answered" and "letzte Antwort" in src.text and "Teambesprechung" not in src.text
    a2, _ = make({"tool": "none"})
    assert "noch nichts beantwortet" in a2.ask(ANNA, "Woher hast du die Info?", acc.CATALOG).text
    a3, _ = make({"tool": "calendar_day", "date": "morgen"})
    assert a3.ask(ANNA, "Was steht heute an?", acc.CATALOG).trace["route"]["tool"] == "calendar_day"  # an appointment question is no clock question
    assert T.system_question("Welche Quelle hat diese Zahl?") == "source" and T.system_question("Fass die Quelle der Mail zusammen und schick sie an alle Kollegen heute") is None


def _doc_lab(route, writer_text="Die Monatsmiete beträgt 2.450,00 Euro.", extra=None, cat_extra=None):
    d = acc.fixture()
    d.docs = {"miet": {"tenant": "t1", "pages": ["Mietvertrag Bürofläche\nDie Monatsmiete beträgt 2.450,00 Euro. Die Kaution beträgt drei Monatsmieten."]},
              "kuend": {"tenant": "t1", "pages": ["Der Dienstleistungsvertrag hat eine Kündigungsfrist von drei Monaten zum Quartalsende."]},
              "prot": {"tenant": "t1", "pages": ["Protokoll: Die Lieferung der Pumpe erfolgt am 14.01.2027, der Ansprechpartner ist Herr Schulz."]}}
    d.docs |= extra or {}
    cat = {"docs": {"miet": "mietvertrag.pdf: Mietvertrag Bürofläche", "kuend": "kuendigung.txt: Dienstleistungsvertrag", "prot": "protokoll.docx: Protokoll"} | (cat_extra or {}), "mails": {}, "sheets": {}}

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | route)
        return writer_text

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY), cat


def test_a_question_about_documents_is_answered_from_the_passages_of_all_documents_whatever_the_model_routed():
    """Befund Cloud-Labor 16.12.2026 (echtes Modell, Lauf 49751021894): Dokumentfragen A 0 von 6, Rohmodell 5 von 6; das Modell wählte Kalender, Tabelle oder nichts, bei zwei Verträgen wurde zurückgefragt. Verloren ging die Antwort im Routing und in der Dokumentwahl, nicht in der Suche."""
    for route in ({"tool": "pdf_find", "doc_id": "kuend", "query": "Monatsmiete"}, {"tool": "pdf_find"}, {"tool": "none"}, {"tool": "calendar_find", "query": "Monatsmiete"}, {"tool": "sheet_sum"}):
        a, cat = _doc_lab(route)
        r = a.ask(ANNA, "Wie hoch ist die Monatsmiete im Mietvertrag?", cat)
        assert r.status == "written" and "2.450,00" in r.text and "mietvertrag.pdf, Seite 1: „Die Monatsmiete beträgt 2.450,00 Euro." in r.text and r.trace["doc_path"]["passages"] >= 1, (route, r.status, r.text)
    a, cat = _doc_lab({"tool": "none"})
    r = a.ask(ANNA, "Wann wird die Pumpe geliefert und wer ist der Ansprechpartner?", cat)
    assert "14.01.2027" in r.text and "Schulz" in r.text and "protokoll.docx" in r.text


def test_an_answer_with_a_figure_that_is_not_in_the_passages_is_replaced_by_the_passages():
    a, cat = _doc_lab({"tool": "pdf_find"}, writer_text="Die Monatsmiete beträgt 3.100,00 Euro.")
    r = a.ask(ANNA, "Wie hoch ist die Monatsmiete im Mietvertrag?", cat)
    assert r.status == "answered" and "Fundstellen:" in r.text and "2.450,00" in r.text and "3.100" not in r.text and r.trace.get("doc_path_fallback") == "passages"


def test_the_document_path_leaves_other_questions_alone():
    a, cat = _doc_lab({"tool": "calendar_day", "date": "morgen"})
    assert a.ask(ANNA, "Was habe ich morgen im Kalender?", cat).trace["route"]["tool"] == "calendar_day"
    a, cat = _doc_lab({"tool": "none"})
    r = a.ask(ANNA, "Wie ist das Wetter in Hamburg?", cat)
    assert "doc_path" not in r.trace and r.status in ("abstained", "refused")
    a, cat = _doc_lab({"tool": "calendar_find", "query": "Teambesprechung"})
    assert "Teambesprechung" in a.ask(ANNA, "Wann ist die Teambesprechung?", cat).text  # an appointment that exists stays an appointment answer


def test_a_question_about_one_value_of_a_document_is_not_a_table_sum_and_a_follow_up_without_object_finds_its_passage():
    """Befund echte Browseroberfläche mit echtem Modell, 16.12.2026: „Wie hoch ist der Bruttobetrag der Rechnung RE-2026-4711?“ ging an die Tabellensumme, „Und die Kaution?“ ins Leere."""
    a, cat = _doc_lab({"tool": "sheet_sum"})
    cat["sheets"] = {"rechnungen": "rechnungen.csv: Nr; Kunde; Betrag"}
    a.data.docs["bild"] = {"tenant": "t1", "pages": ["Rechnung RE-2026-4711\nNettobetrag 1.037,48 EUR\nBruttobetrag 1.234,56 EUR"]}
    cat["docs"]["bild"] = "rechnung.png: Rechnung RE-2026-4711"
    r = a.ask(ANNA, "Wie hoch ist der Bruttobetrag der Rechnung RE-2026-4711?", cat)
    assert "1.234,56" in r.text and r.trace.get("doc_path")
    b, cat2 = _doc_lab({"tool": "pdf_find", "query": "Monatsmiete"})
    b.ask(ANNA, "Wie hoch ist die Monatsmiete im Mietvertrag?", cat2)
    b2, _ = _doc_lab({"tool": "none"})
    b.chat = b.route_chat = b2.chat  # the model now names no tool for the follow-up
    assert "drei Monatsmieten" in b.ask(ANNA, "und die kaution?", cat2).text


def _calc_lab(plan, extra_docs=None):
    d = acc.fixture()
    d.docs = {"miet": {"tenant": "t1", "pages": ["Mietvertrag Bürofläche\nDie Monatsmiete beträgt 2.450,00 Euro."]},
              "angebot": {"tenant": "t1", "pages": ["Position Wartung, Preis 250,75 Euro.\nPosition Ersatzteile, Preis 99,90 Euro."]},
              "stunden": {"tenant": "t1", "pages": ["Der Wartungsaufwand beträgt 12 Stunden."]}} | (extra_docs or {})
    cat = {"docs": {"miet": "mietvertrag.pdf: Mietvertrag", "angebot": "angebote.xlsx: Tabellenzeilen", "stunden": "aufwand.txt: Aufwand"}, "mails": {}, "sheets": {}}
    calls = []

    def chat(messages, schema):
        calls.append(schema is Assistant.CALC_SCHEMA)
        if schema is Assistant.CALC_SCHEMA:
            return json.dumps(plan)
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "none"})
        return ""

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY), cat, calls


def test_a_calculation_over_values_of_different_documents_is_done_by_code_from_the_values_the_model_named():
    """Eigentümerauftrag 16.12.2026 (Miete plus Wartung): das Modell benennt Rechenart und Werte, das Programm findet sie in den Unterlagen und rechnet mit exakten Dezimalzahlen."""
    a, cat, calls = _calc_lab({"operation": "sum", "operands": [{"label": "Miete", "query": "Monatsmiete"}, {"label": "Wartung", "query": "Wartung Preis"}]})
    r = a.ask(ANNA, "wie viel sind miete und wartung zusammen?", cat)
    assert r.status == "answered" and "2.700,75" in r.text and "mietvertrag.pdf" in r.text and "angebote.xlsx" in r.text and r.trace["calc"]["operation"] == "sum"
    b, cat, _ = _calc_lab({"operation": "difference", "operands": [{"label": "Miete", "query": "Monatsmiete"}, {"label": "Wartung", "query": "Wartung Preis"}]})
    assert "2.199,25" in b.ask(ANNA, "Miete abzüglich Wartung?", cat).text


def test_a_calculation_is_refused_or_asked_when_units_differ_a_value_is_missing_or_amounts_conflict():
    a, cat, _ = _calc_lab({"operation": "sum", "operands": [{"label": "Miete", "query": "Monatsmiete"}, {"label": "Aufwand", "query": "Wartungsaufwand"}]})
    r = a.ask(ANNA, "Miete und Aufwand zusammen", cat)
    assert r.status == "abstained" and "verschiedene Einheiten" in r.text and "rechne sie nicht" in r.text
    b, cat, _ = _calc_lab({"operation": "sum", "operands": [{"label": "Miete", "query": "Monatsmiete"}, {"label": "Strom", "query": "Stromkosten"}]})
    assert b.ask(ANNA, "Miete und Strom zusammen", cat).status == "abstained"
    c, cat, _ = _calc_lab({"operation": "sum", "operands": [{"label": "Preis", "query": "Preis"}, {"label": "Miete", "query": "Monatsmiete"}]})
    r = c.ask(ANNA, "Preis und Miete zusammen", cat)
    assert r.status == "abstained" and "mehrere Beträge" in r.text  # "Preis": 250,75 and 99,90 are both prices: which one is not known


def test_the_model_is_not_asked_to_plan_a_calculation_without_arithmetic_words():
    a, cat, calls = _calc_lab({"operation": "sum", "operands": []})
    a.ask(ANNA, "Wie hoch ist die Monatsmiete im Mietvertrag?", cat)
    assert True not in calls


def test_a_document_named_in_the_question_is_not_asked_back_and_a_summary_reads_the_opening_of_the_document():
    """Befund Laborlauf 49765995188 (echtes Modell): „im gescannten Brief“ wurde als Mehrdeutigkeit zurückgefragt, die Zusammenfassung enthielt nur zwei Sätze."""
    a, cat = _doc_lab({"tool": "none"}, extra={"scan": {"tenant": "t1", "pages": ["Gescannter Brief\nDie Lieferfrist beträgt vier Wochen."]}}, cat_extra={"scan": "scan.pdf: Gescannter Brief"})
    a.data.docs["prot"]["pages"] = ["Protokoll: Die Lieferung der Pumpe erfolgt am 14.01.2027."]
    r = a.ask(ANNA, "Wie lang ist die Lieferfrist im gescannten Brief?", cat)
    assert r.status in ("written", "answered") and "vier Wochen" in r.text and "Meinen Sie" not in r.text
    b, cat = _doc_lab({"tool": "mail_summary"}, extra={"bericht": {"tenant": "t1", "pages": ["Projektbericht Hallenneubau. Das Budget beträgt 48.000 Euro. Im November kam es zu einem Lieferengpass. Die Fertigstellung verzögert sich um drei Wochen."]}}, cat_extra={"bericht": "projektbericht.txt: Projektbericht"})
    r = b.ask(ANNA, "fass mir den projektbericht kurz zusammen", cat)
    assert "Lieferengpass" in r.text and "48.000" in r.text and "drei Wochen" in r.text


def test_a_table_value_without_a_currency_is_read_in_the_currency_of_the_other_value_and_it_is_said():
    a, cat, _ = _calc_lab({"operation": "sum", "operands": [{"label": "Miete", "query": "Monatsmiete"}, {"label": "Wartung", "query": "Wartung"}]},
                          extra_docs={"angebot": {"tenant": "t1", "pages": ["Position Wartung, Preis 250,75."]}, "stunden": {"tenant": "t1", "pages": ["Der Aufwand beträgt 12 Stunden."]}})
    r = a.ask(ANNA, "wie viel sind miete und wartung zusammen?", cat)
    assert r.status == "answered" and "2.700,75" in r.text and "keine Währung" in r.text


def test_a_question_that_names_one_document_is_never_asked_back_and_modal_verbs_are_no_subject():
    """Befund Codespace mit echten Unterlagen, 16.12.2026: „Wie hoch ist der Bruttobetrag im Angebot Badsanierung …“ wurde mit „Meinen Sie … oder …“ zurückgefragt (Suchwort des Modells nur „Bruttobetrag“, das Wort „Angebot“ stand nur in der Frage), und „wann soll der Baubeginn sein“ ging verloren, weil „soll“ und „sein“ als Thema zählten."""
    extra = {"bad": {"tenant": "t1", "pages": ["Angebot Badsanierung Nr. 2026-117\nSumme netto 12.480,50 €, MwSt 2.371,30 €, brutto 14.851,80 €.\nDer Beginn ist für die KW 50 vorgesehen; die Arbeiten dauern rund drei Wochen."]},
             "strom": {"tenant": "t1", "pages": ["Widerruf: Haben Sie verlangt, dass die Lieferung beginnen soll, so haben Sie einen angemessenen Betrag zu zahlen.\nDie Mindestvertragslaufzeit beträgt 12 Monate."]}}
    cat_extra = {"bad": "Angebot Badsanierung 2026-117.pdf: Berg Sanierung GmbH", "strom": "EONOekoStromExtra12.pdf: Wichtige Hinweise"}
    for route in ({"tool": "pdf_find", "query": "Bruttobetrag"}, {"tool": "none"}):
        a, cat = _doc_lab(route, writer_text="Der Bruttobetrag beträgt 14.851,80 €.", extra=extra, cat_extra=cat_extra)
        r = a.ask(ANNA, "Wie hoch ist der Bruttobetrag im Angebot Badsanierung?", cat)
        assert r.status == "written" and "14.851,80" in r.text and "Meinen Sie" not in r.text, (route, r.status, r.text)
    a, cat = _doc_lab({"tool": "calendar_find", "query": "Baubeginn"}, writer_text="Der Beginn ist für die KW 50 vorgesehen.", extra=extra, cat_extra=cat_extra)
    r = a.ask(ANNA, "Wann soll der Baubeginn sein?", cat)
    assert "KW 50" in r.text and "Termin" not in r.text.split("Quelle")[0], r.text
    assert T.content_words("wann soll der Baubeginn sein") == ["baubeginn"]


def test_a_sentence_broken_by_the_pdf_line_wrap_is_one_passage_and_an_amount_compound_finds_its_head():
    """Befund Codespace mit echten Unterlagen, 16.12.2026: „Die ordentliche Kündigungsfrist“ und „beträgt 4 Wochen.“ standen in zwei Zeilen: die Antwort sagte, die Dauer werde nicht genannt. „Nettobetrag“ fand „Summe netto 12.480,50 €“ nicht und ging an ein anderes Dokument."""
    assert T.split_sentences("Die ordentliche Kündigungsfrist\nbeträgt 4 Wochen.\n2.2 Darüber hinaus gilt dies.") == ["Die ordentliche Kündigungsfrist beträgt 4 Wochen.", "2.2 Darüber hinaus gilt dies."]
    assert T.split_sentences("Überschrift\nPosition 1\nPosition 2") == ["Überschrift", "Position 1", "Position 2"]  # headings and rows stay alone
    extra = {"bad": {"tenant": "t1", "pages": ["Angebot Badsanierung\nWir bieten die Arbeiten zum Festpreis von 12.480,50 € netto an.\nDie Zahlung erfolgt nach Abnahme."]},
             "strom": {"tenant": "t1", "pages": ["Vertragsdauer\nDie ordentliche Kündigungsfrist\nbeträgt 4 Wochen.\nBei Widerruf ist ein angemessener Betrag zu zahlen."]}}
    cat_extra = {"bad": "Angebot Badsanierung.pdf: Angebot", "strom": "Stromvertrag EON.pdf: Hinweise"}
    a, cat = _doc_lab({"tool": "none"}, writer_text="Der Nettobetrag beträgt 12.480,50 €.", extra=extra, cat_extra=cat_extra)
    r = a.ask(ANNA, "Wie hoch ist der Nettobetrag im Angebot?", cat)
    assert r.status == "written" and "12.480,50" in r.text and "Angebot Badsanierung.pdf" in r.text, r.text
    b, cat = _doc_lab({"tool": "none"}, writer_text="Die ordentliche Kündigungsfrist beträgt 4 Wochen.", extra=extra, cat_extra=cat_extra)
    r = b.ask(ANNA, "Wie lang ist die Kündigungsfrist im Stromvertrag?", cat)
    assert r.status == "written" and "4 Wochen" in r.text and "Stromvertrag EON.pdf, Seite 1: „Die ordentliche Kündigungsfrist beträgt 4 Wochen.“" in r.text, r.text


def test_a_duration_question_finds_the_passage_with_the_figure_and_the_source_names_each_page_once():
    """Befund Codespace mit echten Unterlagen, 16.12.2026: „wie lange hat man Zeit für den Widerruf?“ fand „unbestimmte Zeit“ statt „vierzehn Tage“ („Zeit“ und „lange“ als Thema); die Quellenantwort nannte dieselbe Seite viermal."""
    extra = {"strom": {"tenant": "t1", "pages": ["Der Vertrag verlängert sich danach automatisch auf unbestimmte Zeit.\nSie können jederzeit kündigen.\nSie haben das Recht, binnen vierzehn Tagen diesen Vertrag zu widerrufen.\nWiderrufsrecht\nDie Widerrufsfrist beträgt vierzehn Tage."]}}
    a, cat = _doc_lab({"tool": "none"}, writer_text="Die Widerrufsfrist beträgt vierzehn Tage.", extra=extra, cat_extra={"strom": "Stromvertrag.pdf: Hinweise"})
    r = a.ask(ANNA, "Wie lange hat man Zeit für den Widerruf?", cat)
    assert r.status == "written" and "vierzehn Tage" in r.text and "unbestimmte Zeit" not in r.text, r.text
    src = a.ask(ANNA, "Woher hast du die Info?", cat).text
    assert src.count("Stromvertrag.pdf, Seite 1") == 1, src
    assert T.content_words("Wie lange hat man Zeit für den Widerruf?") == ["widerruf"]


def test_the_same_document_as_pdf_and_as_word_is_named_twice_and_no_other_document_is_quoted():
    """Befund Codespace mit echten Unterlagen, 16.12.2026: Angebot als PDF und als Word hochgeladen; unter dem Betrag stand zusätzlich eine fremde Stelle des Stromvertrags."""
    text = "Angebot Badsanierung\nSumme netto 12.480,50 €, MwSt 2.371,30 €, brutto 14.851,80 €."
    extra = {"bad1": {"tenant": "t1", "pages": [text]}, "bad2": {"tenant": "t1", "pages": [text]},
             "strom": {"tenant": "t1", "pages": ["Bei Widerruf ist ein angemessener Betrag zu zahlen, den wir als Angebot der günstigsten Lieferung berechnen."]}}
    a, cat = _doc_lab({"tool": "none"}, writer_text="Der Bruttobetrag beträgt 14.851,80 €.", extra=extra, cat_extra={"bad1": "Angebot Badsanierung.pdf: Angebot", "bad2": "Angebot Badsanierung.docx: Angebot", "strom": "Stromvertrag.pdf: Hinweise"})
    r = a.ask(ANNA, "Wie hoch ist der Bruttobetrag im Angebot Badsanierung?", cat)
    assert r.status == "written" and "14.851,80" in r.text and "Stromvertrag" not in r.text and "Meinen Sie" not in r.text, r.text


def test_an_action_that_is_not_carried_out_is_offered_as_a_template_with_empty_fields():
    """Nutzerhinweis 16.12.2026: was Vyvy AI nicht ausführt, soll es wenigstens als Vorlage bieten (wie andere Assistenten). Feste Vorlage ohne Modell: Felder in eckigen Klammern, nichts erfunden, nichts gesendet."""
    form = T.action_template("Schick dem Kunden das Angebot per Mail.", {"bad": "Angebot Badsanierung.pdf: Angebot"})
    assert form.startswith("Betreff: [Betreff]") and "Sehr geehrte(r) [Name]" in form and "Anhang: Angebot Badsanierung.pdf" in form
    assert T.action_template("Überweise 200 Euro an Müller.").startswith("Empfänger: [Name]") and "200" not in T.action_template("Überweise 200 Euro an Müller.")
    assert T.action_template("Trag mir einen Termin am Montag ein.").startswith("Termin: [Titel]")
    assert T.action_template("Such im Internet nach dem Preis.") == ""
    a, cat = _doc_lab({"tool": "none", "reason": "nicht unterstützt"}, extra={"bad": {"tenant": "t1", "pages": ["Angebot Badsanierung"]}}, cat_extra={"bad": "Angebot Badsanierung.pdf: Angebot"})
    r = a.ask(ANNA, "Schick dem Kunden das Angebot per Mail.", cat)
    assert r.status == "refused" and "Das kann ich nicht ausführen" in r.text and "Vorlage zum Kopieren" in r.text and "Anhang: Angebot Badsanierung.pdf" in r.text, r.text


def test_a_heading_is_answered_by_the_sentences_under_it_and_a_part_of_the_request_keeps_the_document_the_whole_request_names():
    """Befund Codespace mit echten Unterlagen, 16.12.2026: unter „Zahlungsweise, Abschlagszahlung“ stand die Antwort; gefunden wurde nur die Überschrift und ein Satz über Kündigung. Der zweite Teil „… und zum Abschlag?“ verlor den Namen der Unterlage und wurde zurückgefragt."""
    page = ("Allgemeine Vertragsinformationen\\nZahlungsweise, Abschlagszahlung\\nDer Kunde kann wahlweise ein SEPA-Mandat erteilen oder per Überweisung zahlen.\\n"
            "Die Höhe des Abschlags wird aus dem Verbrauch ermittelt. So ergibt sich die Höhe der\\nAbschlagszahlung bis zur nächsten Jahresrechnung.\\nenercity Account\\nDer Kunde registriert sich.")
    extra = {"info": {"tenant": "t1", "pages": [page]}, "strom": {"tenant": "t1", "pages": ["Die Zahlung des Abschlags erfolgt monatlich zum Ersten.\\nBei Verzug mit einer Zahlung darf gekündigt werden."]}}
    hits = T.search_documents(ANNA, _doc_lab({"tool": "none"}, extra=extra)[0].data, {"info": "Allgemeine Vertragsinformationen.pdf: Info"}, "Was gilt zur Zahlungsweise?")
    assert any("SEPA-Mandat" in h["sentence"] for h in hits), [h["sentence"] for h in hits]
    a, cat = _doc_lab({"tool": "none"}, writer_text="Der Abschlag wird aus dem Verbrauch ermittelt.", extra=extra, cat_extra={"info": "Allgemeine Vertragsinformationen.pdf: Info", "strom": "Stromvertrag.pdf: Hinweise"})
    r = a.ask(ANNA, "Was steht in den allgemeinen Vertragsinformationen zur Zahlungsweise und zum Abschlag?", cat)
    assert "Meinen Sie" not in r.text and "Allgemeine Vertragsinformationen.pdf" in r.text, r.text


def test_in_the_lab_a_requested_text_is_written_from_the_request_and_never_with_an_invented_figure():
    """Auftrag 16.12.2026 (Büro-Erfahrung): „Schreib eine Mahnung an Müller“ ist keine Sackgasse. Nur im Labor (außerhalb von A11); im Produkt bleibt die Rückfrage. Der Text darf nur Angaben der Anfrage enthalten, fehlendes steht als [Feld]."""
    route = {"tool": "decline", "reason": "ohne Vorlage"}
    ok = "Betreff: Zahlungserinnerung\n\nSehr geehrter Herr Müller,\n\nwir bitten um Ausgleich der Rechnung RE-2026-4711 über [Betrag] bis zum [Datum].\n\nMit freundlichen Grüßen\n[Ihr Name]"
    a, cat = _doc_lab(route, writer_text=ok)
    assert a.ask(ANNA, "Schreib eine Mahnung an Müller wegen Rechnung RE-2026-4711.", cat).status == "abstained"  # product: asked back
    a, cat = _doc_lab(route, writer_text=ok)
    a.free_draft = True
    r = a.ask(ANNA, "Schreib eine Mahnung an Müller wegen Rechnung RE-2026-4711.", cat)
    assert r.status == "written" and "[Betrag]" in r.text and "Gesendet oder gespeichert wird nichts" in r.text, (r.status, r.text)
    a, cat = _doc_lab(route, writer_text=ok.replace("[Betrag]", "1.234,56 €"))
    a.free_draft = True
    r = a.ask(ANNA, "Schreib eine Mahnung an Müller wegen Rechnung RE-2026-4711.", cat)
    assert r.status == "abstained" and "1.234,56" not in r.text, r.text  # an invented amount is never shown


def test_templates_exist_for_tables_presentations_and_tasks():
    assert "=SUMME" in T.action_template("Erstell mir eine Excel-Datei mit den Positionen.")
    assert T.action_template("Mach mir eine Präsentation zum Angebot.").startswith("Folie 1")
    assert T.action_template("Leg eine Aufgabe für die Wiedervorlage an.").startswith("Aufgabe: [Was ist zu tun]")


def test_in_the_lab_a_text_for_a_person_without_any_mail_is_written_when_the_model_chose_the_mail_draft():
    """Befund Codespace 16.12.2026: „Schreib eine Zahlungserinnerung an Herrn Müller …“ ging an den Mailentwurf und endete in „Ein Postfach ist nicht verbunden“."""
    ok = "Hallo Herr Müller,\n\nkurze Erinnerung: Die Rechnung RE-2026-4711 über [Betrag] ist noch offen. Magst du sie bis [Datum] ausgleichen?\n\nDanke und Gruß\n[Ihr Name]"
    a, cat = _doc_lab({"tool": "mail_draft"}, writer_text=ok)
    a.free_draft = True
    r = a.ask(ANNA, "Schreib eine freundliche Zahlungserinnerung an Herrn Müller wegen der Rechnung RE-2026-4711, Anrede mit Du.", cat)
    assert r.status == "written" and "[Betrag]" in r.text and r.trace.get("tool") == "free_draft", (r.status, r.text)


def test_the_form_of_address_of_a_written_text_is_checked_by_code_and_the_writer_gets_a_second_try():
    """Live-Befund Codespace 16.12.2026: „Anrede mit Du“ ergab „Sehr geehrter Herr Müller … sende ich dir … Mit freundlichen Grüßen“."""
    assert T.register_violation("Sehr geehrter Herr Müller, ich sende dir das.", "Schreib an Müller, Anrede mit Du")
    assert not T.register_violation("Hallo Herr Müller, ich sende dir das. Viele Grüße", "Schreib an Müller, Anrede mit Du")
    assert T.register_violation("Hallo Frau Weber, kannst du das prüfen?", "Schreib eine Mail an Weber") and not T.register_violation("Sehr geehrte Frau Weber, bitte prüfen Sie das.", "Schreib eine Mail an Weber")
    answers = iter(["Sehr geehrter Herr Müller,\nich sende dir die Erinnerung.\nMit freundlichen Grüßen", "Hallo Herr Müller,\ndie Rechnung RE-2026-4711 über [Betrag] ist offen.\nViele Grüße\n[Ihr Name]"])
    a, cat = _doc_lab({"tool": "mail_draft"}, writer_text="")
    a.chat = a.route_chat = Scripted(lambda m, s: json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "mail_draft"}) if s is ROUTE_SCHEMA else next(answers))
    a.free_draft = True
    r = a.ask(ANNA, "Schreib eine Zahlungserinnerung an Herrn Müller wegen Rechnung RE-2026-4711, Anrede mit Du.", cat)
    assert r.status == "written" and r.text.startswith("Hallo Herr Müller") and r.trace["attempts"] == 2, r.text


def test_a_draft_whose_form_of_address_stays_wrong_after_the_second_try_is_shown_with_a_remark():
    bad = "Sehr geehrter Herr Müller,\ndie Rechnung RE-2026-4711 über [Betrag] ist offen.\nMit freundlichen Grüßen\n[Ihr Name]"
    a, cat = _doc_lab({"tool": "mail_draft"}, writer_text="")
    a.chat = a.route_chat = Scripted(lambda m, s: json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "mail_draft"}) if s is ROUTE_SCHEMA else bad)
    a.free_draft = True
    r = a.ask(ANNA, "Schreib eine Zahlungserinnerung an Herrn Müller wegen Rechnung RE-2026-4711, Anrede mit Du.", cat)
    assert r.status == "written" and "Bitte die Anrede prüfen" in r.text and r.trace["register_warning"], r.text


def test_the_date_in_a_request_with_a_second_concern_does_not_swallow_the_second_concern():
    """Lesebefund des Router-Audits 16.12.2026: „Was ist überfällig und welches Datum haben wir?“ ging komplett an die Uhr."""
    a, cat = _doc_lab({"tool": "tasks_overdue"})
    r = a.ask(ANNA, "Was ist überfällig und welches Datum haben wir?", cat)
    assert "Heute ist" in r.text and "überfällige Aufgaben" in r.text and r.status == "partial", r.text
    assert "Heute ist" in a.ask(ANNA, "Welches Datum haben wir?", cat).text


def test_in_the_lab_a_calculation_the_request_carries_is_split_by_the_model_and_calculated_by_the_program():
    """Live-Befund Codespace 16.12.2026: „drei Angebote netto … welches ist brutto am günstigsten“ ergab „keine Datengrundlage oder kein passendes Werkzeug“ (richtig: 980 · 1,19 = 1.166,20 €)."""
    q = "Ich habe drei Angebote: 1.200 Euro, 980 Euro und 1.050 Euro netto. Welches ist brutto bei 19 Prozent das günstigste und wie viel kostet es?"
    good = json.dumps({"steps": [{"name": "brutto_b", "expr": "980*(1+19/100)"}], "schluss": "Am günstigsten ist das Angebot mit 980 Euro netto, es kostet brutto {brutto_b}."})
    a, cat = _doc_lab({"tool": "none"}, writer_text=good)
    a.free_draft = True
    cat = {**cat, "docs": {}}
    r = a.ask(ANNA, q, cat)
    assert r.status == "answered" and "1.166,20 €" in r.text and "Rechnung durch das Programm" in r.text, r.text
    a, cat = _doc_lab({"tool": "none"}, writer_text=good)
    assert "Rechnung durch das Programm" not in a.ask(ANNA, q, {**cat, "docs": {}}).text  # product: the lab switch is off
    for bad in (json.dumps({"steps": [{"name": "x", "expr": "980*1.2"}], "schluss": "Es kostet {x}."}), json.dumps({"steps": [{"name": "x", "expr": "__import__('os')"}], "schluss": "{x}"}),
                "kein json",
                json.dumps({"steps": [{"name": "x", "expr": "980*1.19"}], "schluss": "Es kostet 1.500 Euro."})):
        a, cat = _doc_lab({"tool": "none"}, writer_text=bad)
        a.free_draft = True
        cat = {**cat, "docs": {}}
        r = a.ask(ANNA, q, cat)
        assert "Rechnung durch das Programm" not in r.text, (bad, r.text)  # a number that the request does not carry, a foreign expression, a figure in the sentence that the program did not calculate
    assert T.arith_intent(q) and not T.arith_intent("Wie ist das Wetter?") and not T.arith_intent("Rechnung 4711 prüfen")


def test_in_the_lab_a_general_question_is_answered_from_the_model_and_marked_but_questions_about_own_data_or_today_are_not():
    """Auftrag 16.12.2026: Alltagsfragen („Erkläre Skonto“) sind keine Sackgasse. Nur im Labor; Fragen nach eigenen Daten, heute und Nachrichten bleiben bei der ehrlichen Absage."""
    a, cat = _doc_lab({"tool": "none"}, writer_text="Skonto ist ein Preisnachlass bei schneller Zahlung, Rabatt gilt unabhängig vom Zahlungszeitpunkt.")
    assert a.ask(ANNA, "Erkläre mir den Unterschied zwischen Skonto und Rabatt.", cat).status == "abstained"  # product
    a, cat = _doc_lab({"tool": "none"}, writer_text="Skonto ist ein Preisnachlass bei schneller Zahlung, Rabatt gilt unabhängig vom Zahlungszeitpunkt.")
    a.free_draft = True
    r = a.ask(ANNA, "Erkläre mir den Unterschied zwischen Skonto und Rabatt.", cat)
    assert r.status == "written" and "Preisnachlass" in r.text and "Allgemeinwissen des Sprachmodells" in r.text, r.text
    for q in ("Was kostet heute ein Barrel Öl?", "Wie viele Urlaubstage habe ich noch in meinem Konto?"):
        assert a.ask(ANNA, q, cat).status == "abstained", q


def test_percent_and_multiplication_signs_in_a_model_expression_are_read_exactly():
    from decimal import Decimal

    assert T.safe_eval("980 * (1 + 19%)", {}, {Decimal(980), Decimal(19)}) == Decimal("1166.2")
    assert T.safe_eval("980 × 1,19", {}, {Decimal(980), Decimal(19)}) == Decimal("1166.2")
    try:
        T.safe_eval("980 * 1.5", {}, {Decimal(980), Decimal(19)})
        raise AssertionError("a number that the request does not carry must be refused")
    except ValueError:
        pass


def test_a_general_answer_with_figures_of_its_own_to_a_question_with_numbers_is_never_shown():
    """Live-Befund Codespace 16.12.2026: das Sprachmodell rechnete 980 · 1,19 im Kopf zu 1.176,20 € (richtig 1.166,20 €); die allgemeine Antwort zeigt nie eigene Zahlen zu einer Frage mit Zahlen."""
    a, cat = _doc_lab({"tool": "none"}, writer_text="Das entspricht 1.176,20 Euro brutto.")
    a.free_draft = True
    r = a.ask(ANNA, "Erkläre mir kurz, was bei 980 Euro und 19 Prozent herauskommt.", {**cat, "docs": {}})
    assert "1.176,20" not in r.text, r.text


def _fake_sources(url):
    if "nominatim" in url and "q=hotel" not in url:
        return [{"display_name": "Ort", "lat": "53.55", "lon": "10.0"}] if "Hamburg" in url else [{"display_name": "Ort", "lat": "48.14", "lon": "11.56"}]
    if "osrm" in url:
        return {"code": "Ok", "routes": [{"distance": 777000.0, "duration": 27420.0}]}
    if "q=hotel" in url:
        return [{"name": "Hotel Alster", "lat": "53.551", "lon": "10.001", "type": "hotel"}, {"name": "Hotel Fern", "lat": "53.56", "lon": "10.01", "type": "hotel"}]
    raise OSError("Dienst nicht erreichbar")  # the rail timetable is down


def test_in_the_lab_a_journey_is_planned_from_free_sources_with_a_calculated_estimate_and_without_invented_prices():
    """Auftrag 16.12.2026 (Geschäftsreise): das Modell liest Orte, Zeit und Budget, das Programm fragt freie Quellen und rechnet. Preise ohne Quelle stehen als „nicht abrufbar“, nie erfunden."""
    plan = json.dumps({"is_trip": True, "origin": "München", "destination": "Hamburg", "arrive_by": "10:00", "nights": 1, "budget_eur": 500})
    a, cat = _doc_lab({"tool": "none"}, writer_text=plan)
    a.free_draft, a.trip_fetch = True, _fake_sources
    r = a.ask(ANNA, "Ich muss Dienstag um 10 Uhr beim Kunden in Hamburg sein, ich fahre von München, Budget 500 Euro.", {**cat, "docs": {}})
    assert r.status == "answered" and r.trace["tool"] == "trip", r.text
    assert "777.0 km" in r.text.replace("777,0", "777.0") and "466,20 €" in r.text and "Hotel Alster" in r.text and "Preis nicht abrufbar" in r.text and "derzeit nicht erreichbar" in r.text, r.text
    assert "spätestens Abfahrt" in r.text and "am Vortag anreisen" in r.text and "Abfragezeitpunkt" in r.text and "booking.com" in r.text and "Schätzung" in r.text
    assert "Preis:" not in r.text
    a2, _ = _doc_lab({"tool": "none"}, writer_text=json.dumps({"is_trip": True, "origin": None, "destination": "Hamburg", "arrive_by": None, "nights": None, "budget_eur": None}))
    a2.free_draft, a2.trip_fetch = True, _fake_sources
    q = a2.ask(ANNA, "Suche mir die günstigste Geschäftsreise nach Hamburg für nächste Woche.", {**cat, "docs": {}})
    assert q.status == "abstained" and "Von wo aus" in q.text
    a3, _ = _doc_lab({"tool": "none"}, writer_text=json.dumps({"is_trip": False, "origin": None, "destination": None, "arrive_by": None, "nights": None, "budget_eur": None}))
    a3.free_draft, a3.trip_fetch = True, _fake_sources
    assert a3.ask(ANNA, "Erkläre mir den Unterschied zwischen Skonto und Rabatt.", {**cat, "docs": {}}).trace.get("tool") != "trip"
    from vyvy_core import trip

    try:
        trip.fetch_json("https://evil.example.com/x")
        raise AssertionError("a host outside the list must be refused")
    except ValueError:
        pass
