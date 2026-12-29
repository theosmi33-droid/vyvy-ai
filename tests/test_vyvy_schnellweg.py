"""Schnellaktionen ohne Sprachmodell (vyvy_core/schnellweg.py): feste Felder statt geratener Absicht; im Freitext nur, was als Ganzes eindeutig ist. Alles andere geht unverändert an das Modell.
Nachweisstand: Rechnung und Dienst echt, Modellserver als Attrappe, die mitzählt."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tests.test_vyvy_dienst import Modell, rufe, sitzung, starte
from vyvy_core import bueroweg as BW
from vyvy_core import dienst as D
from vyvy_core import schnellweg as S

ROOT = Path(__file__).resolve().parent.parent
SEITE = ROOT / "vyvy_core" / "web" / "index.html"


def f(aktion: str, **felder) -> str:
    return S.fuehre_aus({"aktion": aktion, **felder})


@pytest.mark.parametrize("betrag,satz,richtung,erwartet", [
    ("250", "19", "netto", ("250,00", "47,50", "297,50")), ("1.190,00", "19", "brutto", ("1.000,00", "190,00", "1.190,00")), ("100", "20", "netto", ("100,00", "20,00", "120,00")),
    ("99,95", "8,1", "netto", ("99,95", "8,10", "108,05")), ("10", "19", "brutto", ("8,40", "1,60", "10,00")), ("0,01", "7", "brutto", ("0,01", "0,00", "0,01"))])
def test_brutto_und_netto_gehen_immer_auf(betrag, satz, richtung, erwartet):
    text = f("steuer", betrag=betrag, satz=satz, richtung=richtung, waehrung="EUR")
    assert all(x in text for x in erwartet), text


def test_prozent_auf_und_abschlag_nennen_beide_betraege():
    assert "= 47,50 EUR" in f("prozent", art="anteil", grundwert="250", satz="19", waehrung="EUR")
    t = f("prozent", art="abzug", grundwert="1.190", satz="2", waehrung="EUR")
    assert "23,80 EUR" in t and "1.166,20 EUR" in t
    t = f("prozent", art="aufschlag", grundwert="200", satz="12,5", waehrung="CHF")
    assert "25,00 CHF" in t and "225,00 CHF" in t


@pytest.mark.parametrize("datum,anzahl,einheit,richtung,erwartet", [
    ("2026-12-22", "14", "tage", "nach", "Dienstag, 05.01.2027 (KW 1/2027)"), ("2027-01-31", "1", "monate", "nach", "Sonntag, 28.02.2027 (KW 8/2027)"), ("2028-01-31", "1", "monate", "nach", "Dienstag, 29.02.2028"),
    ("2026-12-31", "3", "monate", "vor", "Mittwoch, 30.09.2026"), ("2026-12-22", "2", "wochen", "nach", "Dienstag, 05.01.2027")])
def test_fristen_mit_wochentag_und_kalenderwoche(datum, anzahl, einheit, richtung, erwartet):
    assert erwartet in f("frist", datum=datum, anzahl=anzahl, einheit=einheit, richtung=richtung, land="DE")


def test_eine_frist_auf_wochenende_oder_feiertag_wird_genannt_nicht_verschoben():
    t = f("frist", datum="2026-12-11", anzahl="14", einheit="tage", richtung="nach", land="DE")
    assert "Freitag, 25.12.2026" in t and "Feiertag" in t and "28.12.2026" not in t
    t = f("frist", datum="2026-12-12", anzahl="14", einheit="tage", richtung="nach", land="CH")
    assert "Samstag, 26.12.2026" in t and "Wochenende" in t
    assert "Hinweis" not in f("frist", datum="2026-12-22", anzahl="1", einheit="tage", richtung="nach", land="DE")


def test_tage_zwischen_zwei_daten():
    t = f("abstand", von="2026-12-22", bis="2027-01-05")
    assert "14 Tage" in t and "2 Wochen" in t and "22.12.2026" in t
    assert "14 Tage" in f("abstand", von="2027-01-05", bis="2026-12-22"), "die Reihenfolge ist egal"
    assert "1 Tag" in f("abstand", von="2026-12-22", bis="2026-12-23") and "1 Tage" not in f("abstand", von="2026-12-22", bis="2026-12-23")


def test_kennungen_nur_die_pruefziffer_und_fremde_laender_ohne_urteil():
    assert "Prüfziffer stimmen" in f("kennung", nummer="DE89 3704 0044 0532 0130 00") and "stimmt nicht" in f("kennung", nummer="DE89 3704 0044 0532 0130 01")
    assert "stimmt nicht" in f("kennung", nummer="DE123456780") and "USt-IdNr" in f("kennung", nummer="DE136695976") and "stimmt nicht" not in f("kennung", nummer="DE136695976")
    assert "ob es das Konto gibt" in f("kennung", nummer="DE89370400440532013000")
    for fremd in ("FR40303265045", "12345", "Rechnung 4711"):
        with pytest.raises(ValueError):
            f("kennung", nummer=fremd)


def test_zahlungserinnerung_aus_den_angaben_der_person():
    t = f("zahlungserinnerung", nummer="RE-7", datum="2026-12-05", betrag="1.190", waehrung="EUR", faellig="2027-01-04", frist="2027-01-18")
    assert t == ("Betreff: Zahlungserinnerung zur Rechnung RE-7 vom 05.12.2026\n\nGuten Tag [Name],\n\nfür unsere Rechnung RE-7 vom 05.12.2026 über 1.190,00 EUR, fällig am 04.01.2027, haben wir noch keinen Zahlungseingang gefunden.\n\n"
                 "Bitte überweisen Sie den Betrag bis zum 18.01.2027. Falls Sie inzwischen bezahlt haben, ist diese Nachricht erledigt.\n\nFreundliche Grüße\n[Ihr Name]")
    ohne = f("zahlungserinnerung", nummer="4711", datum="2026-12-05", betrag="50", waehrung="CHF", frist="2027-01-18")
    assert "50,00 CHF" in ohne and "fällig" not in ohne and "Freundliche Grüsse" in ohne and "ß" not in ohne
    assert not any(w in (t + ohne).lower() for w in ("mahn", "verzug", "zinsen", "inkasso", "gericht"))


@pytest.mark.parametrize("felder", [{"nummer": ""}, {"frist": "2026-12-01"}, {"faellig": "2026-11-01"}, {"faellig": "2027-02-01"}, {"betrag": "0"}, {"betrag": "viel"}, {"nummer": "RE 7\nBcc: x"}, {"frist": ""}])
def test_zahlungserinnerung_mit_unstimmigen_angaben_wird_abgelehnt(felder):
    with pytest.raises(ValueError):
        f("zahlungserinnerung", **{"nummer": "RE-7", "datum": "2026-12-05", "betrag": "1.190", "waehrung": "EUR", "frist": "2027-01-18", **felder})


def test_rueckfrage_zu_einer_unstimmigen_rechnung_aus_den_pruefungen_der_karte():
    t = f("rueckfrage", nummer="U-1", datum="2026-12-05", punkte="Steuer zu 19 %: angegeben sind 16,00 EUR\n\n  – IBAN: Prüfziffer stimmt nicht  \nSteuer zu 19 %: angegeben sind 16,00 EUR")
    assert t == ("Betreff: Rückfrage zur Rechnung U-1 vom 05.12.2026\n\nGuten Tag [Name],\n\nbeim Prüfen Ihrer Rechnung U-1 vom 05.12.2026 sind uns diese Punkte aufgefallen:\n\n– Steuer zu 19 %: angegeben sind 16,00 EUR\n– IBAN: Prüfziffer stimmt nicht\n\n"
                 "Bitte sehen Sie sich die Angaben an und schicken Sie uns, falls nötig, eine berichtigte Rechnung.\n\nFreundliche Grüße\n[Ihr Name]")
    assert "ist uns dieser Punkt aufgefallen" in f("rueckfrage", nummer="U-1", datum="", punkte="Brutto fehlt") and "vom" not in f("rueckfrage", nummer="U-1", punkte="Brutto fehlt").splitlines()[0]
    assert f("rueckfrage", nummer="U-1", punkte="Brutto fehlt", land="CH").endswith("Freundliche Grüsse\n[Ihr Name]")
    for punkte in ("", " \n ", "x" * 301, "\n".join(f"Punkt {i}" for i in range(11))):
        with pytest.raises(ValueError):
            f("rueckfrage", nummer="U-1", datum="2026-12-05", punkte=punkte)


def test_skonto_nennt_betrag_abzug_und_beide_fristen():
    t = f("skonto", betrag="1.190", satz="2", datum="2026-12-05", tage="14", zieltage="30", waehrung="EUR")
    assert t.splitlines()[:3] == ["Mit 2 % Skonto (23,80 EUR): 1.166,20 EUR bis Samstag, 19.12.2026 (KW 51/2026)", "Ohne Skonto: 1.190,00 EUR bis Montag, 04.01.2027 (KW 1/2027)", "Gerechnet ab dem 05.12.2026; dieser Tag zählt nicht mit."]
    assert "Wochenende" in t and "Text zum Kopieren: Bei Zahlung bis zum 19.12.2026 gewähren wir 2 % Skonto (23,80 EUR), der Zahlbetrag ist dann 1.166,20 EUR. Ohne Abzug sind 1.190,00 EUR bis zum 04.01.2027 zu zahlen." in t
    ohne = f("skonto", betrag="100", satz="3", datum="2026-12-01", tage="8", waehrung="CHF")
    assert "97,00 CHF bis Mittwoch, 09.12.2026" in ohne and "Ohne Skonto: 100,00 CHF" in ohne and "Wochenende" not in ohne
    for falsch in ({"tage": "0"}, {"tage": "14", "zieltage": "7"}, {"satz": "0"}, {"satz": "100"}, {"betrag": "0"}, {"tage": "x"}):
        with pytest.raises(ValueError):
            f("skonto", **{"betrag": "100", "satz": "2", "datum": "2026-12-01", "tage": "8", **falsch})


def test_jede_aktion_hat_worte_fuer_den_verlauf():
    for aktion in S.AKTIONEN:
        assert S.als_frage({"aktion": aktion, "betrag": "1"}).endswith("(betrag: 1)")


@pytest.mark.parametrize("doc", [{"aktion": "steuer", "betrag": "viel", "satz": "19", "richtung": "netto"}, {"aktion": "steuer", "betrag": "-5", "satz": "19", "richtung": "netto"}, {"aktion": "steuer", "betrag": "5", "satz": "190", "richtung": "netto"},
                                 {"aktion": "steuer", "betrag": "5", "satz": "19", "richtung": "links"}, {"aktion": "frist", "datum": "31.02.2026", "anzahl": "1", "einheit": "tage"}, {"aktion": "frist", "datum": "2026-12-22", "anzahl": "1,5", "einheit": "tage"},
                                 {"aktion": "frist", "datum": "2026-12-22", "anzahl": "99999", "einheit": "jahre"}, {"aktion": "loeschen"}, {}, {"aktion": ["steuer"]}, {"aktion": "steuer", "betrag": {"x": 1}, "satz": "19", "richtung": "netto"}])
def test_unklare_eingaben_werden_abgelehnt_nie_geraten(doc):
    with pytest.raises(ValueError) as e:
        S.fuehre_aus(doc)
    assert str(e.value) and "Traceback" not in str(e.value)


@pytest.mark.parametrize("text,aktion", [("DE89 3704 0044 0532 0130 00", "kennung"), ("IBAN: DE89370400440532013000", "kennung"), ("USt-IdNr. DE136695976", "kennung"), ("19 % von 250 Euro", "prozent"), ("Wie viel sind 2,5 Prozent von 1.200 €?", "prozent")])
def test_nur_als_ganzes_eindeutige_eingaben_brauchen_kein_modell(text, aktion):
    assert S.erkenne(text)["aktion"] == aktion


@pytest.mark.parametrize("text", [
    "Überweise 100 Euro auf DE89 3704 0044 0532 0130 00", "Ist DE89 3704 0044 0532 0130 00 das Konto von Muster GmbH?", "19 % von 250 Euro und das dann brutto?", "Rechne 19 % auf 250 Euro drauf", "19 % von den 250 Euro, die Meier zahlt",
    "Schreib einen Brief: 19 % von 250 Euro", "19 % von 1,250", "Was sind 19 Prozent Umsatzsteuer auf 250 Euro netto, und was kostet das brutto?", "", "4711", "DE123", "Was ist die IBAN?", "3 % von 5 % von 100", "-19 % von 250", "19 % von 250 Dollar"])
def test_alles_mehrdeutige_geht_an_das_modell(text):
    assert S.erkenne(text) is None


def test_keine_aufgabe_der_entwicklungssaetze_wird_dem_modell_weggenommen():
    """Die Messung 114/140 bleibt gültig: keine Entwicklungsaufgabe läuft über die Abkürzung."""
    texte = []

    def sammle(x):
        if isinstance(x, str):
            texte.append(x)
        for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
            sammle(v)

    dateien = sorted(p for p in (ROOT / "data").glob("vyvy_*.jsonl") if "kontrolle" not in p.name)
    for p in dateien:
        for z in p.read_text(encoding="utf-8").splitlines():
            if z.strip():
                sammle(json.loads(z))
    assert len(dateien) >= 5 and len(texte) > 200 and [t for t in texte if S.erkenne(t)] == []


@pytest.fixture()
def dienst(tmp_path):
    m = Modell()
    d, httpd, url = starte(m, tmp_path, rate_je_minute=6000, stoss=100)
    yield d, url, m
    d.beenden()
    httpd.shutdown()
    httpd.server_close()
    m.schliessen()


def test_die_schnellaktion_antwortet_ohne_modell_und_unter_einer_sekunde(dienst):
    _, url, m = dienst
    s = sitzung(url)
    code, doc, _ = rufe(url, "/v1/schnell", "POST", {"aktion": "steuer", "betrag": "250", "satz": "19", "richtung": "netto"}, {D.SITZUNG_KOPF: s})
    assert code == 200 and "297,50" in doc["text"] and doc["weg_regel"] == "schnellweg" and doc["sekunden"] < 1 and m.anfragen == []
    code, doc, _ = rufe(url, "/v1/schnell", "POST", {"aktion": "steuer", "betrag": "x", "satz": "19", "richtung": "netto"}, {D.SITZUNG_KOPF: s})
    assert code == 422 and doc["fehler"]
    assert rufe(url, "/v1/schnell", "POST", {"aktion": "steuer"})[0] == 404


def test_eindeutiger_freitext_kommt_ohne_modell_zurueck_mehrdeutiger_nicht(dienst):
    _, url, m = dienst
    s = sitzung(url)
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": "19 % von 250 Euro"}, {D.SITZUNG_KOPF: s})
    assert code == 200 and "47,50" in doc["text"] and doc["weg_regel"] == "schnellweg" and m.anfragen == []
    rufe(url, "/v1/antwort", "POST", {"frage": "Schreib einen Brief zu 19 % von 250 Euro"}, {D.SITZUNG_KOPF: s})
    assert m.anfragen, "der normale Weg"


def test_eine_datumsfrage_rechnet_das_programm_und_eine_schreibbitte_bekommt_den_tag(dienst):
    _, url, m = dienst
    s = sitzung(url)
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Welches Datum ist 30 Tage nach dem 14.01.2027?"}, {D.SITZUNG_KOPF: s})
    assert code == 200 and "13.02.2027" in doc["text"] and doc["weg_regel"] == "schnellweg" and m.anfragen == []
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Schreib eine kurze Mail an Huber: Zahlung bitte bis 14 Tage nach dem 03.01.2027."}, {D.SITZUNG_KOPF: s})
    assert code == 200 and "Vom Programm gerechnet: 14 Tage nach dem 03.01.2027: Sonntag, 17.01.2027" in json.dumps(m.bodies, ensure_ascii=False)
    assert "17.01.2027" in doc["text"], doc["text"]  # nennt das Modell den Tag nicht, steht er darunter


def test_die_naechste_frage_kennt_das_ergebnis_der_schnellaktion(dienst):
    d, url, m = dienst
    s = sitzung(url)
    rufe(url, "/v1/schnell", "POST", {"aktion": "steuer", "betrag": "250", "satz": "19", "richtung": "netto"}, {D.SITZUNG_KOPF: s})
    rufe(url, "/v1/antwort", "POST", {"frage": "Schreib das Herrn Meier in einer kurzen Mail."}, {D.SITZUNG_KOPF: s})
    assert "297,50" in json.dumps(m.bodies, ensure_ascii=False)
    rufe(url, "/v1/schnell", "POST", {"aktion": "steuer", "betrag": "100", "satz": "19", "richtung": "netto"}, {D.SITZUNG_KOPF: s})
    rufe(url, "/v1/sitzung", "DELETE", kopf={D.SITZUNG_KOPF: s})
    assert d._nachtrag == {}, "endet mit dem Gespräch"


def test_ein_auftrag_zaehlt_in_der_begrenzung_nur_einmal(tmp_path):
    """Befund 22.12.2026: jeder Auftrag verbrauchte zwei Marken, der dritte schnelle Auftrag bekam 429."""
    m = Modell()
    d, httpd, url = starte(m, tmp_path, rate_je_minute=0.001, stoss=3)
    try:
        s = sitzung(url)
        codes = []
        for _ in range(4):
            code, doc, _ = rufe(url, "/v1/auftrag", "POST", {"frage": "19 % von 250 Euro"}, {D.SITZUNG_KOPF: s})
            codes.append(code)
            while code == 202 and rufe(url, "/v1/auftrag/" + doc["auftrag"], kopf={D.SITZUNG_KOPF: s})[1].get("status") not in ("fertig", "fehler"):
                pass
        assert codes == [202, 202, 202, 429]
    finally:
        d.beenden()
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


def test_weichen_kopfsummen_einer_e_rechnung_von_den_positionen_ab_steht_beides_da(tmp_path):
    """Befund 22.12.2026: gezeigt wurden nur die aus den Positionen neu gerechneten Summen; ein Nachlass auf die ganze Rechnung ergab still einen falschen Betrag."""
    from tests.test_vyvy_faktenkarte import erechnung, felder
    from vyvy_core import faktenkarte as F

    xml = erechnung()
    neu = xml.replace(b">510.00<", b">500.00<").replace(b">96.90<", b">95.00<").replace(b">606.90<", b">595.00<")
    neu = neu.replace(b"<ram:LineTotalAmount>500.00<", b"<ram:LineTotalAmount>510.00<")
    assert neu != xml
    (tmp_path / "r.xml").write_bytes(neu)
    text = BW.fuehre_aus_dict({"aktion": "erechnung_lesen", "datei": "r.xml"}, tmp_path).text
    assert "Brutto 595,00 EUR" in text and "606,90" in text and "Hinweis zur Prüfung" in text
    k = F.karte(tmp_path / "r.xml")
    assert felder(k)["Brutto"] == "595,00 EUR" and any(not p["ok"] and "606,90" in p["text"] for p in k["pruefungen"])


def test_die_oberflaeche_bietet_die_aktionen_mit_eigenen_feldern_an_und_fragt_schnell_nach():
    html = (ROOT / "vyvy_core" / "web" / "index.html").read_text(encoding="utf-8")
    assert "/v1/schnell" in html and "ohne KI" in html and 'type="date"' in html
    for aktion in ("steuer", "prozent", "frist", "abstand", "kennung"):
        assert f'value="{aktion}"' in html, aktion
    assert "await pause(1500)" not in html
    assert "fieldset[hidden] { display: none; }" in html, "display: flex überschreibt sonst das Attribut hidden: alle Felder standen gleichzeitig da (im Browser gesehen)"


class Formular(HTMLParser):
    """Die Felder je Schnellaktion, wie sie in der Seite stehen: Name -> (Element, type, Pflicht)."""

    def __init__(self, seite: str) -> None:
        super().__init__()
        self.felder: dict[str, dict[str, tuple[str, str, bool]]] = {}
        self.optionen: dict[str, list[str]] = {}
        self._aktion = self._wahl = ""
        self.feed(seite)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "fieldset":
            self._aktion = a.get("data-aktion", "")
        elif self._aktion and tag in ("input", "select", "textarea"):
            self.felder.setdefault(self._aktion, {})[a["name"]] = (tag, a.get("type", "text"), "required" in a)
            self._wahl = f"{self._aktion}.{a['name']}" if tag == "select" else ""
        elif self._wahl and tag == "option":
            self.optionen.setdefault(self._wahl, []).append(a.get("value"))

    def handle_endtag(self, tag):
        if tag == "fieldset":
            self._aktion = ""
        elif tag == "select":
            self._wahl = ""


WERTE = {"betrag": "1.190,00", "satz": "2", "waehrung": "CHF", "datum": "2026-12-05", "tage": "10", "zieltage": "30", "nummer": "RE-7", "faellig": "2026-12-19", "frist": "2027-01-15", "land": "AT", "punkte": "Die Summe geht nicht auf\nDas Datum fehlt"}


@pytest.mark.parametrize("aktion,pflicht,wahlweise", [
    ("skonto", {"betrag", "satz", "waehrung", "datum", "tage"}, {"zieltage"}),
    ("zahlungserinnerung", {"nummer", "datum", "betrag", "waehrung", "frist"}, {"faellig"}),
    ("rueckfrage", {"nummer", "punkte", "land"}, {"datum"}),
])
def test_die_felder_der_seite_passen_zu_skonto_und_schreiben(aktion, pflicht, wahlweise):
    seite = SEITE.read_text(encoding="utf-8")
    felder = Formular(seite).felder[aktion]
    assert f'<option value="{aktion}">' in seite and {n for n, f in felder.items() if f[2]} == pflicht and set(felder) == pflicht | wahlweise
    assert all(f[1] == "date" for n, f in felder.items() if n in ("datum", "faellig", "frist")) and ("punkte" not in felder or felder["punkte"][0] == "textarea")
    for namen in (pflicht, pflicht | wahlweise):  # was die Seite ohne Einwand abschickt, nimmt das Programm an
        assert f(aktion, **{n: WERTE[n] if n in namen else "" for n in felder})
    block = seite[seite.index(f'data-aktion="{aktion}"'):].split("</fieldset>")[0]
    assert block.count("(optional)") == len(wahlweise)


def test_die_waehrung_der_erinnerung_laesst_sich_offen_vorbelegen():
    """Eine PDF-Karte nennt oft keine Währung; dann darf nicht still EUR im Schreiben stehen."""
    assert Formular(SEITE.read_text(encoding="utf-8")).optionen["zahlungserinnerung.waehrung"] == ["", "EUR", "CHF"]


def test_die_karte_bietet_schreiben_an_und_schickt_nichts_selbst_ab():
    seite = SEITE.read_text(encoding="utf-8")
    assert "Rückfrage schreiben" in seite and "Zahlungserinnerung schreiben" in seite
    vorbelegen = seite[seite.index("function schreibenVorbelegen("):].split("\n}\n")[0]
    assert not re.search(r"fetch|submit|\.click\(", vorbelegen)


def test_kopiert_wird_beim_skonto_der_satz_fuer_die_rechnung_und_beim_schreiben_der_ganze_brief():
    """Die Seite trennt an diesen Worten; ändert sie das Programm, kopierte der Knopf still die Rechnung mit."""
    marke = "Text zum Kopieren: "
    assert f'd.text.split("{marke}").pop()' in SEITE.read_text(encoding="utf-8")
    texte = {a: f(a, **WERTE) for a in ("skonto", "zahlungserinnerung", "rueckfrage")}
    assert texte["skonto"].split(marke)[-1].startswith("Bei Zahlung bis zum ") and all(marke not in texte[a] and texte[a].startswith("Betreff: ") for a in ("zahlungserinnerung", "rueckfrage"))
