"""Die Hülle verschlechtert keinen Entwurf (Eigentümer 26.12.2026): Vorgabe ist nicht die eingegangene Nachricht, der erste Entwurf eines Schreibens bleibt bei Modellen mit `erster_entwurf`,
Vorgabenabgleich, Fundstelle und Aufzählung sind Sache des Programms. Erfundene Beispiele, keine Prüfstandfälle."""

import json

import pytest

from vyvy_core import angaben, bedeutung, entwurfstreue as T, fundstelle as F, kern as K, llm, schreibpruefung

HEUTE = "2026-12-07"
EINGANG = "antworte ihr, der Termin am 4.2. passt\n\n„Hallo, können wir statt am 3.2. auch am 4.2. kommen? Mit freundlichen Grüßen, Frau Sommer“"


def skript(*schritte):
    it, gesehen = iter(schritte), []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append([m["content"] for m in msgs])
        return json.dumps({"args": [], **next(it)})

    chat.gesehen = gesehen
    return chat


@pytest.fixture
def erster_entwurf():
    marke = T.ERSTER_ENTWURF.set(True)
    yield
    T.ERSTER_ENTWURF.reset(marke)


def test_eine_eingegangene_nachricht_ist_keine_vorgabe():
    assert "3.2." not in T.vorgabe(EINGANG) and "4.2." in T.vorgabe(EINGANG)
    stoff = "mach daraus eine liste\n\n„Schrauben 40 Stück, Dübel 40 Stück“"
    assert T.vorgabe(stoff) == stoff


def test_nur_form_vollstaendigkeit_und_rolle_eines_schreibens_bleiben_stehen(erster_entwurf):
    assert T.bleibt("schreib Herrn Kurz, dass wir am Freitag kommen", "Wir kommen am Freitag.", ["Ein Brief braucht eine Anrede: …"])
    assert not T.bleibt("schreib Herrn Kurz, dass wir am Freitag kommen", "Wir kommen am Freitag.", ["Angaben ohne Quelle: 900"])
    assert not T.bleibt("Wie viel sind 3 mal 40 Euro?", "Das sind 120 Euro.", ["Das ist eine Rechnung mit Zahlen der Anfrage"])
    assert T.bleibt("ein gruß an unsere kunden, ab 2027 neue zeiten", "Liebe Kundinnen und Kunden,\nab 2027 gelten neue Zeiten.", ["Das ist eine Rechnung mit Zahlen der Anfrage"])


def test_ohne_den_eintrag_im_register_wird_weiter_korrigiert():
    assert not T.bleibt("schreib Herrn Kurz, dass wir am Freitag kommen", "Wir kommen am Freitag.", ["Ein Brief braucht eine Anrede"])


def test_der_kern_gibt_ein_schreiben_nicht_zum_umschreiben_zurueck(erster_entwurf):
    brief = "Sehr geehrte Frau Sommer,\n\nder Termin am 4.2. passt uns."
    chat = skript({"aktion": "antwort", "text": brief}, {"aktion": "antwort", "text": "etwas anderes"})
    r = K.loese(chat, "schreib Frau Sommer als Mail, dass der Termin am 4.2. passt", HEUTE)
    assert len(chat.gesehen) == 1 and r["status"] == "answered" and "4.2." in r["text"]


def test_der_abgleich_nennt_bedingung_grenzwort_und_vorlaeufig():
    worte = "schreib ihm: 5.3. geht, aber nur wenn der Strom abgestellt ist"
    assert [h for h in T.abgleich(worte, "Gern ab dem 05.03.") if "Bedingung" in h]
    assert [h for h in T.abgleich(worte, "Gern ab dem 05.03.") if "ohne „ab“" in h]
    assert not T.abgleich(worte, "Der 05.03. geht, sofern der Strom abgestellt ist.")
    assert T.abgleich("schreib ihm, die Rechnung zahlen wir nicht", "Die Forderung ruht vorerst.") == ["Bitte prüfen: „vorerst“ steht nicht in Ihrer Vorgabe."]


def test_rechtliche_funde_sind_ein_hinweis_ohne_anweisung_an_das_modell():
    hinweise = bedeutung.hinweise("Wir verzichten auf die Forderung.", "schreib ihm freundlich", "")
    assert all(h.startswith("Bitte prüfen: ") and "Schreib" not in h for h in hinweise)


def test_rechtsquellen_nur_zur_aktuellen_frage():
    vorher = "Wie viele Arbeitsstunden darf ich am Tag arbeiten?"
    alle = angaben.rechtsquellen(vorher + "\nMuss da noch was gemacht werden?", "DE")
    marke = angaben.AKTUELLE_FRAGE.set("Muss da noch was gemacht werden?")
    try:
        assert alle and not angaben.rechtsquellen(vorher + "\nMuss da noch was gemacht werden?", "DE")
    finally:
        angaben.AKTUELLE_FRAGE.reset(marke)


@pytest.mark.parametrize("roh", ["aktion antwort mit text (wissen)\nHallo Frau Sommer", "Hallo Frau Sommer\n\nwissen = Text", "Hallo Frau Sommer\nart = wissen", "Hallo Frau Sommer\n\nwissen = absage"])
def test_steuerzeilen_des_modells_kommen_nicht_an(roh):
    assert llm.ohne_geruest(roh) == "Hallo Frau Sommer"


TABELLE = {"plan.xlsx": "[Woche]\n| Zeile | A | B | C |\n| 1 | Tag | Früh | Spät |\n| 2 | Montag | Mira | Ole |\n| 3 | Dienstag | Ole | Mira |\n| 4 | Mittwoch | Kai | Ole |"}


def test_eine_aufzaehlung_nennt_alle_zeilen_mit_dem_eintrag():
    aus = F.anfuegen("Mira fehlt am Montag.", "Wo ist Mira eingeteilt? Zeig mir die Stelle.", TABELLE)
    assert "Alle Zeilen mit „Mira“ (2, vom Programm bestimmt):" in aus and "Montag | Mira" in aus and "Mira" in aus.split("Dienstag")[1]


def test_die_absatznummer_kommt_aus_der_zitierten_stelle():
    stellen = [{"ort": {"absatz": 3}}]
    assert "Absatz 3" in F._nummern_berichtigt("Steht in Absatz 4.", stellen)
    assert "Absatz 2" in F._nummern_berichtigt("Nach § 5 Absatz 2 gilt das.", stellen)


def test_eine_uhrzeit_mit_fuehrender_null_erfuellt_die_angabe():
    assert schreibpruefung.fehlende_angaben("schreib ihm, wir kommen um 9 uhr", "Wir kommen um 09:00 Uhr.") == []
    assert schreibpruefung.fehlende_angaben("schreib ihm, das kostet 9 euro, wir kommen um 8 uhr", "Wir kommen um 08:00 Uhr.") == ["9"]
