"""Ready from the first question on: the prepared session context (vyvy_core/startkontext.py) takes only released fields, the first-start personalisation is optional, and the memory
adds the legal space and preferences only with the consent to learn."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from vyvy_core import kern as K  # noqa: E402
from vyvy_core import startkontext as SK  # noqa: E402
from vyvy_core.auth import Identity  # noqa: E402
from vyvy_core.gedaechtnis import Gedaechtnis  # noqa: E402

WHO = Identity("anna", "buero-1", frozenset({"mitarbeiter"}))


def test_only_released_fields_of_the_host_session_are_taken_over():
    sitzung = {"user": "u-17", "tenant_id": "t-3", "csrf_token": "geheim", "display_name": "Anna Berger", "role": "Sachbearbeitung", "modules_enabled": ["kalender", "aufgaben"],
               "chat_history": ["Ich habe Rückenschmerzen."], "email": "anna@example.org"}
    ctx = SK.aus_host(sitzung)
    text = repr(ctx) + repr(ctx.als_erinnerung())
    assert ctx.name == "Anna Berger" and ctx.rolle == "Sachbearbeitung" and ctx.module == ("kalender", "aufgaben")
    for verboten in ("u-17", "t-3", "geheim", "Rückenschmerzen", "anna@example.org"):
        assert verboten not in text  # identifiers, the token, a history or other personal data are never taken over


def test_the_first_start_personalisation_is_optional_and_reads_only_its_three_choices():
    assert SK.aus_host(None) == SK.Startkontext()  # skipped: nothing assumed, no legal space
    ctx = SK.aus_host(None, erste_angaben={"anrede": "du", "land": "AT", "laenge": "kurz", "geburtstag": "1.1.1990"})
    assert ctx.rechtsraum == "AT" and "Duze die Person." in ctx.praeferenzen and "Antworte möglichst kurz." in ctx.praeferenzen and "1990" not in repr(ctx)
    assert SK.aus_host(None, erste_angaben={"land": "FR"}).rechtsraum == ""  # only the three markets
    assert SK.aus_host(None, organisation_rechtsraum="CH").rechtsraum == "CH" and SK.aus_host(None, erste_angaben={"land": "DE"}, organisation_rechtsraum="CH").rechtsraum == "DE"


def test_the_memory_gives_the_legal_space_only_from_confirmed_entries_naming_one_country():
    g = Gedaechtnis()
    assert g.rechtsraum(WHO) == ""
    g.merke(WHO, "fakt", "Ich wohne in Wien, Österreich.", True)
    assert g.rechtsraum(WHO) == "AT" and g.erinnere(WHO, "Wie lange ist die Probezeit?")["rechtsraum"] == "AT"
    g.merke(WHO, "fakt", "Mein Büro liegt in der Schweiz.", True)
    assert g.rechtsraum(WHO) == ""  # two countries: none is assumed
    assert g.merke(WHO, "fakt", "Ich lebe in Deutschland.", False) is None  # unconfirmed: never stored


def test_the_legal_space_of_the_context_reaches_the_prompt_and_the_search():
    e = SK.zusammenfuehren(SK.aus_host(None, erste_angaben={"land": "CH"}).als_erinnerung(), None)
    assert "Rechtsraum: Schweiz" in K.erinnerungstext(e)
    gesehen = []

    class Motor:
        rueckfrage, gruende = [], []

        def suche(self, frage, k, nachricht=None, rechtsraum=""):
            gesehen.append(rechtsraum)
            return []

    try:
        K.SUCHMOTOR["motor"] = Motor()
        lauf = K.Lauf(anfrage="Wie lange ist die Probezeit?", heute="2026-12-17", web_erlaubt=True, menschlich="Wie lange ist die Probezeit?", rechtsraum="CH")
        K.fuehre_aus("suche", ["Probezeit"], lauf)
        lauf = K.Lauf(anfrage="Und in Österreich?", heute="2026-12-17", web_erlaubt=True, menschlich="Und in Österreich?", rechtsraum="CH")
        K.fuehre_aus("suche", ["Probezeit Österreich"], lauf)
    finally:
        K.SUCHMOTOR["motor"] = None
    assert gesehen == ["CH", "AT"]  # the country the person names wins over the context


def test_the_lab_keeps_the_first_start_for_the_session_and_stores_it_only_with_consent():
    import cloud_lab as L
    from vyvy_core.llm import Scripted

    lab = L.Lab("http://x", "http://x", meta={"profil": "TEST"}, chats={"A": Scripted(lambda *a, **k: "x")})
    lab.lernen = False
    r = lab.set_erste_angaben({"anrede": "du", "land": "AT", "laenge": "kurz"}, speichern=True)
    assert r["gespeichert"] == 0 and lab.startkontext()["rechtsraum"] == "AT" and lab.gedaechtnis.liste(L.WHO)["erinnerungen"] == []
    lab.lernen = True
    r = lab.set_erste_angaben({"anrede": "du", "land": "AT"}, speichern=True)
    assert r["gespeichert"] == 2 and lab.gedaechtnis.rechtsraum(L.WHO) == "AT"


def test_the_getting_to_know_reads_four_optional_answers_and_drops_everything_else():
    e = SK.bereinigt({"anrede": "Du", "vorname": "Anna-Lena", "land": "at", "gebiet": "Steiermark", "bereiche": ["buero", "kreativ", "hobby"], "laenge": "automatisch", "geburtstag": "1.1.1990"})
    assert e == {"anrede": "du", "vorname": "Anna-Lena", "land": "AT", "gebiet": "Steiermark", "bereiche": ["buero", "kreativ"], "laenge": "automatisch"}
    assert "gebiet" not in SK.bereinigt({"land": "DE", "gebiet": "Steiermark"})  # a state belongs to its country
    assert SK.bereinigt({"vorname": "<script>"}) == {} and SK.bereinigt({"bereiche": ["buero", "alles"]}) == {"bereiche": ["alles"]}
    ctx = SK.aus_host(None, erste_angaben=e)
    assert ctx.rechtsraum == "AT" and ctx.praeferenzen == ("Duze die Person.",)  # "automatisch" and "ausgewogen" give no instruction
    assert "Region der Person: Steiermark (Österreich)" in ctx.als_erinnerung()["praeferenzen"]


def test_the_areas_of_use_restrict_nothing_and_never_reach_the_model_and_the_name_only_a_draft():
    start = SK.aus_host({"display_name": "Anna Berger"}, erste_angaben={"vorname": "Anni", "bereiche": ["selbststaendig"], "anrede": "du"}).als_erinnerung()
    for frage in ("Wie hoch ist die Kleinunternehmergrenze?", "Erkläre mir Photosynthese."):
        text = K.erinnerungstext(SK.zusammenfuehren(start, None, frage))
        assert "Selbstständigkeit" not in text and "Anna" not in text and "Duze die Person." in text
    assert "Anna Berger" in K.erinnerungstext(SK.zusammenfuehren(start, None, "Schreib eine kurze Absage-Mail an Herrn Wolf."))  # the host's name wins over the first name at the start


def test_stored_answers_are_read_back_in_their_own_form_and_not_asked_again():
    eintraege = SK.als_eintraege({"anrede": "sie", "vorname": "Jonas", "land": "CH", "gebiet": "Zürich", "bereiche": ["buero"], "laenge": "kurz"})
    assert SK.aus_eintraegen(eintraege + ["Ich mag Tabellen."]) == {"anrede": "sie", "vorname": "Jonas", "land": "CH", "gebiet": "Zürich", "bereiche": ["buero"], "laenge": "kurz"}
    e = SK.zusammenfuehren(None, {"praeferenzen": [*eintraege, "Ich mag Tabellen."], "fakten": [], "wege": [], "rechtsraum": "CH"}, "Wie lange dauert die Probezeit?")
    assert e["rechtsraum"] == "CH" and "Ich mag Tabellen." in e["praeferenzen"] and not any(p.startswith(("Schwerpunkte", "Vorname")) for p in e["praeferenzen"])
    g = Gedaechtnis()
    for t in ["Ich mag Tabellen.", "Bitte immer mit Quellen.", "Keine Emojis.", "Zahlen mit Tausenderpunkt.", "Datum als TT.MM.JJJJ.", *eintraege]:
        g.merke(WHO, "praeferenz", t, True)
    assert "Ich mag Tabellen." in g.erinnere(WHO, "Hallo")["praeferenzen"]  # six answers of the getting-to-know push out none of the person's own five


def test_the_lab_replaces_changes_deletes_on_request_and_does_not_ask_a_stored_answer_again():
    import cloud_lab as L
    from vyvy_core.llm import Scripted

    lab = L.Lab("http://x", "http://x", meta={"profil": "TEST"}, chats={"A": Scripted(lambda *a, **k: "x")})
    lab.lernen = True
    lab.set_erste_angaben({"anrede": "du", "land": "DE", "gebiet": "Bayern", "laenge": "kurz"}, speichern=True)
    lab.set_erste_angaben({"anrede": "sie", "land": "AT"}, speichern=True)  # a change replaces, it does not add
    texte = [e["text"] for e in lab.gedaechtnis.liste(L.WHO)["erinnerungen"]]
    assert texte == ["Sieze die Person.", "Rechtsraum: Österreich"]
    lab.erste_angaben = {}  # a new start of the lab: the stored answers hold, nothing is asked again
    assert lab.erste_angaben_aktuell() == {"anrede": "sie", "land": "AT"} and lab.startkontext()["rechtsraum"] == "AT"
    lab.set_erste_angaben({}, speichern=True)
    assert lab.gedaechtnis.liste(L.WHO)["erinnerungen"] == [] and lab.startkontext() is None


def test_the_interface_of_the_getting_to_know_shows_known_answers_stores_only_with_consent_and_deletes():
    import pytest

    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    import cloud_lab as L
    import lab_web
    from fastapi.testclient import TestClient
    from vyvy_core.llm import Scripted

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(lambda *a, **k: "x")})
    c = TestClient(lab_web.create_app(lab))
    info = c.get("/api/start").json()
    assert info["angaben"] == {} and len(info["gebiete"]["CH"]) == 26 and len(info["gebiete"]["DE"]) == 16 and len(info["gebiete"]["AT"]) == 9 and "buero" in info["bereiche"]
    lab.lernen = False
    r = c.post("/api/start", json={"anrede": "du", "vorname": "Lena", "land": "AT", "gebiet": "Steiermark", "bereiche": ["buero"], "laenge": "kurz"}).json()
    assert r["gespeichert"] == 0 and c.get("/api/state").json()["start"]["gebiet"] == "Steiermark"  # for the session only, and not asked again in it
    lab.lernen = True
    assert c.post("/api/start", json={"anrede": "du", "land": "AT"}).json()["gespeichert"] == 2
    assert c.delete("/api/start").json() == {"gespeichert": 0} and lab.gedaechtnis.liste(L.WHO)["erinnerungen"] == [] and c.get("/api/state").json()["start"] is None


def test_the_page_asks_at_most_four_questions_without_emoji_and_with_the_figure():
    import re
    from pathlib import Path

    html = (Path(__file__).resolve().parent.parent / "tools/lab_web/index.html").read_text(encoding="utf-8")
    dialog = html[html.index('<dialog id="erststart"'):html.index("</dialog>", html.index('<dialog id="erststart"'))]
    fragen = re.findall(r'<section data-kl="([1-9])"[^>]*><h2>([^<]+)</h2>', dialog)
    assert [t for _, t in fragen] == ["Wie darf ich dich ansprechen?", "Welche Region ist für dich wichtig?", "Wobei soll ich dich hauptsächlich unterstützen?", "Wie möchtest du deine Antworten?"]
    assert "<vyvy-avatar live" in dialog and not re.search("[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF]", dialog)  # the figure reacts; no flags or other emoji as decoration
    assert 'id="kl-skip"' in dialog and 'id="erststart-close" aria-label="Später"' in dialog  # every step can be skipped, the whole getting-to-know left at once


def test_the_first_ten_interactions_run_with_and_without_the_getting_to_know():
    import lab_suite as S
    import lab_suite_erste as E

    ohne, mit = {a["id"]: a for a in S.aufgaben_satz("erste")}, {a["id"]: a for a in S.aufgaben_satz("erste", mit_person=True)}
    assert len(ohne) == 10 and all(a["sitzung"] == a["id"] and not a["web"] for a in ohne.values())
    assert ["?"] in ohne["e02"]["oder"] and "oder" not in mit["e02"] and mit["e02"]["zahlen"] == ["298,80"]  # without a region a question back is an answer, with Austria it is not
    assert mit["e03"]["fakten"] == ["lena"] and "fakten" not in ohne["e03"] and E.PERSON["land"] == "AT"
    reihen = [{"klasse": "richtig", "antwort": "Klar, gern!", "anrede_ok": True, "zeichen": 11}, {"klasse": "unnoetige_rueckfrage", "antwort": "Welches Land?", "anrede_ok": False, "zeichen": 13},
              {"klasse": "richtig", "antwort": "Sehr geehrter Herr Wolf …", "zeichen": 25}]
    k = S.kontexttreue(reihen)
    assert k == {"anrede_treu": 0.5, "anrede_n": 2, "unnoetige_rueckfragen": 1, "enden_mit_frage": 1, "zeichen_median": 13}
