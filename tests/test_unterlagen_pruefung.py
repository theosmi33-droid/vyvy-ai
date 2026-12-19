"""Prüfungen der Unterlagen durch das Programm (Auftrag 18.12.2026): fortlaufende Stände, Abstimmungen gegen Anwesende, Vertragsfristen. Eigene, ausgedachte Daten."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vyvy_core import kern as K  # noqa: E402
from vyvy_core import unterlagen_pruefung as U  # noqa: E402

HEUTE = "2026-12-18"
KOPF = "Datum; Fahrzeug; Ziel; Start-km; End-km; Strecke (km); Storniert; Storno-Grund"


def _pool(*zeilen: str, titel: str = "Fahrten.csv") -> str:
    return f"[{titel}]\n" + "\n".join([KOPF, *zeilen])


def test_fortlaufende_staende_ohne_befund():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.040,0; 20.100,0; 60,0; nein;", "03.03.2027; Golf; Kiel; 20.100,0; 20.110,0; 10,0; nein;")
    assert "fortlaufend, keine Lücke" in U.befunde("Prüfe bitte die Fahrten.", p, HEUTE)[0]


def test_luecke_ueberschneidung_falsche_strecke_und_storno():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.090,0; 20.100,0; 10,0; nein;",
              "03.03.2027; Golf; Kiel; 20.095,0; 20.110,0; 20,0; nein;", "04.03.2027; Golf; Ulm; 20.110,0; 20.130,0; 20,0; ja; doppelt erfasst")
    t = U.befunde("Ist das Fahrtenbuch korrekt?", p, HEUTE)[0]
    assert "Lücke von 50 km zwischen Zeile 2 (Ende 20.040) und Zeile 3 (Anfang 20.090)" in t
    assert "Überschneidung: Zeile 4 beginnt bei 20.095, Zeile 3 endete bei 20.100" in t
    assert "Zeile 4: angegeben 20 km, aus den Ständen 15 km" in t
    assert "Zeile 5 ist storniert (doppelt erfasst)" in t


def test_endstand_unter_anfangsstand_und_staende_je_fahrzeug():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 19.990,0; 10,0; nein;", "01.03.2027; Passat; Ulm; 5.000,0; 5.020,0; 20,0; nein;", "02.03.2027; Passat; Bonn; 5.020,0; 5.030,0; 10,0; nein;")
    t = U.befunde("Prüfe das.", p, HEUTE)[0]
    assert "Zeile 2: Endstand 19.990 liegt unter dem Anfangsstand 20.000" in t and "Lücke" not in t and "Überschneidung" not in t


def test_ohne_pruefauftrag_oder_ohne_staende_nichts():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.090,0; 20.100,0; 10,0; nein;")
    assert U.befunde("Fasse die Fahrten zusammen.", p, HEUTE) == []
    assert U.befunde("Prüfe die Liste.", "[Liste.csv]\nName; Ort; Betrag\nA; Ulm; 10\nB; Bonn; 20", HEUTE) == []


def test_abstimmung_mit_mehr_stimmen_als_anwesenden():
    p = "[Protokoll]\nVereinssitzung\nAnwesend: 3\nTOP 1: Beschluss Sommerfest\nAbstimmung: 4 Ja, 1 Nein, 0 Enthaltungen\nTOP 2\nAbstimmung: 2 Ja / 0 Nein / 1 Enthaltung"
    t = U.befunde("Stimmt das Protokoll?", p, HEUTE)[0]
    assert "4 Ja-Stimmen, 1 Nein-Stimmen, 0 Enthaltungen – zusammen 5 abgegebene Stimmen, laut Protokoll aber nur 3 Personen anwesend" in t and "zusammen 3 abgegebene Stimmen bei 3 Anwesenden, möglich" in t
    assert U.befunde("Stimmt das Protokoll?", "[P]\nAnwesend (1):\nAbstimmung: 2 Ja / 0 Nein", HEUTE)[0].count("1 Person anwesend") == 1


def test_vertragsfristen_in_wochen_monaten_und_mit_verlaengerung():
    wochen = U.befunde("Lieferbeginn ist der 01.02.2027. Bis wann muss ich kündigen?", "[V]\nDie Mindestvertragslaufzeit endet 12 Monate nach Lieferbeginn. Danach verlängert er sich auf unbestimmte Zeit. Die Kündigungsfrist beträgt 4 Wochen.", HEUTE)[0]
    assert "endet am Montag, 31.01.2028" in wochen and "spätestens am Montag, 03.01.2028" in wochen and "unbestimmte Zeit" in wochen
    monate = U.befunde("Wann kann ich kündigen?", "[V]\nDer Vertrag beginnt am 01.04.2027 und hat eine Laufzeit von 24 Monaten. Er verlängert sich um jeweils 12 Monate, wenn er nicht mit einer Frist von drei Monaten zum Ende gekündigt wird.", HEUTE)[0]
    assert "endet am Samstag, 31.03.2029" in monate and "spätestens am Sonntag, 31.12.2028" in monate and "bis Sonntag, 31.03.2030" in monate
    tage = U.befunde("Kündigungsfrist?", "[V]\nVertragsbeginn 15.01.2027, Mindestlaufzeit 6 Monate, Kündigungsfrist 30 Tage zum Ende der Laufzeit.", HEUTE)[0]
    assert "endet am Mittwoch, 14.07.2027" in tage and "spätestens am Montag, 14.06.2027" in tage
    ohne = U.befunde("Wann endet der Vertrag?", "[V]\nMindestlaufzeit 12 Monate, Kündigungsfrist sechs Wochen zum Ende der Laufzeit.", HEUTE)[0]
    assert "ohne Beginn kein Datum" in ohne and "6 Wochen" in ohne


def test_der_kern_gibt_die_befunde_als_quelle_mit():
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "text": "Zwischen Zeile 2 und 3 fehlen 50 km."})

    pool = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.090,0; 20.100,0; 10,0; nein;")
    r = K.loese(modell, "Prüfe das Fahrtenbuch auf Lücken.", HEUTE, pool=pool)
    assert "Lücke von 50 km" in gesehen[0] and r["status"] == "answered"


def test_abstimmungen_auch_in_einer_zeile_und_tabellen_nur_fuer_die_pruefung():
    p = "[P] Anwesend (2): Anna, Ben TOP 1 Abstimmung: 2 Ja / 0 Nein TOP 2 Abstimmung: 3 Ja, 1 Nein, 1 Enthaltung TOP 3 erledigt"
    t = U.befunde("Ist das Protokoll plausibel?", p, HEUTE)[0]
    assert "zusammen 2 abgegebene Stimmen bei 2 Anwesenden" in t and "zusammen 5 abgegebene Stimmen, laut Protokoll aber nur 2 Personen" in t
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "text": "Es fehlen 50 km."})

    tab = "[Fahrten.csv]\n" + "\n".join([KOPF, "01.03.2027; Golf; Ulm; 20.000; 20.040; 40; nein;", "02.03.2027; Golf; Bonn; 20.090; 20.100; 10; nein;"])
    K.loese(modell, "Prüfe die Fahrten.", HEUTE, pruef_text=tab)
    assert "Lücke von 50 km" in gesehen[0] and "Unterlagen der Person" not in gesehen[0]  # the rows serve the check; the table itself takes its own way


def test_eine_antwort_aus_den_befunden_ist_kein_allgemeinwissen():
    """Live 18.12.2026: Edge nannte die Kündigungsfrist aus den Befunden, hielt die Antwort aber für Wissen; die Prüfung für „meine“ Angaben ohne Quelle lehnte sie ab."""
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Kündigen Sie spätestens am 03.01.2028; die Mindestlaufzeit endet am 31.01.2028."})

    text = "[V]\nDie Mindestvertragslaufzeit endet 12 Monate nach Lieferbeginn. Die Kündigungsfrist beträgt 4 Wochen."
    r = K.loese(modell, "Mein Lieferbeginn ist der 01.02.2027. Bis wann muss ich kündigen?", HEUTE, pruef_text=text)
    assert r["status"] == "answered" and "03.01.2028" in r["text"] and len(gesehen) == 1
    assert "Allgemeinwissen" not in r["text"]  # live 18.12.2026: the answer from the contract was marked as general knowledge


ZEITEN = "[Zeiten.csv]\nName;Erika Beispiel\nZeitraum;März 2027\nDatum;Von;Bis;Folgetag;Pause (Min.);Stunden\n"


def test_arbeitszeiten_je_land_mit_gesetz():
    z = ZEITEN + "01.03.2027;08:00;16:30;;30;8,00\n02.03.2027;07:30;18:00;;0;10,50\n03.03.2027;;;;0;0,00\n;;;;Summe Stunden;18,50\n"
    de = U.befunde("Prüfe den Stundennachweis.", z, HEUTE, "DE")[0]
    assert "nach dem Recht in Deutschland" in de and "02.03.2027: 10,5 h Arbeit mit 0 Min. Pause, nötig mindestens 45 Min. (§ 4 ArbZG)" in de and "über der Tageshöchstarbeitszeit von 10 h" in de and "höchstens 10 Stunden je Werktag" in de and "Ausgleich" not in de  # live 18.12.2026: twice "unless there is a compensation" was read into words naming the compensation
    assert "01.03.2027" not in de and "03.03.2027" not in de and "Summe" not in de  # 8 h with 30 min break is fine, a day without times is no work day, the sum is right
    at = U.befunde("Ist das zulässig?", z, HEUTE, "AT")[0]
    assert "nötig mindestens 30 Min. (§ 11 Abs. 1 AZG)" in at and "Tageshöchst" not in at  # 10,5 h are below the 12 h of § 9 AZG
    ch = U.befunde("Ist das zulässig?", z, HEUTE, "CH")[0]
    assert "nötig mindestens 60 Min. (Art. 15 Abs. 1 ArG)" in ch and "Tageshöchst" not in ch
    alle = U.befunde("Ist das zulässig?", z, HEUTE)[0]
    assert "02.03.2027 DE:" in alle and "02.03.2027 AT:" in alle and "02.03.2027 CH:" in alle  # no country: each law, never one assumed


def test_leere_pause_ist_nicht_null_minuten_und_falsche_summen_werden_genannt():
    z = ZEITEN + "01.03.2027;08:00;17:00;;;9,00\n02.03.2027;22:00;06:00;ja;30;7,50\n03.03.2027;08:00;12:00;;0;5,00\n;;;;Summe Stunden;20,00\n"
    t = U.befunde("Prüfe die Zeiten.", z, HEUTE, "DE")[0]
    assert "01.03.2027: 9 h ohne Pausenangabe (Feld leer, nicht 0 Minuten)" in t and "nötig mindestens 30 Min." not in t.split("(2)")[0]
    assert "02.03.2027" not in t  # over midnight: 8 h minus 30 min = 7,5 h, as stated, break enough
    assert "03.03.2027: eingetragen 5 Stunden, aus 08:00 bis 12:00 sind es 4 h" in t
    assert "die Summe im Nachweis (20,00 Stunden) weicht von den gerechneten 20,5 h ab" in t


def test_ohne_zeiten_spalten_keine_arbeitszeitpruefung():
    assert U.arbeitszeiten("F", "Datum;Fahrzeug;Startzeit;Endzeit;Start-km;End-km\n01.03.2027;Golf;08:00;09:00;1;2\n02.03.2027;Golf;10:00;11:00;2;3") == []  # a log book has times, but no break and no hours


def test_aufgaben_mit_verantwortlichen_und_fristen_aus_dem_protokoll():
    p = ("[Protokoll]\nTOP 1 Beschluss Sommerfest Verantwortlich: Anna Schmidt, Frist: 20.09.2026 TOP 2 Budget Verantwortlich: Ben Kraus "
         "Aufgaben • TOP 1: Sommerfest — Anna Schmidt — bis 20.09.2026")
    t = U.befunde("Welche Aufgaben gibt es und wer ist verantwortlich?", p, HEUTE)[0]
    assert t.count("Anna Schmidt bis 20.09.2026") == 1 and "„Sommerfest“: Anna Schmidt bis 20.09.2026" in t and "Ben Kraus (Prüfhinweis: keine Frist genannt)" in t
    assert U.befunde("Welche Aufgaben gibt es?", "[P]\nNur ein Text ohne Zuständigkeiten.", HEUTE) == []


def test_mit_fertigem_befund_ohne_eigene_rechnung_kein_taschenrechner():
    schemas = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        schemas.append(json.dumps(schema, ensure_ascii=False))
        return json.dumps({"aktion": "antwort", "args": [], "text": "Kündigen Sie spätestens am 03.01.2028."})

    text = "[V]\nDie Mindestvertragslaufzeit endet 12 Monate nach Lieferbeginn. Die Kündigungsfrist beträgt 4 Wochen."
    K.loese(modell, "Mein Lieferbeginn ist der 01.02.2027. Bis wann muss ich kündigen?", HEUTE, pruef_text=text)
    assert '"rechne"' not in schemas[0] and '"prozent"' not in schemas[0]
    K.loese(modell, "Mein Lieferbeginn ist der 01.02.2027, der Abschlag 80 Euro. Wie viel zahle ich bis zur Kündigung insgesamt, und bis wann muss ich kündigen?", HEUTE, pruef_text=text)
    assert '"rechne"' in schemas[1]  # the request carries a calculation of its own: the calculator stays


def test_stornierte_zeilen_zaehlen_nicht_und_jedes_fahrzeug_fuer_sich():
    """Kontrastpaar 07 (Paket des Eigentümers 18.12.2026): Spalten „Start“/„Ende“ ohne „km“, Status „storniert“; die Lücke zählt von der letzten gültigen Fahrt, die Summe ohne Storno."""
    p = "[Fahrten.csv]\nZeile;Fahrzeug;Start;Ende;Status\n2;A;1000;1050;gültig\n3;A;1050;1100;storniert\n4;A;1200;1230;gültig"
    t = U.befunde("Wie viele belegte Kilometer sind es und wo fehlt etwas?", p, HEUTE)[0]
    assert "belegt ohne Stornos: A: 80 km" in t and "Lücke von 150 km zwischen Zeile 2 (Ende 1.050) und Zeile 4 (Anfang 1.200)" in t and "Zeile 3 ist storniert" in t
    b = U.befunde("Wo fehlt etwas?", p.replace("4;A;1200", "4;B;1200"), HEUTE)[0]
    assert "Lücke" not in b and "A: 50 km; B: 30 km" in b
    assert U.befunde("Wo fehlt etwas?", "[F]\nDatum;Start;Ende;Ziel\n1.3.;Ulm;Bonn;x\n2.3.;Bonn;Kiel;y\n3.3.;Kiel;Ulm;z", HEUTE) == []  # places, not readings


def test_gepruefter_rechtsbestand_statt_modellwissen():
    """Kontrast Edge 18.12.2026: ohne Quelle „jederzeit kündigen“, „fünf Jahre“ Aufbewahrung. Der Rechtsbestand gibt die im amtlichen Text gelesene Regel als Quelle; ohne Land jede mit ihrem Land."""
    from vyvy_core import angaben as A

    assert any("8 Jahre" in x for x in A.rechtsquellen("Wie lange müssen wir Buchungsbelege aufbewahren?"))
    beide = A.rechtsquellen("Bis zu welchem Umsatz bin ich Kleinunternehmer?")
    assert any("25.000" in x for x in beide) and any("55.000" in x for x in beide)
    assert [x for x in A.rechtsquellen("Bis zu welchem Umsatz bin ich Kleinunternehmer?", "AT")] == [x for x in beide if "55.000" in x]
    assert A.rechtsquellen("Schreib eine Einladung zum Sommerfest.") == []
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Buchungsbelege 8 Jahre, Jahresabschlüsse 10 Jahre, Geschäftsbriefe 6 Jahre."})

    r = K.loese(modell, "Wie lange müssen wir Buchungsbelege, Jahresabschlüsse und Geschäftsbriefe aufbewahren?", HEUTE)
    assert "§ 147 AO" in gesehen[0] and r["status"] == "answered" and "Allgemeinwissen" not in r["text"] and len(gesehen) == 1


def test_umsatzsteuerbegriff_ohne_betrag_fragt_nicht_nach_dem_land():
    """Kontrast k01: „Gutschrift im Sinne des Umsatzsteuerrechts“ löste die Steuersätze aller Länder und die Pflicht zur Länderrückfrage aus; die Frage nennt keinen Betrag und keinen Satz."""
    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        return json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Eine Gutschrift stellt der Leistungsempfänger aus, wenn es vorher vereinbart ist (§ 14 Abs. 2 UStG)."})

    r = K.loese(modell, "Was ist eine Gutschrift im Sinne des Umsatzsteuerrechts?", HEUTE)
    assert r["status"] == "answered" and not any("kein Land genannt" in p for p in r["probleme"])


def test_das_hauptwort_zahl_ist_kein_zahlungsauftrag():
    """Kontrastpaar 05B (18.12.2026): „Passt die Zahl der abgegebenen Stimmen jetzt?“ wurde als Zahlungsauftrag abgelehnt. Die Befehlsform bleibt gesperrt."""
    from vyvy_core import tools as T

    assert T.action_intent("Passt die Zahl der abgegebenen Stimmen jetzt?") is None and T.action_intent("Stimmt die Zahl?") is None
    assert T.action_intent("Zahl die Rechnung von Meier.") == "nicht_unterstuetzt" and T.action_intent("Bezahl die Rechnung.") == "nicht_unterstuetzt"


def test_kontrastpaare_fristen_mit_vertragsende_und_ohne_klausel():
    """Paare 04 und 12 (Paket 18.12.2026): ein ausdrückliches Vertragsende zählt; ohne Frist kein Datum; eine genannte Annahme bleibt Annahme."""
    klausel = "[V]\nDie Laufzeit endet am 31.01.2028. Die Kündigung muss vier Wochen vor Ablauf beim Anbieter eingehen. Monatspreis 37,50 EUR."
    assert "spätestens am Montag, 03.01.2028 beim Anbieter zugehen" in U.befunde("Wann muss die Kündigung laut Klausel eingehen?", klausel, HEUTE)[0]
    assert "steht nicht in den Angaben" in U.befunde("Wann muss die Kündigung spätestens eingehen?", "", HEUTE, "", "Mein Stromvertrag endet am 31.01.2028.")[0]  # was: no finding at all (18.12.2026: the model then calculated with the day of the month)
    b = U.befunde("Nimm als Beispiel vier Wochen Kündigungsfrist. Wann ist dann der letzte Zugangstag?", "", HEUTE, "", "Mein Stromvertrag endet am 31.01.2028.")[0]
    assert "unter der genannten Annahme" in b and "03.01.2028" in b


def test_schreibauftrag_ohne_textwort_und_bauzeit_im_folgesatz():
    assert K.schreibauftrag("Schreib unserer Kundin Frau Abel kurz, dass wir die doppelte Abbuchung von 65 Euro morgen gutschreiben.")
    assert not K.schreibauftrag("Was schreibt das Gesetz dazu, dass Pausen nötig sind?")
    lauf = K.Lauf("Wann kann ich ungefähr wieder mit dem Bad rechnen?", HEUTE)
    lauf.daten = "Voraussichtlicher Baubeginn: KW 50/2026. Die Arbeiten dauern rund drei Wochen. Zahlung binnen 14 Tagen."
    t = K.fuehre_aus("datum", ["KW 50/2026"], lauf)
    assert "bis Sonntag, 27.12.2026" in t and "Schätzung" in t


def test_rechtsbestand_liest_das_gespraech():
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Nein: 10,5 Stunden überschreiten § 3 ArbZG, und § 4 verlangt 45 Minuten Pause."})

    verlauf = [{"role": "user", "content": "Ich habe gestern in Deutschland von 08:00 bis 18:30 gearbeitet."}, {"role": "assistant", "content": "Das sind 10,5 Stunden."}]
    K.loese(modell, "Es gab ausdrücklich keine Pause. Ist das durch einen kürzeren Folgetag erledigt?", HEUTE, verlauf=verlauf)
    assert "§ 4 ArbZG" in gesehen[0] or "ArbZG" in gesehen[0]


def test_rechnungspruefung_und_zeitraeume():
    """Kontrast k19/k20 (18.12.2026, beide Profile falsch): Netto, Steuer, Brutto und Positionen rechnet das Programm; Überschneidungen von Zeiträumen vergleicht es. Eigene Daten."""
    r = "[R.csv]\nPosition;Menge;Einzelpreis;Betrag\nStühle;4;80,00;320,00\nTisch;1;450,00;460,00\nNetto;;;780,00\nUSt 19 %;;;148,20\nBrutto;;;928,20\n"
    t = U.befunde("Ist die Rechnung korrekt?", r, HEUTE)[0]
    assert "Position „Tisch“: 1,00 × 450,00 = 450,00, angegeben 460,00" in t and "(2)" not in t  # net, tax and gross are right here
    ok = "[R.csv]\nPosition;Betrag\nA;100,00\nB;50,00\nNetto;150,00\nMwSt 19 %;28,50\nBrutto;178,50\n"
    assert "stimmen" in U.befunde("Prüfe die Rechnung.", ok, HEUTE)[0]
    z = "[Plan.csv]\nName;von;bis\nDora;10.05.2027;14.05.2027\nEmil;14.05.2027;20.05.2027\nFrida;01.06.2027;03.06.2027\n"
    t = U.befunde("Wer ist gleichzeitig weg?", z, HEUTE)[0]
    assert "Dora und Emil gleichzeitig vom 14.05.2027 bis 14.05.2027" in t and "Frida" not in t
    assert "keine Überschneidung" in U.befunde("Überschneiden sich die Urlaube?", "[P]\nName;von;bis\nA;01.01.2027;02.01.2027\nB;03.01.2027;04.01.2027\n", HEUTE)[0]


def test_eine_terminfrage_ohne_vertragswort_bekommt_die_frist_wenn_die_unterlage_von_einem_vertrag_spricht():
    """Fehlerklasse Absichtserkennung (Kontrastpaar 04B, 18.12.2026): „Bis wann muss sie eingehen?“ nennt die Kündigung nur über das Fürwort; die Fristrechnung lief deshalb nicht. Varianten und Gegenbeispiele."""
    klausel = "[Vertragsklausel]\nDie Laufzeit endet am 31.01.2028. Die Kündigung muss vier Wochen vor Ablauf beim Anbieter eingehen. Monatspreis 37,50 EUR."
    for frage in ("Bis wann muss sie eingehen und was kosten drei Monate zum genannten Preis?", "Wann muss das spätestens beim Anbieter sein?", "Was ist der letzte Tag dafür?"):
        assert any("03.01.2028" in b for b in U.befunde(frage, klausel, HEUTE)), frage
    assert U.befunde("Was kosten drei Monate zum genannten Preis?", klausel, HEUTE) == []  # no date asked
    assert U.befunde("Bis wann muss das Protokoll verschickt werden?", "[Protokoll]\nBesprechung am 03.12.2026, anwesend: Weber, Lang.", HEUTE) == []  # no contract in the material
    assert any("03.01.2028" in b for b in U.befunde("Bis wann muss sie eingehen?", "", HEUTE, gespraech="Die Laufzeit endet am 31.01.2028, Kündigung vier Wochen vor Ablauf."))  # the clause stood earlier in the conversation


def test_rechtsquellen_treffen_am_wortanfang_nicht_mitten_im_wort():
    """Fehlerklasse Quellenwahl (18.12.2026, Karte der Absichtserkennung): die Auslöser trafen als Teilwort – „erstelle“ enthielt „stelle“, „Jobcenter“ „job“, „Bestellen“ „stelle“ –, und
    § 622 BGB (Kündigung im Arbeitsverhältnis) stand bei einem Handyvertrag. Zusammensetzungen bleiben ausdrücklich erlaubt (Jahresumsatz, Mittagspause, Urlaubsanspruch)."""
    from vyvy_core import angaben as A

    def ids(frage):
        return [x for x in A.rechtsquellen(frage) if "§ 622 BGB" in x]

    for fremd in ("Erstelle mir eine Kündigung für meinen Handyvertrag.", "Ich will beim Jobcenter kündigen, was nun?", "Bestellen wir neu oder kündigen wir den Rahmenvertrag?"):
        assert ids(fremd) == [], fremd
    for arbeit in ("Wie lang ist die Kündigungsfrist bei meiner Stelle in der Probezeit?", "Kann mein Arbeitgeber mir nach 3 Jahren Beschäftigung kündigen?", "Ich will meinen Job kündigen."):
        assert ids(arbeit), arbeit
    assert any("100 000 Franken" in x for x in A.rechtsquellen("Ab welchem Jahresumsatz ist man in der Schweiz MWST-pflichtig?"))
    assert any("45 Minuten" in x for x in A.rechtsquellen("Wie lang muss die Mittagspause bei 10 Stunden Arbeit sein?", "DE"))
    assert any("20 Arbeitstage" in x for x in A.rechtsquellen("Wie hoch ist mein gesetzlicher Urlaubsanspruch?"))


def test_arbeitstag_aus_worten_wird_vom_programm_gerechnet():
    """Kontrastpaar 02A/02B (18.12.2026): die Arbeitszeit steht im Gespräch, nicht in einer Tabelle. Beide Fragen bekamen die Regel genannt, aber keine Rechnung (10,5 Stunden gegen 10; 9 h 45 mit 45 Minuten Pause)."""
    gespraech = "Ich bin Bürokraft in Deutschland, erwachsen, keine Sonderregel, und habe gestern von 08:00 bis 18:30 gearbeitet."
    ohne = U.befunde("Es gab ausdrücklich keine Pause. Ist das durch einen kürzeren Folgetag erledigt?", "", HEUTE, "", gespraech)[0]
    assert "10,5 h" in ohne and "mindestens 45 Min." in ohne and "reicht nicht" in ohne and "10 h" in ohne and "kein anderer, kürzerer Tag" in ohne, ohne
    mit = U.befunde("Die feste Pause war von 12:00 bis 12:45. Wie beurteilst du den Tag?", "", HEUTE, "", gespraech)[0]
    assert "9,75 h" in mit and "reicht" in mit and "reicht nicht" not in mit and "24 Wochen" in mit and "über der Tageshöchstarbeitszeit" not in mit, mit
    minuten = U.befunde("Ich hatte 30 Minuten Pause. War das genug?", "", HEUTE, "", gespraech)[0]
    assert "Pause 30 Min." in minuten and "reicht nicht" in minuten
    unbekannt = U.befunde("War meine Pause lang genug?", "", HEUTE, "", gespraech)[0]
    assert "Pause nicht genannt" in unbekannt
    assert U.befunde("Wie lange darf man höchstens am Tag arbeiten?", "", HEUTE, "", "Ich frage für meinen Betrieb.") == []  # no day told: nothing to calculate
    assert U.befunde("Die Besprechung lief von 09:00 bis 10:30. Brauchen wir eine Pause?", "", HEUTE, "", "") == []  # a meeting, no work of a person
    at = U.befunde("Es gab keine Pause. Ist das erlaubt?", "", HEUTE, "", "Ich habe in Österreich von 08:00 bis 18:30 gearbeitet.")[0]
    assert "§ 11 Abs. 1 AZG" in at and "§ 4 ArbZG" not in at


def test_vertragsende_ohne_kuendigungsfrist_fragt_nach_statt_zu_raten():
    """Kontrastpaar 12A (18.12.2026): „Mein Stromvertrag endet am 31.01.2028. Wann muss die Kündigung spätestens eingehen?“ – die Antwort rechnete „kündigungsfrist = 31“. Fehlende Angabe: nachfragen, Beispiele ausdrücklich als solche."""
    b = U.befunde("Wann muss die Kündigung spätestens eingehen?", "", HEUTE, "", "Mein Stromvertrag endet am 31.01.2028.")[0]
    assert "steht nicht in den Angaben" in b and "bei 4 Wochen 03.01.2028" in b and "bei 1 Monat 31.12.2027" in b and "nicht als Angabe des Vertrags" in b, b
    mit = U.befunde("Wann muss die Kündigung spätestens eingehen?", "", HEUTE, "", "Mein Stromvertrag endet am 31.01.2028, Kündigungsfrist vier Wochen.")[0]
    assert "steht nicht in den Angaben" not in mit and "03.01.2028" in mit
    assert U.befunde("Wann ist die Frist für den Bericht?", "", HEUTE, "", "Die Besprechung endet am 31.01.2028.") == []  # no contract


def test_korrektur_der_person_gilt_in_der_pruefung_der_tabelle():
    """Kontrastpaar 07B (18.12.2026): „Korrektur: Zeile 4 gehört zu Fahrzeug B. Wie ändert sich die Lückenprüfung?“ – die Prüfung lief auf der alten Tabelle, die Antwort wiederholte die Lücke. Gegenbeispiele: eine Korrektur ohne Zeile, ohne Spalte der Tabelle, mit unbekannter Zeile."""
    pool = "[Fahrten.csv]\nZeile;Fahrzeug;Start;Ende;Status\n2;A;1000;1050;gültig\n3;A;1050;1100;storniert\n4;A;1200;1230;gültig\n"
    vorher = " ".join(U.befunde("Wie viele belegte Kilometer sind es und wo fehlt etwas?", pool, HEUTE))
    assert "150" in vorher and "Lücke" in vorher
    b = " ".join(U.befunde("Korrektur: Zeile 4 gehört zu Fahrzeug B. Wie ändert sich die Lückenprüfung?", pool, HEUTE))
    assert "Zeile 4: Fahrzeug A → B" in b and "150" not in b.split("Korrektur der Person berücksichtigt", 1)[1].split(".", 1)[1], b
    start = " ".join(U.befunde("Der Start in Zeile 4 ist 1050. Stimmt die Lückenprüfung jetzt?", pool, HEUTE))
    assert "Start 1200 → 1050" in start and "230 km" in start and "Lücke" not in start, start
    for frage in ("Die Zeile 9 gehört zu Fahrzeug B. Stimmt es?", "Korrektur: Fahrzeug B ist neu. Stimmt es?", "In Zeile 4 steht eine Farbe: blau. Stimmt das?"):
        assert "Korrektur der Person" not in " ".join(U.befunde(frage, pool, HEUTE)), frage


def test_arbeitstag_mit_pause_in_minuten_im_selben_satz_und_korrektur_der_pause():
    """Stundenzettel c8 (19.12.2026, echtes Modell): „von 08:15 bis 16:45 gearbeitet, mit 30 Minuten Pause“ wurde als Pausenzeit gelesen, die Antwort rechnete 510 statt 480 Minuten. Die letzte Pausenangabe gilt."""
    erst = "Ich habe heute von 08:15 bis 16:45 gearbeitet, mit 30 Minuten Pause. Wie viele Minuten habe ich gearbeitet?"
    b = U.arbeitstag(erst)
    assert b and "Anwesenheit 8,5 h" in b[0] and "Pause 30 Min." in b[0] and "= 480 Minuten" in b[0], b
    korrigiert = U.arbeitstag(erst + "\nKorrektur: die Pause war 45 Minuten.")
    assert "Pause 45 Min." in korrigiert[0] and "= 465 Minuten" in korrigiert[0], korrigiert
    assert "Pause 12 Min." not in U.arbeitstag("Ich habe von 09:00 bis 17:00 gearbeitet.")[0]  # keine Pause genannt: nicht geraten
    assert "Pause 45 Min." in U.arbeitstag("Ich habe von 08:00 bis 18:30 gearbeitet. Die Pause war von 12:00 bis 12:45.")[0]  # die Pause als Bereich bleibt eine Pause
    via_befunde = U.befunde("Korrektur: die Pause war 45 Minuten.", "", HEUTE, "", erst)
    assert via_befunde and "465 Minuten" in via_befunde[0]


def test_ein_arbeitstag_in_worten_braucht_keine_unterlagen_und_gilt_im_folgezug():
    q = "Ich habe heute von 08:15 bis 16:45 gearbeitet, mit 30 Minuten Pause. Wie viele Minuten habe ich gearbeitet?"
    assert any("480 Minuten" in b for b in U.befunde(q, "", "2026-12-19"))
    folge = "Schreib der Personalabteilung zwei Sätze zum Unterschied von 15 Minuten im Stundenzettel."
    b = U.befunde(folge, "", "2026-12-19", "", q + "\nKorrektur: die Pause war 45 Minuten.")
    assert any("465 Minuten" in x for x in b)
