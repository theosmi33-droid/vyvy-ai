"""Der Dienst gibt dem Modell mit, was das Programm schon weiß, und zeigt Rechtstexte im geprüften Wortlaut. Eigene Dateien; der Modellserver ist der Ersatz aus test_vyvy_dienst."""

import io
import json
import time

import docx
import openpyxl
import pytest
from test_vyvy_dienst import modell, rufe, sitzung, starte  # noqa: F401

from vyvy_core import quellenpflicht as QP

VERTRAG = ("Servicevertrag Personenlift", "Der Vertrag läuft bis zum 30. September 2028.", "Er verlängert sich um ein Jahr, wenn er nicht mit einer Frist von sechs Monaten zum Ende der Laufzeit gekündigt wird.")


def _lade(url, s, name, inhalt):
    code, d, _ = rufe(url, "/v1/hochladen", "POST", kopf={"X-Vyvy-Sitzung": s, "X-Vyvy-Dateiname": name}, roh=inhalt)
    assert code == 200, d


def _frage(url, s, text, **mehr):
    code, d, _ = rufe(url, "/v1/auftrag", "POST", {"frage": text, **mehr}, {"X-Vyvy-Sitzung": s})
    assert code == 202, d
    for _ in range(200):
        st = rufe(url, "/v1/auftrag/" + d["auftrag"], kopf={"X-Vyvy-Sitzung": s})[1]
        if st["status"] in ("fertig", "fehler"):
            return st["ergebnis"]
        time.sleep(0.05)
    raise AssertionError("nicht fertig")


def _mit_dienst(modell, tmp_path, f, **kw):  # noqa: F811
    _, httpd, url = starte(modell, tmp_path, **kw)
    try:
        return f(url, sitzung(url))
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_das_modell_bekommt_die_gerechnete_kuendigungsfrist(modell, tmp_path):  # noqa: F811
    d, b = docx.Document(), io.BytesIO()
    for z in VERTRAG:
        d.add_paragraph(z)
    d.save(b)

    def ablauf(url, s):
        _lade(url, s, "lift.docx", b.getvalue())
        _frage(url, s, "Bis wann müssen wir spätestens kündigen?")

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    gelesen = json.dumps(modell.bodies, ensure_ascii=False)
    assert "Vom Programm geprüft: Vertragsfristen" in gelesen and "31.03.2028" in gelesen


def test_das_modell_bekommt_die_richtige_summe_einer_luecke_in_excel(modell, tmp_path):  # noqa: F811
    w, b = openpyxl.Workbook(), io.BytesIO()
    for z in (["Woche", "Stunden"], ["KW 1", 31], ["KW 2", 28], ["KW 3", 35], ["Summe", "=SUM(B2:B3)"]):
        w.active.append(z)
    w.save(b)

    def ablauf(url, s):
        _lade(url, s, "stunden.xlsx", b.getvalue())
        _frage(url, s, "Stimmt die Summe?")

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    assert "ergeben 94" in json.dumps([m for x in modell.bodies for m in x["messages"] if "Vom Programm geprüft" in str(m.get("content"))], ensure_ascii=False)


def test_eine_rechtsfrage_beantwortet_nur_der_gepruefte_wortlaut(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "In der Probezeit geht das mit kurzer Frist."
    r = _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "Mit welcher Frist darf ich einem Mitarbeiter in Deutschland in der Probezeit kündigen?"))
    assert r["text"].startswith("Geprüfter Wortlaut, nicht von der KI formuliert:") and "zwei Wochen (Abs. 3)" in r["text"] and "§ 622 BGB" in r["text"], r["text"]
    assert "Österreich" not in r["text"] and "OR, Fedlex" not in r["text"] and "kurzer Frist" not in r["text"] and not modell.bodies, "das Modell wird nicht gefragt"


def test_ohne_land_fragt_vyvy_nach_und_versteht_die_kurze_antwort(modell, tmp_path):  # noqa: F811
    def ablauf(url, s):
        erst = _frage(url, s, "Darf ich einem Mitarbeiter in der Probezeit ohne Angabe von Gründen kündigen, und mit welcher Frist?")
        return erst, _frage(url, s, "In der Schweiz")

    erst, dann = _mit_dienst(modell, tmp_path, ablauf)
    assert "Für welches Land" in erst["text"] and erst["rechtsquellen"] == [] and "§" not in erst["text"]
    assert "Art. 335b" in dann["text"] and "§ 622" not in dann["text"] and not modell.bodies


def test_eine_vorschrift_aus_dem_gedaechtnis_wird_zur_ablehnung(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Dafür gilt § 99 BeispG, also zwei Stunden am Tag."
    r = _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "Unsere Kollegin stillt noch, sie arbeitet sieben Stunden. Wie machen wir das?"))
    assert r["status"] == "refused" and "keine geprüfte" in r["text"] and "BeispG" not in r["text"]
    r = _mit_dienst(modell, tmp_path / "b", lambda url, s: _frage(url, s, "Was steht da über die Stunden?", auswahl="Nach § 99 BeispG sind es zwei Stunden am Tag."))
    assert "BeispG" in r["text"], "aus dem mitgegebenen Text darf die Antwort zitieren"


def test_fremd_ist_eine_vorschrift_nach_nummer_oder_gesetz():
    q = QP.fuer_antwort(QP.pruefe("Wie viel Pause bei 7 Stunden Arbeitszeit?", "DE"))
    assert not QP.fremde_vorschrift("Mindestens 30 Minuten (§ 4 ArbZG).", "Wie viel Pause?", q)
    assert all(QP.fremde_vorschrift(t, "Wie viel Pause?", q) for t in ("Das steht in § 4 BEEG.", "Das steht in § 4 UrlG.", "Das steht in § 336a ArbZG."))
    assert not QP.fremde_vorschrift("Die Nordlicht AG und die OHG zahlen je 40 Euro.", "Wer zahlt?", [])


def test_laut_gesetz_ohne_quelle_wird_abgelehnt():
    assert QP.pruefe("Wie lange müssen wir einen fertigen Praktikanten laut Gesetz noch beschäftigen?").fehlt
    assert not QP.pruefe("Schreib dem Mieter, wie lange er laut Gesetz noch wohnen darf.").fehlt


def test_mit_datei_oder_mitgegebenem_text_antwortet_weiter_das_modell():
    frage = "Welche Kündigungsfrist gilt für Angestellte in Österreich?"
    assert QP.pruefe(frage, "AT").klar and not QP.pruefe(frage, "AT", mit_unterlagen=True).klar
    assert not QP.pruefe("Darf sie in der Probezeit schon von daheim arbeiten?\n\n„Die Regelung gilt erst nach Ende der Probezeit.“").klar


def test_unter_der_auswertung_eines_stundenzettels_steht_keine_rechtsquelle(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Anna liegt mit 41 Stunden darüber."
    w, b = openpyxl.Workbook(), io.BytesIO()
    for z in (["Name", "Stunden"], ["Anna", 41], ["Ben", 38]):
        w.active.append(z)
    w.save(b)

    def ablauf(url, s):
        _lade(url, s, "zettel.xlsx", b.getvalue())
        return _frage(url, s, "Wie viele Stunden Arbeitszeit hat jeder, und wer liegt über 40 Stunden?")

    assert "Quelle:" not in _mit_dienst(modell, tmp_path, ablauf)["text"]


def test_was_eine_rechtsfrage_ist():
    q = [{"id": "x"}]
    assert QP.rechtsfrage("Wie viel Pause steht mir bei 7 Stunden Arbeit zu?", q) and QP.rechtsfrage("Wie lange muss ich Rechnungen aufbewahren?", q)
    assert not QP.rechtsfrage("Wie viele Stunden hat jeder gearbeitet, und wer liegt über 40 Stunden?", q) and not QP.rechtsfrage("Bis wann muss ich kündigen?", q, mit_unterlagen=True) and not QP.rechtsfrage("Darf ich laut unserem Mietvertrag kündigen?", q)
    assert not QP.rechtsfrage("Wie lange muss ich Rechnungen aufbewahren?", [])


def test_der_wortlaut_nennt_auch_die_speziellere_quelle_und_hoechstens_drei():
    t = QP.wortlaut(QP.fuer_antwort(QP.pruefe("Wie lange muss ich Rechnungen in Deutschland aufbewahren?", "DE")))
    assert t.count("\n- ") == 2 and "acht Jahre" in t
    assert QP.wortlaut(QP.fuer_antwort(QP.pruefe("Wie viel Pause muss ich bei 7 Stunden Arbeitszeit machen?"))).count("\n- ") == 3


def test_unter_dem_schreiben_steht_ihr_name_statt_des_abwesenden(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Hallo Team,\n\nHerr Lohse fällt diese Woche aus.\n\nMit freundlichen Grüßen\nJan Lohse"
    r = _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "Schreib eine Mail ans Team, dass Herr Lohse diese Woche ausfällt.", auswahl="Ich bin leider krank. Viele Grüße, Jan Lohse"))
    assert r["text"].rstrip().endswith("[Ihr Name]") and "Jan Lohse" not in r["text"], r["text"]


def test_raten_und_termine_aus_kurzen_worten():
    from vyvy_core import unterlagen_pruefung as U

    nachricht = "\n\n„Guten Tag, Ihre Rechnung über 1.000,00 € kann ich nur in Teilen zahlen. S. Moser“"
    plan = U.ratenplan("3 gleiche monatsraten ab feber, immer am 20., fällt das aufs wochenende dann am montag darauf" + nachricht, "2026-12-23")
    assert plan == ["Ratenplan (vom Programm gerechnet): 3 Raten, zusammen 1.000,00 Euro: 22.02.2027: 333,33 Euro; 22.03.2027: 333,33 Euro; 20.04.2027: 333,34 Euro. Die letzte Rate gleicht die Rundung aus. Tage am Wochenende sind auf den Montag danach verschoben."]
    assert U.ratenplan("ab 7.1. alle 2 wochen am donnerstag, insgesamt 4 mal", "2026-12-23") == ["Terminreihe (vom Programm gerechnet): 4 Termine: 07.01.2027; 21.01.2027; 04.02.2027; 18.02.2027."]
    for unklar in ("ab 7.1. alle 2 wochen am dienstag, insgesamt 4 mal", "3 gleiche monatsraten ab feber, immer am 20., am feiertag später" + nachricht, "3 gleiche raten ab 1.2." + nachricht.replace("1.000,00 €", "1.000,00 €, davon 200,00 € schon bezahlt,"), "3 gleiche raten ab 1.2."):
        assert U.ratenplan(unklar, "2026-12-23") == [], unklar


@pytest.mark.parametrize("frage", [
    "Ab 1.2. 900 Euro in 3 Raten, jeweils zum 15.", "Ab 1.2. 900 Euro in 3 Raten, jeweils zum Monatsende", "Ab 1.2. 900 Euro in 3 Raten, jeweils zur Monatsmitte", "Vertrag ab 1.12.2026. 900 Euro in 3 Raten, die Raten beginnen im März",
    "Die Miete ab 1.1.2027 ist klar. Mein Mieter schuldet 900 Euro in 3 Raten.", "ab 23.2. wöchentlich, insgesamt 8 mal, am 30.3. fällt es aus", "ab 23.2. wöchentlich, insgesamt 8 mal, nicht in den Osterferien", "Ab 15.11. zahlt Frau Beck 6 Raten zu je 50 Euro", "1 200 Euro in 4 Raten ab 1.2.",
    "Die Miete ab 1.1.2027. Mein Mieter schuldet 900 Euro in 3 Raten", "Die Ware kommt ab 1.2.2027. Den Kaufpreis von 900 Euro zahlt er in 3 Raten.", "900 Euro in 3 Raten ab 1.2. zu je 250 und der Rest am Schluss", "900 Euro in 3 Raten ab 1.2., er hat 300 davon überwiesen",
    "Ab 1.2. arbeitet er wieder und zahlt 900 Euro in 3 Raten", "900 Euro in 3 Raten ab 1.2., eine hat er überwiesen", "900 Euro in 3 Raten ab 1.2., Frau Beck zahlt die Hälfte", "Statt 900 Euro in 3 Raten ab 1.2. lieber alles auf einmal",
    "ab 12.1. alle zwei Wochen insgesamt 6 mal, der dritte Termin eine Woche später",
    *(f"Teil den Betrag bitte in 4 gleiche Raten ab 1.2.\n\n„{n}“" for n in ("Rechnungsbetrag: EUR 1.250,00 / Versandkosten 12 Euro", "Rechnungssumme CHF 1'250.00, Mahnspesen 20 Franken", "Die Rechnung über 1.250 Euro haben wir halb bezahlt", "Von der Rechnung über 1.250 Euro ist die Hälfte überwiesen",
                                                                            "Auf die Rechnung wurden 1.250 Euro überwiesen", "Rechnung über 1.250 Euro. Ich ziehe 100 ab.", "Die Rechnung über 1.250 Euro ist zu hoch, richtig wären 1100"))])
def test_ein_unklarer_ratenplan_wird_nicht_gerechnet(frage):
    from vyvy_core import unterlagen_pruefung as U

    assert U.ratenplan(frage, "2026-12-23") == []


@pytest.mark.parametrize("frage,erste", [("900 Euro in 3 Raten ab 1.2.", "01.02.2027: 300,00 Euro; 01.03.2027: 300,00 Euro"), ("Ab 1.2. 900 Euro in 3 Raten", "01.02.2027: 300,00 Euro"), ("6 Raten zu je 50 Euro, erste Rate am 15.01.2027", "15.01.2027: 50,00 Euro"), ("Teil den Betrag bitte in 4 gleiche Raten ab 1.2.\n\n„Die Rechnung über 1.250,00 € vom 03.12.2026 kann ich nicht auf einmal zahlen.“", "01.02.2027: 312,50 Euro")])
def test_ein_klarer_ratenplan_wird_gerechnet(frage, erste):
    from vyvy_core import unterlagen_pruefung as U

    plan = U.ratenplan(frage, "2026-12-23")
    assert len(plan) == 1 and erste in plan[0], plan


def test_faellt_die_rechtsantwort_durch_steht_der_gepruefte_wortlaut_da(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Sie verjährt am 17.05.2031, eine Mahnung reicht."
    d = _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "wir haben noch ne rechnung von 2023 an nen firmenkunden in Deutschland offen, 1870 euro. wann verjährt die, und reicht es wenn wir heut ne mahnung schicken?"))
    assert "§§ 195, 199 BGB" in d["text"] and "17.05.2031" not in d["text"], d["text"]
