"""Was das Programm an einem Entwurf ohne Datei richtet. Die Texte sind Ausgaben des echten Modells (Lauf 53188307137, erfundene Bitten). Ohne Modell."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_vorlagen import _antwort  # noqa: E402

from vyvy_core import dialog, schreibpruefung
from vyvy_core import entwurfsform as E
from vyvy_core import vorlagen


@pytest.mark.parametrize("text", ["Betreff: Terminvereinbarung Abnahme Küche\n\nSehr geehrte Frau Yilmaz,\n\nMit freundlichen Grüßen",
                                  "Sie müssen die Reklamation selbst richten.\n\nBetreff: Reklamation 8841\n\nSehr geehrte Damen und Herren,",
                                  "Der Betrieb bleibt zu.\n\nBeste Grüße", "Mit freundlichen Grüssen\n[Name]"])
def test_ein_schreiben_wird_auch_mit_betreff_vorweg_erkannt(text):
    assert E.ist_schreiben(text)


def test_eine_auskunft_ist_kein_schreiben():
    assert not E.ist_schreiben("Skonto ist ein Nachlass für schnelle Zahlung. Er steht auf der Rechnung.")


def test_nicht_vorgegebene_vorschriften_entfallen_mit_ihrem_satz():
    text = ("Sehr geehrte Kundin,\n\nIhr Anspruch für die Lampe ist abgelaufen, da sie drei Jahre alt ist. In Deutschland beträgt die Frist gemäß § 438 Abs. 1 BGB zwei Jahre ab Übergabe. "
            "Auch in der Schweiz (Art. 210 OR) und Österreich (§ 933 Abs. 1 ABGB) beträgt die Frist zwei Jahre. Da die Lampe drei Jahre alt ist, ist die Frist abgelaufen.\n\nMit freundlichen Grüßen")
    neu, weg = E.ohne_fremde_vorschriften(text, "Formuliere an eine Kundin, dass ihr Anspruch abgelaufen ist, weil die Lampe drei Jahre alt ist.")
    assert "§" not in neu and "Art." not in neu and len(weg) == 3, (neu, weg)
    assert neu == "Sehr geehrte Kundin,\n\nIhr Anspruch für die Lampe ist abgelaufen, da sie drei Jahre alt ist. Da die Lampe drei Jahre alt ist, ist die Frist abgelaufen.\n\nMit freundlichen Grüßen"


def test_die_vorschrift_der_person_bleibt():
    text = "Guten Tag,\n\nnach § 286 BGB sind Sie in Verzug. Zusätzlich gilt § 288 BGB.\n\nGruß"
    neu, weg = E.ohne_fremde_vorschriften(text, "Schreib, dass er nach § 286 BGB in Verzug ist.")
    assert "§ 286 BGB" in neu and "288" not in neu and weg == ["§ 288 BGB"]
    assert E.ohne_fremde_vorschriften("Guten Tag,\n\ndie Art der Lieferung passt.", "x") == ("Guten Tag,\n\ndie Art der Lieferung passt.", [])


@pytest.mark.parametrize("roh, fertig", [
    ("die Rechnung von [Feld] Euro bis zum [Feld] zu begleichen.", "die Rechnung von [Betrag] Euro bis zum [Datum] zu begleichen."),
    ("über CHF [Feld] vom [Feld]", "über CHF [Betrag] vom [Datum]"),
    ("am Montag um [Feld] Uhr", "am Montag um [Uhrzeit] Uhr"),
    ("Mit freundlichen Grüßen\n\n[Feld]", "Mit freundlichen Grüßen\n\n[Name]"),
    ("[Feld: Straße und Hausnummer]\nbis zum [Feld: Fristtermin]", "[Straße und Hausnummer]\nbis zum [Fristtermin]"),
    ("zur Rechnung [Feld]", "zur Rechnung [Feld]"),
])
def test_platzhalter_bekommen_den_namen_ihrer_stelle(roh, fertig):
    assert E.platzhalter(roh) == fertig


def test_herkunftszeile_steht_nicht_im_schreiben():
    assert E.ohne_wissenszeile("Mit freundlichen Grüßen\n\n_Allgemeinwissen, ohne Quellenprüfung._") == "Mit freundlichen Grüßen"


def test_bitten_ohne_schreibverb_und_vorlage_zur_antwort():
    assert E.will_text("Reklamiere bei unserem Lieferanten: es fehlen 8 Pakete.")
    assert E.will_text("Mach ein Protokoll zum Telefonat mit Herrn Beck.")
    assert E.will_text("Verschiebe den Termin mit Familie Roth auf Donnerstag. Kurze Nachricht bitte.")
    assert not E.will_text("Wie viel Skonto sind 2 Prozent von 300 Euro?")
    assert vorlagen.erkenne("Antworte Frau Novak auf ihre Frage nach den Öffnungszeiten.") == "kundenantwort"


@pytest.mark.parametrize("text", ["werde ich mich an meine Rechtsmittel wenden", "Sie müssen mit der Kündigung rechnen", "keine Rücknahme oder Rückerstattung"])
def test_weitere_aussagen_zur_rechtslage_bekommen_den_hinweis(text):
    assert schreibpruefung.rechtshinweis(text) == [schreibpruefung.RECHT_UNGEPRUEFT]


def test_ein_abgeschnittener_grund_wird_nicht_gezeigt():
    grund = "Aktuelle oder persönliche Angaben brauchen ein Werkzeug oder eine Quelle"[:60]
    assert dialog.ohne_anweisung(f"Dazu habe ich keine geprüfte Antwort. Nicht belegt: {grund}.") == "Dazu habe ich keine geprüfte Antwort."


def test_im_dienst_gekennzeichnet_ohne_fremde_vorschrift(tmp_path):
    text = "Betreff: Lampe\n\nSehr geehrte Frau Beispiel,\n\ndie Lampe ist drei Jahre alt. Die Frist beträgt gemäß § 438 Abs. 1 BGB zwei Jahre.\n\nMit freundlichen Grüßen\n[Feld]"
    a = _antwort(tmp_path, text, "Bitte Frau Beispiel, die alte Lampe abzuholen.", dateien_woertlich=True)
    assert a["entwurf"] and "§" not in a["text"] and a["text"].endswith("Mit freundlichen Grüßen\n[Name]"), a
    assert any("gestrichen" in h and "§ 438 Abs. 1 BGB" in h for h in a["hinweise"]), a


@pytest.mark.parametrize("datum, gerechnet", [("1. Dezember 2020", False), ("1. Dezember 2035", True)])
def test_eine_frist_in_der_vergangenheit_geht_nicht_in_ein_schreiben(tmp_path, datum, gerechnet):
    a = _antwort(tmp_path, "Sehr geehrte Frau Beispiel,\n\nbitte zahlen Sie innert 10 Tagen.\n\nMit freundlichen Grüßen",
                 f"Schreib eine Zahlungserinnerung an Frau Beispiel zur Rechnung 7 vom {datum}, bitte innert 10 Tagen.", dateien_woertlich=True)
    assert ("11.12." in a["text"]) is gerechnet, a


def test_eine_artikelnummer_ist_keine_vorschrift():
    text = "Guten Tag,\n\nArtikel 4711 und Art. 12 fehlen in der Lieferung.\n\nGruß"
    assert E.ohne_fremde_vorschriften(text, "Reklamiere die Art-Nr. 4711.") == (text, [])


@pytest.mark.parametrize("text", [
    "Die Reklamation wurde unter der Referenznummer 5520-01 registriert. Die Reklamation wurde erfolgreich eingereicht.",
    "Ich habe Ihre Anfrage an den Großhändler gesendet.",
    "Ich habe Ihre Bestellung für 15 Sack Estrich mit Lieferung am 18.01.2027 in unserem System erfasst.",
    "Das Werkzeug hat bestätigt, dass keine Daten zu einer Unterweisung vorliegen.",
    "Es steht in Ihren Unterlagen keine offene Rechnung vom November für Herrn Fuchs.",
    "Sehr geehrter Herr Schulz,\n\nBitte verbinden Sie Ihren Kalender mit VYVY.\n\nMit freundlichen Grüßen",
])
def test_erfundene_vorgaenge_werden_nie_gezeigt(text):
    assert E.unbrauchbar(text, "Reklamiere die Lieferung 5520.")


@pytest.mark.parametrize("text", ["Sehr geehrte Frau Beispiel,\n\nich habe Ihnen die Rechnung am Montag gesendet.\n\nMit freundlichen Grüßen",
                                  "Der Betrieb bleibt am Mittwoch geschlossen.", "Das Paket wurde beschädigt geliefert."])
def test_ein_brief_in_der_stimme_der_person_bleibt(text):
    assert not E.unbrauchbar(text, "Schreib das.")


def test_eine_zinsregel_ohne_vorgabe_entfaellt():
    text = "wir entschuldigen uns. Der Basiszinssatz beträgt aktuell 4,5 Prozent. Die Verzugszinsen betragen somit 13,50 Prozent."
    assert E.ohne_fremde_vorschriften(text, "Schreib eine Entschuldigung.")[0] == "wir entschuldigen uns."
    assert E.ohne_fremde_vorschriften(text, "Schreib etwas zu Verzugszinsen.") == (text, [])


def test_im_dienst_steht_statt_der_erfundenen_ausfuehrung_die_vorlage(tmp_path):
    a = _antwort(tmp_path, "Die Reklamation wurde erfolgreich eingereicht.", "Reklamiere die Lieferung 5520: drei Stühle haben Kratzer.", dateien_woertlich=True)
    assert a["status"] == "refused" and "eingereicht" not in a["text"] and "Vorlage des Programms" in a["text"] and a["entwurf"], a
    b = _antwort(tmp_path / "b", "Jour fixe: Tom bestellt Zement.", "Mach ein Protokoll: Tom bestellt Zement.", dateien_woertlich=True)
    assert b["entwurf"], b
