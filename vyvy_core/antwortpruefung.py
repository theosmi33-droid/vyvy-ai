"""Der fertige Text gegen das, was das Programm schon weiß: seine eigene Rechnung, die Worte der Person, den Aufbau einer Excel-Formel. Kein Modellaufruf, keine Fallnummer.

Anlass (23.12.2026): Das Programm hatte 892,50 Euro gerechnet, die Antwort nannte 637,25 als Gesamtbetrag; ein Schreiben nannte „71,25 Euro weniger“ statt 148,75; eine Absage dankte für ein Vorstellungsgespräch, das
niemand erwähnt hat. Der Kern ruft `beanstande` über geschuetzt.pruefen auf; was hier steht, führt zu einem neuen Versuch mit genau dieser Angabe, und nach zwei Versuchen bekommt die Person gar keine Antwort. Darum
gilt überall: im Zweifel nichts beanstanden. Eine unabhängige Durchsicht fand in der ersten Fassung über dreißig richtige Sätze, die sie abgelehnt hätte; sie stehen jetzt als Tests da. Die Messung
(tools/lab_checks.py) hat eigene Regeln; gleiche Regeln in beiden würden sich gegenseitig bestätigen."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from . import tools as T

_ZAHL = r"\d{1,3}(?:[.'’]\d{3})+(?:,\d{1,4})?|\d+(?:,\d{1,4})?"
_GELD = re.compile(rf"(?<![\d.,'’])({_ZAHL})\s*(?:€|(?:euro?|chf|franken)\b|fr\.)|(?:€|\beur\b|\bchf\b|\bfr\.)\s*({_ZAHL})(?![\d]|[.,'’]\d)", re.I)
_SCHREIBEN = re.compile(r"(?i)\b(?:schreib|formulier|verfass|entwirf|entwerf|setz\w*\s+\w+\s+auf|antwort)\w*")
_ANREDE = re.compile(r"(?im)^\s*(?:sehr\s+geehrte\w*|guten\s+(?:tag|morgen)|hallo|liebe\w*|grüezi|servus|moin)\b")
_GRUSS = re.compile(r"(?i)\b(?:mit\s+(?:freundlichen|besten|herzlichen|vielen|freundlichem|bestem|herzlichem)|freundliche|viele|beste|herzliche|liebe|schöne)\s+gr(?:ü|ue|u)(?:ß|ss)(?:en|e)?\b")


def ist_schreiben(text: str, anfrage: str) -> bool:
    return bool(_SCHREIBEN.search(anfrage) and (_ANREDE.search(text) or _GRUSS.search(text)))


def _wert(s: str) -> Decimal | None:
    return T.parse_amount(re.sub(r"['’]", ".", s))


def _cent(x: Decimal) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _zeige(x: Decimal) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _saetze(text: str) -> list[str]:
    """Sätze und Zeilen; nach „inkl.“, „zzgl.“, „ca.“ und ähnlichen Kürzeln und in einem Datum endet kein Satz."""
    return [s for s in re.split(r"(?<=[.!?])(?<!\d\.)(?<!inkl\.)(?<!zzgl\.)(?<!exkl\.)(?<!ca\.)(?<!bzw\.)(?<!Nr\.)(?<!MwSt\.)(?<!USt\.)(?<!B\.)(?<!z\.)\s+|\n+", text) if s.strip()]


# ---------------------------------------------------------------- Summen einer Steuerrechnung
_ROLLEN = {"brutto": r"\bbrutto\w*", "netto": r"\bnetto\w*", "steuer": r"\b(?:umsatzsteuer|mehrwertsteuer|mwst|ust)\b"}
_TRENNT = re.compile(r"[|;()]|,(?!\d)|\s[+–−=-]\s|\b(?:und|sowie|plus|zuzüglich|zzgl|abzüglich|minus)\b\.?", re.I)
_KEINE_STEUER = re.compile(r"(?i)\b(?:ohne|inklusive|inkl\.?|einschließlich|einschliesslich|mit|samt|exkl\.?|vor|nach)\s+(?:\w+\s+)?(?:umsatzsteuer|mehrwertsteuer|mwst|ust)\b|\b(?:umsatzsteuer|mehrwertsteuer|mwst|ust)\.?\s+(?:auf|aus)\b|gesamt|summe|endbetrag|insgesamt")
_GESAMT = re.compile(r"(?i)\b(?:gesamtbetrag|gesamtsumme|gesamtpreis|endbetrag|insgesamt)\b[^.]{0,40}$")
_ANDERER_BETRAG = re.compile(r"(?i)\b(?:skonto|rabatt|nachlass|anzahlung|teilbetrag|teilzahlung|abschlag\w*|restbetrag|restzahlung|rest|raten?|monatsrate\w*|einzelpreis\w*|stückpreis\w*|stundensatz\w*|stundenlohn|je|pro|à|ein(?:e|er|es)?\s+(?:position|stück|stunde|tisch|stuhl)|zwischensumme|position\s+\d+)\b|\b[Ee]in(?:e|er|es)?\s+(?-i:[A-ZÄÖÜ])\w+\s+(?:kostet|liegt|macht|kommt)\b")
_UNGEFAEHR = re.compile(r"(?i)\b(?:rund|etwa|ca\.?|circa|ungefähr|knapp|gut|gerundet|fast|über|unter|bis\s+zu|mindestens|höchstens)\s*$")
_ALT = r"(?:ursprünglich\w*|zuletzt|früher\w*|vorherig\w*|vorher|zuvor|bisherig\w*|bisher|alte[nrms]?)"
_ALT_DAVOR = re.compile(rf"(?i)\b{_ALT}\b[^,;]{{0,60}}$")
_ALT_IRGENDWO = re.compile(rf"(?i)\b(?:{_ALT}|vergleich\w*|statt|anstatt|ersetzt|zuerst|zuletzt|anfangs|davor|war|waren|gewesen)\b")
_NEU_DAVOR = re.compile(r"(?i)\b(?:jetzt|nun|nunmehr|neu\w*|korrigiert\w*|aktuell\w*|auf|statt|durch|sondern|gilt|gelten)\b[^,;]*$")
_MEHR_WENIGER = re.compile(r"(?i)^\s*(?:(?:netto|brutto)\s+)?(?:weniger|mehr(?!\s+(?:als|zu))|günstiger|billiger|niedriger|geringer|höher|teurer)\b")
_UNTERSCHIED = re.compile(r"(?i)\b(?:unterschied|differenz|ersparnis)\w*\s*(?:beträgt|von|ist|liegt\s+bei|:)\s*$")


def _zelle(satz: str, von: int, bis: int) -> tuple[str, str]:
    """Was zu einem Betrag gehört: der Text davor und danach bis zum nächsten Trenner (Strich, Klammer, „+“, „=“, Komma, „und“) oder Betrag."""
    davor, danach = satz[:von], satz[bis:]
    for m in _GELD.finditer(davor):
        davor = " " * m.end() + davor[m.end():]
    stuecke = [m.end() for m in _TRENNT.finditer(davor)]
    naechster = min([m.start() for m in _TRENNT.finditer(danach)] + [m.start() for m in _GELD.finditer(danach)] + [len(danach)])
    return davor[stuecke[-1] if stuecke else 0:].strip(), danach[:naechster]


def _rolle(davor: str, danach: str) -> str:
    """Netto, brutto oder Steuer, wenn das Wort eindeutig zum Betrag gehört: direkt dahinter („375 Euro netto“) oder als einziges davor in derselben Zelle („Umsatzsteuer: 71,25 Euro“)."""
    for r, rx in _ROLLEN.items():
        if re.match(rf"\s*{rx}", danach, re.I):
            return r
    da = [r for r, rx in _ROLLEN.items() if re.search(rx, davor, re.I)]
    if len(da) != 1 or (da[0] == "steuer" and _KEINE_STEUER.search(davor)):
        return ""
    return da[0]


def summen(text: str, werte: dict, lauf) -> list[str]:
    """Nach einer Korrektur der Person, die das Programm selbst nachgerechnet hat (`neu_vom_programm`), und in einem Schreiben zur letzten Steuerrechnung des Gesprächs: ein Netto-, Brutto-, Steuer- oder Gesamtbetrag, der zu
    keiner Rechnung passt; der geltende Betrag als früherer ausgegeben; ein falscher Unterschied. Nennt die Person mehrere Prozentsätze, geht es um Skonto, Raten, Einzelpreise oder ungefähre Angaben, schweigt die Prüfung."""
    from . import geschuetzt as G

    person = f"{getattr(lauf, 'menschlich', '')}\n{lauf.anfrage}"
    if len(set(re.findall(r"(\d+(?:,\d+)?)\s*(?:%|prozent)", person, re.I))) > 1:
        return []
    neu, zulaessig = getattr(lauf, "neu_vom_programm", None) or {}, set()
    if neu:
        netto, brutto = neu.get("gesamt_netto"), neu.get("gesamt_brutto")
    elif ist_schreiben(text, lauf.anfrage) and "gesamt_brutto" in werte:  # die erste Steuerrechnung des Laufs hat der Kern aus dem Gespräch übernommen; spätere können den früheren Betrag nachrechnen oder einen Teil davon
        paare = [tuple(_cent(x) for x in nb) for e in lauf.rechenlog if e and (nb := G.netto_brutto(e, f"{lauf.kontext}\n{lauf.anfrage}", lauf.rechnungen)) is not None]
        if not paare:
            return []
        netto, brutto = paare[0]
        zulaessig = {x for n, b in paare for x in (n, b, b - n)} | {_cent(x) for x in lauf.rechnungen.values()}
    else:
        return []
    if netto is None or brutto is None:
        return []
    soll = {"netto": netto, "brutto": brutto, "steuer": brutto - netto}
    ersetzt = getattr(lauf, "ersetzt", None) or {}
    alt = {"netto": _cent(ersetzt["gesamt_netto"]), "brutto": _cent(ersetzt["gesamt_brutto"]), "steuer": _cent(ersetzt["gesamt_brutto"] - ersetzt["gesamt_netto"])} if {"gesamt_netto", "gesamt_brutto"} <= set(ersetzt) else {}
    genannt = {w for m in _GELD.finditer(person) if (w := _wert(m.group(1) or m.group(2))) is not None}
    zulaessig |= genannt | set(soll.values())
    alt_gemeint = bool(_ALT_IRGENDWO.search(text))
    funde: list[str] = []
    for satz in _saetze(re.sub(r"\(?\d+(?:,\d+)?\s*(?:%|Prozent\b)\)?", " ", text.replace("*", ""))):
        if _ANDERER_BETRAG.search(satz):
            continue
        for m in _GELD.finditer(satz):
            x = _wert(m.group(1) or m.group(2))
            if x is None or _UNGEFAEHR.search(satz[:m.start()]):
                continue
            davor, danach = _zelle(satz, m.start(), m.end())
            if re.search(r"(?i)\b(?:nicht|kein\w*)\s*$", satz[:m.start()]):  # „keine 571,20 Euro mehr“
                continue
            if _MEHR_WENIGER.match(satz[m.end():]) or _UNTERSCHIED.search(satz[:m.start()]):
                if alt and x not in {abs(soll[r] - alt[r]) for r in soll} | genannt:
                    funde.append(f"Der Unterschied zum früheren Betrag ist brutto {_zeige(abs(soll['brutto'] - alt['brutto']))} und netto {_zeige(abs(soll['netto'] - alt['netto']))}, nicht {_zeige(x)}: nenne den richtigen oder lass ihn weg")
                continue
            if re.search(r"(?i)\bvon\s*$", satz[:m.start()]) and re.match(r"(?i)\s*(?:netto\s+|brutto\s+)?auf\b", satz[m.end():]):  # „sinkt von 571,20 Euro auf 380,80 Euro“
                continue
            if _ALT_DAVOR.search(davor) and not _NEU_DAVOR.search(davor):
                if x in soll.values() and x not in alt.values() and not re.search(r"(?i)\b(?:gilt|gelten|bleib\w*|weiter\w*|unverändert\w*)\b", satz):
                    funde.append(f"{_zeige(x)} ist der geltende Betrag: nenne ihn nicht als früheren („{satz[:60]}“)")
                continue
            rolle = _rolle(davor, danach)
            if not rolle and not (neu and _GESAMT.search(davor)):
                continue
            if x in zulaessig or (x in alt.values() and (alt_gemeint or not rolle or alt[rolle] != x)):
                continue
            wort = {"netto": "Der Gesamtbetrag netto", "brutto": "Der Gesamtbetrag brutto", "steuer": "Die Umsatzsteuer"}.get(rolle, "Der Gesamtbetrag brutto")
            funde.append(f"{wort} ist {_zeige(soll[rolle or 'brutto'])} (vom Programm gerechnet), im Text steht {_zeige(x)}")
    return list(dict.fromkeys(funde))


# ---------------------------------------------------------------- offen dastehende Rechnungen
_EINHEIT = r"(?:\s*(?:€|(?:euro?|chf|franken|stunden|std|h|minuten|min|km|stück|tage?)\b\.?))?"
_KETTE = rf"(?:{_ZAHL}){_EINHEIT}(?:\s*[+–−×x*·-]\s*(?:{_ZAHL}){_EINHEIT}){{1,15}}"
_GLEICH = re.compile(rf"(?i)(?<![\d.,])({_KETTE})\s*=\s*(-?(?:{_ZAHL}))(?![\d]|[.,]\d)")
_IN_KLAMMERN = re.compile(rf"(?i)\b(?:beträgt|sind|ergibt|ergeben|macht|lautet|wäre|wären)\s+({_ZAHL}){_EINHEIT}\s*\(\s*((?:{_ZAHL}){_EINHEIT}(?:\s*\+\s*(?:{_ZAHL}){_EINHEIT}){{1,15}})\s*\)")
_MONAT_AM_ENDE = re.compile(r"(?i)(?:januar|jänner|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember)$")
_URTEIL = re.compile(r"(?i)\b(?:falsch\w*|stimmt|stimmen|statt|richtig\w*|korrekt\w*|nicht|kein\w*|fehler\w*|wrong|incorrect|not)\b")


def _rechne(kette: str) -> tuple[Decimal, Decimal] | None:
    """Ergebnis und Spielraum: Ein Faktor mit Nachkommastellen kann gerundet dastehen („7,33 Stunden × 45 Euro = 330,00 Euro“)."""
    teile = re.split(r"\s*([+–−×x*·-])\s*", re.sub(rf"(?i)({_ZAHL}){_EINHEIT}", r"\1", kette).strip())
    werte = [_wert(t) for t in teile[::2]]
    if any(w is None for w in werte) or len(teile) % 2 == 0:
        return None
    halb = [Decimal("0.5").scaleb(-len(t.partition(",")[2])) if "," in t else Decimal(0) for t in teile[::2]]
    summe, produkt, zeichen, spiel = Decimal(0), werte[0], 1, Decimal(0)
    for i, (op, w) in enumerate(zip(teile[1::2], werte[1:]), 1):
        if op in "×x*·":
            spiel += halb[i] * abs(produkt) + halb[i - 1] * abs(w)
            produkt *= w
        else:
            summe, produkt, zeichen = summe + zeichen * produkt, w, 1 if op == "+" else -1
    return summe + zeichen * produkt, spiel


def _steht_frei(davor: str) -> bool:
    """Beginnt hier eine Rechnung, oder ist es nur ihr hinterer Teil („3 Monate × 49,90 + 29“), eine Uhrzeit, ein Datum?"""
    davor = davor.rstrip()
    if not davor:
        return True
    if re.search(r"[+–−×x*·:/÷%'’-]$", davor) and not re.search(r"[A-Za-zÄÖÜäöüß)]:$", davor):
        return False
    return not re.search(r"[\d(]", re.split(r"[;,]|:\s|[.!?]\s", davor + " ")[-1]) and not _MONAT_AM_ENDE.search(davor)


def nachgerechnet(text: str, vorlage: str = "") -> list[str]:
    """Eine einfache Rechnung, die in der Antwort offen dasteht, wird nachgerechnet: „18,5 + 7 = 24,5“ oder „beträgt 56 (20 + 30)“, in einer Zeile, ohne Prozent, Geteilt, Klammerrechnung, Uhrzeit, Spanne oder gemischte
    Einheiten. Steht im selben Satz, dass etwas falsch oder richtig ist, zitiert er vielleicht eine fremde Rechnung und bleibt außen vor; ebenso, was wörtlich in der `vorlage` steht (Übersetzen eines Textes mit falscher Rechnung)."""
    glatt = lambda t: re.sub(r"[^\d+×x*·=−–,.-]", "", t)  # noqa: E731
    schon_da, funde = glatt(vorlage), []
    for zeile in text.split("\n"):
        if len(zeile) > 600 or not ("=" in zeile or "(" in zeile):
            continue
        for satz in _saetze(re.sub(r"^\s*(?:[-•]|\d{1,2}[.)])\s+", "", zeile.replace("**", ""))):
            if "%" in satz or _URTEIL.search(satz):
                continue
            treffer = [(m.group(1), m.group(2)) for m in _GLEICH.finditer(satz) if _steht_frei(satz[:m.start()]) and not re.match(r"\s*(?:\w+\s*)?[+–−×x*·:/÷=-]\s*\d", satz[m.end():])]
            treffer += [(m.group(2), m.group(1)) for m in _IN_KLAMMERN.finditer(satz)]
            for kette, genannt in treffer:
                einheiten = {e.lower() for e in re.findall(r"(?i)\b(?:stunden|std|h|minuten|min)\b", kette)}
                if einheiten & {"stunden", "std", "h"} and einheiten & {"minuten", "min"} or re.fullmatch(r"\s*\d+\s*[–-]\s*\d+\s*", kette):
                    continue
                if re.match(rf"\s*\d+\s*[–-]\s", kette) and re.search(r"[×x*·]", kette) or (schon_da and f"{glatt(kette)}={genannt}" in schon_da):  # „Position 1 – 4 × 80 Euro“
                    continue
                ergebnis, ist = _rechne(kette), _wert(genannt.lstrip("-"))
                if ergebnis is None or ist is None:
                    continue
                soll, spiel = ergebnis
                ist = -ist if genannt.startswith("-") else ist
                if abs(soll - ist) > Decimal("0.5").scaleb(-len(genannt.partition(",")[2])) + spiel + Decimal("0.0001"):
                    funde.append(f"{' '.join(kette.split())} ergibt {_zeige(soll)}, nicht {genannt}")
    return list(dict.fromkeys(funde))[:3]


# ---------------------------------------------------------------- erfundene Umstände
_KONTAKT = r"((?:Vorstellungs|Bewerbungs|Kennenlern|Telefon|Beratungs|Erst)?[Gg]espräch\w*|Telefonat\w*|Besichtigung\w*|Besuch(?:e?s|e|en)?|Treffens?)"
_DANK_DAFUER = re.compile(rf"\b[Dd]ank\w*\s+(?:\w+\s+)?für\b(?:[^.,;\n]|,\s+(?:die|das|den|der)\s+(?:Sie|wir)\b){{0,160}}?\b{_KONTAKT}\b")
_NACH_UNSEREM = re.compile(rf"\b[Nn]ach\s+(?:unser(?:em|er)|Ihr(?:em|er))\s+(?:\w+\s+)?{_KONTAKT}\b")
_DANACH = re.compile(rf"\b(?:[Nn]ach|[Ii]n|[Bb]ei|[Ww]ährend)\s+(?:unser(?:em|er)|dem|der|Ihr(?:em|er))\s+(?:\w+\s+)?{_KONTAKT}\b[^.\n]{{0,60}}\b(?:besprochen|vereinbart|erwähnt|gesagt|gezeigt|gesehen|senden|schicken|übersenden|erhalten|melden)\b")
_BELEGT = {"gespräch": r"gespräch|besproch|sprach|gesproch|telefon|angerufen|anruf|interview|termin|getroffen|treffen|vorgestellt|vorstell", "telefon": r"telefon|angerufen|anruf|gesproch|gespräch", "besichtig": r"besichtig|besuch|termin|vor\s+ort|angesehen|angeschaut",
           "besuch": r"besuch|termin|vor\s+ort|vorbei|getroffen|treffen", "treffen": r"treffen|getroffen|termin|gespräch|besprech"}


def erfundener_kontakt(text: str, lauf) -> list[str]:
    """Ein Schreiben dankt für ein Gespräch, ein Telefonat, ein Treffen oder einen Besuch oder beruft sich darauf, und weder die Person noch ihre Unterlagen sagen etwas davon."""
    if not ist_schreiben(text, lauf.anfrage):
        return []
    quelle, funde = f"{lauf.kontext}\n{lauf.anfrage}\n{lauf.daten}".lower(), []
    for m in [*_DANK_DAFUER.finditer(text), *_NACH_UNSEREM.finditer(text), *_DANACH.finditer(text)]:
        stamm = next((s for s in _BELEGT if s in m.group(1).lower()), "")
        if stamm and not re.search(_BELEGT[stamm], quelle):
            funde.append(f"Von „{m.group(1)}“ steht nichts im Auftrag: lass das weg und erfinde keine Umstände")
    return list(dict.fromkeys(funde))[:2]


# ---------------------------------------------------------------- Excel-Formeln
_AUFRUF = re.compile(r"\b(SUMMEWENNS|SUMMEWENN|ZÄHLENWENNS|ZÄHLENWENN|MITTELWERTWENNS|MITTELWERTWENN|SVERWEIS|WVERWEIS)\(", re.I)
_MUSTER = {  # B: Bereich, K: Kriterium oder Wert, Z: Zahl, W: Wahrheitswert; ein + wiederholt das letzte Paar
    "SUMMEWENN": ("BK", "BKB"), "MITTELWERTWENN": ("BK", "BKB"), "ZÄHLENWENN": ("BK",), "SUMMEWENNS": ("BBK+",), "MITTELWERTWENNS": ("BBK+",), "ZÄHLENWENNS": ("BK+",),
    "SVERWEIS": ("KBZ", "KBZW"), "WVERWEIS": ("KBZ", "KBZW")}
_BAU = {"SUMMEWENN": "SUMMEWENN(Suchbereich;Kriterium;Summenbereich)", "MITTELWERTWENN": "MITTELWERTWENN(Suchbereich;Kriterium;Wertebereich)", "ZÄHLENWENN": "ZÄHLENWENN(Bereich;Kriterium)",
        "SUMMEWENNS": "SUMMEWENNS(Summenbereich;Suchbereich1;Kriterium1;…)", "MITTELWERTWENNS": "MITTELWERTWENNS(Wertebereich;Suchbereich1;Kriterium1;…)", "ZÄHLENWENNS": "ZÄHLENWENNS(Bereich1;Kriterium1;…)",
        "SVERWEIS": "SVERWEIS(Suchwert;Bereich;Spaltennummer;FALSCH)", "WVERWEIS": "WVERWEIS(Suchwert;Bereich;Zeilennummer;FALSCH)"}
_BEREICH = re.compile(r"(?:(?:'[^']+'|[\wÄÖÜäöüß.]+)!)?\$?[A-Z]{0,3}\$?\d{0,7}:\$?[A-Z]{0,3}\$?\d{0,7}|[A-Za-zÄÖÜäöüß_]\w*\[[^\]]+\]", re.I)


def _argumente(rest: str) -> list[str] | None:
    """Die Argumente eines Aufrufs ab der öffnenden Klammer; None, wenn sie nicht schließt."""
    tiefe, zitat, teile, wort = 1, False, [], ""
    for z in rest:
        if z in "\"„“”":
            zitat = not zitat if z == '"' else z == "„" or (not zitat and z == "“")
        if not zitat and z == "(":
            tiefe += 1
        elif not zitat and z == ")":
            tiefe -= 1
            if tiefe == 0:
                return [*teile, wort.strip()]
        if z == ";" and not zitat and tiefe == 1:
            teile.append(wort.strip())
            wort = ""
        else:
            wort += z
    return None


def _art(a: str) -> str:
    if _BEREICH.fullmatch(a):
        return "B"
    if re.match(r"[\"„“”]", a):
        return "K"
    if re.fullmatch(r"(?i)falsch|wahr|0|1", a):
        return "W"
    return "?"  # Zelle, Zahl, Name, verschachtelter Aufruf: könnte vieles sein


def _passt(arten: list[str], muster: str, bereich_als_kriterium: bool) -> bool:
    if muster.endswith("+"):
        kopf = len(muster) - 3
        if len(arten) < kopf + 2 or (len(arten) - kopf) % 2:
            return False
        muster = muster[:kopf] + "BK" * ((len(arten) - kopf) // 2)
    if len(arten) != len(muster):
        return False
    erlaubt = {"B": "B?", "K": "KW?B" if bereich_als_kriterium else "KW?", "Z": "W?", "W": "W?"}
    return all(a in erlaubt[m] for a, m in zip(arten, muster))


def formeln(text: str) -> list[str]:
    """Excel-Aufrufe mit Bedingung oder Verweis, deren Angaben in Zahl oder Reihenfolge nicht zum Aufbau der Funktion passen: So eine Formel lehnt Excel ab, oder sie rechnet das Falsche."""
    funde = []
    for m in _AUFRUF.finditer(text):
        name, argumente = m.group(1).upper(), _argumente(text[m.end():m.end() + 400])
        if argumente is None or len(argumente) == 1 or any("…" in a or "..." in a or re.search(r"(?i)bereich|kriteri|such", a) for a in argumente):  # „SUMMEWENN()“ im Fließtext, Kommas statt Semikolon, der Aufbau in Worten
            continue
        if not any(_passt([_art(a) for a in argumente], muster, "VERWEIS" not in name) for muster in _MUSTER[name]):
            funde.append(f"Die Formel {name} ist so nicht gültig. Aufbau: {_BAU[name]}")
    return list(dict.fromkeys(funde))


def beanstande(text: str, werte: dict, lauf) -> list[str]:
    return summen(text, werte, lauf) + nachgerechnet(text, f"{lauf.kontext}\n{lauf.anfrage}") + erfundener_kontakt(text, lauf) + formeln(text)


# ---------------------------------------------------------------- Unterschrift
_SELBST = re.compile(r"(?i)\bich\s+(?:bin|heiße|heisse)\b|\bmein\s+name\b|\bunter(?:schr|zeichn|schreib)\w*|\bgru(?:ß|ss)\s+von\b|\bim\s+(?:namen|auftrag)\s+von\b|\babsender\w*|\bgezeichnet\b")
_NAME = r"[A-ZÄÖÜ][\wäöüß.-]+(?:[ ]+[A-ZÄÖÜ][\wäöüß-]+){0,3}"
_NACH_GRUSS = re.compile(rf"(\s*,?[ ]*(?:\n+[ ]*)?(?:\*\*)?)({_NAME})((?:\*\*)?[ ]*)(?=\n|$)")


def _gezeichnet(text: str) -> tuple[int, int, str] | None:
    """Der Name unter dem letzten Gruß: Anfang, Ende, Name."""
    stelle = next(reversed([m.end() for m in _GRUSS.finditer(text)]), None)
    m = _NACH_GRUSS.match(text, stelle) if stelle is not None else None
    return (m.start(2), m.end(2), m.group(2)) if m else None


def unterschrift(text: str, frage: str, auswahl: str = "") -> str:
    """Unter einem neu geschriebenen Schreiben steht nicht der Name von jemandem, ÜBER den oder AN den geschrieben wird: Hat er die mitgeschickte Nachricht selbst unterschrieben oder nennt die Frage ihn mit „Herr“, „Frau“
    oder „Kollege“, wird er zu [Ihr Name]. Schreibt die Person für jemanden oder nennt sie sich selbst, bleibt der Name. Der Aufrufer lässt Bearbeitungen eines eigenen Textes aus."""
    unten = _gezeichnet(text)
    if unten is None or not _SCHREIBEN.search(frage) or _SELBST.search(frage):
        return text
    von, bis, name = unten
    nachname = re.escape(name.split()[-1])
    if re.search(rf"\b(?:für|als|namens)\s+(?:(?:herrn?|frau|kolleg\w*)\s+)?(?:\w+\s+)?{nachname}\b", frage, re.I):
        return text
    fremder = _gezeichnet(auswahl) if auswahl else None
    fremd = (fremder is not None and fremder[2].split()[-1] == name.split()[-1]) or re.search(rf"\b(?:[Hh]errn?|[Ff]rau|[Kk]olleg(?:e|en|in))\s+(?:Dr\.\s+|Prof\.\s+)?(?:[A-ZÄÖÜ][\wäöüß-]+\s+)?{nachname}\b", frage)
    return text[:von] + "[Ihr Name]" + text[bis:] if fremd else text
