"""Der fertige Text gegen das, was das Programm schon weiß: seine eigene Rechnung, die Worte der Person, den Aufbau einer Excel-Formel. Kein Modellaufruf, keine Fallnummer.

Anlass (23.12.2026): Das Programm hatte 892,50 Euro gerechnet, die Antwort nannte 637,25 als Gesamtbetrag; ein Schreiben nannte „71,25 Euro weniger“ statt 148,75; eine Absage dankte für ein Vorstellungsgespräch, das
niemand erwähnt hat. Der Kern ruft `beanstande` über geschuetzt.pruefen auf; was hier steht, führt zu einem neuen Versuch mit genau dieser Angabe, und nach zwei Versuchen bekommt die Person gar keine Antwort. Darum
gilt überall: im Zweifel nichts beanstanden. Eine unabhängige Durchsicht fand in der ersten Fassung über dreißig richtige Sätze, die sie abgelehnt hätte; sie stehen jetzt als Tests da. Die Messung
(tools/lab_checks.py) hat eigene Regeln; gleiche Regeln in beiden würden sich gegenseitig bestätigen."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from . import tools as T
from . import verify as V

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
_ANDERER_BETRAG = re.compile(r"(?i)\b(?:skonto|rabatt|nachlass|anzahlung|teilbetrag|teilzahlung|abschlag\w*|restbetrag|restzahlung|rest|raten?|monatsrate\w*|zwischensumme|porto|versand\w*|mahngebühr\w*|guthaben|gutschrift)\b")
_UNGEFAEHR = re.compile(r"(?i)\b(?:rund|etwa|ca\.?|circa|ungefähr|knapp|gut|gerundet|fast|über|unter|bis\s+zu|mindestens|höchstens)\s*$")
_BETRAGSWORT = r"(?:(?:netto|brutto|gesamt|rechnungs|end|angebots)*(?:betrag\w*|preis\w*|summe\w*)|netto\w*|brutto\w*|umsatzsteuer|mwst|wert)"
_ALT_WORT = r"(?:ursprünglich\w*|früher\w*|vorherig\w*|bisherig\w*|alte[nrms]?)"
_ALS_ALT = re.compile(rf"(?i)\b{_ALT_WORT}\s+(?:{_BETRAGSWORT}\s+){{1,2}}(?:von\s+|war\s+|waren\s+|lag\s+bei\s+|betrug\s+|:\s*)?$|\bstatt\s+(?:bisher\s+|zuvor\s+)?(?:der\s+|den\s+)?$|\b(?:vorher|zuvor|bisher|früher)\s+(?:waren\s+es\s+|war\s+es\s+)?$")
_ALS_NEU = re.compile(rf"(?i)\b(?:jetzt|nun|nunmehr)\s+(?:nur\s+(?:noch\s+)?)?$|\b(?:neue[rnms]?|korrigierte[rnms]?|aktuelle[rnms]?)\s+(?:{_BETRAGSWORT}\s+){{1,2}}(?:von\s+|ist\s+|beträgt\s+|liegt\s+bei\s+|lautet\s+|:\s*)?$")
_MEHR_WENIGER = re.compile(r"(?i)^\s*(?:(?:netto|brutto)\s+)?(?:weniger|mehr(?!\s+(?:als|zu))|günstiger|billiger|niedriger|geringer|höher|teurer)\b")
_UM = re.compile(r"(?i)\b(?:unterschied|differenz|ersparnis)\w*\s*(?:beträgt|von|ist|liegt\s+bei|:)\s*$|\b(?:sink|steig|stieg|sank|reduzier|erhöh|verringer|senk|vermind|ermäßig)\w*\b[^.\d]{0,40}\bum\s*$")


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
    if len(set(re.findall(r"(?<![\d,.])(\d{1,3}(?:,\d{1,3})?)\s*(?:%|prozent)", person, re.I))) > 1:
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
    faktor = brutto / netto if netto else Decimal(1)
    je_stueck = {_cent(y) for x in genannt for y in (x * faktor, x * (faktor - 1), x / faktor)}
    unterschiede = {abs(soll[r] - alt[r]) for r in soll} if alt else set()
    nur_neu, nur_alt = set(soll.values()) - set(alt.values()) - genannt, set(alt.values()) - set(soll.values()) - genannt
    bekannt = zulaessig | genannt | je_stueck | unterschiede | set(soll.values()) | set(alt.values())
    im_gespraech = {w for m in _GELD.finditer(lauf.kontext) if (w := _wert(m.group(1) or m.group(2))) is not None}
    funde: list[str] = []
    for satz in _saetze(re.sub(r"\(?(?<![\d,.])\d{1,3}(?:,\d{1,3})?\s*(?:%|Prozent\b)\)?", " ", text.replace("*", ""))):
        if len(satz) > 1500 or _ANDERER_BETRAG.search(satz):
            continue
        for m in _GELD.finditer(satz):
            x, links, rechts = _wert(m.group(1) or m.group(2)), satz[max(0, m.start() - 120):m.start()], satz[m.end():m.end() + 60]
            if x is None or _UNGEFAEHR.search(links) or re.search(r"(?i)\b(?:nicht|kein\w*)\s*$", links):  # „keine 571,20 Euro mehr“
                continue
            if alt and (_MEHR_WENIGER.match(rechts) or _UM.search(links)):
                if x not in unterschiede | genannt | je_stueck:
                    funde.append(f"Der Unterschied zum früheren Betrag ist brutto {_zeige(abs(soll['brutto'] - alt['brutto']))} und netto {_zeige(abs(soll['netto'] - alt['netto']))}, nicht {_zeige(x)}: nenne den richtigen oder lass ihn weg")
                continue
            if x in nur_neu and _ALS_ALT.search(links):
                funde.append(f"{_zeige(x)} ist der geltende Betrag: nenne ihn nicht als früheren („{satz.strip()[:60]}“)")
                continue
            if x in nur_alt and _ALS_NEU.search(links):
                funde.append(f"{_zeige(x)} ist der frühere Betrag, es gilt brutto {_zeige(brutto)} und netto {_zeige(netto)}")
                continue
            rolle = _rolle(*_zelle(satz, m.start(), m.end())) if x not in bekannt or x in nur_alt else ""
            if x in nur_alt and rolle == "steuer" and x == alt["steuer"] and any(_zeige(n) in satz for n in nur_neu) and _zeige(soll["steuer"]) not in satz and not re.search(rf"(?i)\b(?:{_ALT_WORT}|vorher|zuvor|bisher|zuletzt|statt|waren?)\b|\bvon\s*$", links):
                funde.append(f"Die Umsatzsteuer ist {_zeige(soll['steuer'])} (vom Programm gerechnet), {_zeige(x)} gehört zur früheren Rechnung")
                continue
            if x in bekannt or (x in im_gespraech and re.search(rf"(?i)\b(?:{_ALT_WORT}|vorher|zuvor|bisher|früher|statt|waren?|anfangs|zunächst)\b", links)):  # „ursprünglich waren es 481,95 Euro“ stand so im Gespräch
                continue
            if rolle or (neu and _GESAMT.search(links)):
                wort = {"netto": "Der Gesamtbetrag netto", "brutto": "Der Gesamtbetrag brutto", "steuer": "Die Umsatzsteuer"}.get(rolle, "Der Gesamtbetrag brutto")
                funde.append(f"{wort} ist {_zeige(soll[rolle or 'brutto'])} (vom Programm gerechnet), im Text steht {_zeige(x)}")
    return list(dict.fromkeys(funde))


# ---------------------------------------------------------------- offen dastehende Rechnungen
_EINHEIT = r"(?:\s*(?:€|(?:euro?|chf|franken|stunden?|std|h|minuten?|min|km|stück|tage?|wochen?|monate?)\b\.?))?"
_NORM = {"€": "euro", "eur": "euro", "chf": "franken", "stunden": "h", "stunde": "h", "std": "h", "minuten": "min", "minute": "min", "tage": "tag", "wochen": "woche", "monate": "monat"}
_KETTE = rf"(?:{_ZAHL}){_EINHEIT}(?:\s*[+–−×x*·-]\s*(?:{_ZAHL}){_EINHEIT}){{1,15}}"
_GLEICH = re.compile(rf"(?i)(?<![\d.,])({_KETTE})\s*=\s*(-?(?:{_ZAHL}))(?![\d]|[.,]\d)")
_IN_KLAMMERN = re.compile(rf"(?i)\b(?:beträgt|sind|ergibt|ergeben|macht|lautet|wäre|wären)\s+({_ZAHL}){_EINHEIT}\s*\(\s*((?:{_ZAHL}){_EINHEIT}(?:\s*\+\s*(?:{_ZAHL}){_EINHEIT}){{1,15}})\s*\)")
_MONAT_AM_ENDE = re.compile(r"(?i)(?:januar|jänner|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember)$")
_URTEIL = re.compile(r"(?i)\b(?:falsch\w*|statt|nicht|kein\w*|fehler\w*|wrong|incorrect|not|unstimmig\w*)\b")  # „stimmt“ ohne „nicht“ bestätigt die Rechnung: dann muss sie auch stimmen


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
    seit_zahl = re.split(r"\d", re.split(r"[;,]|:\s|[.!?]\s", davor + " ")[-1])  # „Für 3 Nächte zahlen Sie 3 × 94“: Die 3 davor gehört nur dazu, wenn ein Rechenzeichen folgt
    return not (len(seit_zahl) > 1 and re.search(r"[+–−×x*·:/÷(-]", seit_zahl[-1])) and "(" not in seit_zahl[-1] and not _MONAT_AM_ENDE.search(davor)


def _gleiche_einheit(kette: str, danach: str) -> bool:
    """„4 × 45 Minuten = 3 Stunden“ rechnet um, das prüft hier niemand."""
    einheiten = {_NORM.get(e.lower(), e.lower()) for e in re.findall(r"(?i)€|\b(?:euro?|chf|franken|stunden?|std|h|minuten?|min|tage?|wochen?|monate?)\b", kette)}
    m = re.match(r"(?i)\s*(€|(?:euro?|chf|franken|stunden?|std|h|minuten?|min|tage?|wochen?|monate?|jahre?|kg|g|km|m|cm|liter|l)\b)", danach)
    ziel = _NORM.get(m.group(1).lower(), m.group(1).lower()) if m else ""
    return not (ziel and (ziel not in einheiten if einheiten else ziel not in ("euro", "franken"))) and not re.search(r"(?<![\d.,])\d{1,3},\d{3}(?!\d)", kette)  # „1,200 + 300“: englische Tausender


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
            treffer = [(m.group(1), m.group(2)) for m in _GLEICH.finditer(satz) if _gleiche_einheit(m.group(1), satz[m.end():]) and _steht_frei(satz[:m.start()]) and not re.match(r"\s*(?:\w+\s*)?[+–−×x*·:/÷=-]\s*\d", satz[m.end():])]
            treffer += [(m.group(2), m.group(1)) for m in _IN_KLAMMERN.finditer(satz)]
            for kette, genannt in treffer:
                einheiten = {e.lower() for e in re.findall(r"(?i)\b(?:stunden|std|h|minuten|min)\b", kette)}
                if einheiten & {"stunden", "std", "h"} and einheiten & {"minuten", "min"} or ((b := re.fullmatch(r"\s*(\d+)\s*[–-]\s*(\d+)\s*", kette)) and int(b.group(2)) > int(b.group(1))):
                    continue
                if re.match(rf"\s*\d+\s*[–-]\s", kette) and re.search(r"[×x*·]", kette) or (schon_da and f"{glatt(kette)}={genannt}" in schon_da):  # „Position 1 – 4 × 80 Euro“
                    continue
                ergebnis, ist = _rechne(kette), _wert(genannt.lstrip("-"))
                if ergebnis is None or ist is None:
                    continue
                soll, spiel = ergebnis
                ist = -ist if genannt.startswith("-") else ist
                if abs(soll - ist) > Decimal("0.5").scaleb(-len(genannt.partition(",")[2])) + spiel + (Decimal("0.03") if re.search(r"(?i)franken|chf", satz) else Decimal("0.0001")):  # in der Schweiz wird auf fünf Rappen gerundet
                    funde.append(f"{' '.join(kette.split())} ergibt {_zeige(soll)}, nicht {genannt}")
    return list(dict.fromkeys(funde))[:3]


# ---------------------------------------------------------------- erfundene Umstände
_KONTAKT = r"((?:Vorstellungs|Bewerbungs|Kennenlern|Telefon|Beratungs|Erst)?[Gg]espräch\w*|Telefonat\w*|Besichtigung\w*|Besuch(?:e?s|e|en)?|Treffens?)"
_DANK_DAFUER = re.compile(rf"\b[Dd]ank\w*\s+(?:\w+\s+)?für\b(?:(?!\b(?:freuen|hoffen|laden|bitten|möchten|können|würden|einer|einem|eine|ein)\b)[^.,;\n]|,\s+(?:die|das|den|der)\s+(?:Sie|wir)\b){{0,160}}?\b{_KONTAKT}\b")
_ZEIT_GENOMMEN = re.compile(rf"\b[Zz]eit\s+für\s+(?:das|unser|ein|dieses)\s+(?:\w+\s+)?{_KONTAKT}\s+genommen\b|\b[Bb]ezugnehmend\s+auf\s+(?:unser|das|Ihr)\w*\s+(?:\w+\s+)?{_KONTAKT}\b")
_NACH_UNSEREM = re.compile(rf"\b[Nn]ach\s+(?:unser(?:em|er)|Ihr(?:em|er))\s+(?:\w+\s+)?{_KONTAKT}\b")
_DANACH = re.compile(rf"\b(?:[Nn]ach|[Ii]n|[Bb]ei|[Ww]ährend)\s+(?:unser(?:em|er)|dem|der|Ihr(?:em|er))\s+(?:\w+\s+)?{_KONTAKT}\b[^.\n]{{0,60}}\b(?:besprochen|vereinbart|erwähnt|gesagt|gezeigt|gesehen|senden|schicken|übersenden|melden)\b")
_BELEGT = {"gespräch": r"gespräch|besproch|sprach|gesproch|telefon|angerufen|anruf|interview|termin|getroffen|treffen|vorgestellt|vorstell", "telefon": r"telefon|angerufen|anruf|gesproch|gespräch", "besichtig": r"besichtig|besuch|termin|vor\s+ort|angesehen|angeschaut",
           "besuch": r"besuch|termin|vor\s+ort|vorbei|getroffen|treffen", "treffen": r"treffen|getroffen|termin|gespräch|besprech"}


def erfundener_kontakt(text: str, lauf) -> list[str]:
    """Ein Schreiben dankt für ein Gespräch, ein Telefonat, ein Treffen oder einen Besuch oder beruft sich darauf, und weder die Person noch ihre Unterlagen sagen etwas davon."""
    if not ist_schreiben(text, lauf.anfrage):
        return []
    quelle, funde = V.ohne_ungeprueftes(f"{lauf.kontext}\n{lauf.anfrage}\n{lauf.daten}").lower(), []
    text = V.UNGEPRUEFT.sub(" ", text)
    for m in [*_DANK_DAFUER.finditer(text), *_ZEIT_GENOMMEN.finditer(text), *_NACH_UNSEREM.finditer(text), *_DANACH.finditer(text)]:
        wort = next(g for g in m.groups() if g)
        stamm = next((s for s in _BELEGT if s in wort.lower()), "")
        if stamm and not re.search(_BELEGT[stamm], quelle):
            funde.append(f"Von „{wort}“ steht nichts im Auftrag: lass das weg und erfinde keine Umstände")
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


def ungeprueft_uebernommen(text: str, lauf) -> list[str]:
    """Was die vorige Antwort als ungeprüft markiert hat, steht jetzt ohne Klammer da: Es ist dadurch nicht belegt („Schreib ihm das so“)."""
    if not (offen := " ; ".join(m[1] for m in V.UNGEPRUEFT.finditer(lauf.kontext))):
        return []
    zahlen, tage = V.fraglich(text, lauf)
    da = [T.de_number(x) for x in sorted(zahlen & {Decimal(n) for n in V._numbers(offen)})] + [d for d in tage if d in V._dates(offen)]
    return ["Angaben ohne Quelle: " + ", ".join(da)] if da else []


_FERTIG = re.compile(r"Fertigstellung mit der genannten Dauer \(([^)]*)\) ab Wochenbeginn: bis \w+, (\d{2})\.(\d{2})\.(\d{4}), Kalenderwoche (\d+)")


def ende_uebergangen(text: str, lauf) -> list[str]:
    """Das Programm hat aus Beginn und Dauer das Ende gerechnet, die Antwort nennt einen anderen Tag oder eine andere Woche dafür („ab KW 51“ bei Beginn in KW 50 und drei Wochen Arbeit; Aufgabe 06A)."""
    m = _FERTIG.search(lauf.daten or "")
    if not m or not re.search(r"(?i)\bfertig|\bbis\s+wann|\bwann\b|\brechnen\b|\bende\b|\bdauert", lauf.anfrage):
        return []
    dauer, tag, monat, jahr, kw = m.groups()
    if re.search(rf"\b0?{int(tag)}\.\s?(?:0?{int(monat)}\.|[A-ZÄÖÜ][a-zäöü]+)|(?i:\bKW|\bKalenderwoche)\s*{kw}\b", text) or not re.search(r"\d{1,2}\.\d{1,2}\.|(?i:\bKW|\bKalenderwoche)\s*\d", text):
        return []
    return [f"Beginn plus Dauer ({dauer}) ergibt als Ende den {tag}.{monat}.{jahr} (Kalenderwoche {kw}), so hat es das Programm gerechnet. Nenne dieses Ende"]


_NUR_ANGEKUENDIGT = re.compile(r"(?i)^\W*(?:ich\s+(?:schreibe|erstelle|verfasse|formuliere|entwerfe|bereite|mache)\b|die\s+(?:e-?mail|absage|nachricht|antwort)\s+(?:wird|wurde|ist)\b|hier\s+ist\b)[^\n]{0,160}$")


def nur_angekuendigt(text: str, lauf) -> list[str]:
    """„Ich schreibe die Absage für Frau Koch.“ und sonst nichts: Verlangt war der Text selbst."""
    if _NUR_ANGEKUENDIGT.match(text.strip()) and not re.search(r"(?i)\bdatei|\bword\b|\bexcel|\bpdf\b", f"{text} {lauf.anfrage}"):
        return ["Das kündigt den Text nur an. Schreib den vollständigen Text jetzt hin"]
    return []


_ABZUG = re.compile(r"(?i)(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|prozent)\s*(skonto|rabatt|nachlass)")


def abzug_und_rest(text: str, lauf) -> list[str]:
    """Skonto und Zahlbetrag vertauscht („Der zu überweisende Betrag ist 74,40 Euro“ bei 3 % von 2.480): Die Zahlen stimmen, ihre Namen nicht."""
    from decimal import Decimal as D

    from . import nachrechnung as N

    m = _ABZUG.search(lauf.anfrage)
    betraege = {x for z in re.findall(r"(\d{1,3}(?:[.']\d{3})+(?:,\d{2})?|\d+(?:,\d{2})?)\s*(?:€|euro|eur|chf|franken)", lauf.anfrage, re.I) if (x := N._zahl(z)) is not None} if m else set()
    if len(betraege) != 1:
        return []
    ganz = betraege.pop()
    abzug = (ganz * N._zahl(m[1]) / 100).quantize(D("0.01"))
    deutsch = lambda x: f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")  # noqa: E731
    richtig = f"Du hast Abzug und Zahlbetrag vertauscht. Richtig ist: Zu zahlen sind {deutsch(ganz - abzug)}, der Abzug ({m[2]}) beträgt {deutsch(abzug)}. Schreib genau das"
    for satz in re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])|\n", text.replace("**", "")):
        if re.search(r"(?i)\bnach\s+(?:dem\s+)?abzug|\babzüglich|\bnach\s+skonto", satz):
            continue
        zahlen = {x for z in re.findall(r"\d{1,3}(?:[.']\d{3})+(?:,\d{2})?|\d+(?:[.,]\d{2})?", satz) if (x := N._zahl(z)) is not None}
        if abzug in zahlen and ganz - abzug not in zahlen and re.search(r"(?i)\b(?:zu\s+)?(?:überweis\w*|zahlbetrag|zu\s+zahlen\w*|zahlen\s+sie)\b", satz) and not re.search(r"(?i)skonto|rabatt|nachlass|abzug|weniger|spar", satz):
            return [richtig]
        if ganz - abzug in zahlen and abzug not in zahlen and ganz not in zahlen and re.search(rf"(?i)\b(?:{m[2]}-?\s?betrag|{m[2]}\s+beträgt|{m[2]}\s+ist)\b", satz):
            return [richtig]
    return []


def beanstande(text: str, werte: dict, lauf) -> list[str]:
    from . import bedeutung, befundabgleich, entwurf, schreibpruefung

    return befundabgleich.beanstande(text, lauf) + bedeutung.zeugnis_verkehrt(text, lauf) + nur_angekuendigt(text, lauf) + abzug_und_rest(text, lauf) + ende_uebergangen(text, lauf) + ungeprueft_uebernommen(text, lauf) + entwurf.ungepruefter_betrag(text, lauf) + summen(text, werte, lauf) + nachgerechnet(text, f"{lauf.kontext}\n{lauf.anfrage}") + erfundener_kontakt(text, lauf) + rollen_vertauscht(text, lauf) + formeln(text) + schreibpruefung.beanstande(text, lauf)


# ---------------------------------------------------------------- wer an wen schreibt
_ANTWORT_VERLANGT = re.compile(r"(?i)\b(?:antworte|beantworte|absagen?|zusagen?|abzusagen|zuzusagen|bestätigen?|reagiere)\b|\bschreib\w*\b[^.?!\n]{0,40}\bzurück\b|\bsag\w*\b[^.?!\n]{0,40}\b(?:ab|zu)\b|\blehn\w*\b[^.?!\n]{0,40}\bab\b|\bnimm\b[^.?!\n]{0,40}\ban\b|"
                               r"(?<!soll )(?<!sollen )\b(?:bitte|so)\s+(?:(?:so|bitte|kurz|freundlich|höflich|sachlich|entsprechend|darauf|ihm|ihr|denen)\s+)*antworten\b|"  # „bitte so antworten“ (26.12.2026)
                               r"^\W*antwort(?:en)?(?=\s*(?::|(?:bitte|ihm|ihr|denen|kurz|freundlich|höflich|sachlich)\b))")  # „antwort bitte: …“; „die Antwort fehlt“ ist keiner
_EIGENE_NACHRICHT = re.compile(r"(?i)\b(?:hab(?:e)?\s+ich|ich\s+hab(?:e)?|wir\s+haben|haben\s+wir)\b[^.?!\n]*\b(?:geschickt|geschrieben|gesendet|gemailt|verschickt)\b|\bzurückgeschrieben\b|\bfür\s+mich\b|\bmeine[rn]?\s+(?:mail|nachricht)\b|\bwarte\b|\bnicht\s+geantwortet\b|\b(?:so|das)\s+(?:schicken|senden|rausschicken|abschicken)\b|\bnochmals?\b|\bnoch\s+mal\b")
_WEITERGELEITET = re.compile(r"(?im)^\s*(?:-{3,}|_{3,}|>|von:|an:|gesendet:|from:|betreff:.*\n.*von:)|\bursprüngliche\s+nachricht\b|\bweitergeleitet|\bschrieb\s*:")
_PERSONENNAME = r"(?:(?:Dr\.|Prof\.|Mag\.|Ing\.|DI|Dipl\.-Ing\.)\s+)*(?:[A-ZÄÖÜ]\.\s*|[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?[ ]+){0,2}[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?"
_GEZEICHNET = re.compile(rf"(?:\b(?:Gr(?:ü|ue|u)(?:ß|ss)e?n?|[Dd]ank\s+im\s+Voraus|MfG|VG|LG)\b[ ]*[,.!]?\s*|\b[Dd]ank[ ]*[,.!]?[ ]*\n\s*)({_PERSONENNAME})(?=\s*(?:[,\n(/|–-]|$))")
_ANGEREDET = re.compile(rf"(?m)^\W{{0,3}}(?:Sehr\s+geehrte[rs]?|Liebe[rs]?|Hallo|Guten\s+(?:Tag|Morgen|Abend)|Servus|Grüezi|Moin|Werte[rs]?)[ ]+((?:(?:Herrn?|Frau)\s+)?{_PERSONENNAME})(?=\s*[,!\n])")
_ROLLENZEILE = re.compile(r"\(Die mitgeschickte Nachricht hat ([^()\n]{2,60}?) an ([^()\n]{2,60}?) gerichtet\. \2 ist die Person")
_KEINE_PERSON = re.compile(r"(?i)^(?:damen|herren|team|kollegen|kolleginnen|kundin|kunde|zusammen|alle|ihr\w*|euer|eure)\b")
_JEMAND = re.compile(r"\b(?:[Hh]errn?|[Ff]rau|[Dd]em|[Dd]er)\s+(?:(?:Dr\.|Prof\.)\s+)?((?:[A-ZÄÖÜ][\wäöüß-]+[ ]*){1,3})|\b[Aa]n\s+(?:(?:den|die|das|unsere?n?|meine?n?)\s+)?((?:[A-ZÄÖÜ][\wäöüß-]+[ ]*){1,3})")

_AN_JEMAND = re.compile(r"(?:\b(?i:schreib|sag|antwort|mail|schick|teil)\w*\b[^.?!\n]{0,30}?\b(?:[Hh]errn|[Ff]rau|[Dd]em|[Dd]er)|\b[Aa]n(?:\s+(?:den|die|das|unsere?n?|meine?n?|Herrn?|Frau))*)\s+((?:[A-ZÄÖÜ][\wäöüß-]+[ ]*){1,3})")  # wem die Person jetzt schreiben will; „der Herr Kofler und ich kommen“ nennt keinen Empfänger


def _nachname(name: str) -> str:
    return name.split()[-1].split("-")[-1].lower()


def rollenzeile(frage: str, nachricht: str) -> str:
    """Wer der mitgeschickten Nachricht schrieb und an wen: Das Modell redete sonst die Person selbst an und unterschrieb mit dem Namen des Empfängers (23.12.2026). Nur wenn die Person eine Antwort will und die Nachricht
    genau eine Unterschrift hat. Ohne namentliche Anrede („Sehr geehrte Damen und Herren“, „Guten Tag“) steht nur da, von wem sie kommt: Daran hängt die Rolle nicht (26.12.2026, das Büro schrieb als sein eigener Kunde). Eine weitergeleitete oder eigene Nachricht, ein anderer Mensch in der Frage, der Name des Angeredeten in der Frage (außer „ich bin …“): keine Zeile."""
    unten, oben = list(_GEZEICHNET.finditer(nachricht)), list(_ANGEREDET.finditer(nachricht))
    if len(unten) != 1 or len(oben) > 1 or not _ANTWORT_VERLANGT.search(frage) or _EIGENE_NACHRICHT.search(frage) or _WEITERGELEITET.search(nachricht) or nachricht[unten[0].end():].count("\n") > 6:
        return ""
    absender, angeredet, nur_fest = " ".join(unten[0][1].split()), " ".join(oben[0][1].split()) if oben else "", False
    if re.search(r"(?i)\b(?:ihm|ihn|er)\b", frage) and angeredet.startswith("Herr") or re.search(r"(?i)\b(?:ihr|sie)\b", frage) and angeredet.startswith("Frau"):  # „Sag ihm ab“ zu einer Nachricht an Herrn Lohse: Meist ist er die Person selbst, vielleicht aber der Empfänger. Dann steht nur da, was sicher ist
        nur_fest = True
    if _KEINE_PERSON.search(absender) or angeredet and (_KEINE_PERSON.search(angeredet) or _nachname(absender) == _nachname(angeredet)):
        return ""
    ich = re.search(r"(?i)\b(?:ich\s+bin|mein\s+name\s+ist|ich\s+heiße)\s+(?:(?:der|die|das)\s+)?((?:[\wäöüß.-]+\s*){1,3})", frage)
    if ich and any(w in ich[1].lower() for w in re.findall(r"[a-zäöüß]{3,}", absender.lower())):  # der eigene Text
        return ""
    rest = frage.replace(ich[0], " ") if ich else frage
    if angeredet and re.search(rf"(?i)\b{re.escape(_nachname(angeredet))}\b", rest) or any(_nachname(absender) not in (m[1] or m[2]).lower() for m in _JEMAND.finditer(rest)):
        return ""
    if not angeredet:
        return f"(Die mitgeschickte Nachricht kommt von {absender}. Du schreibst die Antwort für die Person, die sie bekommen hat, nicht aus Sicht von {absender}; dein Text geht an {absender}.)"
    siezen = f" und kommt von {angeredet}. Beide siezen sich, also Nachname statt Vorname" if re.match(r"(?:Herr|Frau)", angeredet) and re.search(r"\b(?:Sie|Ihnen|Ihre?[nmrs]?)\b", nachricht) else f" und kommt von {angeredet}"
    if nur_fest:
        return f"(Die mitgeschickte Nachricht hat {absender} an {angeredet} gerichtet.)"
    return f"(Die mitgeschickte Nachricht hat {absender} an {angeredet} gerichtet. {angeredet} ist die Person, für die du schreibst; dein Text geht an {absender}{siezen}.)"


_UMENTSCHIEDEN = re.compile(r"(?i)^\W*(?:halt|stopp?|nein|moment|ach|oh|doch)\b|\bdoch\s+(?:nicht|ab|zu)|\bstatt\s*dessen\b|\blieber\s+(?:ab|zu|nicht)")
_ANDERER_NAME = re.compile(r"\b(?i:für|an|mahne?|sag|schreib|antworte|informiere?|lieber|erinnere?|bitte)\s+(?i:(?:bitte|doch|lieber|auch|noch|jetzt)\s+)*(?i:herrn?\s+|frau\s+)?(?!Inventur|Absage|Zusage|Termin|Leider|Wir|Ich)[A-ZÄÖÜ][a-zäöüß]+")


def rolle_gilt_weiter(frage: str, verlauf: list) -> str:
    """Die Rollenzeile aus der Frage davor, wenn die Person ihre Antwort nur umentscheidet („halt, doch nicht absagen, wir kommen zu zweit“). Nennt sie einen anderen Menschen als Ziel, einen Betrag oder etwas Neues, gilt sie
    nicht: Sonst ginge die Mahnung an Frau Lohr an den Absender der Einladung."""
    letzte = next((str(m.get("content") or "") for m in reversed(verlauf) if m.get("role") == "user"), "")
    zeile = re.search(r"\(Die mitgeschickte Nachricht (?:hat [^()\n]+ ist die Person, für die du schreibst; |kommt von [^()\n]+ Du schreibst die Antwort )[^()\n]+\)", letzte)
    if not zeile or not _UMENTSCHIEDEN.search(frage) or len(frage.split()) > 25 or frage.rstrip().endswith("?") or re.search(r"(?i)€|\beuro\b|\bfranken\b|\bprozent\b|%|\brechne\b|\bmahn", frage):
        return ""
    absender = (_ROLLENZEILE.search(zeile[0]) or re.search(r"kommt von ([^()\n]{2,60}?)\. Du schreibst", zeile[0]))[1]
    return "" if any(_nachname(absender) not in m[0].lower() for m in _ANDERER_NAME.finditer(frage)) else zeile[0]


def rollen_vertauscht(text: str, lauf) -> list[str]:
    """Redet das Schreiben die Person selbst an, oder steht der Name des Empfängers unter dem Gruß? Grundlage ist die letzte Rollenzeile dieses Gesprächs; schickt die Person danach eine andere Nachricht mit oder nennt sie
    jemand anderen, gilt sie nicht mehr."""
    zeilen = _ROLLENZEILE.findall(lauf.anfrage) or _ROLLENZEILE.findall(lauf.kontext)
    if not zeilen:
        return []
    absender, person = zeilen[-1]
    if not _ROLLENZEILE.search(lauf.anfrage) and ("\n\n„" in lauf.anfrage or re.search(r"(?i)\bschreib\w*\s+(?:\w+\s+){0,3}eine?n?\b|\bunterschrieben\s+von\b", lauf.anfrage) or any(_nachname(absender) not in m[1].lower() for m in _AN_JEMAND.finditer(lauf.anfrage))):
        return []
    aus, oben, unten = [], _ANGEREDET.search(text), _gezeichnet(text)
    if oben and _nachname(oben[1]) == _nachname(person):
        aus.append(f"Die Anrede nennt {person}, das ist die Person, für die du schreibst: Der Text geht an {absender}")
    if unten and _nachname(unten[2]) == _nachname(absender):
        aus.append(f"Unter dem Text steht {absender}, dorthin geht er: unterschreibe für {person}")
    return aus


# ---------------------------------------------------------------- Unterschrift
_SELBST = re.compile(r"(?i)\bich\s+(?:bin|heiße|heisse)\b|\bmein\s+name\b|\bunter(?:schr|zeichn|schreib)\w*|\bgru(?:ß|ss)\s+von\b|\bim\s+(?:namen|auftrag)\b|\babsender\w*|\bgezeichnet\b")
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
    if unten is None:
        return text
    von, bis, name = unten
    if re.fullmatch(r"(?i)(?:(?:ihr|dein|euer)e?\s+)?vyvy(?:\s+ai)?", name.strip()) and "vyvy" not in frage.casefold():  # das Programm schreibt für die Person, es unterschreibt nicht
        ende = text.find("\n", bis)
        return text[:von].rstrip(" \t\n*") + (text[ende:] if ende >= 0 else "")
    if _SELBST.search(frage):
        return text
    if not _SCHREIBEN.search(frage) and not (_ANTWORT_VERLANGT.search(frage) or re.search(r"(?i)\bbestätig", frage)):  # „Mach das höflicher“: der eigene Text behält seinen Namen
        return text
    if not _SCHREIBEN.search(frage) and not any(_nachname(m[1]) == _nachname(name) for m in _GEZEICHNET.finditer(auswahl)):  # „bestätig bitte nur den Eingang“: Der Absender der mitgeschickten Nachricht unterschreibt nie die Antwort
        return text
    nachname = re.escape(name.split()[-1])
    if re.search(rf"\b(?:für|als|namens)\s+(?:(?:herrn?|frau|kolleg\w*)\s+)?(?:\w+\s+)?{nachname}\b", frage, re.I):
        return text
    if re.search(rf"\b{nachname}\s+(?:möchte|will|bittet|soll\s+(?:zu|ab)sagen|lässt)\b", frage):  # „Frau Kern möchte Herrn Lohse zusagen“: Sie schreibt
        return text
    fremder = [m[1] for m in _GEZEICHNET.finditer(auswahl)]
    fremd = (bool(fremder) and _nachname(fremder[-1]) == _nachname(name)) or re.search(rf"\b(?:[Hh]errn?|[Ff]rau|[Kk]olleg(?:e|en|in))\s+(?:Dr\.\s+|Prof\.\s+)?(?:[A-ZÄÖÜ][\wäöüß-]+\s+)?{nachname}\b", frage)
    return text[:von] + "[Ihr Name]" + text[bis:] if fremd else text
