"""Phase 1.1: Das Programm rechnet Belege, Tabellen und Mengen nach (vyvy_core/nachrechnung.py), und die Antwort hält sich daran (antwortpruefung, entwurf). Eigene Belege; heute ist der 23.12.2026."""

import datetime as dt
import json
import sys
import time
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_vyvy_dienst import modell  # noqa: F401
from test_vyvy_programmwissen import _frage, _lade, _mit_dienst
from test_vyvy_termine_im_dienst import _docx, _xlsx

from vyvy_core import antwortpruefung as P
from vyvy_core import befundabgleich as BA
from vyvy_core import dienst as DI
from vyvy_core import nachrechnung as N

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import klassentest_belege as K  # noqa: E402

RECHNUNG = """[Seite 1] Schlosserei Hagenbuch, Am Wehr 4
Rechnung 5512 vom 14.12.2026
Geländer nachschweißen        7 Std à 62,00     434,00
Handlauf Edelstahl            4 m x 55,50       220,00
Anfahrt                                          38,00
Netto                                           692,00
USt 19 %                                        131,48
Gesamtbetrag                                    823,48
Zahlbar binnen 30 Tagen netto, bei Zahlung innerhalb von 8 Tagen ab Rechnungsdatum 2 % Skonto."""


@pytest.mark.parametrize("start", [20261223, 11, 12, 13])
def test_klassentest_erkennt_95_prozent_und_beanstandet_keinen_gegenfall(start):
    gesamt, gut, schlecht = K.messe(start, je=12, gegen=300)
    fehler, erkannt = (sum(v for k, v in c.items() if k != "GEGENFALL") for c in (gesamt, gut))
    assert gesamt["GEGENFALL"] == gut["GEGENFALL"] == 300, [(f.klasse, t) for f, t in schlecht if not f.erwartet][:2]
    assert erkannt >= 0.95 * fehler and all(gut[k] >= 0.5 * gesamt[k] for k in gesamt)


def _ein(text, name="beleg.pdf"):
    return [b for b in N.pruefe(name, text) if b.thema != "skonto"]


def test_eine_falsche_position_mit_allem_was_daraus_folgt():
    b, = _ein(RECHNUNG)
    assert not b.stimmt and "4 × 55,50 = 222,00, angegeben sind 220,00 (2,00 zu wenig)" in b.text
    assert "Netto 694,00 statt 692,00; 19 % Steuer 131,86 statt 131,48; Gesamtbetrag 825,86 statt 823,48, Unterschied 2,38" in b.text
    s, = [b for b in N.pruefe("beleg.pdf", RECHNUNG) if b.thema == "skonto"]
    assert "Dienstag, 22.12.2026" in s.text and "zu zahlen 809,34" in s.text and "zu zahlen 807,01" in s.text


def test_stimmt_alles_sagt_es_das_und_nur_was_geprueft_ist():
    b, = _ein(RECHNUNG.replace("220,00", "222,00").replace("692,00", "694,00").replace("131,48", "131,86").replace("823,48", "825,86"))
    assert b.stimmt and "2 Positionen (Menge × Einzelpreis), Netto 694,00, 19 % Steuer 131,86, Gesamtbetrag 825,86" in b.text


@pytest.mark.parametrize("zeile", ["Handlauf Edelstahl 4 m x 55,50 abzüglich 10 %   199,80", "Schrauben 400 Stk à 5,50 je 100   22,00", "Handlauf wahlweise Messing 4 m x 80,00   220,00", "Kleinteile laut Liste   220,00"])
def test_was_es_nicht_versteht_beanstandet_es_nicht(zeile):
    netto = 434 + 38 + {"H": 0}.get("", 0)
    betrag = D(zeile.split()[-1].replace(",", "."))
    text = RECHNUNG.replace("Handlauf Edelstahl            4 m x 55,50       220,00", zeile)
    n = netto + betrag
    s = N._cent(n * 19 / 100)
    for alt, neu in (("692,00", n), ("131,48", s), ("823,48", n + s)):
        text = text.replace(alt, f"{neu:.2f}".replace(".", ","))
    assert not [b for b in _ein(text) if not b.stimmt]


def test_eine_spalte_die_aus_zwei_anderen_folgt_und_ihre_summe():
    text = K.Wuerfel(1).blatt("Wasser", [["Haus", "Stand alt", "Stand neu", "m³"], ["Nr. 3", "410", "455", "45"], ["Nr. 5", "120", "171", "15"], ["Nr. 7", "88", "102", "14"], ["Nr. 9", "300", "333", "33"], ["Summe", "", "", "107"], ["Preis je m³", "", "", "2,50"], ["Kosten", "", "", "267,50"]])
    b = [x for x in _ein(text, "wasser.xlsx") if not x.stimmt]
    assert len(b) == 1 and "Zeile 3 (Nr. 5): Stand neu minus Stand alt = 51, eingetragen sind 15" in b[0].text and "Summe 143 statt 107" in b[0].text and "Kosten 357,50 statt 267,50" in b[0].text


BESTELLT = K.Wuerfel(1).blatt("Bestellung", [["Artikel", "Einheit", "Menge"], ["Teelichter weiß", "Karton", "9"], ["Tischdecke rund", "Stück", "24"], ["Kerzenhalter", "Stück", "30"]])
GELIEFERT = "[Seite 1] Deko Ammerland\nLieferschein 118 vom 20.12.2026\n24 Stück Tischdecke rund\n5 Karton Teelichter weiß"


def test_mengen_zweier_belege_auch_was_ganz_fehlt():
    b, = N.vergleiche([("lieferschein.pdf", GELIEFERT), ("bestellung.xlsx", BESTELLT)])
    assert not b.stimmt and "Teelichter weiß: bestellt 9 Karton, geliefert 5, es fehlen 4" in b.text and "Kerzenhalter: bestellt 30 Stück, steht nicht in Lieferschein" in b.text and "Gleich: Tischdecke rund" in b.text


def test_ein_vermerk_verhindert_stimmt_alles():
    voll = GELIEFERT.replace("5 Karton", "9 Karton") + "\n30 Stück Kerzenhalter"
    assert N.vergleiche([("b.xlsx", BESTELLT), ("l.pdf", voll)])[0].stimmt
    b, = N.vergleiche([("b.xlsx", BESTELLT), ("l.pdf", voll + "\nVermerk: 3 Kerzenhalter zerbrochen, zurückgegeben")])
    assert b.auffaellig and "zerbrochen" in b.text and "nicht eingerechnet" in b.text


def test_zwei_verschiedene_belege_und_umbenannte_artikel_ergeben_nichts():
    anderes = "[Seite 1] Lieferschein 7\n3 Stück Bürostuhl\n2 Stück Rollcontainer"
    assert N.vergleiche([("b.xlsx", BESTELLT), ("l.pdf", anderes)]) == []
    umbenannt = GELIEFERT + "\n30 Stück Leuchter Messing"
    b, = N.vergleiche([("b.xlsx", BESTELLT), ("l.pdf", umbenannt)])
    assert "Nicht sicher zuzuordnen, bitte ansehen: Kerzenhalter (bestellt 30), Leuchter Messing (geliefert 30)" in b.text and set(b.offen) == {"Kerzenhalter", "Leuchter Messing"} and "steht nicht in" not in b.text


ANGRIFF = json.loads((Path(__file__).parent / "daten/nachrechnung_angriff.json").read_text(encoding="utf-8"))


def _alle(belege):
    """Jeder Beleg ist [Name, Text] oder [Name, nach der Lage gelesen, wie das Modell es liest]."""
    belege = [(b[0], b[1], b[-1]) for b in belege]
    return [x for n, form, text in belege for x in N.pruefe(n, form, text)] + N.vergleiche(belege)


@pytest.mark.parametrize("fall", [f for f in ANGRIFF if f["erwartet"] == "keine"], ids=lambda f: f["name"])
def test_ein_richtiger_beleg_wird_nie_beanstandet(fall):
    """175 richtige Belege eines unabhängigen Angriffs (23.12.2026); die erste Fassung beanstandete 106 davon."""
    befunde = _alle(fall["belege"])
    assert not [b.text for b in befunde if not b.stimmt], fall["warum"]
    assert not [x for x in fall.get("darf_nicht", []) if any(x in b.text for b in befunde)]


def test_echte_fehler_desselben_angriffs_ohne_falsche_bestaetigung():
    """36 Belege mit einem echten Fehler. Schweigen ist erlaubt, „stimmt“ nicht."""
    erkannt = 0
    for f in (f for f in ANGRIFF if f["erwartet"] == "abweichung"):
        befunde = _alle(f["belege"])
        gemeldet = any(not b.stimmt or b.auffaellig for b in befunde)
        erkannt += gemeldet
        assert gemeldet or not [b.text for b in befunde if b.thema == "beleg"], f["name"]
        if gemeldet:
            assert (all(b.stimmt for b in befunde) or all(any(x in b.text for b in befunde) for x in f.get("muss", []))) and not any(x in b.text for b in befunde for x in f.get("darf_nicht", [])), f["name"]
    assert erkannt >= 22


ANGRIFF2 = json.loads((Path(__file__).parent / "daten/nachrechnung_angriff2.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("fall", [f for f in ANGRIFF2["belege"] if f["erwartet"] == "keine"], ids=lambda f: f["name"])
def test_was_vereinbart_ist_beanstandet_es_nicht(fall):
    """83 richtige Belege eines zweiten, gezielten Angriffs (23.12.2026): Zuschlag, Fläche, Aktionspreis, Hinweis unter der Tabelle. Vorher waren 40 beanstandet."""
    befunde = _alle(fall["belege"])
    assert not [b.text for b in befunde if not b.stimmt], fall["warum"]
    assert not [x for x in fall.get("darf_nicht") or [] if any(x in b.text for b in befunde)]


def test_echte_fehler_des_zweiten_angriffs():
    gemeldet, stumm = 0, set()
    for f in (f for f in ANGRIFF2["belege"] if f["erwartet"] != "keine"):
        befunde = _alle(f["belege"])
        da = [b for b in befunde if not b.stimmt or b.auffaellig]
        gemeldet += bool(da)
        assert da or not [b.text for b in befunde if b.thema in ("beleg", "mengen", "stunden")], f["name"]
        assert not any(x in b.text for b in befunde for x in f.get("darf_nicht") or []), f["name"]
        if not da:
            stumm.add(f["name"])
    assert gemeldet >= 44, stumm


@pytest.mark.parametrize("satz,teil", [
    ("Rollladen 1,20 x 1,40 m   3 Stk à 85,00   428,40", ""),  # Fläche: die Zeile erklärt es selbst
    ("Rollladen breit   3 Stk à 85,00   318,40", "3 × 85,00 = 255,00, angegeben sind 318,40 (63,40 mehr). Ob das so vereinbart ist, steht nicht dabei")])
def test_ohne_schreibfehler_heisst_es_faellt_auf(satz, teil):
    netto = D(satz.split()[-1].replace(",", ".")) + 312
    steuer = N._cent(netto * 19 / 100)
    z = lambda x: f"{x:.2f}".replace(".", ",")  # noqa: E731
    befunde = N.pruefe("r.pdf", f"[Seite 1] Rechnung 8 vom 14.12.2026\n{satz}\nMontage   6 Std à 52,00   312,00\nNetto   {z(netto)}\nUSt 19 %   {z(steuer)}\nGesamtbetrag   {z(netto + steuer)}")
    assert all(b.stimmt for b in befunde) and (any(b.auffaellig and teil in b.text for b in befunde) if teil else not any(b.auffaellig for b in befunde))


def test_ein_hinweis_in_der_datei_steht_beim_befund():
    blatt = K.Wuerfel(1).blatt("Miete", [["Wohnung", "Monate", "Miete", "Einnahme"], ["EG", "12", "640", "7680"], ["OG links", "11", "655", "6877"], ["OG rechts", "12", "620", "7440"], ["DG", "10", "580", "5800"], ["OG links: im November halbe Miete", "", "", ""]])
    b, = [x for x in _ein(blatt, "miete.xlsx") if x.auffaellig]
    assert "Zeile 3 (OG links): Monate × Miete = 7.205, eingetragen sind 6.877. In der Datei steht dazu: „OG links: im November halbe Miete“" in b.text


FAHRTEN = [["Datum", "Ziel", "km Start", "km Ende", "Strecke km"], ["01.12.2026", "Bonn", "41200", "41260", "60"], ["02.12.2026", "Köln", "41260", "41301", "41"], ["04.12.2026", "Siegburg", "41349", "41380", "31"], ["07.12.2026", "Bonn", "41380", "41440", "60"], ["08.12.2026", "Trier", "41440", "41735", "295"]]


def test_eine_luecke_im_fahrtenbuch():
    b, = [x for x in _ein(K.Wuerfel(1).blatt("Fahrten", FAHRTEN), "fahrtenbuch.xlsx") if x.auffaellig]
    assert "zwischen Zeile 3 und 4: km Ende 41.301, danach km Start 41.349, 48 nicht eingetragen" in b.text
    ohne = [FAHRTEN[0], *([z[0], z[1], str(1000 * i), str(1000 * i + 20), "20"] for i, z in enumerate(FAHRTEN[1:], 1))]  # jede Zeile ein anderes Fahrzeug
    assert not [x for x in _ein(K.Wuerfel(1).blatt("Fahrten", ohne), "f.xlsx") if x.auffaellig]


@pytest.mark.parametrize("text,funde", [
    ("Die Sitzung ist am Montag, 15.12.2026, um 14 Uhr.", ["Der 15.12.2026 ist ein Dienstag"]), ("Treffen: Mittwoch, den 6. Jänner 2027", []), ("Mo | 14.12.2026 | Frühdienst\nDi | 16.12.2026 | Spätdienst", ["Der 16.12.2026 ist ein Mittwoch"]),
    ("Sonnabend, 19.12.2026", []), ("von Montag bis Freitag, 18.12.2026", []), ("Do. 31.02.2027", []), ("Position mi 12.12.2026", [])])
def test_ein_wochentag_der_nicht_zum_datum_passt(text, funde):
    befunde = [b.text for b in N.pruefe("einladung.docx", text) if b.thema == "termin"]
    assert len(befunde) == bool(funde) and all(x in befunde[0] for x in funde)


def test_keine_datei_haelt_den_dienst_auf():
    viele = K.Wuerfel(3).blatt("Umsatz", [[f"Sp{i}" for i in range(10)], *([str((i * 37 + j * 11) % 997) for j in range(10)] for i in range(150))])
    t0 = time.process_time()
    N.pruefe("umsatz.xlsx", viele)
    assert time.process_time() - t0 < 3
    for kaputt in ("Getriebe 1.234.56\nÖlwechsel 65,44\nNetto 1.300,00", "| Zeile | A |\n| 1 |", "Netto\n19 %\n,,,", RECHNUNG[::-1]):
        N.pruefe("x.pdf", kaputt)
        N.vergleiche([("x.pdf", kaputt), ("y.pdf", RECHNUNG)])


# ---------------------------------------------------------------- die Antwort dagegen
def _lauf(frage, befunde):
    N.AKTUELL.set(tuple(befunde))
    return SimpleNamespace(anfrage=frage, kontext="", menschlich="", daten="\n".join(b.text for b in befunde), heute="2026-12-23", rechnungen={}, rechenlog=[], cache={}, prozente=[], genutzt=set())


@pytest.fixture(autouse=True)
def _leer():
    yield
    N.merke([], [])


@pytest.mark.parametrize("antwort,durch", [
    ("Die Rechnung stimmt: 692,00 plus 131,48 sind 823,48.", False), ("Ja, alles korrekt.", False), ("Der Gesamtbetrag ist 823,48 Euro.", False),
    ("Nein, beim Handlauf Edelstahl sind 4 × 55,50 = 222,00 Euro. Richtig wären 825,86 Euro.", True), ("Nicht ganz: Es müssten 825,86 Euro sein.", True)])
def test_eine_abweichung_darf_nicht_unter_den_tisch_fallen(antwort, durch):
    lauf = _lauf("rechne die bitte nach, passt das?", N.pruefe("beleg.pdf", RECHNUNG))
    assert (BA.beanstande(antwort, lauf) == []) is durch


def test_ungefragt_genuegt_dass_der_beleg_nicht_bestaetigt_wird():
    lauf = _lauf("Von wem ist die Rechnung?", N.pruefe("beleg.pdf", RECHNUNG))
    assert BA.beanstande("Von der Schlosserei Hagenbuch.", lauf) == [] and BA.beanstande("Von der Schlosserei Hagenbuch, die Beträge stimmen.", lauf)


@pytest.mark.parametrize("antwort,durch", [
    ("Es fehlen 4 Karton Teelichter und alle 30 Kerzenhalter.", True), ("Es fehlen 3 Karton Teelichter und alle 30 Kerzenhalter.", False), ("- Teelichter weiß: 4 Karton\n- Kerzenhalter: 30 Stück", True),
    ("1. Teelichter weiß: 4 Karton\n2. Kerzenhalter: 20 Stück", False), ("Bei den Teelichtern fehlen 4, bitte bis 08.01.2027 nachliefern. Kerzenhalter fehlen ganz.", True)])
def test_mengen_in_der_antwort_muessen_die_gerechneten_sein(antwort, durch):
    lauf = _lauf("fehlt was?", N.vergleiche([("b.xlsx", BESTELLT), ("l.pdf", GELIEFERT)]))
    assert (BA.widersprueche(antwort, lauf) == []) is durch


def _pruefe_antwort(f):
    befunde = _alle(f["belege"])
    lauf = _lauf(f["frage"], befunde)
    N.merke(befunde, [b[1] for b in f["belege"]])
    lauf.daten = "\n".join([f["frage"], *(b[-1] for b in f["belege"]), *(f"Vom Programm geprüft: {b.text}" for b in befunde)])
    lauf.menschlich = f["frage"]
    return P.beanstande(f["antwort"], {}, lauf)


NOCH_DURCH = {"position-falsch-docx-016", "tabelle-produkt-falsch-excel-091", "rechnung-richtig-mit-skonto-176"}  # „so steht es auf der Rechnung“; der höchste Umsatz; ein Datum, das der Kern prüft
NOCH_VERWORFEN = {"fuenf-artikel-zwei-fehlen-199", "rechnung-richtig-mit-skonto-241",  # eine Telefonnummer, die in keiner Unterlage steht; Skonto vom Netto, ohne das Netto zu nennen
                  "position-falsch-docx-015", "steuer-falsch-mwst-satz-hinten-045"}  # gewollt: Wer einen Betrag nennt, der auf einem gefundenen Fehler beruht, sagt das dazu, auch ungefragt


@pytest.mark.parametrize("teil", range(4))
def test_276_antworten_richtige_bleiben_falsche_nicht(teil):
    """Antworten zu denselben Belegen, vom Angreifer geschrieben. Vorher: 43 von 165 richtigen verworfen, 47 von 111 falschen durchgelassen."""
    durch, verworfen = set(), {}
    for f in ANGRIFF2["antworten"][teil::4]:
        funde = _pruefe_antwort(f)
        if f["richtig"] and funde:
            verworfen[f["name"]] = funde
        elif not f["richtig"] and not funde:
            durch.add(f["name"])
    assert set(verworfen) <= NOCH_VERWORFEN, {k: v for k, v in verworfen.items() if k not in NOCH_VERWORFEN}
    assert durch <= NOCH_DURCH


PROBEN = {n: json.loads((Path(__file__).parent / f"daten/{n}.json").read_text(encoding="utf-8")) for n in ("alltagsprobe", "alltagsprobe2", "alltagsprobe3")}
NUR_IM_TEXT = {"ms04", "cp02", "sd03", "av02", "av04", "ub02", "ik02"}  # der Fehler steht in Sätzen, in einer Regel oder in einem Protokoll (abgesagte Stunde, Mietdauer, Preis im Brief): Schritt 1.2
ANGEKUENDIGT = {"v020_getraenke_teillieferung"}  # nichts falsch, aber zu sagen: Der Lieferschein kündigt den Rest selbst an


@pytest.mark.parametrize("fall", [f for p in PROBEN.values() for f in p], ids=lambda f: f["name"])
def test_alltagsprobe_belege(fall):
    """290 Vorgänge aus kleinen Betrieben in DE, AT und CH, blind geschrieben, als echte Dateien erzeugt und mit dem Leser des Produkts gelesen. Beim jeweils ersten Lauf wurden 6 von 45, 16 von 40 und 13 von 32 Fehlern gemeldet."""
    befunde = _alle(fall["belege"])
    gemeldet = [b.text for b in befunde if not b.stimmt or b.auffaellig]
    if fall["fehler"]:
        assert bool(gemeldet or any(b.offen for b in befunde)) != (fall["name"] in NUR_IM_TEXT)
    else:
        assert not [b.text for b in befunde if not b.stimmt] and (not gemeldet or fall["name"] in ANGEKUENDIGT), gemeldet


# So viele falsche Antworten kommen durch. Sie verwechseln Zeilen, Tage oder Angaben („Der Toner kostet 31,40 €“, das ist der Preis der Versandtaschen): Das ist keine Nachrechnung, es kommt mit den Schritten 1.2 und 1.4.
DURCH = {"alltagsprobe": 49, "alltagsprobe2": 38, "alltagsprobe3": 47}
VERWORFEN = {"alltagsprobe": set(), "alltagsprobe3": {"cp02", "bh02", "ph02", "av02", "ub02"}, "alltagsprobe2": {"v076_cafe_tagesabschluesse", "v088_zweirad_kinderrad"}}  # die berichtigte Wochensumme und das Netto aus einem berichtigten Bruttobon rechnet das Programm nicht mit aus


@pytest.mark.parametrize("teil", range(3))
@pytest.mark.parametrize("probe", sorted(PROBEN))
def test_alltagsprobe_antworten(probe, teil):
    durch, verworfen = 0, {}
    for f in PROBEN[probe]:
        for q in f["fragen"]:
            for a in q["antworten"][teil::3]:
                funde = _pruefe_antwort({"belege": f["belege"], "frage": q["frage"], "antwort": a["text"]})
                if a["richtig"] and funde:
                    verworfen[f["name"]] = funde
                durch += not a["richtig"] and not funde
    assert set(verworfen) <= VERWORFEN[probe], {k: v for k, v in verworfen.items() if k not in VERWORFEN[probe]}
    assert durch <= DURCH[probe]


@pytest.mark.parametrize("kopf,zeilen", [
    ("Backware | Stück | je Stück € | Betrag €", ["Kornspitz | 220 | 0,62 | 136,40", "Mohnweckerl | 180 | 0,78 | 140,40", "Kipferl | 95 | 1,20 | 140,00"]),
    ("Was | Wieviel | Zu | Macht", ["Kornspitz | 220 | 0,62 | 136,40", "Mohnweckerl | 180 | 0,78 | 140,40", "Kipferl | 95 | 1,20 | 140,00"]),
    ("G | E | M | T", ["136,40 | 0,62 | 220 Stk | Kornspitz", "140,40 | 0,78 | 180 Stk | Mohnweckerl", "140,00 | 1,20 | 95 Stk | Kipferl"])])
def test_menge_preis_und_betrag_folgen_aus_den_zahlen_nicht_aus_der_ueberschrift(kopf, zeilen):
    t, = N._tabellen("\n".join([kopf, *zeilen]))
    r = N._rollen(t)
    assert [t.zeilen[0][i] for i in (r.name, r.preis, r.betrag)] == ["Kornspitz", "0,62", "136,40"] and t.zeilen[0][r.menge].startswith("220")
    assert any("Kipferl" in b.text and "114" in b.text and "140" in b.text for b in N.pruefe("x.docx", "\n".join([kopf, *zeilen])))


def test_drei_faktoren_und_eine_tarifnummer():
    miete = "Menge | Was | Tage | EUR/Stk. | EUR\n3 | Pavillon | 2 | 55,00 | 330,00\n12 | Garnitur | 2 | 6,50 | 165,00\n6 | Heizstrahler | 2 | 18,00 | 216,00\nNetto | 711,00\nUmsatzsteuer 19 % | 135,09\nBrutto | 846,09"
    b, = [b for b in N.pruefe("m.pdf", miete) if not b.stimmt or b.auffaellig]
    assert "Garnitur" in b.text and "156,00" in b.text and "165,00" in b.text
    liste = "Tarif | Arbeit | CHF\n10.01 | Modell | 34.00\n10.12 | Farbbestimmung | 46.00\n22.05 | Krone | 412.00"
    rechnung = "[Seite 1] Rechnung 9\nTarif | Arbeit | Anz. | Ansatz | Betrag CHF\n10.01 | Modell | 2 | 34.00 | 68.00\n22.05 | Krone | 1 | 412.00 | 412.00\nTotal | 480.00"
    assert not [b.text for b in N.vergleiche([("preisliste.pdf", liste), ("rechnung.pdf", rechnung)]) if not b.stimmt or b.auffaellig]


def test_zahlen_die_sich_aufheben_sind_keine_beziehung():
    """Menge 1 minus Tage 1 plus Preis ist immer der Preis: Daraus wurde ein Fehlalarm der dritten Alltagsprobe."""
    text = "Menge | Was | Tage | EUR/Stk. | EUR\n1 | Zelt | 1 | 210,00 | 210,00\n8 | Garnitur | 1 | 11,00 | 88,00\n1 | Tanzboden | 1 | 96,00 | 96,00\n1 | Lichterkette | 1 | 14,00 | 14,00\nNetto | 408,00\nUmsatzsteuer 19 % | 77,52\nBrutto | 485,52\nAnzahlung | -200,00\nRestzahlung | 285,52"
    assert not [b.text for b in N.pruefe("z.pdf", text) if not b.stimmt or b.auffaellig]


def test_eine_unbekannte_summenzeile_ist_trotzdem_eine_summe():
    text = "Leistung | Menge | Preis CHF | Total CHF\nKonsultation | 1 | 145.00 | 145.00\nAufnahme | 2 | 96.00 | 192.00\nZwischentotal exkl. MWST | 337.00\nMWST 8.1 % | 27.30\nOffen bei Abholung | 384.30"
    b, = [b for b in N.pruefe("t.pdf", text) if not b.stimmt]
    assert "337.00 plus 27.30 Steuer ergeben 364.30, als Offen bei Abholung angegeben sind 384.30" in b.text


def test_word_mit_tabstopps_und_rabatt_mit_prozentsatz():
    text = "Rechnung 96/26\n\t\t\tFl.\tBezeichnung\tPreis\tSumme\n\t\t\t60\tVeltliner\t8,20\t492,00\nLage Loiser Berg\n\t\t\t60\tRosé\t7,40\t444,00\n\t\t\tZwischensumme\t936,00\n\t\t\t8 % Mengenrabatt ab 120 Flaschen\t-46,80\n\t\t\tNetto\t889,20\n\t\t\t20 % USt\t177,84\n\t\t\tGesamtbetrag\t1.067,04"
    b, = [b for b in N.pruefe("r.docx", text) if not b.stimmt]
    assert "8 % Mengenrabatt ab 120 Flaschen von 936,00 sind 74,88, angegeben sind 46,80" in b.text and "das wären 5 %" in b.text and "Gesamtbetrag 1.033,34 statt 1.067,04" in b.text


def test_ein_kassenbuch_laeuft_weiter():
    zeilen = [["Datum", "Text", "Einnahme", "Ausgabe", "Bestand"], ["", "Anfang", "", "", "380,00"], ["04.05.", "Tag", "574,30", "", "954,30"], ["05.05.", "Tag", "522,80", "", "1477,10"], ["05.05.", "Markt", "", "118,60", "1358,50"],
              ["07.05.", "Reparatur", "", "145,00", "1358,50"], ["07.05.", "Tag", "604,50", "", "1963,00"], ["08.05.", "Bank", "", "1000,00", "963,00"]]
    b, = [b for b in N.pruefe("kasse.xlsx", K.Wuerfel(1).blatt("Kasse", zeilen)) if not b.stimmt]
    assert "die Buchung ist nicht eingerechnet" in b.text and "um 145,00 zu hoch, der letzte wäre 818,00 statt 963,00" in b.text


def test_ein_alter_steuersatz_faellt_auf():
    text = "[Seite 1] Rechnung 12 vom 19.02.2026\nSchrank 1 Stk à CHF 2'890.00   2'890.00\nMontage 9 Std à CHF 115.00   1'035.00\nTotal exkl. MWST   3'925.00\nMWST 7.7 %   302.23\nTotal inkl. MWST CHF   4'227.23"
    b, = [b for b in N.pruefe("r.pdf", text) if b.auffaellig]
    assert "7.7 % Umsatzsteuer gibt es dort nicht (mehr)" in b.text and "Normalsatz 8,1 %" in b.text and "317.93 statt 302.23" in b.text
    assert not [b for b in N.pruefe("r.pdf", text.replace("2026", "2023")) if b.auffaellig]


def test_eine_rechnung_ueber_zwei_seiten_und_ihr_uebertrag():
    from vyvy_core import tabellenlage as L

    seite1 = """Elektro Tannert
Pos     Menge    Text            Preis      Betrag
1       10 Stk   Rahmen           2,10       21,00
2       10 Stk   Schalter         7,45       74,50
                 Zwischensumme               95,50

Elektro Tannert, Zwickau, Seite 1"""
    seite2 = """                 Übertrag                    59,50
3       4 Std    Monteur         52,00      208,00
4       2 Stk    Anfahrt         24,00       48,00
                 Netto                      315,50
                 19 % MwSt.                  59,95
                 Rechnungsbetrag            375,45"""
    text = L.lies(f"{seite1}\n\n{seite2}", verbinden=True)
    assert text.count("Pos | Menge") == 1 and text.index("Zwickau, Seite 1") < text.index("Pos | Menge")
    b, = [b for b in N.pruefe("r.pdf", text) if not b.stimmt or b.auffaellig]
    assert "95,50, als Übertrag angegeben sind 59,50" in b.text


@pytest.mark.parametrize("frage,antwort,durch", [
    ("wie viel muss ich überweisen", "Bitte überweisen Sie 823,48 Euro.", False), ("wie viel muss ich überweisen", "Verlangt sind 823,48 Euro, richtig gerechnet wären es 825,86 Euro.", True),
    ("fass zusammen", "Schlosserarbeiten für 823,48 Euro.", False), ("fass zusammen", "Schlosserarbeiten der Firma Hagenbuch, Rechnung vom 14.12.2026.", True)])
def test_ein_betrag_der_auf_dem_fehler_beruht_braucht_den_hinweis(frage, antwort, durch):
    assert (BA.betroffene_betraege(antwort, _lauf(frage, N.pruefe("beleg.pdf", RECHNUNG))) == []) is durch


def test_netto_ist_nicht_der_zahlbetrag_und_mit_skonto_ist_es_weniger():
    richtig = RECHNUNG.replace("220,00", "222,00").replace("692,00", "694,00").replace("131,48", "131,86").replace("823,48", "825,86")
    lauf = _lauf("was müssen wir zahlen", N.pruefe("beleg.pdf", richtig))
    N.merke(list(N.AKTUELL.get()), [richtig])
    assert "zu zahlen ist der Gesamtbetrag 825,86" in BA.falsches_etikett("694,00 Euro.", lauf)[0]
    assert BA.falsches_etikett("825,86 Euro, davon 694,00 Euro netto.", lauf) == [] and BA.falsches_etikett("Netto sind es 694,00 Euro.", lauf) == []
    assert "netto sind es 694,00" in BA.falsches_etikett("Die Rechnung beläuft sich auf 825,86 Euro netto.", lauf)[0] and "mit Steuer sind es 825,86" in BA.falsches_etikett("Gesamtpreis 694,00 € inklusive 19 % MwSt.", lauf)[0]
    assert BA.betroffene_betraege("Mit Skonto zahlen Sie 825,86 Euro.", lauf) and BA.betroffene_betraege("Mit Skonto zahlen Sie 809,34 Euro.", lauf) == [] and BA.betroffene_betraege("Mit Skonto sparen Sie 16,52 Euro.", lauf) == []


# ---------------------------------------------------------------- im Dienst
def test_das_modell_und_die_person_bekommen_die_abweichung(modell, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(DI, "heute", lambda: dt.date(2026, 12, 23))
    bestellt = _xlsx(["Artikel", "Einheit", "Menge"], ["Teelichter weiß", "Karton", 9], ["Tischdecke rund", "Stück", 24])
    geliefert = _docx("Lieferschein 118 vom 20.12.2026", "24 Stück Tischdecke rund", "5 Karton Teelichter weiß")
    modell.antwort_text = "Alles geliefert, es stimmt."
    aus = {}

    def ablauf(url, s):
        _lade(url, s, "bestellung.xlsx", bestellt)
        _lade(url, s, "lieferschein.docx", geliefert)
        aus["doc"] = _frage(url, s, "ist alles da was wir bestellt haben?")

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    gelesen = json.dumps(modell.bodies[0], ensure_ascii=False)
    assert "Vom Programm geprüft: Mengen verglichen" in gelesen and "es fehlen 4" in gelesen
    assert "Dem Programm ist etwas aufgefallen, das in der Antwort fehlt" in json.dumps(modell.bodies[1], ensure_ascii=False)  # Word gegen Excel: ein Hinweis, kein Urteil (N.schnellspur)


def test_ein_urteil_ueber_zwei_belege_nur_bei_feststehendem_aufbau():
    b = N.vergleiche([("b.xlsx", BESTELLT), ("l.pdf", GELIEFERT)])
    assert not b[0].stimmt and N.schnellspur(b, ["b.xlsx", "l.xlsx"]) == b
    weich, = N.schnellspur(b, ["b.xlsx", "l.pdf"])
    assert weich.stimmt and weich.auffaellig and "es fehlen 4" in weich.text and weich.punkte == b[0].punkte


def test_die_zweite_datei_ueber_ihr_wort():
    from vyvy_core import gespraechsdateien as GD

    namen = ["preisliste-2027.xlsx", "rechnung-ott.pdf", "vertrag.docx"]
    da = [json.loads(x["auftrag"])["datei"] for _, x in GD.vorab("Stimmen die Preise in rechnung-ott.pdf mit unserer Preisliste überein?", namen)]
    assert set(da) == {"preisliste-2027.xlsx", "rechnung-ott.pdf"}


def test_ein_eingefuegter_text_wird_genauso_nachgerechnet(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Beim Handlauf sind 4 × 55,50 Euro 222,00 Euro, nicht 220,00. Richtig wären 825,86 Euro."
    _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "passt die so?", auswahl=RECHNUNG.removeprefix("[Seite 1] ")), nativ=True)
    assert "(Vom Programm geprüft: Nachgerechnet in „mitgeschickter Text“, passt nicht: Position „Handlauf Edelstahl“" in json.dumps(modell.bodies[0], ensure_ascii=False)


def test_scheitert_das_modell_steht_der_befund_da(modell, tmp_path):  # noqa: F811
    modell.antwort_text, aus = "Ja, die Rechnung stimmt.", {}
    _mit_dienst(modell, tmp_path, lambda url, s: aus.update(doc=_frage(url, s, "passt die so?", auswahl=RECHNUNG)), nativ=True)
    text = json.dumps(aus["doc"], ensure_ascii=False)
    assert "Dem Programm ist aufgefallen" in text and "825,86 statt 823,48" in text and "Ja, die Rechnung stimmt" not in text and "nichts selbst nachrechnen" not in text  # eine Prüffrage: Programmsatz (belegurteil)


def test_ein_befund_gilt_nur_fuer_seinen_zug(modell, tmp_path):  # noqa: F811
    def ablauf(url, s):
        _frage(url, s, "passt die so?", auswahl=RECHNUNG)
        modell.bodies.clear()
        _frage(url, s, "Danke. Passt dir Dienstag oder ist Mittwoch besser?")

    modell.antwort_text = "Dienstag passt."
    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    assert len(modell.bodies) == 1, "keine Korrektur wegen eines Befunds aus der Frage davor"
