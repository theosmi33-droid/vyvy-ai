"""Termine, die in keiner Quelle stehen, aber aus ihr folgen: „14 Tage ab Rechnungsdatum“, „sechs Wochen vor dem Seminar“, „drei Monate auf das Ende eines Monats“, „jeweils am zweiten Donnerstag des Monats“, „ab 12.1. alle
zwei Wochen, insgesamt 6 mal“. Das Programm rechnet sie und gibt sie dem Modell als belegte Zeile mit.

Anlass (23.12.2026, 36 ungesehene Alltagsfragen): 14 von 22 Fehlschlägen waren Ablehnungen, neun davon an einem richtig gerechneten Termin. Der Kern lässt nur Angaben zu, die in einer Quelle stehen, und das Modell durfte
nicht rechnen. Regel wie in antwortpruefung: Gerechnet wird nur, was eindeutig dasteht, mit genannter Richtung („vor“, „nach“, „ab“) und genau einem Bezugstag. Ein falscher Tag „vom Programm gerechnet“ ist schlimmer als keiner."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from . import angaben as A

_ZAHLWORT = A.ZAHLWORT | {"elf": 11, "zwölf": 12, "zwoelf": 12, "vierzehn": 14, "dreißig": 30, "dreissig": 30, "sechzig": 60, "neunzig": 90}
_N = r"(\d{1,3}|" + "|".join(sorted(_ZAHLWORT, key=len, reverse=True)) + r")"
_EINHEIT = r"(tag|woche|monat|jahr)(?:e?n|e|s)?"
_MONATE = {"januar": 1, "jänner": 1, "jaenner": 1, "februar": 2, "feber": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
_TAGE = ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag")
_WORT = {"tag": ("Tag", "Tage"), "woche": ("Woche", "Wochen"), "monat": ("Monat", "Monate"), "jahr": ("Jahr", "Jahre")}
_DATUM = re.compile(r"(?<![\d.,])(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4}|\d{2}))?(?!\d|,\d)|(?<![\d.,])(\d{1,2})\.\s*(" + "|".join(_MONATE) + r")\b(?:\s+(\d{4}))?|\b(\d{4})-(\d{2})-(\d{2})\b", re.I)
_FRAGT_TERMIN = re.compile(r"(?i)\b(?:bis\s+wann|wann|fällig\w*|faellig\w*|frist\w*|spätestens|spaetestens|letzte[rnm]?\s+\w*tag|datum|rechtzeitig|noch\s+(?:gratis|kostenlos|kostenfrei|umsonst|absagen|stornieren|zurückgeben)|wie\s+lange?|kündig\w*|kuendig\w*|termin\w*|zahlen|überweis\w*|skonto|plan)\b")


def _zahl(wort: str) -> int:
    return int(wort) if wort.isdigit() else _ZAHLWORT[wort.lower()]


def _heute(heute: str) -> dt.date:
    return dt.date.fromisoformat(heute)


def _tag(d: dt.date) -> str:
    return f"{_TAGE[d.weekday()].capitalize()}, {d.strftime('%d.%m.%Y')}"


def tage_im_text(text: str, heute: str, kuenftig: bool = False) -> list[tuple[dt.date, int, int]]:
    """Alle Tage mit ihrer Stelle im Text. Fehlt das Jahr, gilt der nächste solche Tag ab heute (`kuenftig`, für die Worte der Person) oder der heute nächstgelegene. Unmögliche Tage fehlen."""
    h, aus = _heute(heute), []
    for m in _DATUM.finditer(text):
        t, mo, j = (m[1], m[2], m[3]) if m[1] else (m[4], str(_MONATE[m[5].lower()]), m[6]) if m[4] else (m[9], m[8], m[7])
        try:
            if j:
                d = dt.date(int(j) + (2000 if len(j) == 2 else 0), int(mo), int(t))
            elif kuenftig:
                d = next(k for k in (dt.date(h.year, int(mo), int(t)), dt.date(h.year + 1, int(mo), int(t))) if k >= h)
            else:
                d = min((dt.date(y, int(mo), int(t)) for y in (h.year - 1, h.year, h.year + 1)), key=lambda x: abs((x - h).days))
        except (ValueError, StopIteration):
            continue
        aus.append((d, m.start(), m.end()))
    return aus


def verschoben(d: dt.date, n: int, einheit: str, vor: bool) -> dt.date:
    k = -n if vor else n
    return d + (dt.timedelta(days=k) if einheit == "tag" else dt.timedelta(weeks=k) if einheit == "woche" else relativedelta(months=k) if einheit == "monat" else relativedelta(years=k))


def _dauer(n: int, einheit: str, dativ: bool = False) -> str:
    wort = _WORT[einheit][0 if n == 1 else 1]
    return f"{n} {wort}{'n' if dativ and n != 1 and not wort.endswith('n') else ''}"


def fliesstext(text: str) -> str:
    """Der Zeilenumbruch einer Seite ist kein Satzende: „nicht drei Monate / vor Ablauf gekündigt“ wird ein Satz. Eine Zeile, die groß beginnt oder nach einem Punkt oder Doppelpunkt folgt, bleibt eine eigene."""
    return re.sub(r"(?<=[^\s.:;!?|])[ \t]*\n+[ \t]*(?=[a-zäöüß])", " ", text)


def _saetze(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;!?])(?<!\d\.)(?<!Nr\.)(?<!bzw\.)(?<!ca\.)\s+|\n+", text) if s.strip()]


_FRISTLAENGE = re.compile(rf"(?i)\b{_N}\s+{_EINHEIT}\b")
_RECHNUNGSTAG = re.compile(r"(?i)\b(?:rechnungsdatum|datum\s+der\s+rechnung|rechnung\b[^\n.;]{0,40}?\bvom|rechnung\s+\S+\s+vom)\s*:?\s*$")
_ZIEL = re.compile(rf"(?i)\b(?:zahlbar|zahlung|zahlungsziel|zahlungsfrist|zu\s+zahlen|fällig|begleichen)\b[^.;\n]{{0,40}}?\b{_N}\s+{_EINHEIT}\b(?:\s+(?:netto|ab\s+(?:rechnungsdatum|rechnungsstellung|rechnungseingang|erhalt)|nach\s+(?:rechnungsdatum|rechnungsstellung|erhalt|rechnungseingang)))?|\b{_N}\s+{_EINHEIT}\s+(?:netto|(?:ab|nach)\s+rechnungsdatum)\b")
_AB_ERHALT = re.compile(r"(?i)\b(?:erhalt|eingang|zugang|lieferung)\b")


def _rechnungstag(unterlagen: str, heute: str) -> dt.date | None:
    """Das Datum der Rechnung, wenn die Unterlagen genau eines so nennen."""
    tage = {d for d, von, _ in tage_im_text(unterlagen, heute) if _RECHNUNGSTAG.search(unterlagen[max(0, von - 80):von])}
    return tage.pop() if len(tage) == 1 else None


_SKONTO = re.compile(r"(?i)skonto|%|prozent")
_SATZTEIL = re.compile(r"[;]|,(?!\d)|\b(?:oder|sonst|danach|bzw\.)")


def zahlungsziel(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„30 Tage netto“, „10 Tage 2 % Skonto“ und das Datum der Rechnung: die beiden Tage. Eine Frist ab Erhalt, zwei Zahlungsziele oder zwei Rechnungen: nichts."""
    if not re.search(r"(?i)fällig|faellig|zahl|überweis|ueberweis|skonto|bis\s+wann|wann|frist|termin", anfrage) or (tag := _rechnungstag(unterlagen, heute)) is None:
        return []
    ziele, skonti = set(), set()
    for satz in _saetze(unterlagen):
        for teil in _SATZTEIL.split(satz):
            if not (laengen := {(_zahl(m[1]), m[2].lower()) for m in _FRISTLAENGE.finditer(teil)}) or _AB_ERHALT.search(teil):
                continue
            if _SKONTO.search(teil) and re.search(r"(?i)skonto", satz):
                saetze = set(re.findall(r"(\d{1,2}(?:,\d{1,2})?)\s*(?:%|prozent)", teil, re.I))
                if len(laengen) != 1 or len(saetze) != 1:
                    return []
                skonti.add((*laengen.pop(), saetze.pop()))
            elif _ZIEL.search(teil) and not _SKONTO.search(teil):
                ziele |= laengen
    if len(ziele) > 1 or len(skonti) > 2:
        return []
    aus = [f"Skonto (vom Programm gerechnet): {satz} % bei Zahlung innerhalb von {_dauer(n, einheit, True)} ab Rechnungsdatum {tag.strftime('%d.%m.%Y')}, also bis {_tag(verschoben(tag, n, einheit, False))}." for n, einheit, satz in sorted(skonti)]
    return aus + [f"Zahlungsziel (vom Programm gerechnet): {_dauer(n, einheit)} ab Rechnungsdatum {tag.strftime('%d.%m.%Y')} ist {_tag(verschoben(tag, n, einheit, False))}." for n, einheit in ziele]


_RELATIV = re.compile(rf"(?i)\b{_N}\s+{_EINHEIT}\s+(vor|nach)\s+(?:(?:dem|der|den|des|einem|einer|ihrem|ihrer|unserem|unserer)\s+)?((?:\w+[ -]){{0,2}}?\w+)")
_ANFANG = re.compile(r"(?i)(?:s?(?:beginn|start|termin|antritt|tag))s?$")  # „Seminarbeginn“ ist der Tag des Seminars
_KEIN_EREIGNIS = re.compile(r"(?i)^(?:ablauf|ende|vertrag\w*|miet\w*|liefer\w*|zahl\w*|fällig\w*|laufzeit\w*|vertragsende|erhalt|eingang|zugang|bekanntgabe|zustellung|rechnung\w*|unterzeichnung|vertragsschluss|abnahme|kündigung|(?:quartal|monat|jahr|woche|tag)(?:e?[ns]|e)?|(?:quartals|monats|jahres|wochen)(?:ende\w*|letzte\w*|beginn|anfang|wechsel))$")


def vor_und_nach_einem_ereignis(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„Bis sechs Wochen vor dem Seminar kostenfrei“: der Tag, wenn die Unterlagen das Ereignis mit genau einem Datum nennen."""
    if not _FRAGT_TERMIN.search(anfrage):
        return []
    zeilen: list[str] = []
    for m in _RELATIV.finditer(unterlagen):
        n, einheit, richtung = _zahl(m[1]), m[2].lower(), m[3].lower()
        direkt = [d for d, von, _ in tage_im_text(unterlagen[m.start(4):m.start(4) + 40], heute) if von <= 5]
        name = ""
        if direkt:
            tage = {direkt[0]}
        else:
            wort = next((w for w in m[4].split() if w[:1].isupper() and len(w) > 3), "")
            if not wort or _KEIN_EREIGNIS.match(wort):
                continue
            kern, name = _ANFANG.sub("", wort), wort  # „vor Beginn“, „vor dem Termin“: kein eigenes Wort, es zählt der einzige Termin der Unterlagen
            stamm = re.escape(re.sub(r"(?:s|es|en|n|e)$", "", kern)[:12])
            tage = {d for s in _saetze(unterlagen) if len(kern) > 3 and re.search(rf"(?i){stamm}", s) for d, _, _ in tage_im_text(s, heute)}
            if not tage:  # „Seminar: Lohnabrechnung kompakt / Termin: 18.02.2027“: das Ereignis ist der einzige „Termin“ der Unterlagen
                tage = {d for d, von, _ in tage_im_text(unterlagen, heute) if re.search(r"(?i)\b(?:termin|datum|am|beginn)\s*:?\s*(?:\w{2,10},?\s+)?(?:den\s+)?$", unterlagen[max(0, von - 25):von]) and d > _heute(heute)}
        if len(tage) != 1:
            continue
        tag = tage.pop()
        ziel = verschoben(tag, n, einheit, richtung == "vor")
        zeilen.append(f"Termin (vom Programm gerechnet): {_dauer(n, einheit)} {richtung} dem {tag.strftime('%d.%m.%Y')}{f' ({name})' if name else ''} ist {_tag(ziel)}.")
    return list(dict.fromkeys(zeilen))[:4]


_ZUM_ENDE = re.compile(r"(?i)\b(?:auf|zum|per)\s+(?:(?:das|den|dem|jedes|eines|jeweils)\s+)*(?:(ende\s+(?:eines|des|jedes)\s+(?:kalender)?monats|monatsende|monatsletzten?|letzten\s+(?:tag\s+)?(?:eines|des|jedes)\s+monats)|(ende\s+(?:eines|des|jedes)\s+(?:kalender)?(?:quartals|vierteljahres)|quartalsende))")


def _monatsende(d: dt.date) -> dt.date:
    return d + relativedelta(day=31)


def _quartalsende(d: dt.date) -> dt.date:
    return _monatsende(d.replace(day=1, month=(d.month - 1) // 3 * 3 + 3))


def _tage_der_kuendigung(anfrage: str, heute: str) -> list[dt.date]:
    """Wann die Person kündigen will: ein genannter Tag, oder die Spanne „noch vor Silvester“, „dieses Jahr“, „heute“."""
    if len(tage := {d for d, _, _ in tage_im_text(anfrage, heute, kuenftig=True)}) == 1:
        return [tage.pop()]
    h = _heute(heute)
    if tage:
        return []
    if re.search(r"(?i)\b(?:vor\s+silvester|vor\s+(?:dem\s+)?jahres(?:ende|wechsel)|(?:noch\s+)?(?:dieses|heuer|in\s+diesem)\s+jahr|noch\s+im\s+dezember)\b", anfrage):
        return [h, dt.date(h.year, 12, 31)]
    return [h] if re.search(r"(?i)\b(?:heute|jetzt|sofort|gleich)\b", anfrage) else [h + dt.timedelta(days=1)] if re.search(r"(?i)\bmorgen\b", anfrage) else []


def ende_nach_kuendigung(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„Kündigungsfrist drei Monate auf das Ende eines Monats“ und ein Tag der Kündigung: der letzte Tag des Vertrags. Nur bei genau einer Frist (die der Probezeit zählt nicht) und wenn jeder mögliche Tag dasselbe ergibt."""
    if not re.search(r"(?i)kündig|kuendig", anfrage) or not (tage := _tage_der_kuendigung(anfrage, heute)):
        return []
    fristen = set()
    for s in _saetze(unterlagen):
        if re.search(r"(?i)kündig|kuendig", s) and not re.search(r"(?i)(?:in|während)\s+der\s+probezeit|innerhalb\s+der\s+probezeit", s) and (e := _ZUM_ENDE.search(s)):
            laengen = {(_zahl(m[1]), m[2].lower()) for m in _FRISTLAENGE.finditer(s)}
            fristen |= {(n, einheit, bool(e[2])) for n, einheit in laengen} if len(laengen) == 1 else {(0, "", False), (1, "", False)}
    if len(fristen) != 1:
        return []
    n, einheit, quartal = fristen.pop()
    enden = {(_quartalsende if quartal else _monatsende)(verschoben(t, n, einheit, False)) for t in tage}
    if len(enden) != 1:
        return []
    return [f"Vertragsende (vom Programm gerechnet): Geht die Kündigung spätestens am {tage[-1].strftime('%d.%m.%Y')} zu, endet der Vertrag mit der Frist von {_dauer(n, einheit, True)} zum {'Quartalsende' if quartal else 'Monatsende'} am {_tag(enden.pop())}."]


_NTER = {"ersten": 1, "1.": 1, "zweiten": 2, "2.": 2, "dritten": 3, "3.": 3, "vierten": 4, "4.": 4, "letzten": -1}
_WOCHENTAG_IM_MONAT = re.compile(r"(?i)\b(?:jeden|jeweils\s+(?:am\s+)?|immer\s+(?:am\s+)?|am\s+|jeweils\s+)\s*(ersten|zweiten|dritten|vierten|letzten|[1-4]\.)\s+(" + "|".join(_TAGE) + r")\s+(?:im|des|eines|jedes|jeden)\s+(?:kalender)?monats?")


def _nter_wochentag(jahr: int, monat: int, n: int, tag: int) -> dt.date:
    if n < 0:
        d = _monatsende(dt.date(jahr, monat, 1))
        return d - dt.timedelta(days=(d.weekday() - tag) % 7)
    d = dt.date(jahr, monat, 1)
    return d + dt.timedelta(days=(tag - d.weekday()) % 7 + 7 * (n - 1))


def wochentag_im_monat(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„Jeweils am zweiten Donnerstag des Monats“: die nächsten Termine, so viele, wie die Person nennt, sonst drei; „ab Januar“ in den Unterlagen schiebt den Beginn hinaus."""
    if not re.search(r"(?i)termin|wann|nächste|naechste|datum|sitzung|treffen", anfrage):
        return []
    regeln = {(m[1].lower(), m[2].lower()) for m in _WOCHENTAG_IM_MONAT.finditer(f"{unterlagen}\n{anfrage}")}
    if len(regeln) != 1:
        return []
    nte, wochentag = regeln.pop()
    m = re.search(rf"(?i)\b(?:nächsten?|naechsten?|kommenden)\s+{_N}\b|\b{_N}\s+(?:\w+\s+)?(?:\w*termine|sitzungen|treffen)\b", anfrage)
    n, h = min(24, _zahl(m[1] or m[2])) if m else 3, _heute(heute)
    ab = re.search(r"(?i)\bab\s+(" + "|".join(_MONATE) + r")\b(?:\s+(\d{4}))?", unterlagen)
    beginn = h
    if ab:
        monat = _MONATE[ab[1].lower()]
        beginn = max(h, dt.date(int(ab[2]) if ab[2] else h.year + (monat < h.month), monat, 1))
    termine, monat = [], beginn.replace(day=1)
    while len(termine) < n:
        d = _nter_wochentag(monat.year, monat.month, _NTER[nte], _TAGE.index(wochentag))
        if d >= beginn and d > h:
            termine.append(d)
        monat += relativedelta(months=1)
    return [f"Termine (vom Programm gerechnet): jeweils am {nte} {wochentag.capitalize()} des Monats: " + "; ".join(d.strftime("%d.%m.%Y") for d in termine) + "."]


_UEBERFAELLIG = re.compile(r"(?i)überfällig|ueberfaellig|säumig|\b(?:älteste|aelteste)\w*\b|(?:schon|bereits)\s+fällig|in\s+verzug|zahlungsverzug|offene[nr]?\s+posten|noch\s+(?:nicht\s+bezahlt|offen)")


def _betrag(zelle: str) -> Decimal | None:
    z = re.sub(r"(?i)\s|€|eur|chf|fr\.|['’]", "", zelle)
    if not re.fullmatch(r"-?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?", z):
        return None
    return Decimal(z.replace(".", "").replace(",", "."))


def _zelltabellen(text: str) -> list[list[list[str]]]:
    """Die Tabellen eines gelesenen Excel-Blatts oder Word-Texts als Zeilen von Zellen; die Zeilennummer und die Spaltenbuchstaben der Anzeige gehören nicht dazu."""
    tabellen: list[list[list[str]]] = [[]]
    for zeile in text.split("\n"):
        if " | " not in zeile:
            tabellen.append([])
            continue
        zellen = [z.strip() for z in zeile.strip().strip("|").split("|")]
        if zellen[0] == "Zeile" and all(re.fullmatch(r"[A-Z]{1,2}", z) for z in zellen[1:]):
            tabellen.append([["#"]])  # ab hier steht die Zeilennummer vorn
            continue
        tabellen[-1].append(zellen[1:] if tabellen[-1][:1] == [["#"]] and zellen[0].isdigit() else zellen)
    return [[z for z in t if z != ["#"]] for t in tabellen if len(t) > 2]


def ueberfaellige_posten(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """Die überfälligen Posten einer Liste mit den Spalten „Fällig“ und „Offen“ und ihre Summe. Ein unlesbarer Betrag oder Tag, eine zweite solche Tabelle, eine gekürzte Datei: Dann rechnet das Programm nichts."""
    if not _UEBERFAELLIG.search(anfrage) or "gekürzt" in unterlagen:
        return []
    passend = []
    for t in _zelltabellen(unterlagen):
        kopf = [z.lower() for z in t[0]]
        faellig, offen = [i for i, z in enumerate(kopf) if re.match(r"(?:fällig|faellig|zahlbar\s+bis|zahlungsziel)", z)], [i for i, z in enumerate(kopf) if re.match(r"(?:noch\s+)?offen(?:er?\s+betrag)?\b|restbetrag\b|offener\b", z)]
        if len(faellig) == 1 and len(offen) == 1:
            passend.append((t, faellig[0], offen[0]))
    if len(passend) != 1:
        return []
    (t, f, o), posten = passend[0], []
    for zeile in t[1:]:
        if len(zeile) != len(t[0]) or not any(zeile):
            return []
        if re.match(r"(?i)(?:zwischen|gesamt)?(?:summe|gesamt|total)", next(z for z in zeile if z)):
            continue
        tage, betrag = tage_im_text(zeile[f], heute), _betrag(zeile[o])
        if len(tage) != 1 or betrag is None:
            return []
        if tage[0][0] < _heute(heute) and betrag > 0:
            posten.append((tage[0][0], betrag, ", ".join(z for i, z in enumerate(zeile[:f]) if i < 3 and i != o and z and _betrag(z) is None)))
    if not posten:
        return [f"Überfällig am {_heute(heute).strftime('%d.%m.%Y')} (vom Programm geprüft): kein Posten der Liste."]
    posten.sort(key=lambda p: p[0])
    geld = lambda x: f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")  # noqa: E731
    liste = "; ".join(f"{name}: offen {geld(b)}, fällig am {d.strftime('%d.%m.%Y')}" for d, b, name in posten[:12]) + (f"; und {len(posten) - 12} weitere" if len(posten) > 12 else "")
    return [f"Überfällig am {_heute(heute).strftime('%d.%m.%Y')} (vom Programm gerechnet, die älteste zuerst): {liste}. Zusammen {geld(sum(b for _, b, _ in posten))} in {len(posten)} Posten."]


def zeilen(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """Alles, was sich aus Frage und Unterlagen eindeutig rechnen lässt."""
    unterlagen = fliesstext(unterlagen)
    try:
        return [*zahlungsziel(anfrage, unterlagen, heute), *vor_und_nach_einem_ereignis(anfrage, unterlagen, heute), *ende_nach_kuendigung(anfrage, unterlagen, heute), *wochentag_im_monat(anfrage, unterlagen, heute), *ueberfaellige_posten(anfrage, unterlagen, heute)][:5]
    except (ValueError, OverflowError, KeyError):  # ein Datum, das es nicht gibt: Dann rechnet das Programm nichts
        return []
