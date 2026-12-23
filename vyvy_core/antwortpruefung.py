"""Der fertige Text gegen das, was das Programm schon weiß: seine eigene Rechnung, die Worte der Person, den Aufbau einer Excel-Formel. Kein Modellaufruf, keine Fallnummer.

Anlass (23.12.2026): Das Programm hatte 892,50 Euro gerechnet, die Antwort nannte 637,25 als Gesamtbetrag; ein Schreiben nannte „71,25 Euro weniger“ statt 148,75; eine Absage dankte für ein Vorstellungsgespräch, das
niemand erwähnt hat. Der Kern ruft `beanstande` über geschuetzt.pruefen auf; was hier steht, führt zu einem neuen Versuch mit genau dieser Angabe. Darum gilt: Beanstandet wird nur, was sicher widerspricht. Was offen
ist, bleibt stehen. Die Messung (tools/lab_checks.py) hat eigene Regeln; gleiche Regeln in beiden würden sich gegenseitig bestätigen."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from . import tools as T

_GELD = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.'’]\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(?:€|euro?\b|chf\b|franken\b|fr\.)|(?:€|\beur|\bchf|\bfr\.)\s*(\d{1,3}(?:[.'’]\d{3})+(?:[.,]\d{2})?|\d+(?:[.,]\d{2})?)(?![\d.,]*\d)", re.I)
_JE = re.compile(r"(?i)\b(?:je|pro|à|a|einzelpreis\w*|stückpreis\w*|stundensatz\w*|stundenlohn\w*)\s*(?:\w+\s+){0,2}$")
_JE_DANACH = re.compile(r"(?i)^\s*(?:netto\s+|brutto\s+)?(?:je|pro|/)\s*\w")
_ROLLEN = {"brutto": r"\bbrutto", "netto": r"\bnetto", "steuer": r"\b(?:umsatzsteuer|mehrwertsteuer|mwst|ust|steuerbetrag|steuer)\b"}
_NICHT_DIE_STEUER = re.compile(r"(?i)\b(?:zuzüglich|zzgl|inklusive|inkl|einschließlich|einschliesslich|mit|plus|samt)\b[^,;]*$|(?:gesamt|summe|endbetrag|rechnungsbetrag|insgesamt|macht\s+das)[^,;]*$")
_MEHR_WENIGER = re.compile(r"(?i)^\s*(?:(?:netto|brutto)\s+)?(?:weniger|mehr|günstiger|billiger|niedriger|geringer|höher|teurer)\b")
_UNTERSCHIED = re.compile(r"(?i)\b(?:unterschied|differenz|ersparnis|minderung|reduzierung|senkung|erhöhung|steigerung)\w*(?:\s+\w+){0,3}\s+(?:von|um|beträgt|ist|sind)\s*$|\bum\s*$")
_ALT = r"(?:ursprünglich\w*|früher\w*|vorherig\w*|vorher|zuvor|bisherig\w*|bisher|alte[nrms]?)"
_ALT_DAVOR = re.compile(rf"(?i)\b{_ALT}(?:\s+(?!jetzt|nun|neu)[\wäöüß-]+){{0,4}}\s*$")
_NEU_DAVOR = re.compile(r"(?i)\b(?:jetzt|nun|nunmehr|neu\w*|korrigiert\w*|aktuell\w*|auf|statt\w*)\b[^,;]*$")
_SCHREIBEN = re.compile(r"(?i)\b(?:schreib|formulier|verfass|entwirf|entwerf|setz\w*\s+\w+\s+auf|antwort)\w*")
_ANREDE = re.compile(r"(?im)^\s*(?:sehr\s+geehrte\w*|guten\s+(?:tag|morgen)|hallo|liebe\w*|grüezi|servus|moin)\b")
_GRUSS = re.compile(r"(?i)\b(?:mit\s+(?:freundlichen|besten|herzlichen|vielen)|freundliche|viele|beste|herzliche|liebe|schöne)\s+gr(?:ü|ue)(?:ß|ss)en?\b")


def ist_schreiben(text: str, anfrage: str) -> bool:
    return bool(_SCHREIBEN.search(anfrage) and (_ANREDE.search(text) or _GRUSS.search(text)))


def _wert(s: str) -> Decimal | None:
    return T.parse_amount(s)


def _cent(x: Decimal) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _zeige(x: Decimal) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _saetze(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])(?<!\d\.)\s+|\n+", text) if s.strip()]


def _teil(satz: str, von: int, bis: int) -> tuple[str, str]:
    """Was unmittelbar am Betrag hängt: davor und danach bis zum Komma, zur Klammer, zum „und“ oder zur nächsten Zahl. Ein Prozentsatz trennt nicht („Umsatzsteuer (19 %): 71,25“)."""
    ohne = lambda t: re.sub(r"\(?\d+(?:,\d+)?\s*(?:%|Prozent)\)?", " ", t)  # noqa: E731
    return re.split(r"[,;()]|\d|\bund\b", ohne(satz[:von]))[-1], re.split(r"[,;()]|\d|\bund\b|\bzuzüglich\b", ohne(satz[bis:]))[0]


def _rolle(davor: str, danach: str) -> str:
    """Netto, brutto oder Steuer, wenn genau eines davon am Betrag steht; das Wort direkt dahinter geht vor („375 Euro netto“)."""
    for teil in (danach[:24], davor[-48:]):
        da = [r for r, rx in _ROLLEN.items() if re.search(rx, teil, re.I)]
        if da == ["steuer"] and teil == davor[-48:] and _NICHT_DIE_STEUER.search(davor):  # „Zuzüglich 8,1 Prozent MWST ergibt sich ein Gesamtbetrag von 583,74“
            return ""
        if len(da) == 1:
            return da[0]
        if da:
            return ""
    return ""


def summen(text: str, werte: dict, lauf) -> list[str]:
    """Ein genannter Netto-, Brutto- oder Steuerbetrag, der nicht der gerechnete ist; der geltende Betrag als früherer ausgegeben; ein falscher Unterschied. Geltend ist, was das Programm aus den Worten der Person gerechnet
    hat (`neu_vom_programm`), in einem Schreiben auch die letzte Steuerrechnung des Gesprächs. Beträge, die die Person selbst nennt, sind nie falsch."""
    from . import geschuetzt as G

    neu, weitere = getattr(lauf, "neu_vom_programm", None) or {}, set()
    if neu:
        netto, brutto = neu.get("gesamt_netto"), neu.get("gesamt_brutto")
    elif ist_schreiben(text, lauf.anfrage) and "gesamt_brutto" in werte:  # die erste Steuerrechnung des Laufs hat der Kern aus dem Gespräch übernommen; spätere können den früheren Betrag zum Vergleich nachrechnen
        paare = [tuple(_cent(x) for x in nb) for e in lauf.rechenlog if e and (nb := G.netto_brutto(e, f"{lauf.kontext}\n{lauf.anfrage}", lauf.rechnungen)) is not None]
        if not paare:
            return []
        netto, brutto = paare[0]
        weitere = {x for n, b in paare[1:] for x in (n, b, b - n)} - {netto, brutto, brutto - netto}
    else:
        return []
    if netto is None or brutto is None:
        return []
    soll = {"netto": netto, "brutto": brutto, "steuer": brutto - netto}
    ersetzt = getattr(lauf, "ersetzt", None) or {}
    alt = {"netto": ersetzt["gesamt_netto"], "brutto": ersetzt["gesamt_brutto"], "steuer": ersetzt["gesamt_brutto"] - ersetzt["gesamt_netto"]} if {"gesamt_netto", "gesamt_brutto"} <= set(ersetzt) else {}
    alt = {k: _cent(v) for k, v in alt.items()}
    genannt = {w for m in _GELD.finditer(f"{getattr(lauf, 'menschlich', '')}\n{lauf.anfrage}") if (w := _wert(m.group(1) or m.group(2))) is not None}
    funde: list[str] = []
    for satz in _saetze(text):
        for m in _GELD.finditer(satz):
            x = _wert(m.group(1) or m.group(2))
            davor, danach = _teil(satz, m.start(), m.end())
            if x is None or _JE.search(satz[:m.start()]) or _JE_DANACH.match(satz[m.end():]):
                continue
            if alt and (_MEHR_WENIGER.match(satz[m.end():]) or _UNTERSCHIED.search(satz[:m.start()])):
                richtig = {abs(soll[r] - alt[r]) for r in soll}
                if x not in richtig and x not in genannt:
                    funde.append(f"Der Unterschied zum früheren Betrag ist brutto {_zeige(abs(soll['brutto'] - alt['brutto']))} und netto {_zeige(abs(soll['netto'] - alt['netto']))}, nicht {_zeige(x)}: nenne den richtigen oder lass ihn weg")
                continue
            if _ALT_DAVOR.search(davor) and not _NEU_DAVOR.search(davor):
                if x in soll.values() and x not in alt.values():
                    funde.append(f"{_zeige(x)} ist der geltende Betrag: nenne ihn nicht als früheren („{satz[:60]}“)")
                continue
            rolle = _rolle(davor, danach)
            if rolle and x != soll[rolle] and x not in genannt and x not in alt.values() and x not in weitere:
                wort = {"netto": "Der Gesamtbetrag netto", "brutto": "Der Gesamtbetrag brutto", "steuer": "Die Umsatzsteuer"}[rolle]
                funde.append(f"{wort} ist {_zeige(soll[rolle])} (vom Programm gerechnet), im Text steht {_zeige(x)}")
    return list(dict.fromkeys(funde))


_KONTAKT = re.compile(r"(?i)\b((?:vorstellungs|bewerbungs|kennenlern|telefon|beratungs|erst)?gespräch\w*|telefonat\w*|besichtigung\w*|besuch\w*|treffen\w*)\b")
_GEWESEN = re.compile(r"(?i)\bdank\w*\b|\bwie\s+(?:\w+\s+)?besprochen\b|\bbezugnehmend\b|\bnach\s+(?:unserem|dem|ihrem)\b|\b(?:in|bei|während)\s+(?:unserem|unserer|dem|der|ihrem)\s+(?:\w+\s+)?(?:gespräch|telefonat|besuch|treffen|besichtigung)|\binvestiert|\bgeführt\w*|\bhaben\s+(?:wir\s+)?uns\s+gefreut")
_KUENFTIG = re.compile(r"(?i)\bgern\w*\s+(?:auch\s+)?(?:zu|für|in)\s+(?:einem|ein|einer)\b|\b(?:für|zu)\s+ein(?:em|e|en)?\s+(?:\w+\s+)?(?:gespräch|telefonat|besuch|treffen)|\bjederzeit\b|\bwürde\w*\b|\bmöchte\w*\b|\bvereinbar\w*")


def _stamm(wort: str) -> str:
    w = wort.lower()
    return next((s for s in ("gespräch", "telefon", "besichtig", "besuch", "treffen") if s in w), w)


def erfundener_kontakt(text: str, lauf) -> list[str]:
    """Ein Schreiben beruft sich auf ein Gespräch, ein Telefonat oder einen Besuch, von dem weder die Person noch ihre Unterlagen etwas sagen."""
    if not ist_schreiben(text, lauf.anfrage):
        return []
    quelle = f"{lauf.kontext}\n{lauf.anfrage}\n{lauf.daten}".lower()
    funde = []
    for satz in _saetze(text):
        m = _KONTAKT.search(satz)
        if m and _GEWESEN.search(satz) and not _KUENFTIG.search(satz) and _stamm(m.group(1)) not in quelle and not (_stamm(m.group(1)) == "gespräch" and re.search(r"besproch|sprach|telefon", quelle)):
            funde.append(f"Von „{m.group(1)}“ steht nichts im Auftrag: lass den Satz „{satz.strip()[:70]}“ weg und erfinde keine Umstände")
    return funde[:2]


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


def _passt(arten: list[str], muster: str) -> bool:
    if muster.endswith("+"):
        kopf = len(muster) - 3
        if len(arten) < kopf + 2 or (len(arten) - kopf) % 2:
            return False
        muster = muster[:kopf] + "BK" * ((len(arten) - kopf) // 2)
    if len(arten) != len(muster):
        return False
    erlaubt = {"B": "B?", "K": "KW?", "Z": "W?", "W": "W?"}
    return all(a in erlaubt[m] for a, m in zip(arten, muster))


def formeln(text: str) -> list[str]:
    """Excel-Aufrufe mit Bedingung oder Verweis, deren Angaben in Zahl oder Reihenfolge nicht zum Aufbau der Funktion passen: So eine Formel lehnt Excel ab, oder sie rechnet das Falsche."""
    funde = []
    for m in _AUFRUF.finditer(text):
        name, argumente = m.group(1).upper(), _argumente(text[m.end():m.end() + 400])
        if argumente is None or len(argumente) == 1:  # „SUMMEWENN()“ im Fließtext, oder Kommas statt Semikolon
            continue
        if not any(_passt([_art(a) for a in argumente], muster) for muster in _MUSTER[name]):
            funde.append(f"Die Formel {name} ist so nicht gültig. Aufbau: {_BAU[name]}")
    return list(dict.fromkeys(funde))


_Z = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_EINHEIT = r"(?:\s*(?:€|euro?\b|chf\b|franken\b|stunden\b|std\.?|h\b|minuten\b|min\.?|km\b|stück\b|tage?\b|%))?"
_KETTE = rf"(?:{_Z}){_EINHEIT}(?:\s*[+–−×x*-]\s*(?:{_Z}){_EINHEIT})+"
_GLEICH = re.compile(rf"(?i)(?<![\d.,])({_KETTE})\s*=\s*(-?(?:{_Z}))(?![\d]|[.,]\d)")
_IN_KLAMMERN = re.compile(rf"(?i)(?<![\d.,])({_Z}){_EINHEIT}\s*\(\s*((?:{_Z}){_EINHEIT}(?:\s*\+\s*(?:{_Z}){_EINHEIT})+)\s*\)")


def _rechne(kette: str) -> Decimal | None:
    teile = re.split(r"\s*([+–−×x*-])\s*", re.sub(rf"(?i)({_Z}){_EINHEIT}", r"\1", kette).strip())
    werte = [_wert(t) for t in teile[::2]]
    if any(w is None for w in werte) or len(teile) % 2 == 0:
        return None
    summe, produkt, zeichen = Decimal(0), werte[0], 1
    for op, w in zip(teile[1::2], werte[1:]):
        if op in "×x*":
            produkt *= w
        else:
            summe, produkt, zeichen = summe + zeichen * produkt, w, 1 if op == "+" else -1
    return summe + zeichen * produkt


def nachgerechnet(text: str) -> list[str]:
    """Eine Rechnung, die in der Antwort offen dasteht („18,5 + 7 = 24,5“, „56 (20 + 30)“), wird nachgerechnet; gerundete Ergebnisse gelten auf ihre Stellen genau. Prozent, Uhrzeiten und Datumsangaben bleiben außen vor."""
    funde = []
    for m, kette, genannt in [*((m, m.group(1), m.group(2)) for m in _GLEICH.finditer(text)), *((m, m.group(2), m.group(1)) for m in _IN_KLAMMERN.finditer(text))]:
        if "%" in m.group(0):
            continue
        soll, ist = _rechne(kette), _wert(genannt.lstrip("-"))
        if soll is None or ist is None:
            continue
        ist = -ist if genannt.startswith("-") else ist
        stellen = Decimal(1).scaleb(-len(genannt.partition(",")[2]))
        if abs(soll - ist) >= stellen and abs(soll - ist) > Decimal("0.01"):
            funde.append(f"{' '.join(kette.split())} ergibt {_zeige(soll)}, nicht {genannt}")
    return list(dict.fromkeys(funde))[:3]


def beanstande(text: str, werte: dict, lauf) -> list[str]:
    return summen(text, werte, lauf) + nachgerechnet(text) + erfundener_kontakt(text, lauf) + formeln(text)


_VORSTELLUNG = re.compile(r"(?i)\bich\s+(?:bin|heiße|heisse)\b|\bmein\s+name\b|\bunter(?:schr|zeichn|schreib)\w*|\bgru(?:ß|ss)\s+von\b|\bim\s+namen\s+von\b|\babsender\w*|\bgezeichnet\b")


def unterschrift(text: str, frage: str, auswahl: str = "") -> str:
    """Unter einem Schreiben steht nie der Name von jemandem, ÜBER den oder AN den geschrieben wird: Der Name aus dem mitgeschickten Text oder mit „Herr“/„Frau“ aus der Frage wird zu [Ihr Name]. Nennt die Person sich
    selbst oder sagt, wer unterschreibt, bleibt der Name."""
    m = None
    for m in _GRUSS.finditer(text):
        pass
    if m is None or _VORSTELLUNG.search(frage):
        return text
    kopf, ende = text[:m.end()], text[m.end():]
    zeilen = re.match(r"(\s*,?\s*\n+\s*)([A-ZÄÖÜ][\wäöüß.-]+(?:[ ]+[A-ZÄÖÜ][\wäöüß-]+){0,3})[ ]*(?=\n|$)", ende)
    if zeilen is None:
        return text
    nachname = zeilen.group(2).split()[-1]
    fremd = re.search(rf"\b(?:[Hh]errn?|[Ff]rau)\s+(?:Dr\.\s+|Prof\.\s+)?(?:[A-ZÄÖÜ][\wäöüß-]+\s+)?{re.escape(nachname)}\b", frage) or (auswahl and re.search(rf"\b{re.escape(nachname)}\b", auswahl))
    return kopf + zeilen.group(1) + "[Ihr Name]" + ende[zeilen.end():] if fremd else text
