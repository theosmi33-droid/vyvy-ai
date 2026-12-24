"""Quellenpflicht für Rechts-, Steuer- und Fristenauskünfte in DE, AT und CH (vyvy_core/quellenpflicht.py, core/rechtsthemen.json, core/rechtsbestand.json): mit belegter, datierter Quelle eine Antwort mit Quelle
und Stand, ohne Quelle eine ehrliche Ablehnung, und das Modell wird dafür nicht einmal gefragt. Fragen nach dem Inhalt eines eigenen Dokuments sind keine Rechtsauskunft und gehen durch."""

import json
import re
import threading
from pathlib import Path

import pytest

from tests.test_vyvy_bueroweg import Skript
from tests.test_vyvy_dienst import rufe
from vyvy_core import angaben as A
from vyvy_core import dienst as DI
from vyvy_core import quellenpflicht as Q
from vyvy_core import suche
from vyvy_core.llm import LlamaServer

ROOT = Path(__file__).resolve().parent.parent


def pruefe(frage: str, land: str = ""):
    return Q.pruefe(frage, land or suche.rechtsraum(frage))


# ---------------------------------------------------------------- Daten
def test_jeder_eintrag_des_bestands_hat_land_quelle_und_einen_tag_der_lesung():
    eintraege = json.loads((ROOT / "core" / "rechtsbestand.json").read_text(encoding="utf-8"))["eintraege"]
    assert len(eintraege) >= 24
    for e in eintraege:
        assert e["land"] in ("DE", "AT", "CH", "") and e["quelle"].strip() and e["text"].strip() and e["id"], e["id"]
        assert re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", Q.stand_von(e["quelle"])), f"{e['id']}: der Tag der Lesung steht nicht in der Quelle"


def test_die_themenliste_ist_gueltig_und_jedes_thema_hat_woerter():
    d = Q._daten()
    assert len(d["_themen"]) >= 8 and len(d["_eigene"]) >= 2
    assert all(woerter for _, woerter, _ in d["_themen"])


def test_der_stand_ist_der_tag_der_lesung_nicht_das_datum_der_fassung():
    assert Q.stand_von("Art. 10 Abs. 2 MWSTG, Fedlex Stand 01.01.2025, gelesen 18.12.2026") == "18.12.2026"
    assert Q.stand_von("ohne Datum", "20.12.2026") == "20.12.2026"


# ---------------------------------------------------------------- belegt: Deutschland, Österreich, Schweiz
@pytest.mark.parametrize("frage,eintrag,land", [
    ("Wie lang ist die gesetzliche Kündigungsfrist für einen Angestellten in Deutschland nach der Probezeit?", "de-kuendigung-arbeit", "DE"),
    ("Gilt für Kleinunternehmer in Österreich gesetzlich eine Steuerbefreiung?", "at-kleinunternehmer", "AT"),
    ("Ab welchem Umsatz ist man in der Schweiz gesetzlich mehrwertsteuerpflichtig?", "ch-mwst-grenze", "CH"),
])
def test_mit_quelle_im_bestand_ist_die_anfrage_beantwortbar_und_traegt_quelle_und_stand(frage, eintrag, land):
    p = pruefe(frage)
    assert p.pflichtig and not p.fehlt and p.land == land
    assert [q.id for q in p.quellen] == [eintrag] and all(q.land == land and re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", q.stand) for q in p.quellen)
    zeile = Q.fusszeile(Q.fuer_antwort(p))
    assert zeile.startswith("Quelle: ") and re.search(r"\(Stand (?:18|24)\.12\.2026\)", zeile) and "gelesen" not in zeile


@pytest.mark.parametrize("frage,eintrag,land,wort", [
    ("Wie lange ist die Verjährungsfrist für Forderungen in Deutschland?", "de-verjaehrung", "DE", "drei Jahre"),
    ("Wie lange gilt die Gewährleistung beim Kauf in Deutschland?", "de-gewaehrleistung", "DE", "zwei Jahre"),
    ("Wie lang ist die Widerrufsfrist in Deutschland?", "de-widerruf", "DE", "14 Tage"),
    ("Wie lange ist die Gewährleistungsfrist in Österreich?", "at-gewaehrleistung", "AT", "drei Jahre"),
    ("Wie lange ist die Verjährungsfrist für Forderungen in der Schweiz?", "ch-verjaehrung", "CH", "zehn Jahre"),
    ("Wie lange gilt die Gewährleistung beim Kauf in der Schweiz?", "ch-gewaehrleistung", "CH", "zwei Jahre"),
    ("Welche Kündigungsfrist gilt in der Schweiz für einen Angestellten nach der Probezeit?", "ch-kuendigung-arbeit", "CH", "zwei Monate"),
    ("Wie lange gilt die Entgeltfortzahlung bei Krankheit in Deutschland?", "de-entgeltfortzahlung", "DE", "sechs Wochen"),
    ("Wann verjährt ein Schadenersatzanspruch in Österreich?", "at-schadenersatz-verjaehrung", "AT", "drei Jahre"),
])
def test_die_am_20_12_2026_gelesenen_quellen_beantworten_ihr_thema_mit_stand(frage, eintrag, land, wort):
    p = pruefe(frage)
    assert not p.fehlt and [q.id for q in p.quellen] == [eintrag] and p.quellen[0].land == land
    assert p.quellen[0].stand == "20.12.2026" and wort in p.quellen[0].text
    assert "(Stand 20.12.2026)" in Q.fusszeile(Q.fuer_antwort(p))


def test_rechnungsangaben_nennen_alle_zehn_pflichtangaben_samt_quelle():
    q = Q.bestand("Welche Pflichtangaben muss eine Rechnung haben?", "DE")
    assert [x.id for x in q] == ["de-rechnungsangaben"] and q[0].stand == "20.12.2026"
    for wort in ("Anschrift", "Steuernummer", "Ausstellungsdatum", "fortlaufende Rechnungsnummer", "Zeitpunkt", "Steuerbetrag", "Aufbewahrungspflicht", "Gutschrift"):
        assert wort in q[0].text


# ---------------------------------------------------------------- fehlende Quelle: ehrliche Ablehnung
@pytest.mark.parametrize("frage,land,amtlich", [
    ("Wie lange ist die Verjährungsfrist für Forderungen in Österreich?", "AT", "ris.bka.gv.at"),
    ("Gilt die gesetzliche Kündigungsfrist von vier Wochen auch in Österreich?", "AT", "ris.bka.gv.at"),  # der Bestand kennt nur die deutsche Regel: für Österreich gibt es keine Quelle
    ("Wie hoch ist der Mindestlohn in Deutschland?", "DE", "gesetze-im-internet.de"),
    ("Was besagt § 626 BGB?", "", "gesetze-im-internet.de"),
    ("Wie hoch ist der Mindestlohn in der Schweiz?", "CH", "fedlex.admin.ch"),  # kein Bundesmindestlohn im Bestand
    ("Gibt es in Österreich ein Widerrufsrecht für Verbraucher?", "AT", "ris.bka.gv.at"),  # der Bestand kennt nur die deutsche Regel
    ("Wie lange verjähren Mietforderungen in Österreich?", "AT", "ris.bka.gv.at"),  # § 1489 ABGB gilt für Schadenersatz, nicht für Forderungen allgemein
    ("Bis wann muss ich die Umsatzsteuervoranmeldung abgeben?", "", "gesetze-im-internet.de"),
])
def test_ohne_quelle_im_bestand_wird_abgelehnt_und_der_weg_zur_amtlichen_fassung_genannt(frage, land, amtlich):
    p = pruefe(frage)
    assert p.fehlt and p.land == land
    text = Q.ablehnung(p)
    assert amtlich in text and "keine geprüfte, datierte Quelle" in text and "Gedächtnis des Sprachmodells" in text


@pytest.mark.parametrize("frage", [
    "Welche Kündigungsfrist steht im Vertrag mit Müller?",
    "Schreibe eine Mail an Herrn Meier wegen der Gewährleistung laut unserem Vertrag",
    "Wann läuft die Frist in Rechnung R-1003 ab?",
    "Was sagt das Angebot zu Gewährleistung?",  # research/reality_lab L19-006
    "Wo steht etwas zum Thema Gewährleistung?",  # L19-016
    "äh Wo steht etwas zum Thema Gewährleistung ja",  # L19-039
    "Rechne 980 Euro plus 19 Prozent Umsatzsteuer, was kostet das brutto?",
    "Wie wird das Wetter morgen?",
    "Fasse das Protokoll zusammen.",
    "Welche Termine habe ich am Montag?",
])
def test_fragen_zu_eigenen_dokumenten_rechnungen_und_alltag_sind_keine_rechtsauskunft(frage):
    assert not pruefe(frage).pflichtig


def test_nennt_die_anfrage_das_gesetz_ausdruecklich_gilt_sie_auch_mit_dokumentwort_als_rechtsfrage():
    assert pruefe("Was sagt § 438 BGB zur Gewährleistung, die in unserem Vertrag steht?").pflichtig
    assert pruefe("Wie lange ist die gesetzliche Verjährungsfrist, unabhängig vom Vertrag mit Müller?").pflichtig


def test_eine_nachfrage_gehoert_zum_thema_davor():
    p = Q.pruefe("Und in Österreich?", "AT", "Wie lange ist die Verjährungsfrist für Forderungen in Deutschland?")
    assert p.fehlt and p.thema == "verjaehrung"
    assert not Q.pruefe("Und in Österreich?", "AT", "Wie wird das Wetter morgen?").pflichtig
    assert not Q.pruefe("Schreibe mir bitte einen ausführlichen Brief an Herrn Meier wegen der Mitarbeiterbesprechung", "", "Verjährungsfrist Deutschland").pflichtig  # eine lange neue Anfrage zählt für sich


def test_die_umsatzsteuersaetze_bleiben_der_beantwortete_weg_und_werden_nicht_abgelehnt():
    for land in A.UMSATZSTEUER:
        assert not pruefe(f"Wie hoch ist der Umsatzsteuersatz in {A.UMSATZSTEUER[land][0]}?").fehlt


# ---------------------------------------------------------------- im Dienst: das Modell wird nicht gefragt, die Antwort trägt die Quelle
@pytest.fixture()
def dienst(tmp_path):
    modell = Skript([{"aktion": "antwort", "args": [], "art": "wissen", "text": "Die Kündigungsfrist beträgt nach der Probezeit grundsätzlich vier Wochen zum 15. oder zum Monatsende."}])
    anfragen = []
    handler = modell.httpd.RequestHandlerClass
    original = handler.do_POST

    def zaehle(self):
        anfragen.append(self.path)
        return original(self)

    handler.do_POST = zaehle
    d = DI.Dienst(LlamaServer(modell.url, timeout=20), tmp_path / "daten", rate_je_minute=600, stoss=50)
    httpd = DI.baue(d, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", anfragen
    httpd.shutdown()
    httpd.server_close()
    modell.httpd.shutdown()


def frage(url: str, text: str):
    s = rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
    code, d, _ = rufe(url, "/v1/antwort", "POST", {"frage": text}, {"X-Vyvy-Sitzung": s})
    rufe(url, "/v1/sitzung", "DELETE", kopf={"X-Vyvy-Sitzung": s})
    return code, d


def modellaufrufe(anfragen) -> int:
    return sum(1 for a in anfragen if a == "/v1/chat/completions")


def test_ohne_quelle_antwortet_der_dienst_mit_der_ablehnung_und_fragt_das_modell_nicht(dienst):
    url, anfragen = dienst
    code, d = frage(url, "Wie lange ist die Verjährungsfrist für Forderungen in Österreich?")
    assert code == 200 and d["status"] == "refused" and "ris.bka.gv.at" in d["text"] and d["rechtsquellen"] == []
    assert modellaufrufe(anfragen) == 0


def test_mit_quelle_traegt_die_antwort_quelle_und_stand_im_text_und_als_feld(dienst):
    url, anfragen = dienst
    code, d = frage(url, "Wie lang ist die gesetzliche Kündigungsfrist für einen Angestellten in Deutschland nach der Probezeit?")
    assert code == 200 and d["status"] == "answered" and modellaufrufe(anfragen) >= 1
    assert [q["id"] for q in d["rechtsquellen"]] == ["de-kuendigung-arbeit"] and d["rechtsquellen"][0]["stand"] == "24.12.2026"
    assert d["text"].startswith("Geprüfter Wortlaut") and "§ 622 BGB" in d["text"].split("Einordnung der KI")[0] and "Stand 24.12.2026" in d["text"]  # seit 23.12.2026 vor der Antwort des Modells


def test_eine_frage_zum_eigenen_vertrag_geht_an_das_modell_ohne_quellenzeile(dienst):
    url, anfragen = dienst
    code, d = frage(url, "Welche Kündigungsfrist steht im Vertrag mit Müller?")
    assert code == 200 and modellaufrufe(anfragen) >= 1 and "Quelle:" not in d["text"]


def test_rechnungen_werden_acht_jahre_aufbewahrt_und_die_ao_fristen_bleiben_daneben_stehen():
    ids = [q.id for q in Q.bestand("Wie lange muss ich Rechnungen aufbewahren?", "DE")]
    assert ids == ["de-aufbewahrung", "de-rechnungsaufbewahrung"]
    assert "acht Jahre" in Q.bestand("Wie lange muss ich Rechnungen aufbewahren?", "DE")[1].text


# ---------------------------------------------------------------- nur das Recht des genannten Landes (23.12.2026: „bin angestellte in wien“ bekam § 622 BGB und das Schweizer OR)
@pytest.mark.parametrize("frage,land,eintraege", [
    ("ich bin in graz angestellt und will kündigen, welche frist hab ich?", "AT", ["at-kuendigung-arbeit"]), ("Komme aus zürich, wie kündige ich als Angestellter?", "CH", ["ch-kuendigung-arbeit"]),
    ("Wir sitzen in Klagenfurt: Welche Kündigungsfrist gilt für unsere Arbeitnehmerin?", "AT", ["at-kuendigung-arbeit"])])
def test_ein_ort_nennt_das_land_auch_klein_geschrieben(frage, land, eintraege):
    assert suche.rechtsraum(frage) == land and [q.id for q in Q.bestand(frage, land)] == eintraege


def test_klein_geschriebene_ortsnamen_ohne_in_oder_aus_nennen_kein_land():
    assert suche.rechtsraum("der wels ist ein fisch, der kiel gehört zum schiff") == "" and suche.rechtsraum("in wien und in berlin") == ""


def test_das_land_aus_der_frage_davor_gilt_weiter():
    davor, danach = "bin angestellte in wien und will kündigen", "und wenn der arbeitgeber die kündigung ausspricht?"
    assert [e["id"] for e in A.rechtseintraege(f"{davor}\n{danach}")] == ["at-kuendigung-arbeit"] == [q.id for q in Q.pruefe(danach, "", davor).quellen]
    assert Q.pruefe(danach, "", davor).land == "AT" and {e["land"] for e in A.rechtseintraege("Kündigungsfrist für Angestellte")} == {"DE", "AT", "CH"}


@pytest.mark.parametrize("davor", ["Schreib unserem Kunden Huber in Zürich, dass die Lieferung kommt.", "Ich fahre nach Wien.", "Schreib dem Kunden in Zürich, dass wir den Wartungsvertrag kündigen.", "Die Rechnung lautet auf 500 CHF."])
def test_ein_land_aus_einem_anderen_thema_zaehlt_nicht(davor):
    frage = "Welche Kündigungsfrist gilt für Arbeitnehmer?"
    assert {e["land"] for e in A.rechtseintraege(f"{davor}\n{frage}")} == {"DE", "AT", "CH"} and Q.pruefe(frage, "", davor).land == ""


def test_auch_ein_mitarbeiter_in_wien_bekommt_oesterreichisches_recht():
    assert [e["id"] for e in A.rechtseintraege("Unser Mitarbeiter in Wien kündigt, welche Frist gilt?")] == ["at-kuendigung-arbeit"]


def test_der_eigene_ort_gilt_fuer_die_rechtsfrage_danach():
    assert [e["id"] for e in A.rechtseintraege("Ich bin Angestellte in Wien.\nWie lange ist die Kündigungsfrist für Angestellte?")] == ["at-kuendigung-arbeit"]


@pytest.mark.parametrize("frage,land", [("mitarbeiterin bei uns in chur (CH), können wir ihr kündigen?", "CH"), ("Firma in AT, Mitarbeiter kündigt, welche Frist?", "AT"), ("unser lager (DE), arbeiter kündigt", "DE"), ("Variante (A) oder (D), der Mitarbeiter kündigt", ""), ("Position A oder D, der Mitarbeiter kündigt", "")])
def test_das_laenderkuerzel_nennt_das_land(frage, land):
    assert suche.rechtsraum(frage) == land


def test_eine_ankuendigung_ist_keine_kuendigung():
    assert A.rechtseintraege("Schreib eine Mail, die die Rechnung an unsere Mitarbeiter ankündigt.") == [] and A.rechtseintraege("Mitarbeiter in Wien kündigt")


@pytest.mark.parametrize("frage, land, gruppe", [
    ("Welche Kündigungsfrist gilt für Auszubildende in Deutschland?", "DE", "Jugendliche"),
    ("Welche Kündigungsfrist gilt für unsere schwangere Mitarbeiterin in Deutschland?", "DE", "Schwangere"),
    ("Wie lange dürfen unsere LKW-Fahrer in Deutschland am Tag arbeiten?", "DE", "Fahrpersonal"),
])
def test_eine_personengruppe_mit_eigenen_vorschriften_bekommt_nie_die_allgemeine_regel(frage, land, gruppe):
    """Live am 24.12.2026: „maximal 12 Stunden“ für Lehrlinge unter 18, mit echter Quelle, die für sie nicht gilt."""
    p = Q.pruefe(frage, land)
    assert p.fehlt and gruppe in p.gruppe and gruppe in Q.ablehnung(p) and "Stunden" not in Q.ablehnung(p)
    assert not A.rechtsquellen(frage, land)


@pytest.mark.parametrize("frage, land", [
    ("Wie viele Stunden dürfen unsere Mitarbeiter in Salzburg maximal am Tag arbeiten?", "AT"),
    ("Welche Kündigungsfrist gilt für eine Mitarbeiterin im dritten Dienstjahr in Winterthur?", "CH"),
])
def test_ohne_besondere_gruppe_bleibt_die_quelle(frage, land):
    assert Q.pruefe(frage, land).quellen and not Q.pruefe(frage, land).gruppe


def test_ein_schreiben_an_lehrlinge_ist_keine_rechtsfrage():
    p = Q.pruefe("Schreib unseren Lehrlingen eine Mail, dass die Arbeitszeit am Freitag um 14 Uhr endet und sie die Stunden eintragen sollen", "AT")
    assert not p.fehlt


@pytest.mark.parametrize("frage, eintrag, muss, nie", [
    ("wie viele stunden dürfen unsere lehrlinge unter 18 in salzburg maximal am tag arbeiten", "at-jugend-arbeitszeit", "8 Stunden täglich", "12 Stunden"),
    ("Wie viele Stunden darf unser 17-jähriger Azubi in Kassel am Tag höchstens arbeiten?", "de-jugend-arbeitszeit", "8 Stunden täglich", "10 Stunden"),
    ("Wie lange dürfen Jugendliche in Winterthur pro Tag arbeiten?", "ch-jugend-arbeitszeit", "9 Stunden täglich", "45 Stunden"),
])
def test_jugendliche_bekommen_ihre_eigene_vorschrift(frage, eintrag, muss, nie):
    land = {"at": "AT", "de": "DE", "ch": "CH"}[eintrag[:2]]
    p = Q.pruefe(frage, land)
    assert [q.id for q in p.quellen] == [eintrag] and muss in p.quellen[0].text and nie not in p.quellen[0].text
    assert Q.pruefe("Wie viele Stunden dürfen unsere Mitarbeiter maximal am Tag arbeiten?", land).quellen[0].id == f"{eintrag[:2]}-arbeitszeit"


def test_eine_regelfrage_ohne_thema_und_quelle_wird_nicht_aus_dem_gedaechtnis_beantwortet():
    p = Q.pruefe("Welche Kündigungsfrist gilt für Handelsvertreter in Österreich?", "AT")
    assert p.fehlt and "keine geprüfte" in Q.ablehnung(p)
    assert not Q.pruefe("Bis zu welchem Tag müssen wir spätestens kündigen, damit er Ende 2027 ausläuft?", "DE").fehlt
    assert not Q.pruefe("Welche Kündigungsfrist gilt bei Huber & Co?", "DE").fehlt  # der eigene Vertrag mit dieser Firma
    assert not Q.pruefe("Welche Kündigungsfrist steht in unserem Vertrag mit der Reinigung?", "DE").fehlt


@pytest.mark.parametrize("frage, land, eintrag, zahl", [
    ("azubi zum fachinformatiker in rostock, chef will 6 monate probezeit in den vertrag schreiben, geht das?", "DE", "de-ausbildung-probezeit", "vier Monate"),
    ("kollegin in kassel ist schwerbehindert, wieviel zusatzurlaub steht ihr zu?", "DE", "de-schwerbehindert-urlaub", "fünf Arbeitstage"),
    ("ab wann dürfen wir rechnungen von 2021 in trier schreddern?", "DE", "de-aufbewahrung", "8 Jahre"),
    ("wie lange müssen wir die unterlagen zum grundstück in st. pölten aufheben?", "AT", "at-aufbewahrung", "22 Jahren"),
    ("bis zu welchem betrag reicht bei uns in wels eine kleinbetragsrechnung?", "AT", "at-kleinbetragsrechnung", "400 Euro"),
    ("wie viele wochen ferien hat eine 18-jährige angestellte in chur mindestens?", "CH", "ch-ferien", "fünf Wochen"),
    ("welcher mwst-satz gehört auf eine hotelrechnung in luzern?", "CH", "ch-mwst-saetze", "3,8 Prozent"),
    ("wie lange pause müssen unsere leute in biel bei 9,5 stunden machen?", "CH", "ch-arbeitszeit", "eine Stunde"),
])
def test_alltagsfragen_finden_die_vorschrift_des_richtigen_landes(frage, land, eintrag, zahl):
    """Blindsatz vom 24.12.2026: Nur 9 von 18 Rechtsfragen wurden erkannt, der Rest kam aus dem Gedächtnis."""
    assert suche.rechtsraum(frage) == land
    p = Q.pruefe(frage, land)
    assert [q.id for q in p.quellen] == [eintrag] and zahl in p.quellen[0].text


@pytest.mark.parametrize("frage", ["wie lang ist die karenz in graz höchstens?", "welche abfindung steht einem mitarbeiter in köln zu?", "darf ein mitarbeiter in olten überstunden verweigern, wie viele muss er machen?"])
def test_ohne_quelle_wird_eine_rechtsfrage_abgelehnt(frage):
    assert Q.pruefe(frage, suche.rechtsraum(frage)).fehlt


@pytest.mark.parametrize("frage", [
    "wie viel urlaub habe ich noch?", "wann ist der urlaub von frau kern im kalender eingetragen?", "schreib herrn beck, dass wir die pause verlängern müssen",
    "bis wann muss die kündigung da sein?\n\n„Obstkorb-Abo in Köln, Kündigung sechs Wochen vor Ablauf.“", "wie hoch ist der skonto bei 3 prozent von 2.480 euro?",
])
def test_eigene_daten_schreiben_und_rechnungen_sind_keine_rechtsfragen(frage):
    assert not Q.pruefe(frage, suche.rechtsraum(frage)).fehlt


def test_saetze_mit_unbelegten_zahlen_fallen_aus_der_einordnung():
    q = [{"id": "de-verzugszinsen", "quelle": "§ 288 BGB", "stand": "18.12.2026"}]
    t = "Sie können 9 Prozentpunkte über dem Basiszinssatz verlangen. Da der Basiszinssatz aktuell bei -0,50 % liegt, sind es 8,50 %."
    assert Q.nur_belegt(t, q, "welchen zinssatz können wir verlangen?") == "Sie können 9 Prozentpunkte über dem Basiszinssatz verlangen."


def test_ein_selbst_genannter_steuersatz_wird_nicht_von_der_quelle_ueberschrieben():
    """Lauf 51532594098, v2c: Verlangt waren 7,7 Prozent, mit der Quelle daneben stand im Schreiben ein Betrag mit 8,1 Prozent."""
    for frage in ("Ich brauche eine Offerte über vier Positionen zu je 90 Franken netto, dazu 7,7 Prozent MWST. Wie hoch ist der Gesamtbetrag brutto?", "Ein Tisch kostet 520 Franken netto. Was kostet er brutto bei 7,7 Prozent MWST?"):
        assert not A.rechtseintraege(frage, "CH")
    assert [e["id"] for e in A.rechtseintraege("welcher mwst-satz gilt für ein hotel in luzern?", "CH")] == ["ch-mwst-saetze"]
