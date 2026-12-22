"""Excel-Check für die Faktenkarte: Umfang je Blatt und was beim Durchsehen auffällt – Fehlerwerte, Formeln auf leere Zellen oder Text, Lücken, Zahlen als Text, Summen, ausgeblendete Blätter, Zeilen und Spalten.

Grundsatz: Ein falscher Alarm ist schlimmer als ein fehlender Befund. Gemeldet wird nur die Ausnahme in einem sonst klaren Muster (eine leere Zelle in einer gefüllten Spalte, eine Summe mit eindeutigem Bereich);
eine vorbereitete Leerzeile, eine Spalte für Bemerkungen oder „Gesamt“ unter Netto und Steuer ist kein Befund. Nichts wird berichtigt. Gelesen wird fortlaufend und nur bis MAX_ZELLEN, damit eine große Datei
weder Speicher noch Zeit frisst. Ergebnisse von Formeln sind die, die Excel in der Datei gespeichert hat; fehlen alle (die Datei wurde nie in Excel gerechnet), rechnet vyvy_core/buerodatei.py eine kleine Mappe selbst.
"""

from __future__ import annotations

import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from statistics import median

from . import buerodatei as B
from . import geschuetzt as G
from . import tools as T
from .bueroweg import MAX_ENTPACKT, ki_hinweis

MAX_ZELLEN = 200_000  # je Datei
MAX_BEFUNDE = 10  # je Blatt gezeigt, danach die Zahl der übrigen
MAX_BESTAETIGT = 5
MAX_ADRESSEN = 8
SELBST_RECHNEN = 2_000  # so viele Formeln höchstens, wenn die Datei keine Ergebnisse trägt
MAX_SCHRITTE = 1_000_000  # je Blatt für das Nachrechnen der Summen; darüber bleiben die übrigen Summen ungeprüft

_FEHLER_DE = {"#VALUE!": "#WERT!", "#REF!": "#BEZUG!", "#N/A": "#NV", "#NUM!": "#ZAHL!", "#SPILL!": "#ÜBERLAUF!"}
_FEHLER = {"#DIV/0!", "#NAME?", "#NULL!", "#CALC!", "#KALK!", *_FEHLER_DE, *_FEHLER_DE.values()}
_BEZUG = re.compile(r"(?<![\w:$!.'\]])(?:(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d{1,7})(?![\w(:!.])")
_RUNDEN = re.compile(r"\s*ROUND\((.*),\s*\d+\s*\)\s*", re.I)
_NUR_RECHNUNG = re.compile(r"[\d.\s+\-*/()^%§]*")
_SUM = re.compile(r"=\s*SUM\(\s*\$?([A-Z]{1,3})\$?(\d{1,7})\s*:\s*\$?([A-Z]{1,3})\$?(\d{1,7})\s*\)\s*", re.I)
_SUMMENWORT = re.compile(r"(?i)\s*(?:gesamt|summe|total|gesamtsumme|endsumme|insgesamt)\s*(?:\(?(?:eur|euro|€|chf|netto)\)?)?\s*:?\s*")
_ANDERE_ZEILE = re.compile(r"(?i)netto|brutto|\bust\b|mwst|steuer|summe|gesamt|total|rabatt|skonto|nachlass|versand|porto|fracht|übertrag|saldo|anzahlung|abzüglich|abzgl|zzgl|davon|durchschnitt|mittelwert|anteil|vorjahr|budget|\bplan\b|\bziel\b")
_ZEITTEXT = re.compile(r"\d{1,4}[.:/-]\d{1,2}(?:[.:/-]\d{1,4})?(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?")  # ein getipptes Datum oder eine Uhrzeit: damit rechnet Excel
_JAHR = re.compile(r"(?:19|20)\d{2}")
_ZAHLTEXT = re.compile(r"[-+]?(?:\d{1,3}(?:[.' ]\d{3})+|\d+)(?:[.,]\d+)?(?:\s?(?:€|EUR|CHF|%))?")
_GELDTEXT = re.compile(r"[-+]?(?:\d{1,3}(?:[.' ]\d{3})+|\d+),\d{2}(?:\s?(?:€|EUR|CHF))?|[-+]?\d{1,3}(?:'\d{3})+\.\d{2}")


@dataclass
class _Blatt:
    name: str
    zellen: dict[tuple[int, int], object] = field(default_factory=dict)  # (Zeile, Spalte) -> Wert, bei einer Formel ihr Ergebnis oder None
    formeln: dict[tuple[int, int], str] = field(default_factory=dict)
    gelesen: bool = True
    vollstaendig: bool = True


def _buchstabe(spalte: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(spalte)


def _nummer(buchstaben: str) -> int:
    from openpyxl.utils import column_index_from_string

    return column_index_from_string(buchstaben.upper())


def _ort(z: tuple[int, int]) -> str:
    return f"{_buchstabe(z[1])}{z[0]}"


def _orte(zellen: list[tuple[int, int]]) -> str:
    namen = [_ort(z) for z in zellen[:MAX_ADRESSEN]]
    if len(zellen) > MAX_ADRESSEN:
        return ", ".join(namen) + f" und {len(zellen) - MAX_ADRESSEN} weiteren"
    return " und ".join([", ".join(namen[:-1]), namen[-1]]) if len(namen) > 1 else namen[0]


def _zeilen(ws):
    ws.reset_dimensions()  # der eingetragene Umfang eines Blatts stimmt nicht immer; gezählt wird, was da ist
    return enumerate(ws.iter_rows(values_only=True), 1)


def _lies(pfad: Path) -> tuple[list[_Blatt], list[str]]:
    from openpyxl import load_workbook

    with zipfile.ZipFile(pfad) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_ENTPACKT:
            raise ValueError("entpackt zu groß")
    wb = load_workbook(str(pfad), read_only=True)
    blaetter, versteckt, uebrig = [], [], MAX_ZELLEN
    felder = MAX_ZELLEN * 20  # auch leere Plätze kosten Zeit: eine einzelne Zelle weit rechts oder unten zählt mit
    try:
        for ws in wb.worksheets:
            b = _Blatt(ws.title, gelesen=uebrig > 0)
            blaetter.append(b)
            if ws.sheet_state != "visible":
                versteckt.append(ws.title)
            if not b.gelesen:
                continue
            for r, werte in _zeilen(ws):
                felder -= max(1, len(werte))
                for c, v in enumerate(werte, 1):
                    if v is None:
                        continue
                    uebrig -= 1
                    if not isinstance(v, str) and hasattr(v, "ref"):  # Matrixformel oder Datentabelle
                        v = getattr(v, "text", None) or "="
                    if isinstance(v, str) and v.startswith("="):
                        b.formeln[(r, c)], v = v, None
                    b.zellen[(r, c)] = v
                if uebrig <= 0 or felder <= 0:
                    uebrig, b.vollstaendig = 0, False
                    break
    finally:
        wb.close()
    if any(b.formeln for b in blaetter):
        _ergebnisse(pfad, blaetter)
    return blaetter, versteckt


def _ergebnisse(pfad: Path, blaetter: list[_Blatt]) -> None:
    from openpyxl import load_workbook

    wb = load_workbook(str(pfad), read_only=True, data_only=True)
    gefunden = 0
    try:
        for b in blaetter:
            if not b.formeln:
                continue
            letzte = max(r for r, _ in b.formeln)
            for r, werte in _zeilen(wb[b.name]):
                if r > letzte:
                    break
                for c, v in enumerate(werte, 1):
                    if v is not None and (r, c) in b.formeln:
                        b.zellen[(r, c)] = v
                        gefunden += 1
    finally:
        wb.close()
    if not gefunden and sum(len(b.formeln) for b in blaetter) <= SELBST_RECHNEN and sum(len(b.zellen) for b in blaetter) <= 10 * SELBST_RECHNEN and all(b.gelesen and b.vollstaendig for b in blaetter):
        try:
            gerechnet = B.berechne_xlsx(pfad)
        except Exception:  # noqa: BLE001 - eine Formel, die das Programm nicht rechnet: dann gibt es für diese Mappe keine Ergebnisse
            return
        je_name = {b.name: b for b in blaetter}
        for (name, adresse), v in gerechnet.items():
            m = re.fullmatch(r"([A-Z]+)(\d+)", adresse)
            je_name[name].zellen[(int(m.group(2)), _nummer(m.group(1)))] = v


def _zahl(v: object) -> Decimal | None:
    return Decimal(str(v)) if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) else None


# ---------------------------------------------------------------- Formeln
def _gestalt(formel: str) -> tuple[str, list[re.Match]] | None:
    """Eine Formel nur aus Bezügen, Zahlen und Grundrechenarten (auch in ROUND) als Muster mit § je Bezug; sonst None: in WENN, SVERWEIS oder einer Verkettung ist eine leere Zelle oder ein Text Absicht."""
    treffer = list(_BEZUG.finditer(formel))
    rest = _BEZUG.sub("§", formel[1:])
    if m := _RUNDEN.fullmatch(rest):
        rest = m.group(1)
    return (rest.strip(), treffer) if treffer and len(treffer) <= 50 and rest.count("§") == len(treffer) and _NUR_RECHNUNG.fullmatch(rest) else None


def _faktoren(muster: str) -> list[bool]:
    """Je Bezug: steht er direkt an * oder / oder ganz allein? Ein leerer Summand ist üblich (Einnahme oder Ausgabe), ein leerer Faktor nicht."""
    stellen = [m.start() for m in re.finditer("§", muster)]
    return [muster == "§" or muster[:i].rstrip()[-1:] in ("*", "/") or muster[i + 1:].lstrip()[:1] in ("*", "/") for i in stellen]


def _formelbefunde(b: _Blatt, alle: dict[str, _Blatt]) -> tuple[dict[tuple[int, int], str], list[str]]:
    """Formeln, die mit Text rechnen (je Zelle ein Satz), und Formeln, die mit einer leeren Zelle rechnen."""
    feste = {r for (r, c) in b.zellen if (r, c) not in b.formeln}
    mit_text: dict[tuple[int, int], str] = {}
    leer: dict[tuple[int, str], list[tuple[tuple[int, int], str]]] = defaultdict(list)
    durch_null: list[str] = []
    anzahl: Counter = Counter()
    for ort, formel in b.formeln.items():
        g = _gestalt(formel)
        if g is None:
            continue
        muster, treffer = g
        rechnet = re.search(r"[+\-*/^]", muster) is not None
        anzahl[(ort[1], muster)] += 1
        belegt, leere = 0, []
        teiler = [muster[: x.start()].rstrip().endswith("/") for x in re.finditer("§", muster)]
        for m, faktor, teilt in zip(treffer, _faktoren(muster), teiler):
            name = (m.group(1) or m.group(2) or "").replace("''", "'")
            ziel = alle.get(name) if name else b
            if ziel is None or not ziel.gelesen or not ziel.vollstaendig:
                belegt = -100  # nicht nachsehbar: kein Urteil über diese Formel
                break
            z = (int(m.group(4)), _nummer(m.group(3)))
            wo = _ort(z) + (f" im Blatt „{name}“" if name and name != b.name else "")
            if z not in ziel.zellen:
                if faktor:
                    leere.append(wo)
                continue
            belegt += 1
            v = ziel.zellen[z]
            if teilt and b.zellen[ort] is None and _zahl(v) == 0:  # ohne gespeichertes Ergebnis (nie in Excel geöffnet) steht der Fehlerwert nicht in der Datei
                durch_null.append(f"Die Formel in {_ort(ort)} teilt durch null ({wo} ist 0)")
            if rechnet and _zahl(b.zellen[ort]) is None and isinstance(v, str) and v.strip() and v.strip() not in _FEHLER and T.parse_amount(v) is None and not _ZEITTEXT.fullmatch(v.strip()) and ort not in mit_text:
                kurz = v.strip() if len(v.strip()) <= 30 else v.strip()[:30] + " …"
                mit_text[ort] = f"Die Formel in {_ort(ort)} rechnet mit dem Text „{kurz}“ in {wo}"
        if belegt >= 0 and leere and (belegt or len(treffer) == 1) and ort[0] in feste:
            leer[(ort[1], muster)].append((ort, leere[0]))
    aus = []
    for schluessel, funde in leer.items():
        if len(funde) == 1 or 4 * len(funde) <= anzahl[schluessel]:  # viele gleiche Formeln auf leere Zellen sind eine Vorlage, keine Ausnahme
            aus += [f"Die Formel in {_ort(ort)} rechnet mit der leeren Zelle {wo}" for ort, wo in funde]
    return mit_text, [*durch_null[:MAX_BEFUNDE], *aus]


# ---------------------------------------------------------------- Spalten
def _spaltenbefunde(b: _Blatt) -> tuple[list[str], list[str]]:
    """Zahlen als Text und leere Zellen in sonst gefüllten Spalten."""
    spalten: dict[int, list[int]] = defaultdict(list)
    je_zeile: Counter = Counter()
    for r, c in b.zellen:
        spalten[c].append(r)
        je_zeile[r] += 1
    als_text, luecken = [], []
    for c in sorted(spalten):
        zeilen = sorted(spalten[c])
        texte = [(r, v.strip()) for r in zeilen if isinstance(v := b.zellen[(r, c)], str)]
        kopf = texte[0] if texte and texte[0][0] == zeilen[0] else None
        zahlen = sum(1 for r in zeilen if _zahl(b.zellen[(r, c)]) is not None)
        zahltexte = [r for r, t in texte if (r, t) != kopf and not _JAHR.fullmatch(t) and _ZAHLTEXT.fullmatch(t) and not re.match(r"[-+]?0\d", t) and T.parse_amount(re.sub(r"\s?%$", "", t)) is not None]
        andere = len(texte) - len(zahltexte) - (1 if kopf else 0)
        if zahltexte and zahlen >= 3 and zahlen > len(zahltexte) and andere * 5 <= zahlen:
            als_text.append(f"{'Zahl' if len(zahltexte) == 1 else 'Zahlen'} als Text gespeichert in {_orte([(r, c) for r in zahltexte])}; Summen übergehen sie")
        elif not zahlen and len(zahltexte) >= 3 and andere <= 0 and all(_GELDTEXT.fullmatch(b.zellen[(r, c)].strip()) for r in zahltexte):
            als_text.append(f"Spalte {_buchstabe(c)}: {len(zahltexte)} Zahlen sind als Text gespeichert ({_ort((zahltexte[0], c))} bis {_ort((zahltexte[-1], c))}); Summen übergehen sie")
        spanne = zeilen[-1] - zeilen[0] + 1
        if len(zeilen) >= 10 and len(zeilen) < spanne <= 2 * len(zeilen):
            da = set(zeilen)
            ueblich = median(je_zeile[r] for r in zeilen)
            leer = [r for r in range(zeilen[0] + 1, zeilen[-1]) if r not in da and je_zeile[r] >= max(1, ueblich / 2)]
            if leer and len(leer) <= max(1, len(zeilen) // 20):
                luecken.append(f"Leere {'Zelle' if len(leer) == 1 else 'Zellen'} {_orte([(r, c) for r in leer])} in der sonst gefüllten Spalte {_buchstabe(c)}" + (f" („{kopf[1][:30]}“)" if kopf else ""))
    return als_text, luecken


# ---------------------------------------------------------------- Summen
def _beschriftung(b: _Blatt, r: int) -> str:
    return " ".join(v for c in range(1, 8) if isinstance(v := b.zellen.get((r, c)), str))


def _toleranz(werte: list[Decimal]) -> Decimal:
    return Decimal("0.0051") if all(-x.as_tuple().exponent <= 2 for x in werte) else max(Decimal("0.01"), Decimal("0.0051") * len(werte))


def _summensatz(ort: tuple[int, int], genannt: Decimal, von: tuple[int, int], bis: tuple[int, int], summe: Decimal, gut: bool) -> str:
    bereich = f"{_ort(von)} bis {_ort(bis)} ergeben {G.zeige(summe)}"
    return f"Summe in {_ort(ort)} stimmt ({bereich})" if gut else f"Summe in {_ort(ort)} nennt {G.zeige(genannt)}, {bereich} (Differenz {G.zeige(abs(genannt - summe))})"


def _ausgelassen(b: _Blatt, ort: tuple[int, int], letzte: int, bereiche: dict[int, list[tuple[int, int]]]) -> list[int]:
    """Datenzeilen zwischen dem Ende einer SUM-Formel und ihrer eigenen Zelle: lückenlos anschließend, von derselben Art wie die letzte gezählte Zeile, von keiner anderen Summe der Spalte gezählt und nicht
    selbst Steuer, Rabatt oder Zwischensumme."""
    r, c = ort
    zeilen = list(range(letzte + 1, r))
    if not 1 <= len(zeilen) <= 3 or (letzte, c) not in b.zellen:
        return []
    muster = _BEZUG.sub("§", b.formeln.get((letzte, c), ""))
    for z in zeilen:
        if _zahl(b.zellen.get((z, c))) is None or _BEZUG.sub("§", b.formeln.get((z, c), "")) != muster or _ANDERE_ZEILE.search(_beschriftung(b, z)) or any(von <= z <= bis for von, bis in bereiche[c]):
            return []
    return zeilen


def _spaltensummen(b: _Blatt) -> tuple[list[str], list[str]]:
    gut, offen = [], []
    summenzeilen = {r: c for (r, c), v in sorted(b.zellen.items(), reverse=True) if isinstance(v, str) and _SUMMENWORT.fullmatch(v)}  # Zeile -> erste Spalte mit dem Wort
    bereiche: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for f in b.formeln.values():
        if (m := _SUM.fullmatch(f)) and m.group(1).upper() == m.group(3).upper():
            bereiche[_nummer(m.group(1))].append((int(m.group(2)), int(m.group(4))))
    schritte = 0
    kandidaten = [(r, c) for (r, c), f in b.formeln.items() if _SUM.fullmatch(f)] + [(r, c) for (r, c) in b.zellen if r in summenzeilen and c > summenzeilen[r] and (r, c) not in b.formeln]
    for ort in sorted(kandidaten):
        if schritte > MAX_SCHRITTE:
            break
        r, c = ort
        genannt = _zahl(b.zellen.get(ort))
        if m := _SUM.fullmatch(b.formeln.get(ort, "")):
            von, bis = (int(m.group(2)), _nummer(m.group(1))), (int(m.group(4)), _nummer(m.group(3)))
            if von[1] != c or bis[1] != c or not von[0] <= bis[0] < r:
                continue
            if fehlt := _ausgelassen(b, ort, bis[0], bereiche):
                was = f"{_ort((fehlt[0], c))} ({G.zeige(_zahl(b.zellen[(fehlt[0], c)]))})" if len(fehlt) == 1 else f"{_ort((fehlt[0], c))} bis {_ort((fehlt[-1], c))}"
                alle = [_zahl(b.zellen.get((z, c))) for z in range(von[0], fehlt[-1] + 1)]
                richtig = "" if None in alle else f"; {_ort(von)} bis {_ort((fehlt[-1], c))} ergeben {G.zeige(sum(alle, Decimal(0)))}"
                offen.append(f"Die Summe in {_ort(ort)} rechnet {_ort(von)} bis {_ort(bis)} und lässt {was} aus{richtig}")
                continue
            if r not in summenzeilen or genannt is None or bis[0] - von[0] > MAX_ZELLEN:
                continue
            schritte += bis[0] - von[0] + 1
            bereich = [(z, c) for z in range(von[0], bis[0] + 1) if (z, c) in b.zellen]
            if not bereich or any(b.zellen[z] is None for z in bereich):
                continue
            werte = [x for z in bereich if (x := _zahl(b.zellen[z])) is not None]
            summe = sum(werte, Decimal(0))
            stimmt = abs(summe - genannt) <= _toleranz(werte)
            (gut if stimmt else offen).append(_summensatz(ort, genannt, von, bis, summe, stimmt))
            continue
        if genannt is None:
            continue
        zeilen = []
        z = r - 1
        while (x := _zahl(b.zellen.get((z, c)))) is not None and z not in summenzeilen:
            zeilen.append((z, x))
            z -= 1
        schritte += len(zeilen) + 1
        zeilen.reverse()
        if len(zeilen) < 2 or _zahl(b.zellen.get((z, c))) is not None or any(_ANDERE_ZEILE.search(_beschriftung(b, z)) for z, _ in zeilen) or any(_SUM.fullmatch(b.formeln.get((z, c), "")) for z, _ in zeilen):
            continue
        jahr_oben = zeilen[0][1] == zeilen[0][1].to_integral_value() and 1900 <= zeilen[0][1] <= 2100  # eine Jahreszahl als Überschrift
        if jahr_oben and len(zeilen) > 2 and abs(sum((x for _, x in zeilen[1:]), Decimal(0)) - genannt) <= _toleranz([x for _, x in zeilen]):
            zeilen = zeilen[1:]
        werte = [x for _, x in zeilen]
        summe = sum(werte, Decimal(0))
        von, bis = (zeilen[0][0], c), (zeilen[-1][0], c)
        if abs(summe - genannt) <= _toleranz(werte):
            gut.append(_summensatz(ort, genannt, von, bis, summe, True))
            continue
        keine_summe = jahr_oben or abs(genannt) < max(abs(x) for x in werte) or abs(genannt - summe) * 2 > sum(abs(x) for x in werte)  # ein Durchschnitt, ein Höchstwert, eine Kennzahl
        gerundet = genannt in (1, 100) and abs(genannt - summe) * 50 <= genannt  # Anteile, die gerundet nicht genau 100 ergeben
        if not keine_summe and not gerundet:
            offen.append(_summensatz(ort, genannt, von, bis, summe, False))
    return gut, offen


def _zeilensummen(b: _Blatt) -> tuple[list[str], list[str]]:
    """Eine Spalte „Summe“: nachgerechnet wird die Zeile links davon, und nur, wenn das für mindestens vier von fünf Zeilen aufgeht. Sonst ist die Spalte etwas anderes, zum Beispiel Menge mal Preis."""
    gut, offen, schritte = [], [], 0
    for (kopf, c), v in sorted(b.zellen.items()):
        if not (isinstance(v, str) and _SUMMENWORT.fullmatch(v)) or c < 3 or _zahl(b.zellen.get((kopf + 1, c))) is None or schritte > MAX_SCHRITTE:
            continue
        stimmt, falsch = 0, []
        r = kopf + 1
        while (genannt := _zahl(b.zellen.get((r, c)))) is not None:
            werte = []
            links = c - 1
            while links >= 1 and (x := _zahl(b.zellen.get((r, links)))) is not None:
                werte.append(x)
                links -= 1
            schritte += len(werte) + 1
            if len(werte) >= 2:
                summe = sum(werte, Decimal(0))
                if abs(summe - genannt) <= _toleranz(werte):
                    stimmt += 1
                else:
                    falsch.append(_summensatz((r, c), genannt, (r, links + 1), (r, c - 1), summe, False))
            r += 1
        if stimmt < 3 or stimmt * 5 < (stimmt + len(falsch)) * 4:
            continue
        if falsch:
            offen += falsch
        else:
            gut.append(f"Summen in Spalte {_buchstabe(c)} stimmen ({stimmt} Zeilen)")
    return gut, offen


# ---------------------------------------------------------------- die Karte
def _befunde(b: _Blatt, alle: dict[str, _Blatt]) -> tuple[list[str], list[str]]:
    fehler: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for ort, v in sorted(b.zellen.items()):
        if isinstance(v, str) and v.strip() in _FEHLER:
            fehler[_FEHLER_DE.get(v.strip(), v.strip())].append(ort)
    if not b.vollstaendig:
        return [], [f"Fehlerwert {code} in {_orte(orte)}" for code, orte in fehler.items()]
    mit_text, leere = _formelbefunde(b, alle)
    for code, orte in fehler.items():  # Fehler und Ursache in einem Satz
        for ort in [o for o in orte if o in mit_text]:
            mit_text[ort] += f" und zeigt {code}"
            orte.remove(ort)
    als_text, luecken = _spaltenbefunde(b)
    gut_s, offen_s = _spaltensummen(b)
    gut_z, offen_z = _zeilensummen(b)
    return (gut_s + gut_z)[:MAX_BESTAETIGT], [*(f"Fehlerwert {code} in {_orte(orte)}" for code, orte in fehler.items() if orte), *offen_s, *offen_z, *mit_text.values(), *leere, *als_text, *luecken]


def _umfang(b: _Blatt) -> str:
    if not b.gelesen:
        return "nicht gelesen"
    if not b.zellen:
        return "leer"
    zahl = f"{len({r for r, _ in b.zellen})} Zeilen, {len({c for _, c in b.zellen})} Spalten" + (f", {len(b.formeln)} Formeln" if b.formeln else "")
    return zahl if b.vollstaendig else "mindestens " + zahl


def pruefe(pfad: Path) -> dict:
    """{"felder", "pruefungen", "hinweise"} für vyvy_core/faktenkarte.py. Eine beschädigte oder entpackt zu große Datei wirft."""
    blaetter, versteckt = _lies(pfad)
    alle = {b.name: b for b in blaetter}
    pruefungen: list[dict] = []
    for b in blaetter:
        if not b.gelesen or not b.zellen:
            continue
        gut, offen = _befunde(b, alle)
        vorn = f"Blatt „{b.name}“: "
        pruefungen += [{"ok": True, "text": vorn + t} for t in gut] + [{"ok": False, "text": vorn + t} for t in offen[:MAX_BEFUNDE]]
        if len(offen) > MAX_BEFUNDE:
            pruefungen.append({"ok": False, "text": f"{vorn}und {len(offen) - MAX_BEFUNDE} weitere"})
    verborgen = [f"Ausgeblendete{'s Blatt' if len(versteckt) == 1 else ' Blätter'}: " + ", ".join(f"„{n}“" for n in versteckt)] if versteckt else []
    verborgen += [was.replace("ausgeblendet", f"ausgeblendet im Blatt „{n}“", 1) for n, was in B.verborgen_xlsx(pfad, {b.name: b.zellen for b in blaetter}).items() if was != B.BLATT_WEG]
    zeile = "; ".join(verborgen)
    hinweise = [zeile[0].upper() + zeile[1:]] if zeile else []
    hinweise += ki_hinweis("\n".join({v for b in blaetter for v in b.zellen.values() if isinstance(v, str)}))
    if any(not b.gelesen or not b.vollstaendig for b in blaetter):
        hinweise.append(f"Sehr große Datei: gelesen und geprüft wurden die ersten {f'{MAX_ZELLEN:,}'.replace(',', '.')} Zellen")
    return {"felder": [{"bezeichnung": f"Blatt „{b.name}“", "wert": _umfang(b)} for b in blaetter], "pruefungen": pruefungen, "hinweise": hinweise}
