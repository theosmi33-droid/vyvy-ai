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
