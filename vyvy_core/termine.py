"""Termine, die in keiner Quelle stehen, aber aus ihr folgen: „14 Tage ab Rechnungsdatum“, „sechs Wochen vor dem Seminar“, „drei Monate auf das Ende eines Monats“, „jeweils am zweiten Donnerstag des Monats“. Das Programm
rechnet sie und gibt sie dem Modell als belegte Zeile mit.

Anlass (23.12.2026, 36 ungesehene Alltagsfragen): 14 von 22 Fehlschlägen waren Ablehnungen, neun davon an einem richtig gerechneten Termin. Der Kern lässt nur Angaben zu, die in einer Quelle stehen, und das Modell durfte
nicht rechnen.

Grundsatz: Ein falscher Tag „vom Programm gerechnet“ ist schlimmer als keiner. Die erste Fassung suchte nach bekannten Mustern und rechnete los; eine unabhängige Durchsicht fand über zwanzig Sätze, in denen das falsch war
(„30 Tage Ende des Monats“, „zum 15. oder zum Monatsende“, „erstmals zum …“). Darum umgekehrt: Der ganze Satz muss einer bekannten Form entsprechen. Jedes Wort, das nicht in der Liste steht, jede zweite Frist, jeder
zweite Tag heißt schweigen. Die Durchsicht steht als Tests in tests/test_vyvy_termine.py."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from . import angaben as A
from . import feiertage

_ZAHLWORT = A.ZAHLWORT | {"elf": 11, "zwölf": 12, "zwoelf": 12, "vierzehn": 14, "dreißig": 30, "dreissig": 30, "sechzig": 60, "neunzig": 90}
_N = r"(\d{1,3}|" + "|".join(sorted(_ZAHLWORT, key=len, reverse=True)) + r")"
_EINHEIT = r"(tag|woche|monat|jahr)(?:e?n|e|s)?"
MONATE = {"januar": 1, "jänner": 1, "jaenner": 1, "februar": 2, "feber": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
_TAGE = ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag")
_WORT = {"tag": ("Tag", "Tage"), "woche": ("Woche", "Wochen"), "monat": ("Monat", "Monate"), "jahr": ("Jahr", "Jahre")}
_DATUM = re.compile(r"(?<![\d.,])(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4}|\d{2}))?(?!\d|,\d)|(?<![\d.,])(\d{1,2})\.\s*(" + "|".join(MONATE) + r")\b(?:\s+(\d{4}))?|\b(\d{4})-(\d{2})-(\d{2})\b", re.I)
_FRISTLAENGE = re.compile(rf"(?i)\b{_N}\s+{_EINHEIT}\b")
_ZEITWORT = re.compile(rf"(?i)\b(?:heute|morgen|übermorgen|gestern|jetzt|sofort|silvester|jahres(?:ende|wechsel)|neujahr|{'|'.join(MONATE)}|{'|'.join(_TAGE)}|(?:dieses|nächstes|heuer|kommendes|nächsten|kommenden|diesen)\s+(?:jahr|monat|quartal|woche))\b")
KNAPP_VORBEI = 92  # „am 15.12. gekündigt“ am 23.12.: Ein Tag ohne Jahr, der gerade vorbei ist, kann gemeint sein


def _zahl(wort: str) -> int:
    return int(wort) if wort.isdigit() else _ZAHLWORT[wort.lower()]


def _heute(heute: str) -> dt.date:
    return dt.date.fromisoformat(heute)


def _tag(d: dt.date) -> str:
    return f"{_TAGE[d.weekday()].capitalize()}, {d.strftime('%d.%m.%Y')}"


def _alle_tage(text: str, heute: str) -> list[tuple[int, int, str, int, int]]:
    """(Tag, Monat, Jahr oder leer, Anfang, Ende) jeder Datumsangabe."""
    return [(int(m[1] or m[4] or m[9]), int(m[2] or m[8] or MONATE[m[5].lower()]), (m[3] or m[6] or m[7] or ""), m.start(), m.end()) for m in _DATUM.finditer(text)]


def tage_im_text(text: str, heute: str) -> list[tuple[dt.date, int, int]]:
    """Alle Tage mit ihrer Stelle im Text; ohne Jahr der heute nächstgelegene. Unmögliche Tage fehlen."""
    h, aus = _heute(heute), []
    for t, mo, j, von, bis in _alle_tage(text, heute):
        try:
            aus.append((dt.date(int(j) + (2000 if len(j) == 2 else 0), mo, t) if j else min((dt.date(y, mo, t) for y in (h.year - 1, h.year, h.year + 1)), key=lambda x: abs((x - h).days)), von, bis))
        except ValueError:
            continue
    return aus


def kommende_tage(text: str, heute: str) -> list[tuple[dt.date, int, int]] | None:
    """Die Tage in den Worten der Person, ohne Jahr der nächste ab heute. None, wenn einer nicht eindeutig ist: Er war gerade erst, oder es gibt ihn nicht."""
    h, aus = _heute(heute), []
    for t, mo, j, von, bis in _alle_tage(text, heute):
        try:
            if j:
                aus.append((dt.date(int(j) + (2000 if len(j) == 2 else 0), mo, t), von, bis))
                continue
            d = dt.date(h.year, mo, t)
            if d < h:
                if (h - d).days <= KNAPP_VORBEI:
                    return None
                d = dt.date(h.year + 1, mo, t)
            elif (h - dt.date(h.year - 1, mo, t)).days <= KNAPP_VORBEI:
                return None
        except ValueError:
            return None
        aus.append((d, von, bis))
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
    return [s.strip() for s in re.split(r"(?<=\d{4}\.)\s+(?=[A-ZÄÖÜ])|(?<=[.;!?])(?<!\d\.)(?<!Nr\.)(?<!bzw\.)(?<!ca\.)(?<!inkl\.)(?<!zzgl\.)\s+|\n+", text) if s.strip()]


def _worte(satz: str) -> list[str]:
    return re.findall(r"[a-zäöüß]+", satz.lower())


# ---------------------------------------------------------------- Zahlungsziel und Skonto
_KENNUNG = r"(?:(?:nr\.?|nummer)\s*:?\s*)?(?=[\w/.-]*\d)[\w/.-]+"
_RECHNUNG_VOM = re.compile(rf"(?i)^(?:\[seite \d+\]\s*)?(?:e-)?rechnung\s+(?:{_KENNUNG}\s*,?\s*)?vom\s*$")
_DATUMSFELD = re.compile(r"(?i)(?:^|[\s,;|])(?:rechnungsdatum|datum\s+der\s+rechnung)\s*(?::|\|)?\s*$|^datum\s*(?::|\|)\s*$")
_IST_RECHNUNG = re.compile(r"(?im)^\s*(?:\[Seite 1\]\s*)?(?:e-)?rechnung\b|\brechnungs(?:nummer|nr)\b|\brechnung\s+(?:nr|nummer)\b|\brechnungsdatum\s*[:|]?\s*\d")
_ANDERES_BLATT = re.compile(r"(?im)^\s*(?:\[Seite 1\]\s*)?(?:angebot|offerte|kostenvoranschlag|auftragsbestätigung|bestellbestätigung|bestellung|lieferschein|vertrag|preisliste)\b")
_NACHWEIS = re.compile(r"(?i)\bvaluta|\bfrist\s+beginnt|\bdankend|\berhalten\b|\bbereits\b|\brestbetrag|\bverlängert|\bbezahlt\b|\bbeglichen\b|\bpaypal|\bkreditkarte|\blastschrift|\babgebucht|\babbuch|\beinzug|\beingezogen|\bvorkasse|\banzahlung|\bteilzahlung|\beingang\s+der\s+ware|\bfällig\s+am|\bzahlbar\s+bis|\bbis\s+zum\s+\d|\baufschub|\bstundung|\bgestundet|\btelefonat|\babweichend|\bänderung|\boffener?\s+(?:betrag|rest)\w*\s*:?\s*0,00|\bzu\s+zahlen\s*:?\s*0,00")
_KEINE_RECHNUNG = re.compile(r"(?i)\bmahnung|zahlungserinnerung|gutschrift|storno|korrekturrechnung|proforma|pro-forma|abschlagsrechnung|ratenzahlung|\braten?\b")
_ZAHLSATZ = re.compile(r"(?i)\bzahl(?:bar|ung\w*|en|t)\b|\bfällig|\bfaellig|\bskonto|\bbegleich|\büberweis|\bnetto\s+kasse|\bvorkasse|\blastschrift|\babgebucht|\beingezogen|\bohne\s+abzug")
_ANDERE_ZAHLUNG = re.compile(r"(?i)\bsofort|\bumgehend|\bvorkasse|\bvoraus|\blastschrift|\babgebucht|\babbuch|\beingezogen|\beinzug|\bbar\b|\banzahlung|\bbereits|\bdankend|\berhalten\b")
_AB_RECHNUNG = r"(?:\s+(?:ab|nach)\s+(?:dem\s+)?(?:rechnungsdatum|datum\s+der\s+rechnung|rechnungsstellung))"
_INNERHALB = r"(?:(?:innerhalb|binnen|innert)\s+(?:von\s+)?|in\s+)"
_OHNE_ABZUG = r"(?:\s+(?:(?:rein\s+)?netto|ohne\s+(?:jeden\s+)?abzug))"
_NT = rf"{_N}\s+(tag|woche)(?:e?n|e)?"
_ZIEL_FORM = re.compile(rf"(?i)^(?:(?:der\s+)?(?:rechnungs|gesamt)?betrag\s+ist\s+)?(?:zahlungsziel|zahlungsfrist|zahlungsbedingung(?:en)?|zahlbar|fällig|zahlung|zu\s+zahlen)?\s*:?\s*(?:ist\s+|beträgt\s+)?{_INNERHALB}?{_NT}{_OHNE_ABZUG}?{_AB_RECHNUNG}?{_OHNE_ABZUG}?(?:\s+(?:zahlbar|fällig|zu\s+zahlen))?$")
_AUF_BETRAG = r"(?:\s+auf\s+den\s+(?:rechnungs|gesamt)?betrag)?"
_PROZENT = r"(\d{1,2}(?:,\d{1,2})?)\s*(?:%|prozent)"
_BITTE_FORM = re.compile(rf"(?i)^(?:bitte\s+)?(?:überweisen|zahlen|begleichen)\s+sie\s+(?:bitte\s+)?(?:(?:den|die)\s+(?:rechnungs|gesamt)?(?:betrag|rechnung)\s+)?{_INNERHALB}{_NT}{_AB_RECHNUNG}?{_OHNE_ABZUG}?(?:\s+auf\s+(?:das|unser)\s+(?:(?:unten\s+)?(?:genannte|angegebene|unten\s+stehende)s?\s+)?konto)?$")
_SKONTO_FORM = (re.compile(rf"(?i)^(?:(?:bei\s+)?zahlung\s+|zahlbar\s+)?{_INNERHALB}?{_NT}{_AB_RECHNUNG}?\s*[:,]?\s*(?:mit\s+|abzüglich\s+|gewähren\s+wir\s+|erhalten\s+sie\s+)?{_PROZENT}\s+skonto{_AUF_BETRAG}$"),
                re.compile(rf"(?i)^(?:abzüglich\s+|mit\s+)?{_PROZENT}\s+skonto\s+(?:bei\s+zahlung\s+)?{_INNERHALB}{_NT}{_AB_RECHNUNG}?$"))


def _rechnungstage(unterlagen: str, heute: str) -> set[dt.date]:
    """Jeder Tag, der in den Unterlagen als Rechnungsdatum steht: „Rechnung RE-7 vom …“ am Anfang der Zeile, „Rechnungsdatum: …“, eine Zeile „Datum: …“."""
    aus = set()
    for zeile in (z for block in re.split(r"\n{2,}", unterlagen) if _IST_RECHNUNG.search(block) and not _ANDERES_BLATT.search(block) for z in _saetze(block)):  # „Datum: …“ auf einem Angebot ist kein Rechnungsdatum
        for d, von, _ in tage_im_text(zeile, heute):
            if _RECHNUNG_VOM.search(zeile[:von].strip()) or _DATUMSFELD.search(zeile[:von].strip() if zeile[:von].strip().lower().startswith("datum") else zeile[:von]):
                aus.add(d)
    return aus


def zahlungsziel(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„30 Tage netto“, „10 Tage 2 % Skonto“ und das Datum der Rechnung: die beiden Tage. Jeder Satz über die Zahlung mit einer Frist oder einem Tag muss einer bekannten Form entsprechen; „nach Abnahme“, „Ende des Monats“,
    „sofort“, eine Mahnung, eine Gutschrift oder zwei Rechnungen heißen: nichts rechnen."""
    if not re.search(r"(?i)fällig|faellig|zahl|überweis|ueberweis|skonto|bis\s+wann|wann|frist|termin", anfrage) or _KEINE_RECHNUNG.search(unterlagen) or _NACHWEIS.search(unterlagen) or not _IST_RECHNUNG.search(unterlagen):
        return []
    if len(tage := _rechnungstage(unterlagen, heute)) != 1 or (len(re.findall(r"(?im)^(?:\[seite \d+\]\s*)?(?:e-)?rechnung\s+\S*\d", unterlagen)) > 1):
        return []
    tag, ziele, skonti = tage.pop(), set(), set()
    for satz in _saetze(unterlagen):
        if not _ZAHLSATZ.search(satz) and not re.search(rf"(?i)^{_NT}{_OHNE_ABZUG}", satz):
            continue
        if _ANDERE_ZAHLUNG.search(satz):
            return []
        if not _FRISTLAENGE.search(satz) and not _DATUM.search(satz) and not re.search(r"(?i)\bmonatsende|\bende\s+des", satz):
            continue
        for teil in re.split(r";\s*|,(?!\d)\s*|\s+(?:oder|sonst|danach)\s+", satz.rstrip(".;! ")):
            teil = re.sub(r"^(?:Zahlungsbedingungen|Zahlung|Konditionen)\s*:\s*", "", teil.strip(), flags=re.I)
            if (m := _ZIEL_FORM.match(teil) or _BITTE_FORM.match(teil)):
                ziele.add((_zahl(m[1]), m[2].lower()))
            elif (m := _SKONTO_FORM[0].match(teil)):
                skonti.add((_zahl(m[1]), m[2].lower(), m[3]))
            elif (m := _SKONTO_FORM[1].match(teil)):
                skonti.add((_zahl(m[2]), m[3].lower(), m[1]))
            else:
                return []
    if len(ziele) > 1 or len(skonti) > 2:
        return []
    ab = f"ab Rechnungsdatum {tag.strftime('%d.%m.%Y')}"
    aus = [f"Skonto (vom Programm gerechnet): {satz} % bei Zahlung innerhalb von {_dauer(n, einheit, True)} {ab}, also bis {_tag(verschoben(tag, n, einheit, False))}." for n, einheit, satz in sorted(skonti)]
    return aus + [f"Zahlungsziel (vom Programm gerechnet): {_dauer(n, einheit)} {ab} ist {_tag(verschoben(tag, n, einheit, False))}." for n, einheit in ziele]


# ---------------------------------------------------------------- vor und nach einem Ereignis
_FRAGT_TERMIN = re.compile(r"(?i)\b(?:bis\s+wann|wann|fällig\w*|faellig\w*|frist\w*|spätestens|spaetestens|letzte[rnm]?\s+\w*tag|datum|rechtzeitig|noch\s+(?:gratis|kostenlos|kostenfrei|umsonst|absagen|stornieren|zurückgeben)|wie\s+lange?|termin\w*|absag\w*|stornier\w*)\b")
_RELATIV = re.compile(rf"(?i)\b{_N}\s+{_EINHEIT}\s+(vor|nach)\s+(?:(?:dem|der|den|des|einem|einer|ihrem|ihrer|unserem|unserer)\s+)?((?:\w+[ -]){{0,2}}?\w+)")
_ANFANG = re.compile(r"(?i)(?:s?(?:beginn|start|termin|antritt|tag))s?$")  # „Seminarbeginn“ ist der Tag des Seminars
_KEIN_EREIGNIS = re.compile(r"(?i)^(?:ablauf|ende|vertrag\w*|miet\w*|liefer\w*|zahl\w*|fällig\w*|laufzeit\w*|vertragsende|erhalt|eingang|zugang|bekanntgabe|zustellung|rechnung\w*|unterzeichnung|vertragsschluss|abnahme|kündigung|leistung\w*|übergabe|(?:quartal|monat|jahr|woche|tag)(?:e?[ns]|e)?|"
                             r"(?:quartals|monats|jahres|wochen)(?:ende\w*|letzte\w*|beginn|anfang|wechsel))$")


_VOR_EREIGNIS = re.compile(r"(?i)^(?:(?:anmeldebestätigung|buchungsbestätigung|bestätigung|teilnahmebestätigung|einladung|teilnahme)\s+)?(?:(?:für|zu|zum|zur|an)\s+)?(?:(?:das|der|die|den|dem|unser\w*|ihr\w*|ein\w*)\s+)*$")
_BIS_ZUM_TAG = re.compile(r"(?:\s+(?:im|in|der|die|das|den|dem|für|zum|zur|des|von|findet|ist|wird|beginnt|startet|(?-i:[A-ZÄÖÜ])[\wäöüß-]*|\d{2}))*\s*,?\s+am\s+(?:(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\s*,?\s+)?(?:den\s+)?$", re.I)
_NACH_TAG = re.compile(r"(?i)^\s*(?:[.,;]|$|in\b|im\b|um\b|von\b|ab\b|statt\b)")
_VERLEGT = re.compile(r"(?i)\bverlegt|\bverschob|\bverschieb|\bneuer\s+termin|\bersatztermin|\babgesagt|\bfällt\s+aus|\bentfällt|\bterminänderung")


def _tag_des_ereignisses(stamm: str, unterlagen: str, heute: str) -> dt.date | None:
    """Der Tag, an dem das Ereignis stattfindet: „Seminar Datenschutz im Büro am 18.02.2027“ oder eine Zeile „Termin: 18.02.2027“. Nennt irgendein Satz über das Ereignis noch einen anderen Tag (Anmeldeschluss, Buchung) oder
    einen Monat ohne Tag, steht er nicht fest."""
    feste, alle, zeile_davor = set(), set(), ""
    if _VERLEGT.search(unterlagen):
        return None
    for satz in _saetze(unterlagen):
        satz = re.sub(r"^\[Seite \d+\]\s*", "", satz)
        tage, m = tage_im_text(satz, heute), re.search(rf"(?i)\b{stamm}(?:s|es|en|e|n)?\b", satz) if stamm else None
        davor, zeile_davor = zeile_davor, satz
        if m is None:
            if t := re.match(r"(?i)^(?:kurs|seminar|veranstaltungs)?termin\s*:\s*(?:\w+,\s*)?", satz):  # „Kurs: Excel“ und in der nächsten Zeile „Termin: 18.02.2027“
                feste |= {d for d, von, bis in tage if von == t.end() and stamm and re.match(rf"(?i){stamm}", davor) and not satz[bis:].strip(" .")}
                alle |= {d for d, _, _ in tage}
            elif stamm and re.search(rf"(?i){stamm}", satz):  # „Seminarunterlagen kommen am …“
                alle |= {d for d, _, _ in tage}
            continue
        if re.search(rf"(?i)\b(?:{'|'.join(MONATE)})\b", _DATUM.sub(" ", satz)):
            return None
        alle |= {d for d, _, _ in tage}
        feste |= {d for d, von, bis in tage if _VOR_EREIGNIS.match(satz[:m.start()]) and _BIS_ZUM_TAG.fullmatch(satz[m.end():von]) and _NACH_TAG.match(satz[bis:])}
    return feste.pop() if len(alle) == 1 and feste == alle else None


def vor_und_nach_einem_ereignis(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„Bis sechs Wochen vor dem Seminar kostenfrei“: der Tag, wenn die Unterlagen das Ereignis selbst mit genau einem Datum nennen."""
    if not _FRAGT_TERMIN.search(anfrage):
        return []
    zeilen: list[str] = []
    for m in _RELATIV.finditer(unterlagen):
        n, einheit, richtung = _zahl(m[1]), m[2].lower(), m[3].lower()
        direkt = [d for d, von, _ in tage_im_text(unterlagen[m.start(4):m.start(4) + 40], heute) if von <= 5]
        name = ""
        if direkt:
            tag = direkt[0]
        else:
            wort = next((w for w in m[4].split() if w[:1].isupper() and len(w) > 3), "")
            if not wort or _KEIN_EREIGNIS.match(wort) or richtung == "nach":
                continue
            kern, name = _ANFANG.sub("", wort), wort
            if len(kern) <= 3:  # „zwei Wochen vor Beginn“: gemeint ist das Ereignis, das derselbe Satz davor nennt
                davor = [w for w in re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]{3,}", unterlagen[max(0, m.start() - 160):m.start()]) if _ANFANG.sub("", w) != w and len(_ANFANG.sub("", w)) > 3]
                if not davor:
                    continue
                kern = _ANFANG.sub("", davor[-1])
            tag = _tag_des_ereignisses(re.escape(re.sub(r"(?:s|es|en|n|e)$", "", kern)[:12]), unterlagen, heute)
        if tag is None:
            continue
        zeilen.append(f"Termin (vom Programm gerechnet): {_dauer(n, einheit)} {richtung} dem {tag.strftime('%d.%m.%Y')}{f' ({name})' if name else ''} ist {_tag(verschoben(tag, n, einheit, richtung == 'vor'))}.")
    return list(dict.fromkeys(zeilen))[:4]


# ---------------------------------------------------------------- Ende nach einer Kündigung
_ZUM_ENDE = re.compile(r"(?i)\b(?:auf|zum|per)\s+(?:(?:das|den|dem|jedes|eines|jeweils)\s+)*(?:(ende\s+(?:eines|des|jedes)\s+(?:kalender)?monats|monatsende|monatsletzten?|letzten\s+(?:tag\s+)?(?:eines|des|jedes)\s+monats)|(ende\s+(?:eines|des|jedes)\s+(?:kalender)?(?:quartals|vierteljahres)|quartalsende))")
_KUENDIGUNGSWORTE = set(("die der das den dem des eine einer eines ein und kündigung kündigungsfrist kündigungsfristen gekündigt kündigen kündbar beträgt ist kann werden erfolgt erfolgen hat zu muss sind nach probezeit danach für beide beiden seiten parteien vertragsparteien vertragsteile "
                        "beidseitig beidseits beiderseits gegenseitig mit frist von jeweils auf zum per ende jeden jedes monat monate monaten monats kalendermonats woche wochen monatsende monatsletzten letzten tag quartalsende quartals kalenderquartals kalendervierteljahres vierteljahres "
                        "schriftlich schriftform bedarf möglich gilt einzuhalten einhaltung unter vertrag arbeitsverhältnis dienstverhältnis mietverhältnis vertragsverhältnis brieflich").split())
_ANDERE_BINDUNG = re.compile(r"(?i)\berstmal|\bfrühestens|\bmindest\w*(?:laufzeit|dauer|vertragsdauer)|\bbefrist|\bverzicht|\blaufzeit|\bläuft\b|\bverlänger|\bbis\s+zum\s+\d|\w*laufzeit|\bmietdauer|\bmietzeit|\bendet\b|\bende\s+am\b|\bgeschlossen|\bfest\s+(?:bis|abgeschlossen)|\bbis\b|\bsperrfrist|\bbindung|\bmindest|\bkeine\s+(?:kündigung|beendigung)|\bausgeschlossen|\bvertragsende|\bvertragsdauer|\bfeste\w*\s+dauer|\bunkündbar")
_PROBEZEIT = re.compile(r"(?i)\bprobezeit\b")
_BEGINN = re.compile(r"(?i)\b(?:beginn\w*|eintritt\w*|vertragsbeginn|ab(?:\s+dem)?|seit(?:\s+dem)?|anstellung\s+(?:ab|per)|per)\b\D{0,25}$")
_EIGENE_KUENDIGUNG = re.compile(r"(?i)\b(?:ich|wir)\b[^?!]{0,60}\b(?:kündige[n]?|kuendige[n]?)\b|\b(?:kündige[n]?|kuendige[n]?)\s+(?:ich|wir)\b|\b(?:ich|wir)\b[^?!]{0,80}\b(?:kündigung|kuendigung)\s+(?:geb|überreich|abgeb|einreich)\w*")
_VORBEI_ODER_ANDERS = re.compile(r"(?i)\bgekündigt|\bgekuendigt|\bprobezeit|\bdoch\s+nicht|\bnicht\b|\b(?:chef\w*|arbeitgeber\w*|vermieter\w*|mieter\w*|firma|mitarbeiter\w*)\s+(?:mir\s+|uns\s+|mich\s+)?(?:kündig|kuendig)|\bangefangen|\b(?:zum|per|auf\s+den|bis\s+zum)\s+\d")


_WANN = r"(?:heute|morgen|jetzt|(?:am\s+)?\d{1,2}\.\s?(?:\d{1,2}\.|[A-Za-zä]+)(?:\s?\d{2,4})?|vor\s+(?:dem\s+)?(?:silvester|jahres\w+)|dieses\s+jahr)"
_KUENDIGE_WANN = re.compile(rf"(?i)\b{_WANN}\s+(?:\w+\s+){{0,4}}?(?:die\s+)?(?:kündig|kuendig)|\b(?:kündige[n]?|kuendige[n]?)\s+(?:\w+\s+){{0,3}}?{_WANN}")


def _monatsende(d: dt.date) -> dt.date:
    return d + relativedelta(day=31)


def _quartalsende(d: dt.date) -> dt.date:
    return _monatsende(d.replace(day=1, month=(d.month - 1) // 3 * 3 + 3))


def _tage_der_kuendigung(anfrage: str, heute: str) -> list[dt.date]:
    """Wann die Person kündigen will: genau ein genannter Tag, oder „noch vor Silvester“, „heute“, „morgen“. Eine zweite Zeitangabe, ein Monat ohne Tag, eine Kündigung der anderen Seite oder in der Vergangenheit: nichts."""
    tage = kommende_tage(anfrage, heute)
    if tage is None or not _EIGENE_KUENDIGUNG.search(anfrage) or _VORBEI_ODER_ANDERS.search(anfrage):
        return []
    if _FRISTLAENGE.search(anfrage) or not re.search(_KUENDIGE_WANN, anfrage):  # „Ich kündige in zwei Wochen, soll ich es heute sagen?“
        return []
    rest = anfrage
    for _, von, bis in reversed(tage):
        rest = f"{rest[:von]} {rest[bis:]}"
    worte, h = {w[0].lower() for w in re.finditer(_ZEITWORT, rest)}, _heute(heute)
    if len(tage) == 1 and not worte:
        return [tage[0][0]] if tage[0][0] >= h else []
    if tage or len(worte) != 1:
        return []
    wort = worte.pop()
    if wort == "silvester" or wort.startswith("jahres"):
        return [h, dt.date(h.year, 12, 31)] if re.search(r"(?i)\bvor\s+(?:dem\s+)?(?:silvester|jahres)", rest) else []
    return [h] if wort == "heute" else [h + dt.timedelta(days=1)] if wort == "morgen" else []


def ende_nach_kuendigung(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„Kündigungsfrist für beide Seiten drei Monate auf das Ende eines Monats“ und der Tag der Kündigung: der letzte Tag des Vertrags. Alle Sätze über die Kündigung dürfen nur bekannte Wörter enthalten; eine Laufzeit, eine
    Mindestdauer, der 15., verschiedene Fristen je Seite, eine Probezeit, deren Ende nicht feststeht: nichts rechnen."""
    if not re.search(r"(?i)kündig|kuendig", anfrage) or not (tage := _tage_der_kuendigung(anfrage, heute)) or _ANDERE_BINDUNG.search(unterlagen):
        return []
    if len(re.findall(r"(?im)^\s*(?:\[Seite 1\]\s*)?\w*vertrag\b", unterlagen)) > 1 or any(w.lower() not in unterlagen.lower() for w in re.findall(r"(?i)\b\w+(?:vertrag|abo)\b", anfrage)):  # mehrere Verträge, oder die Frage meint einen anderen
        return []
    if any(d >= _heute(heute) for d, _, _ in tage_im_text(unterlagen, heute)):  # „Vertragsbeginn 01.02.2027“, „01.06.2026 – 31.05.2028“: Ein künftiger Tag im Vertrag ändert vielleicht alles
        return []
    fristen = set()
    for satz in _saetze(unterlagen):
        if not re.search(r"(?i)kündig|kuendig|\bprobezeit\b[^.]*\bfrist\b", satz):
            if _FRISTLAENGE.search(satz) and not re.search(r"(?i)\b(?:probezeit|ferien|urlaub|lohnfortzahlung|entgeltfortzahlung)\b", satz):  # „Ab dem 5. Dienstjahr: drei Monate“, „24 Monate ab …“: eine Dauer, die hier niemand erklärt
                return []
            continue
        satz = re.sub(r"^\s*(?:\[Seite \d+\]\s*)?(?:§\s*)?\d+[.)]?\s*", "", satz)
        in_probezeit = bool(re.search(r"(?i)(?:in|während|innerhalb)\s+der\s+probezeit", satz))
        rest = _FRISTLAENGE.sub(" ", satz)
        if re.search(r"\d", rest) or any(w not in _KUENDIGUNGSWORTE and not (in_probezeit and w in ("in", "während", "innerhalb", "vorher")) for w in _worte(rest)):
            return []
        laengen = [(_zahl(m[1]), m[2].lower()) for m in _FRISTLAENGE.finditer(satz)]
        if in_probezeit or not laengen:
            continue
        if len(laengen) != 1 or not (e := _ZUM_ENDE.search(satz)):
            return []
        fristen.add((*laengen[0], bool(e[2])))
    if len(fristen) != 1:
        return []
    if _PROBEZEIT.search(unterlagen):  # nur nach der Probezeit gilt die lange Frist: Beginn und Dauer müssen dastehen und vorbei sein
        beginn = {d for z in unterlagen.split("\n") for d, von, _ in tage_im_text(z, heute) if _BEGINN.search(z[:von])}
        dauer = {(_zahl(m[1]), m[2].lower()) for m in re.finditer(rf"(?i)\bprobezeit\b[^.;,\n\d]{{0,25}}?\b{_N}\s+{_EINHEIT}\b", unterlagen) if not re.search(r"(?i)frist", m[0])}
        if len(beginn) != 1 or len(dauer) != 1 or verschoben(beginn.pop(), *dauer.pop(), False) > min(tage):
            return []
    n, einheit, quartal = fristen.pop()
    enden = {(_quartalsende if quartal else _monatsende)(verschoben(t, n, einheit, False)) for t in tage}
    if len(enden) != 1:
        return []
    return [f"Vertragsende (vom Programm gerechnet): Geht die Kündigung spätestens am {tage[-1].strftime('%d.%m.%Y')} zu, endet der Vertrag mit der Frist von {_dauer(n, einheit, True)} zum {'Quartalsende' if quartal else 'Monatsende'} am {_tag(enden.pop())}."]


_NICHT_DAS_EIGENE = re.compile(r"(?i)\bwir\b|\bunser\w*|\barbeitgeber(?:in)?\s+(?:in|und)\b|\bmitarbeiter\w*|\bbefrist\w*|\blehrling\w*|\bprobe\w*|\bfreie[rn]?\s+dienst|\bersten?\s+monat|\bfrist\w*|\w+frist\b|\bwohnung|\bmiet\w*|\babo\w*|\w+abo\b|"
                               r"\b(?:eine[rmn]?|meine[rmn]?|dem|der|den)\s+(?!(?:chef|boss|vorgesetzte|arbeitgeber|firma|büro|personal)\w*)(?:\w+\s+)?(?:angestellt|arbeiter|arbeitnehmer|dienstnehmer|sekretär|kolleg|vertrag\b(?!\s+steht))\w*")


def ende_nach_oesterreichischem_recht(anfrage: str, heute: str) -> list[str]:
    """§ 20 Abs. 4 AngG, § 1159 Abs. 4 ABGB: Kündigt die Dienstnehmerin selbst, ein Monat zum Monatsletzten. Nur für „ich kündige am …“ einer Angestellten oder eines Arbeiters; was im Vertrag steht, geht vor, und das sagt die Zeile."""
    if not re.search(r"(?i)\b(?:ich\s+bin|bin)\s+(?:\w+\s+){0,2}(?:angestellte[rn]?|arbeitnehmer(?:in)?|dienstnehmer(?:in)?|arbeiter(?:in)?)\b", anfrage) or _NICHT_DAS_EIGENE.search(anfrage):
        return []
    if not (tage := _tage_der_kuendigung(re.sub(r"(?i)\bnicht\w*|\bnix\b", " ", anfrage), heute)):
        return []
    enden = {_monatsende(verschoben(t, 1, "monat", False)) for t in tage}
    return [f"Ende des Dienstverhältnisses nach dieser Vorschrift (vom Programm gerechnet): Geht die Kündigung spätestens am {tage[-1].strftime('%d.%m.%Y')} zu und ist nichts anderes vereinbart, ist der letzte Tag {_tag(enden.pop())}."] if len(enden) == 1 else []


# ---------------------------------------------------------------- wiederkehrende Termine
_NTER = {"ersten": 1, "1.": 1, "zweiten": 2, "2.": 2, "dritten": 3, "3.": 3, "vierten": 4, "4.": 4, "letzten": -1}
_WOCHENTAG_IM_MONAT = re.compile(r"(?i)\b(?:jeden|jeweils\s+(?:am\s+)?|immer\s+(?:am\s+)?|am\s+|jeweils\s+)\s*(ersten|zweiten|dritten|vierten|letzten|[1-4]\.)\s+(" + "|".join(_TAGE) + r")\s+(?:im|des|eines|jedes|jeden)\s+(?:kalender)?monats?")
_AUSNAHME = re.compile(r"(?i)\baußer|\bausser|\bausgenommen|\bentfäll|\bentfallen|\bausfäll|\bfällt\b[^.]*\baus\b|\bverschob|\bverschieb|\berstmal|\bletztmal|\bferien|\bfeiertag|\balle\s+(?:zwei|drei|2|3)\b|\bvierteljähr|\bhalbjähr|\bquartal|\bungerade|\bgerade|\bbis\s+(?:ende\s+)?(?:" + "|".join(MONATE) + r")\b")
_REIHENWORTE = set("die das der den ein eine findet finden statt ab jeweils am immer jeden des eines im monat monats kalendermonats um uhr ist sind trifft treffen uns wir sich gibt es ersten zweiten dritten vierten letzten in raum büro".split()) | set(_TAGE)

_TERMINFRAGE = set("und die der den das als datum bitte wann ist sind nächste nächsten naechste naechsten kommende kommenden termin termine noch mal uns unsere dann nenn mir sag gib welche".split())


def _nter_wochentag(jahr: int, monat: int, n: int, tag: int) -> dt.date:
    if n < 0:
        d = _monatsende(dt.date(jahr, monat, 1))
        return d - dt.timedelta(days=(d.weekday() - tag) % 7)
    d = dt.date(jahr, monat, 1)
    return d + dt.timedelta(days=(tag - d.weekday()) % 7 + 7 * (n - 1))


def wochentag_im_monat(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """„Die Sitzungen finden ab Januar jeweils am zweiten Donnerstag des Monats statt“: die nächsten Termine, so viele, wie die Person nennt, sonst drei. Die Frage muss dieselbe Sache nennen, der Satz darf nur die Regel und
    höchstens ein „ab Monat“ enthalten; eine Ausnahme irgendwo in den Unterlagen oder ein Feiertag unter den Terminen: nichts."""
    saetze = [(s, m) for s in _saetze(unterlagen) for m in _WOCHENTAG_IM_MONAT.finditer(s)]
    if len(saetze) != 1 or _AUSNAHME.search(unterlagen) or re.search(r"(?i)\b(?:war|waren|letzten?\s+(?:drei|zwei|\d)|bisherig\w*|vergangen\w*)\b", anfrage):
        return []
    satz, m = saetze[0]
    ohne_zeit = re.sub(r"(?i)\bum\s+\d{1,2}(?:[:.]\d{2})?\s*(?:uhr|h)\b|\buhr\b", " ", _WOCHENTAG_IM_MONAT.sub(" ", satz))
    ab = re.findall(r"(?i)\bab\s+(" + "|".join(MONATE) + r")\b(?:\s+(\d{4}))?", ohne_zeit)
    rest = re.sub(r"(?i)\bab\s+(?:" + "|".join(MONATE) + r")\b(?:\s+\d{4})?", " ", ohne_zeit)
    fremd = [w for w in _worte(rest) if w not in _REIHENWORTE]
    if len(ab) > 1 or re.search(r"\d", rest) or re.search(r"(?i)\bab\b", rest) or len(fremd) != 1:  # genau ein Hauptwort: worum es geht
        return []
    stamm = re.sub(r"(?:en|e|s|n)$", "", fremd[0])
    allgemein = not set(_worte(anfrage)) - _TERMINFRAGE - set(_ZAHLWORT)  # „die nächsten zwei Termine bitte“
    if not (stamm[:7] in anfrage.lower() or allgemein) or not re.search(r"(?i)termin|wann|nächste|naechste|kommende|datum", anfrage):
        return []
    for anderer in _saetze(unterlagen):  # „Im Januar findet keine Sitzung statt“, „Nächste Sitzung: 18.01.2027“; ein vergangener Tag im Kopf des Protokolls stört nicht
        if anderer != satz and stamm[:7] in anderer.lower():
            rest = _DATUM.sub(" ", anderer)
            if re.search(rf"(?i)\b(?:{'|'.join(MONATE)})|\bkein\w*\b|\bnicht\b|\bzusätzlich", rest) or any(d >= _heute(heute) for d, _, _ in tage_im_text(anderer, heute)):
                return []
    anzahl = re.search(rf"(?i)\b(?:nächsten?|naechsten?|kommenden)\s+{_N}\b|\b{_N}\s+(?:\w+\s+)?(?:\w*termine|sitzungen|treffen)\b", anfrage)
    n, h = min(24, _zahl(anzahl[1] or anzahl[2])) if anzahl else 3, _heute(heute)
    beginn = h
    if ab:
        monat = MONATE[ab[0][0].lower()]
        beginn = max(h, dt.date(int(ab[0][1]) if ab[0][1] else h.year + (monat < h.month), monat, 1))
    termine, monat = [], beginn.replace(day=1)
    while len(termine) < n:
        d = _nter_wochentag(monat.year, monat.month, _NTER[m[1].lower()], _TAGE.index(m[2].lower()))
        if d >= beginn and d > h:
            termine.append(d)
        monat += relativedelta(months=1)
    if any(feiertage.feiertag(d, land) for d in termine for land in ("DE", "AT", "CH")):
        return []
    return [f"Termine (vom Programm gerechnet): jeweils am {m[1].lower()} {m[2].capitalize()} des Monats: " + "; ".join(d.strftime("%d.%m.%Y") for d in termine) + "."]


# ---------------------------------------------------------------- überfällige Posten
_UEBERFAELLIG = re.compile(r"(?i)überfällig|ueberfaellig|säumig|\b(?:älteste|aelteste)\w*\b|(?:schon|bereits)\s+fällig|in\s+verzug|zahlungsverzug")
_KOPF_FAELLIG = re.compile(r"(?i)fällig(?:\s+am|\s+bis|keit|keitsdatum)?|faellig(?:\s+am)?|zahlbar\s+bis")
_KOPF_OFFEN = re.compile(r"(?i)(?:noch\s+)?offen(?:er\s+(?:betrag|rest))?(?:\s*(?:in\s+)?\(?(?:€|eur|euro|chf|franken)\)?)?|restbetrag(?:\s*\(?(?:€|eur|euro|chf)\)?)?")
_SUMMENZEILE = re.compile(r"(?i)(?:(?:zwischen|gesamt)?summe|gesamt|total|insgesamt|gesamtbetrag|offen\s+gesamt)\s*:?")
_SONDERFALL = re.compile(r"(?i)\bbezahlt\b|beglichen|gestundet|stundung|strittig|storn|ratenzahlung|widerspr|gutschrift|insolv|erledigt")
_WAEHRUNG = re.compile(r"(?i)€|\beur\b|\beuro\b|\bchf\b|\bfranken\b|\bfr\.|\$|\busd\b|£|\bgbp\b")


def _betrag(zelle: str) -> Decimal | None:
    z = re.sub(r"(?i)\s|€|eur|chf|fr\.|['’]", "", zelle)
    if re.fullmatch(r"-?\d+\.\d{2}", z):  # Schweizer Schreibweise: 1'351.25
        return Decimal(z)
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


def _nebenspalten_klar(t: list[list[str]], offen: int) -> bool:
    """Sagt keine andere Spalte etwas zur Zahlung („Bezahlt am“, „Neue Frist“, „Status“)? Eine Spalte „Bezahlt“ mit Beträgen ist in Ordnung, wenn Betrag minus Bezahlt in jeder Zeile den offenen Rest ergibt."""
    for i, kopf in enumerate(t[0]):
        if i == offen or not re.search(r"(?i)bezahlt|gezahlt|zahlung|eingang|frist|stundung|status|mahn|storn|vermerk", kopf):
            continue
        if not any(z[i] for z in t[1:] if len(z) == len(t[0])):
            continue
        betrag = next((k for k, z in enumerate(t[0]) if re.fullmatch(r"(?i)(?:rechnungs|gesamt)?betrag(?:\s*\(?(?:€|eur|euro|chf)\)?)?|brutto|summe", z)), None)
        zeilen = [z for z in t[1:] if len(z) == len(t[0]) and not _SUMMENZEILE.fullmatch(next((x for x in z if x), ""))]
        if betrag is None or any((b := _betrag(z[betrag])) is None or (g := _betrag(z[i] or "0")) is None or (o := _betrag(z[offen])) is None or b - g != o for z in zeilen):
            return False
    return True


def ueberfaellige_posten(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """Die überfälligen Posten einer Liste mit den Spalten „Fällig am“ und „Offen“ und ihre Summe. Ein unlesbarer Betrag, ein Tag ohne Jahr, zwei Währungen, ein Vermerk „gestundet“ oder „bezahlt“, eine zweite solche Tabelle:
    Dann rechnet das Programm nichts."""
    if not _UEBERFAELLIG.search(anfrage):
        return []
    passend = []
    for t in _zelltabellen(unterlagen):
        faellig, offen = [i for i, z in enumerate(t[0]) if _KOPF_FAELLIG.fullmatch(z)], [i for i, z in enumerate(t[0]) if _KOPF_OFFEN.fullmatch(z)]
        if len(faellig) == 1 and len(offen) == 1:
            passend.append((t, faellig[0], offen[0]))
        elif any(re.search(r"(?i)fällig|offen", z) for z in t[0]):
            return []
        if len(faellig) == 1 and len(offen) == 1 and not _nebenspalten_klar(t, offen[0]):
            return []
    if len(passend) != 1:
        return []
    (t, f, o), posten, waehrungen = passend[0], [], set()
    for zeile in t[1:]:
        if len(zeile) != len(t[0]) or not any(zeile):
            return []
        if _SUMMENZEILE.fullmatch(next(z for z in zeile if z)) and not zeile[f]:
            continue
        tage, betrag = [d for d in _alle_tage(zeile[f], heute) if d[2]], _betrag(zeile[o])
        if len(tage) != 1 or betrag is None or any(_SONDERFALL.search(z) for z in zeile):
            return []
        waehrungen |= {frozenset(w.lower().replace("euro", "eur").replace("€", "eur").replace("franken", "chf").replace("fr.", "chf") for z in zeile for w in _WAEHRUNG.findall(z))}
        tag = tage_im_text(zeile[f], heute)[0][0]
        if tag < _heute(heute) and betrag > 0:
            posten.append((tag, betrag, ", ".join([z for i, z in enumerate(zeile) if i not in (o, f) and z and _betrag(z) is None and not _DATUM.fullmatch(z)][:3])))
    if len(waehrungen) > 1 or any(len(w) > 1 for w in waehrungen):
        return []
    if not posten:
        return [f"Überfällig am {_heute(heute).strftime('%d.%m.%Y')} (vom Programm geprüft): kein Posten der Liste."]
    posten.sort(key=lambda p: p[0])
    geld = lambda x: f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")  # noqa: E731
    liste = "; ".join(f"{name}: offen {geld(b)}, fällig am {d.strftime('%d.%m.%Y')}" for d, b, name in posten[:12]) + (f"; und {len(posten) - 12} weitere" if len(posten) > 12 else "")
    return [f"Überfällig am {_heute(heute).strftime('%d.%m.%Y')} (vom Programm gerechnet, die älteste zuerst): {liste}. Zusammen {geld(sum(b for _, b, _ in posten))} in {len(posten)} Posten."]


def zeilen(anfrage: str, unterlagen: str, heute: str) -> list[str]:
    """Alles, was sich aus Frage und Unterlagen eindeutig rechnen lässt. Aus einer gekürzten Datei nichts: Hinter der Kürzung kann die Ausnahme stehen."""
    if "[gekürzt]" in unterlagen:
        return []
    unterlagen = fliesstext(unterlagen)
    try:
        return [*zahlungsziel(anfrage, unterlagen, heute), *vor_und_nach_einem_ereignis(anfrage, unterlagen, heute), *ende_nach_kuendigung(anfrage, unterlagen, heute), *wochentag_im_monat(anfrage, unterlagen, heute), *ueberfaellige_posten(anfrage, unterlagen, heute)][:5]
    except (ValueError, OverflowError, KeyError):  # ein Datum, das es nicht gibt: Dann rechnet das Programm nichts
        return []
