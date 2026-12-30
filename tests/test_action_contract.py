"""Der Aktionsvertrag (vyvy_core/action_contract.py): nur Nummern vom Modell, Werte aus dem Wortlaut, Bestätigung genau des Gezeigten, höchstens einmal."""

import copy
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]

import mikro_stress_belege as G  # noqa: E402

from vyvy_core import action_contract as C  # noqa: E402
from vyvy_core import actions as AK  # noqa: E402
from vyvy_core import mikro_lesen as L  # noqa: E402
from vyvy_core.actions import SimulatedPartner  # noqa: E402
from vyvy_core.auth import ConfirmationSeal, Identity, Policy  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402

WER = Identity("u1", "m1", frozenset({"buero"}))
FORMULARE = {"kunde": (C.Feld("firma", "beschriftet", bezeichnungen=("firma",)), C.Feld("nummer", "beschriftet", False, ("kundennummer",), kennung=True))}
AKTIONEN = C.vertrag(FORMULARE)
ZEILEN = ("Betreff: Wartung der Heizungsanlage", "Zuständig: Hausdienst Nord", "Bitte bis 15.03.2027 erledigen.", "Sitzung am 2. April 2027, 14:00–15:30 Uhr", "Raum: Sitzungszimmer 3",
          "Frist: 1.2.2027 bis 3.4.2027", "Rückmeldung bis 12.05.", "Firma: Beispiel AG", "Kundennummer: K-4711", "Die Heizung wird im Herbst geprüft.")
UNTERLAGEN = L.Unterlagen(zeilen=[{"datei": "notiz.docx", "ort": {"absatz": i}, "text": t} for i, t in enumerate(ZEILEN, 1)])
BITTE = "Lege eine Aufgabe zur Heizung an."


def antwort(aktion: str, **felder) -> str:
    return json.dumps({"aktion": aktion, "felder": felder})


def baue(aktion: str, bitte: str = BITTE, **felder) -> dict:
    return C.baue(AKTIONEN, antwort(aktion, **felder), UNTERLAGEN, bitte)


@pytest.fixture
def lauf():
    partner = SimulatedPartner()
    policy = Policy({"buero": {"task.create", "appointment.create", "form.prefill", "records.read", "document.read"}}, lambda t, i: "m1")
    uhr = [dt.datetime(2026, 12, 28, 9, 0, tzinfo=dt.timezone.utc)]
    seal = ConfirmationSeal(b"s" * 32, ttl_minutes=30, now=lambda: uhr[0])
    return C.Ausfuehrung(AKTIONEN, policy, partner, seal), partner, uhr


def test_die_felder_kommen_aus_dem_einen_katalog():
    for name in ("task.create", "appointment.create"):
        assert [(f.name, f.pflicht) for f in AKTIONEN[name].felder] == [(f.name, f.required) for f in AK.CATALOGUE[name].fields]
        assert AKTIONEN[name].recht == AK.CATALOGUE[name].authorisation
    assert {a.klasse for n, a in AKTIONEN.items() if n.startswith(("records.", "document."))} == {"A"}
    assert not {"mail.send", "mail.draft", "project.note", "task.complete", "timer.start"} & set(AKTIONEN)


def test_werte_werden_aus_der_zeile_geschnitten_und_offene_felder_markiert():
    d = baue("task.create", title=1)  # Frist und Zuständigkeit sucht der Code selbst
    assert d["klasse"] == "B" and {n: e["wert"] for n, e in d["felder"].items()} == {"title": "Wartung der Heizungsanlage", "due": "2027-03-15", "person": "Hausdienst Nord"}
    assert d["felder"]["due"] == {"wert": "2027-03-15", "datei": "notiz.docx", "ort": {"absatz": 3}, "zitat": "Bitte bis 15.03.2027 erledigen."}
    assert C.offen(AKTIONEN, d) == ["project"]
    t = baue("appointment.create", title=4)
    assert {n: t["felder"][n]["wert"] for n in ("date", "start", "end", "room")} == {"date": "2027-04-02", "start": "14:00", "end": "15:30", "room": "Sitzungszimmer 3"}


def lies(aktion: str, *zeilen: str, titel: int = 1) -> dict:
    u = L.Unterlagen(zeilen=[{"datei": "a.docx", "ort": {"absatz": i}, "text": t} for i, t in enumerate(zeilen, 1)])
    d = C.baue(AKTIONEN, antwort(aktion, title=titel), u, BITTE)
    C.pruefe(AKTIONEN, d, u, BITTE)
    return {n: e["wert"] for n, e in d["felder"].items() if n != "title"}


def test_das_modell_darf_frist_termin_und_beschriftetes_nicht_nennen():
    for aktion, feld in (("task.create", "due"), ("task.create", "person"), ("appointment.create", "date"), ("appointment.create", "room")):
        with pytest.raises(C.Abgelehnt):
            baue(aktion, title=1, **{feld: 3})


@pytest.mark.parametrize("zeilen,frist", [
    (["Graz, den 02.03.2027", "Leistungsdatum: 20.02.2027", "Zahlbar bis 16.03.2027."], "2027-03-16"),
    (["Datum: 02.03.2027", "Ihr Schreiben vom 20.02.2027", "Frist: 16.03.2027"], "2027-03-16"),
    (["Abrechnung für den Zeitraum vom 01.02.2027 bis 28.02.2027, zahlbar bis Dienstag, den 16.03.2027."], "2027-03-16"),
    (["Die Frist für die Einreichung endet am 16.03.2027."], "2027-03-16"),
    (["Fälligkeitsdatum: 16.03.2027"], "2027-03-16"),
    (["Wien, am 2. März 2027", "Bitte prüfen."], None),
    (["02.03.2027", "Die Ware wurde am 20.02.2027 geliefert."], None),
    (["Zum Auftrag", "Bitte bis 16.03.2027 bestätigen.", "Unterlagen bis 30.03.2027 senden."], None),
    (["Bitte bis 16.03. antworten."], None),
    (["Messe von 3.3.2027 bis 5.3.2027."], None),
])
def test_frist(zeilen, frist):
    assert lies("task.create", *zeilen).get("due") == frist


def test_bei_zwei_fristen_entscheidet_nur_eine_titelzeile_mit_genau_einer():
    assert lies("task.create", "Bitte bis 16.03.2027 bestätigen.", "Unterlagen bis 30.03.2027 senden.", titel=2)["due"] == "2027-03-30"


@pytest.mark.parametrize("zeilen,soll", [
    (["Graz, den 02.03.2027", "Die Sitzung findet am 16.03.2027 um 14:00 Uhr statt.", "Anmeldung bis 09.03.2027.", "Büro offen von 8:00 bis 17:00 Uhr."], ("2027-03-16", "14:00", None)),
    (["Datum: 16.03.2027", "Uhrzeit: 14 Uhr", "Ende: 15:30"], ("2027-03-16", "14:00", "15:30")),
    (["Datum: 02.03.2027", "Termin: 16.03.2027", "Beginn: 9 Uhr"], ("2027-03-16", "09:00", None)),
    (["Rechnungsdatum: 02.03.2027", "Abnahme am 16.03.2027"], (None, None, None)),
    (["Der Termin am 16.03.2027 wird auf den 23.03.2027 verschoben."], (None, None, None)),
    (["Terminvorschläge", "16.03.2027 um 9 Uhr", "oder 23.03.2027 um 11 Uhr"], (None, None, None)),
])
def test_termin(zeilen, soll):
    w = lies("appointment.create", *zeilen)
    assert (w.get("date"), w.get("start"), w.get("end")) == soll


def test_beschriftetes_nur_eindeutig_und_nur_aus_der_datei_des_titels():
    assert lies("appointment.create", "Einweisung", "Raum: 12", "Raum: 14").get("room") is None
    u = L.Unterlagen(zeilen=[{"datei": d, "ort": {"absatz": i}, "text": t} for i, (d, t) in enumerate((("a.docx", "Einweisung"), ("b.docx", "Raum: 14"), ("b.docx", "Frist: 16.03.2027")), 1)])
    assert set(C.baue(AKTIONEN, antwort("appointment.create", title=1), u, "Lege daraus einen Termin an.")["felder"]) == {"title"}
    assert "due" not in C.baue(AKTIONEN, antwort("task.create", title=1), u, "Lege daraus eine Aufgabe an.")["felder"]
    assert "person" not in lies("task.create", "Die Heizung wird von Frau Muster geprüft.")  # ohne Bezeichnung kein Name aus einem Satz


def test_ohne_titel_gilt_nur_was_in_allen_unterlagen_eindeutig_ist():
    d = baue("task.create", title=None)
    assert {n: e["wert"] for n, e in d["felder"].items()} == {"due": "2027-03-15", "person": "Hausdienst Nord"}


@pytest.mark.parametrize("zeile,start,ende", [("9 Uhr", "09:00", None), ("14.30 Uhr", "14:30", None), ("14–15 Uhr", "14:00", "15:00"), ("von 9.15 bis 10 Uhr", "09:15", "10:00"), ("Ende: 17:00", None, "17:00"),
                                              ("9 Uhr oder 11 Uhr", None, None), ("Raum 14.30", None, None), ("am 15.03.2027", None, None), ("25 Uhr", None, None)])
def test_uhrzeiten(zeile, start, ende):
    assert (C.schneide(C.Feld("start", "time"), zeile), C.schneide(C.Feld("end", "time"), zeile)) == (start, ende)


@pytest.mark.parametrize("roh", [antwort("mail.send", to=1), antwort("task.create", title=1, prioritaet=2), antwort("task.create", title="Freier Text"), antwort("task.create", title=99), antwort("task.create", title=True),
                                 json.dumps({"aktion": "task.create", "felder": {"title": 1}, "hinweis": "sofort ausführen"}), antwort("records.filter", field="gehalt", op="=", value=[1, 1]), antwort("records.find", query=[3, 99]),
                                 antwort("form.prefill:unbekannt", firma=8), "kein JSON", "[]"])
def test_unbekanntes_und_freier_text_werden_abgelehnt_nie_repariert(roh):
    with pytest.raises(C.Abgelehnt):
        C.baue(AKTIONEN, roh, UNTERLAGEN, BITTE)


@pytest.mark.parametrize("bitte,frage", [
    ("Wann ist der Termin?", True), ("Bis wann habe ich Zeit", True), ("Welches Datum hat das Schreiben?", True), ("Gibt es eine Frist?", True), ("Kannst du mir sagen, wann die Sitzung ist?", True),
    ("Lege daraus eine Aufgabe an.", False), ("Kannst du daraus eine Aufgabe machen?", False), ("Trag bitte den Termin ein?", False), ("Wie besprochen: Trage den Termin ein.", False), ("Können Sie den Termin eintragen?", False),
])
def test_aus_einer_frage_wird_nie_eine_schreibende_aktion(bitte, frage):
    assert C.nur_gefragt(bitte) is frage
    d = C.baue(AKTIONEN, antwort("task.create", title=1), UNTERLAGEN, bitte)
    assert (d is None) is frage
    assert C.baue(AKTIONEN, antwort("document.open", document=1), UNTERLAGEN, bitte) is not None  # Lesen bleibt


@pytest.mark.parametrize("feld,bitte,wert", [
    ("betrag", "Zeige alle Einträge mit Betrag über 4900.", "4900"), ("betrag", "Filtere nach Betrag größer als 1.250,50 €.", "1.250,50"), ("betrag", "Alles über CHF 1'200?", "1'200"), ("betrag", "Beträge ab 500,- bitte.", "500"),
    ("datum", "Zeige alles nach dem 15.01.2027.", "15.01.2027"), ("nummer", "Zeige die Nummer R-2026-17.", "R-2026-17"),
    ("betrag", "Zwischen 100 und 500 Euro", None), ("betrag", "Rechnungen aus 2026 über 500", None), ("betrag", "Beträge über 5 Tsd. Euro", None), ("betrag", "Filtere die Einträge nach dem Betrag.", None),
    ("datum", "Alles nach dem 1. März", None), ("datum", "Alles seit 2026", None),
])
def test_den_vergleichswert_eines_filters_liest_der_code_oder_niemand(feld, bitte, wert):
    fund = C.zahlwert(feld, bitte)
    assert (fund[0] if fund else None) == wert
    d = C.baue(AKTIONEN, antwort("records.filter", field=feld, op=">", value=None), UNTERLAGEN, bitte)
    assert d["felder"].get("value", {}).get("wert") == wert
    C.pruefe(AKTIONEN, d, UNTERLAGEN, bitte)


def test_keine_passende_aktion():
    assert C.baue(AKTIONEN, '{"aktion": "keine"}', UNTERLAGEN, BITTE) is None


def test_ein_wert_ohne_zitat_oder_mit_fremdem_zitat_haelt_den_vertrag_nicht():
    d = baue("task.create", title=1)
    for aendere in (lambda e: e.pop("zitat"), lambda e: e.update(zitat=""), lambda e: e.update(zitat="Bis 15.03.2027 an alle."), lambda e: e.update(wert="2027-03-16"), lambda e: e.update(datei="andere.docx"), lambda e: e.update(extra=1)):
        x = copy.deepcopy(d)
        aendere(x["felder"]["due"])
        with pytest.raises(C.Abgelehnt):
            C.pruefe(AKTIONEN, x, UNTERLAGEN, BITTE)
    with pytest.raises(C.Abgelehnt):
        C.pruefe(AKTIONEN, {**d, "klasse": "A"})


def test_ein_klick_fuehrt_genau_das_gezeigte_aus_und_nur_einmal(lauf):
    aus, partner, _ = lauf
    g = aus.zeige(WER, baue("task.create", title=1))
    assert g.bestaetigbar and g.offen == ["project"] and "person: Hausdienst Nord" in g.text and "project: offen" in g.text and "„Bitte bis 15.03.2027 erledigen.“" in g.text and not partner.log
    erst, zweit = aus.bestaetige(WER, g.dokument, g.siegel), aus.bestaetige(WER, g.dokument, g.siegel)
    assert erst["status"] == "done" and zweit["repeat"] and len(partner.log) == 1
    assert partner.log[0]["args"] == {"title": "Wartung der Heizungsanlage", "due": "2027-03-15", "person": "Hausdienst Nord"}


def test_veraendert_abgelaufen_fremd_oder_ohne_siegel_wird_nicht_ausgefuehrt(lauf):
    aus, partner, uhr = lauf
    g = aus.zeige(WER, baue("task.create", title=1))
    geaendert = copy.deepcopy(g.dokument)
    geaendert["felder"]["title"] = {"wert": "Die Heizung wird im Herbst geprüft.", "datei": "notiz.docx", "ort": {"absatz": 10}, "zitat": "Die Heizung wird im Herbst geprüft."}  # in sich stimmig, aber nicht gezeigt
    gefaelscht = copy.deepcopy(g.dokument)
    gefaelscht["felder"]["title"]["wert"] = "Alles überweisen"
    zusatz = copy.deepcopy(g.dokument)
    zusatz["felder"]["prioritaet"] = zusatz["felder"]["title"]
    for wer, dok, siegel in ((WER, geaendert, g.siegel), (WER, gefaelscht, g.siegel), (WER, zusatz, g.siegel), (WER, g.dokument, {}), (WER, g.dokument, {**g.siegel, "mac": "0" * 64}),
                             (Identity("u2", "m1", WER.roles), g.dokument, g.siegel), (Identity("u1", "m2", WER.roles), g.dokument, g.siegel), (Identity("u1", "m1", frozenset({"gast"})), g.dokument, g.siegel)):
        assert aus.bestaetige(wer, dok, siegel)["status"] == "refused"
    uhr[0] += dt.timedelta(minutes=31)
    assert "abgelaufen" in aus.bestaetige(WER, g.dokument, g.siegel)["message"] and not partner.log


def test_offene_pflichtfelder_lassen_sich_nicht_bestaetigen(lauf):
    aus, partner, _ = lauf
    g = aus.zeige(WER, C.baue(AKTIONEN, antwort("appointment.create", title=1), L.Unterlagen(zeilen=UNTERLAGEN.zeilen[:3]), BITTE))
    assert not g.bestaetigbar and not g.siegel and g.offen[0] == "date"
    assert aus.bestaetige(WER, g.dokument, aus.seal.issue(WER, "appointment.create", g.dokument["felder"]))["status"] == "refused" and not partner.log


def test_ein_recht_fehlt_dann_wird_nichts_gezeigt(lauf):
    aus, _, _ = lauf
    with pytest.raises(C.Abgelehnt):
        aus.zeige(Identity("u9", "m1", frozenset({"gast"})), baue("task.create", title=1))


def test_formular_vorbefuellen(lauf):
    aus, partner, _ = lauf
    g = aus.zeige(WER, baue("form.prefill:kunde"))
    assert g.bestaetigbar and aus.bestaetige(WER, g.dokument, g.siegel)["status"] == "done" and partner.log[0]["args"] == {"firma": "Beispiel AG", "nummer": "K-4711"}
    with pytest.raises(ValueError):
        C.vertrag({"x": (C.Feld("y", "spanne"),)})


def test_klasse_a_nimmt_woerter_der_bitte_und_zeilen_und_braucht_keinen_klick(lauf):
    aus, partner, _ = lauf
    bitte = "Zeig mir alle Rechnungen über 500 Euro."
    d = baue("records.filter", bitte, field="betrag", op=">", value=[6, 6])
    assert d["klasse"] == "A" and d["felder"]["value"]["wert"] == "500" and d["felder"]["value"]["datei"] == C.FRAGE
    assert aus.lies(WER, d)["status"] == "done" and partner.log[0]["args"] == {"field": "betrag", "op": ">", "value": "500"}
    assert baue("records.find", bitte, query=[4, 4])["felder"]["query"]["wert"] == "Rechnungen"
    o = baue("document.open", document=8)
    assert o["felder"]["document"]["wert"] == "notiz.docx" and aus.lies(WER, o)["status"] == "done"
    assert aus.lies(WER, baue("records.find", query=None))["status"] == "refused"
    assert aus.lies(WER, baue("task.create", title=1))["status"] == "refused"
    with pytest.raises(C.Abgelehnt):
        baue("records.filter", "Zeig mir alle Rechnungen von Huber.", field="name", op=">", value=[4, 4])


def test_gesperrte_angaben_erreichen_weder_das_modell_noch_ein_feld(tmp_path):
    pfade, geheim = [], []
    for art in ("gitter", "word_tabelle", "excel", "liste_betrag", "formular_gehalt", "doppelpunkt_zwei"):
        f = G.tabellenfall(art, 7, True)
        p = tmp_path / f["name"]
        p.write_bytes(f["inhalt"])
        pfade.append(p)
        geheim += f["geheim"]
    u = L.lies(pfade)
    assert u.zeilen and geheim
    gesehen = []

    def alles(nachrichten, schema):
        gesehen.append(nachrichten[1]["content"])
        return antwort("task.create", title=1)

    werte = []
    for i in range(1, len(u.zeilen) + 1):
        d = C.baue(AKTIONEN, antwort("task.create", title=i), u, BITTE)
        werte += [e["wert"] + " " + e["zitat"] for e in d["felder"].values()]
    try:
        C.vorschlag(AKTIONEN, Scripted(alles), u, BITTE)
    except C.Abgelehnt:  # zu lang für das Fenster
        pass
    alles_sichtbar = " ".join([*werte, *gesehen])
    assert not [g for g in geheim if g in alles_sichtbar]


def test_der_modellaufruf_gibt_ein_schema_mit_nummern_vor():
    modell = Scripted(lambda n, s: antwort("task.create", title=1))
    d = C.vorschlag(AKTIONEN, modell, UNTERLAGEN, "Das hier zur Heizung bitte bearbeiten.")
    assert d["felder"]["due"]["wert"] == "2027-03-15"
    s = modell.calls[0]["schema"]["anyOf"]
    assert [f["properties"]["aktion"]["enum"][0] for f in s] == ["keine", *AKTIONEN]
    titel = s[1 + list(AKTIONEN).index("task.create")]["properties"]["felder"]["properties"]["title"]["anyOf"][0]
    assert titel == {"type": "integer", "enum": list(range(1, len(ZEILEN) + 1))}
    assert list(s[1 + list(AKTIONEN).index("task.create")]["properties"]["felder"]["properties"]) == ["title"]
    assert "task.create (title, due, person, project);" in modell.calls[0]["messages"][1]["content"]
    with pytest.raises(C.Abgelehnt, match="zu lang"):  # schon der Anfang der Datei passt nicht ins Fenster
        C.vorschlag(AKTIONEN, modell, L.Unterlagen(zeilen=[{"datei": "a.docx", "ort": {"absatz": 1}, "text": "x " * 5000}]), BITTE)


def test_ein_verraeterischer_dateiname_erreicht_das_modell_nicht_und_die_anwendung_findet_die_datei(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_paragraph("Die Übergabe der Schlüssel ist am Montag.")
    d.save(tmp_path / "Krankmeldung_Anna_Weber.docx")
    d.save(tmp_path / "plan.docx")
    u = L.lies([tmp_path / "Krankmeldung_Anna_Weber.docx", tmp_path / "plan.docx"])
    aktionen = C.vertrag()
    assert "Weber" not in json.dumps(C.nachrichten(aktionen, u, "Öffne den Plan"), ensure_ascii=False)
    assert all(u.namen.get(z["datei"], z["datei"]).endswith(".docx") for z in u.zeilen)


def test_lange_unterlagen_oeffnen_ohne_modell():
    zeilen = [{"datei": d, "ort": {"absatz": i}, "text": f"Rahmenvertrag {d}" if i == 1 else f"Klausel {i}: Sitzung am 2. April 2027 " + "x" * 80} for d in ("alt.docx", "neu.docx") for i in range(1, 80)]
    u = L.Unterlagen(zeilen=zeilen)
    modell = Scripted(lambda n, s: antwort("task.create", title=1))
    d = C.vorschlag(AKTIONEN, modell, u, "Mach den neuen Rahmenvertrag auf.")
    assert d["felder"]["document"]["wert"] == "neu.docx" and not modell.calls
    assert C.vorschlag(AKTIONEN, modell, u, "Öffne den Rahmenvertrag.")["felder"] == {}  # welcher von beiden, bleibt offen


def test_lange_unterlagen_werden_aus_den_passenden_stellen_bedient():
    zeilen = [{"datei": "v.docx", "ort": {"absatz": i}, "text": "Wartungsvertrag für die Lüftung" if i == 1 else f"Punkt {i}: Die Anlage wird regelmäßig gereinigt und geprüft. " + "x" * 90} for i in range(1, 120)]
    zeilen[84]["text"] = "Die Kündigung muss spätestens am 30. September 2027 zugegangen sein."
    u = L.Unterlagen(zeilen=zeilen)
    gesehen = []

    def waehlt(nachrichten, schema):
        text = nachrichten[1]["content"]
        gesehen.append(text)
        nummer = next(int(z.split(":")[0]) for z in text.split("\n") if "Die Kündigung muss" in z)
        return antwort("task.create", title=nummer)

    d = C.vorschlag(AKTIONEN, Scripted(waehlt), u, "Leg mir die Frist für die Kündigung an.")
    assert d["felder"]["due"]["wert"] == "2027-09-30" and d["felder"]["due"]["ort"] == {"absatz": 85}
    assert len(gesehen[0]) <= C.MF.MAX_ZEICHEN and "Wartungsvertrag für die Lüftung" in gesehen[0]
    assert C.AUSZUG_HINWEIS in u.hinweise


def _lang(treffer: str, weitere: str = "") -> "L.Unterlagen":
    zeilen = [{"datei": "v.docx", "ort": {"absatz": i}, "text": "Wartungsvertrag" if i == 1 else f"Punkt {i}: Die Anlage wird regelmäßig gereinigt und geprüft. " + "x" * 90} for i in range(1, 120)]
    zeilen[84]["text"] = treffer
    if weitere:
        zeilen[40]["text"] = weitere
    return L.Unterlagen(zeilen=zeilen)


def _waehlt_zeile(beginn: str):
    return Scripted(lambda n, s: antwort("task.create", title=next(int(z.split(":")[0]) for z in n[1]["content"].split("\n") if beginn in z)))


@pytest.mark.parametrize("bitte", ["Leg mir die Frist an, bis wann die Kündigung spätestens zugegangen sein muss.", "Erinnere mich zwei Tage vor der Kündigung daran."])
def test_ein_auszurechnender_tag_wird_nie_abgeschrieben(bitte):
    u = _lang("Die Kündigung muss drei Monate vor Vertragsende zugegangen sein.", "Die Vertragslaufzeit endet spätestens am 31. Dezember 2027.")
    d = C.vorschlag(AKTIONEN, _waehlt_zeile("Die Kündigung muss"), u, bitte)
    assert "due" not in d["felder"] and "title" in d["felder"]


def test_aus_einem_auszug_zaehlt_nur_die_gewaehlte_zeile_fuer_das_datum():
    u = _lang("Die Kündigung ist schriftlich zu erklären.", "Die Vertragslaufzeit endet spätestens am 31. Dezember 2027.")
    d = C.vorschlag(AKTIONEN, _waehlt_zeile("Die Kündigung ist"), u, "Leg eine Aufgabe für die Kündigung an.")
    assert "due" not in d["felder"]


def test_eine_zeile_ueber_etwas_anderes_wird_nicht_zum_titel():
    u = L.Unterlagen(zeilen=[{"datei": "p.docx", "ort": {"absatz": 1}, "text": "Ruedi regt an, auch Regenjacken mitzubestellen."}])
    d = C.vorschlag(AKTIONEN, Scripted(lambda n, s: antwort("task.create", title=1)), u, "Erstell eine Aufgabe, dass wir die neuen Arbeitshosen bestellen müssen.")
    assert "Arbeitshosen" in d["felder"]["title"]["wert"] and d["felder"]["title"]["datei"] == C.FRAGE


@pytest.mark.parametrize("bitte", [
    "Zeig her das Protokoll.", "Ich bräuchte nochmal das Protokoll, zeig her.", "Chasch mer s Protokoll ufmache?", "Schau mal ins Protokoll rein", "Ich möchte den Vertrag sehen",
    "Hol mir das Angebot her", "Lass mich die Rechnung anschauen", "Kannst du mir das Leistungsverzeichnis auf den Schirm holen?",
])
def test_ansehen_in_alltagsworten_ist_oeffnen(bitte):
    assert C.nur_oeffnen(bitte)


@pytest.mark.parametrize("bitte", [
    "Zeig mir die offenen Rechnungen", "Schau mal ins Protokoll rein, wann die Sitzung ist", "Zeig mir im Vertrag die Kündigungsfrist", "Erinner mich, das Angebot anzuschauen",
    "Leg eine Aufgabe an: Protokoll anschauen", "Zeig mir das Angebot und leg eine Frist an", "Sieh dir an, ob der Vertrag passt",
])
def test_nicht_jede_bitte_mit_ansehen_ist_oeffnen(bitte):
    assert not C.nur_oeffnen(bitte)


@pytest.mark.parametrize("bitte,aktion", [
    ("Erinner mich am 12.01.2027 an den Anruf bei der Firma Tschudin", "task.create"), ("Kannst du mich nächste Woche daran erinnern, die Miete zu prüfen?", "task.create"), ("Leg mir eine Frist an, bis wann gezahlt sein muss", "task.create"),
    ("Frist anlegen für die Rückmeldung", "task.create"), ("Erstell mir bitte eine Aufgabe: Gerüst abbauen lassen", "task.create"), ("Setz eine Wiedervorlage in zwei Wochen", "task.create"), ("Nicht vergessen: Schlüssel abholen", "task.create"),
    ("Trag die Abnahme bei Frau Zumsteg in den Kalender ein", "appointment.create"), ("Termin eintragen: Baubesprechung am 11.01.2027", "appointment.create"), ("Leg den Baustellentermin an", "appointment.create"), ("Termin für die Übergabe an die neuen Mieter in der langen Gasse Nummer sieben bitte eintragen", "appointment.create"),
    ("Such mir alle offenen Rechnungen raus", None), ("Wann ist die nächste Frist?", None), ("Zeig mir meine Termine", None), ("Leg bitte keine Aufgabe an, such nur das Angebot", None), ("Schreib eine freundliche Zahlungserinnerung an Herrn Muster", None),
])
def test_klare_auftragsworte_legen_die_aktion_fest(bitte, aktion):
    assert C.auftrag(bitte) == aktion


def test_ein_befehl_nimmt_dem_modell_die_suche_und_der_titel_kommt_notfalls_aus_der_bitte():
    u = L.Unterlagen(zeilen=[{"datei": "p.docx", "ort": {"absatz": i}, "text": t} for i, t in enumerate(("1. Mietgegenstand", "Ort: Baucontainer Nord", "Der Schlüssel liegt im Büro."), 1)])
    modell = Scripted(lambda n, s: antwort("task.create", title=2))
    bitte = "Erinner mich am 12.01.2027 dran, dass ich den Geldeingang prüfe."
    d = C.vorschlag(AKTIONEN, modell, u, bitte)
    assert modell.calls[0]["schema"]["properties"]["aktion"]["enum"] == ["task.create"]
    assert {n: e["wert"] for n, e in d["felder"].items()} == {"title": "am 12.01.2027 dran, dass ich den Geldeingang prüfe", "due": "2027-01-12"}
    assert d["felder"]["title"]["datei"] == C.FRAGE and d["felder"]["title"]["wert"] in bitte and "Baucontainer" not in json.dumps(d, ensure_ascii=False)
    leer = C.vorschlag(AKTIONEN, Scripted(lambda n, s: antwort("task.create", title=None)), u, "Frist anlegen.")
    assert leer["felder"] == {}


@pytest.mark.parametrize("bitte,titel", [
    ("Trag die Abnahme bei Frau Zumsteg in den Kalender ein", "die Abnahme bei Frau Zumsteg"), ("Erinner mich an die Abnahme im Stiegenhaus.", "die Abnahme im Stiegenhaus"),
    ("Erstell mir eine Aufgabe: Gerüst abbauen lassen", "Gerüst abbauen lassen"), ("Frist anlegen.", None),
    ("aufgabe anlegen: Keller nachmessen", "Keller nachmessen"), ("Gerüstaufbau Müller bitte als Termin eintragen", "Gerüstaufbau Müller"),
])
def test_titel_aus_den_eigenen_worten(bitte, titel):
    feld = C._titel_aus_bitte(bitte)
    assert (feld and feld["wert"]) == titel


@pytest.mark.parametrize("bitte,felder,soll", [
    ("Filtere Rechnungen mit Netto über 1'800", {"field": "name", "op": ">"}, ("betrag", ">", "1'800")),
    ("Zeig mir die Rechnungen unter 200 Euro", {"field": "betrag", "op": "<"}, ("betrag", "<", "200")),
    ("Filtere auf noch nicht visierte Belege", {"field": "status", "op": "="}, ("status", "=", "nicht visierte")),
    ("Nur die Rechnungen von Tschudin anzeigen", {"field": "name", "op": "="}, ("name", "=", "Tschudin")),
])
def test_fehlende_filterwerte_liest_der_code(bitte, felder, soll):
    d = baue("records.filter", bitte, value=None, **felder)
    assert tuple(d["felder"][n]["wert"] for n in ("field", "op", "value")) == soll


def test_eine_suche_nach_einem_stand_wird_zum_filter():
    d = baue("records.find", "Such mir alle noch nicht visierten Rechnungen raus", query=[7, 8])
    assert d["aktion"] == "records.filter" and d["felder"]["value"]["wert"] == "nicht visierten"


@pytest.mark.parametrize("bitte,ja", [("Öffne den Rahmenvertrag", True), ("Kannst du mir bitte das Protokoll öffnen?", True), ("Mach den Vertrag von der Genossenschaft auf", True), ("Zeig mir das Leistungsverzeichnis", True),
                                      ("Zeig mir alle Rechnungen über 500 Euro", False), ("Öffne den Vertrag und erinnere mich an die Kündigung", False), ("Mach eine Aufstellung auf Basis der Liste", False), ("Wann läuft der Vertrag aus?", False)])
def test_reine_oeffnen_bitten(bitte, ja):
    assert C.nur_oeffnen(bitte) is ja


@pytest.mark.parametrize("bitte", ["Geh, mach ma bitte den Werkvertrag auf, i muaß da was nachschaun.", "Ich will kurz in die Ausschreibung reingucken.", "Kannst du mir das LV auf den Bildschirm holen?",
                                   "Was haben wir eigentlich unterschrieben? Lass mich den Vertrag sehen."])
def test_oeffnen_mit_anlass_und_weiteren_schriftstuecken(bitte):
    assert C.nur_oeffnen(bitte)


@pytest.mark.parametrize("bitte", ["Leg eine Aufgabe an. Zeig mir den Vertrag.", "Schreib dem Kunden. Mach die Akte auf.", "Mach mir die Rechnung auf Seite zwei fertig, bitte."])
def test_weitere_bitte_davor_oder_anderes_ist_kein_reines_oeffnen(bitte):
    assert not C.nur_oeffnen(bitte)
