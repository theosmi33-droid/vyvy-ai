"""Beweisprüfer (vyvy_core/beweis.py) mit von Hand geschriebenen Formeln: Was das Programm aus richtigen, falschen und unsinnigen Formeln macht. Nachweisstand: Code; wie gut das Modell die Formeln schreibt, misst nur tools/live/beweis_lauf.py."""

import json
import re
from pathlib import Path

import pytest

from vyvy_core import beweis as B

DATEN = Path(__file__).parent / "daten"
FAELLE = {f["name"]: f for n in ("", "2", "3") for f in json.loads((DATEN / f"alltagsprobe{n}.json").read_text(encoding="utf-8"))}


def _pruefe(name: str, *regeln: str) -> B.Ergebnis:
    return B.pruefe(B.nummeriere([(b[0], b[1]) for b in FAELLE[name]["belege"]]), list(regeln))


def _aus_beispiel(text: str) -> B.Blatt:
    belege: list[tuple[str, list[str]]] = []
    for z in text.splitlines():
        if z.startswith("BELEG"):
            belege.append((z.split("(")[1][:-1], []))
        else:
            t = re.sub(r"\s*\[[A-Z]\] ", " | ", z.split(": ", 1)[1])
            t = re.sub(r"(?<![A-Za-z])[A-Z]:(?=\d)", "", t)
            belege[-1][1].append(t.removeprefix(" | "))
    return B.nummeriere([(n, "\n".join(x)) for n, x in belege])


@pytest.mark.parametrize("frage, antwort", B.BEISPIELE)
def test_die_beispiele_fuer_das_modell_sind_selbst_richtig(frage: str, antwort: str) -> None:
    blatt = _aus_beispiel(frage)
    assert blatt.text == frage
    e = B.pruefe(blatt, json.loads(antwort)["regeln"])
    assert e.status == "SICHER" and all(x.stimmt and (not x.auffaellig or "Locher“ steht nur in" in x.text) for x in e.befunde), [x.text for x in e.befunde]


@pytest.mark.parametrize("name, regeln, stuecke", [
    ("v073_cafe_kassenbuch_mai", ["F6..F12 = F^+D-E", "Z13 = F12"], ["1.901,60", "2.046,60"]),
    ("v096_hofladen_lager_juni", ["F5..F10 = C+D-E"], ["64", "46"]),
    ("v050_pflege_fahrtenbuch_juni", ["F7..F14 = E-D", "Z15 = SUMME(F7:F14)"], ["293", "239"]),
    ("fs04", ["E4..E8 = (C-B)*60/45", "D17..D17 = B*C", "Z18 = SUMME(D17:D17)", "Z19 = Z18*19/119", "B17 = SUMME(E4:E8)"], ["8", "10"]),
])
def test_ein_fehler_wird_an_seiner_stelle_gemeldet(name: str, regeln: list[str], stuecke: list[str]) -> None:
    e = _pruefe(name, *regeln)
    text = " ".join(x.text for x in e.befunde if not x.stimmt or x.auffaellig)
    assert e.status == "SICHER" and all(s in text for s in stuecke), (e, [x.text for x in e.befunde])


def test_richtige_belege_stimmen() -> None:
    e = _pruefe("Bäckerei Lieferung Rechnung ok", "F18..F20 = C*E", "Z13 = SUMME(F18:F20)", "Z14 = 7%*Z13", "Z15 = Z13+Z14", "C18 = C6", "C19 = C7", "C20 = C8")
    assert e.status == "SICHER" and all(x.stimmt for x in e.befunde) and len(e.befunde) == 2


@pytest.mark.parametrize("regeln", [
    ["F18..F20 = C+E", "Z13 = SUMME(C18:C20)"],  # falsche Rechenart, falsche Spalte: mehrere Brüche
    ["C18 = C8", "C19 = C6", "C20 = C7"],  # Artikel vertauscht zugeordnet
    ["Z14 = 19%*Z13"],  # ein Satz, der nicht auf dem Beleg steht
    ["Q99 = A1", "Z13 = Z999", "Unsinn", "Z13 = (((", "Z13 = 1/0"],
    [],
])
def test_falsch_verstandener_aufbau_wird_nie_zur_abweichung(regeln: list[str]) -> None:
    e = _pruefe("Bäckerei Lieferung Rechnung ok", *regeln)
    assert all(x.stimmt and not x.auffaellig for x in e.befunde), [x.text for x in e.befunde]


def test_eine_zeile_mit_anderer_spaltenzahl_hat_keine_spalten() -> None:
    b = B.nummeriere([("k.pdf", "Datum | Zweck | Ein | Aus | Stand\n01.03. | Porto |  | 12,40 | 107,60\n02.03. | Marken |  | 7,60 | 100,00\nSumme | 60,00 | 20,00 | ")])
    assert b.wert("C", 4) is None and b.wert("Z", 4) == 20 and b.wert("Y", 4) == 60


def test_die_grammatik_laesst_nur_formeln_zu() -> None:
    """Die Schreibweise der Beispiele geht durch die Leseregel; freie Beträge kommen in ihr nicht vor."""
    for _, antwort in B.BEISPIELE:
        regeln = json.loads(antwort)["regeln"]
        assert len(B.lies_regeln(regeln)) == len(regeln)
    assert B.lies_regeln(["Der Betrag ist 12,40 €"]) == []


RECHNUNG = """Rechnung 17
Pos | Artikel | Menge | Einh. | Preis | Betrag
1 | Kette | 3 | Stk | 24,50 | 73,50
2 | Schlauch 28 | 4 | Stk | 6,90 | 27,60
3 | Reifen | 2 | Stk | 31,00 | 62,00
4 | Klingel | 5 | Stk | 4,20 | {klingel}
Netto | {netto}
19 % MwSt. | {steuer}
Gesamt | {gesamt}"""
RICHTIG = {"klingel": "21,00", "netto": "184,10", "steuer": "34,98", "gesamt": "219,08"}
REGELN = ["F3..F6 = C*E", "F7 = SUMME(F3:F6)", "F8 = 19%*F7", "F9 = F7+F8"]


def _rechnung(regeln: list[str], **anders: str) -> B.Ergebnis:
    return B.pruefe(B.nummeriere([("r.pdf", RECHNUNG.format(**{**RICHTIG, **anders}))]), regeln)


@pytest.mark.parametrize("ersatz", [
    {}, {0: "F3..F6 = B*D"}, {0: "E3..E6 = C*D"}, {0: "F3..F6 = C*E*(1-D%)"}, {0: "F3..F4 = C*E"}, {1: "F7 = SUMME(E3:E5)"}, {2: "F8 = F7*19/119"},
])
def test_verzaehlte_buchstaben_grenzen_und_steuerformen_berichtigt_das_programm(ersatz: dict[int, str]) -> None:
    regeln = [ersatz.get(i, r) for i, r in enumerate(REGELN)]
    e = _rechnung(regeln)
    assert e.status == "SICHER" and all(x.stimmt and not x.auffaellig for x in e.befunde), (e.grund, [x.text for x in e.befunde])
    falsch = _rechnung(regeln, klingel="12,00")
    assert any(not x.stimmt and "21,00" in x.text and "12,00" in x.text for x in falsch.befunde), falsch


@pytest.mark.parametrize("regel", ["F8 = F9*3", "F9 = F7+17", "F9 = F8", "F9 = F7-F8"])
def test_eine_falsch_gemeinte_stelle_ist_kein_befund_und_keine_bestaetigung(regel: str) -> None:
    e = _rechnung([*REGELN[:2], regel])
    assert e.status == "UNSICHER" and not e.befunde, [x.text for x in e.befunde]


def test_was_nur_auf_einem_beleg_steht_faellt_auf_und_andere_kennungen_auch() -> None:
    a = "Bestellung\nNr. | Artikel | Menge\nT-1 | Toner cyan TN-240 | 2\nT-2 | Toner gelb TN-240 | 3\nT-3 | Toner schwarz TN-240 | 4\nT-9 | Papier | 7"
    b = "Lieferschein\nNr. | Artikel | Geliefert\nT-1 | Toner cyan TN-240 | 2\nT-2 | Toner gelb TN-240 | 3\nT-4 | Toner schwarz TN-247 | 4"
    e = B.pruefe(B.nummeriere([("b.pdf", a), ("l.pdf", b)]), ["C9 = C3", "C10 = C4", "C11 = C5"])
    text = " ".join(x.text for x in e.befunde)
    assert "„Papier“ steht nur in „b.pdf“" in text and "verschiedene Kennungen" in text and all(x.stimmt for x in e.befunde)


def test_zwei_belege_ohne_vergleich_sind_nicht_bestaetigt() -> None:
    e = B.pruefe(B.nummeriere([("r.pdf", RECHNUNG.format(**RICHTIG)), ("l.pdf", "Lieferschein\nKette 3 Stück")]), REGELN)
    assert e.status == "UNSICHER" and "nicht miteinander verglichen" in e.grund


def test_jede_zahl_traegt_ihren_buchstaben() -> None:
    b = B.nummeriere([("r.pdf", "Leistung | Menge × Satz | Betrag\nHaushalt | 7,75 Std. × 38,60 € | 299,15 €\nWege | 4 × 4,90 € | 19,60 €\nSumme | 318,75 €\ndarin 19 % MwSt. 50,89 EUR, netto 267,86 EUR\n12 Stk Fichte 150–175 cm 15,80 13% 189,60\nIBAN DE00 1234 5678 0000 1111 22 · Tel. 0941 000 25 44\nZahlbar bis 28.12.2026, Rechnung 26-0871")])
    assert {k: str(b.wert(*k)) for k in (("B", 2), ("D", 2), ("C", 2), ("D", 3), ("Z", 4), ("Y", 5), ("Z", 5), ("A", 6), ("Y", 6), ("Z", 6))} == {
        ("B", 2): "7.75", ("D", 2): "38.60", ("C", 2): "299.15", ("D", 3): "4.90", ("Z", 4): "318.75", ("Y", 5): "50.89", ("Z", 5): "267.86", ("A", 6): "12", ("Y", 6): "15.80", ("Z", 6): "189.60"}
    assert not b.zahlen[7] and not b.zahlen[8] and "B:7,75 Std. × D:38,60 €" in b.text


def test_ein_unterschied_zwischen_belegen_ist_ein_hinweis_und_nur_bei_gleicher_art() -> None:
    a = "Angebot\nArtikel | Menge | Preis\nKette | 3 | 24,50\nReifen | 2 | 31,00\nSumme | 135,50"
    c = "Rechnung\nArtikel | Menge | Preis\nKette | 5 | 24,50\nReifen | 2 | 31,00\nSumme | 184,50"
    b = B.nummeriere([("a.pdf", a), ("r.pdf", c)])
    e = B.pruefe(b, ["B8 = B3", "B9 = B4", "C8 = C3", "C9 = C4", "Z10 = Z5"])
    assert [x.auffaellig for x in e.befunde] == [True] and "Kette" in e.befunde[0].text and "Summe" not in e.befunde[0].text
    assert not [x for x in B.pruefe(b, ["B8 = C3"]).befunde if x.auffaellig]


@pytest.mark.parametrize("regel, ist, meldet", [("Z7 = SUMME(F3:F6)", "163,10", True), ("Z7 = SUMME(F3:F6)", "148,10", True), ("Z7 = SUMME(F3:F6)", "97,33", False)])
def test_eine_summe_faellt_nur_mit_einem_typischen_fehler_auf(regel: str, ist: str, meldet: bool) -> None:
    """Fehlt ein Posten oder sind Ziffern vertauscht, steht es da; passt gar nichts zusammen, hat das Modell den Bereich falsch verstanden."""
    e = _rechnung([REGELN[0], regel], netto=ist)
    assert any(x.auffaellig or not x.stimmt for x in e.befunde) is meldet, (e.grund, [x.text for x in e.befunde])


def test_der_zweite_blick_entscheidet_ob_ein_bruch_zaehlt() -> None:
    b = B.nummeriere([("r.pdf", RECHNUNG.format(**{**RICHTIG, "klingel": "12,00"}))])
    offen = B.kandidaten(b, REGELN)
    assert offen and "21,00" in B._behauptung(b, offen[0]) and "12,00" in B._behauptung(b, offen[0])
    frage = B.blick_nachrichten(b, "{}", offen[0])
    assert [m["role"] for m in frage[-3:]] == ["user", "assistant", "user"] and frage[:-2] == B.nachrichten(b)  # derselbe Anfang: Der Beleg wird nicht neu gelesen
    ja = B.pruefe_mit_blick(b, REGELN, {g.ziel: "fehler" for g in offen})
    assert any("21,00" in x.text and "12,00" in x.text and (x.auffaellig or not x.stimmt) for x in ja.befunde)
    for urteil in ("formel", "erklaert"):
        nein = B.pruefe_mit_blick(b, REGELN, {g.ziel: urteil for g in offen})
        assert nein.status == "UNSICHER" and not any(x.auffaellig or not x.stimmt for x in nein.befunde)
    gut = B.nummeriere([("r.pdf", RECHNUNG.format(**RICHTIG))])
    assert not B.kandidaten(gut, REGELN) and B.pruefe_mit_blick(gut, REGELN, {}).status == "SICHER"
