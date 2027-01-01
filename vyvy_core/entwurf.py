"""Der Entwurf statt der Ablehnung (Entscheid des Eigentümers, 23.12.2026): Findet der Kern nach zwei Versuchen noch Angaben, die in keiner Quelle stehen, bekam die Person bisher gar nichts, auch wenn der Text
sonst fertig war. Jetzt sieht sie ihn, und jede ungeprüfte Angabe steht in einer Klammer, die sie vor dem Verwenden selbst auflösen muss: „fällig am [nicht geprüft: 29.12.2026]“.

Angehalten wird weiter:
  - ein Schreiben mit einem ungeprüften Geldbetrag; was kein klarer Auskunftswunsch ist, gilt als Schreiben, und eine Zahl ohne andere Einheit darin als Geldbetrag;
  - alles, von dem das Programm weiß, dass es falsch ist (antwortpruefung), und jede andere Beanstandung als eine fehlende Quelle;
  - eine Auskunft zu Recht, Steuern und gesetzlichen Fristen (quellenpflicht);
  - eine erfundene Bankverbindung, ein Betrag oder Tag in Worten, der in keiner Quelle steht: Sie lassen sich nicht sicher markieren.

Markiert wird nach einer eigenen Regel, strenger als die Prüfung des Kerns: Jedes Wort mit einer Ziffer muss in einer Quelle stehen oder vom Programm gerechnet sein. Der Kern lässt einstellige Zahlen durch und hält
„1.200“ für belegt, weil 12 × 100 zufällig passt; in einem Entwurf neben anderen Klammern sähe das aus wie geprüft. Und was in einer Klammer steht, sieht das Modell in der nächsten Frage nicht mehr
(dialog.antworte übergibt das Gespräch ohne diese Werte), sonst rechnete es „1.384,20 × 1“ und die Zahl gälte als Ergebnis des Rechners."""

from __future__ import annotations

import copy
import datetime as dt
import re
from collections import Counter
from contextvars import ContextVar
from decimal import ROUND_HALF_UP, Decimal

from . import angaben as A
from . import antwortpruefung as P
from . import nachrechnung
from . import quellenpflicht as QP
from . import termine
from . import tools as T
from . import verify as V
from . import zahlformat as Z

OHNE_QUELLE = ("Angaben ohne Quelle:", "Das ist eine Rechnung mit Zahlen der Anfrage", "Der Text nennt Zahlen, die nicht in der Anfrage stehen")
ROHER_AUFRUF = re.compile(r"<\s*/?\s*(?:tool_call|tool_response|function|parameter)\b", re.I)  # das Modell schrieb einen Werkzeugaufruf in seinen Text (Messung 23.12.2026, e10-1): nie zeigen
_UMSTAND = re.compile(r"^Von „([^“]+)“ steht nichts im Auftrag")
FORM = ("Anrede mit", "Ein Brief", "Für die Datei", "Der Text lässt Angaben", "Der Dateiname")  # die zeigt der Kern auch ohne Klammer
IN_WORTEN = "Betrag oder Tag in Worten"
HOECHSTENS = 12  # mehr Klammern liest niemand mehr nach
SCHLUSS = "Was in eckigen Klammern als „nicht geprüft“ markiert ist, steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte es nicht nachrechnen. Bitte prüfen Sie es, bevor Sie den Text verwenden."
FORMEL_OFFEN = "Die Formel hat die KI gewählt; ob sie zur Frage passt, hat das Programm nicht geprüft."
SCHLUSS_UMSTAND = "Was als „steht nicht im Auftrag“ markiert ist, hat die KI ergänzt. Bitte streichen Sie es, wenn es nicht stimmt."
ANGEHALTEN = "Diesen Text zeige ich nicht: Ein Geldbetrag darin steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte ihn nicht nachrechnen. Nennen Sie mir den richtigen Betrag, dann mache ich weiter."

ZU_VIELE = "Diesen Text zeige ich nicht: Er enthält zu viele Angaben, die weder in Ihrer Frage noch in Ihren Dateien stehen. Nennen Sie mir die Tage, Fristen und Nummern, dann schreibe ich ihn neu."

_WAEHRUNG = r"(?:€|(?:euro?|chf|franken|rappen|cent)\b|fr\.)"
_ANDERE_EINHEIT = r"(?:%|(?:prozent|uhr|h|tage?n?|wochen?|monate?n?|jahre?n?|stunden?|std|minuten?|min|stück|personen|mitarbeiter\w*|gäste|seiten|mal|km|kg|liter|quadratmeter|qm|m²|m|raten?|stühle|geräte|positionen|cm|mm|kwh|kw|gb|mb|grad|gramm|g|tonnen|t|kilometer|meter|mann|leute|kisten|paletten|teile)\b)"
_BIS_UHR = r"(?:\s?(?:–|-|bis|und|oder)\s?\d{1,2}(?:[:.]\d{2})?\s?uhr\b)"
# Übliche Kurzformen in den Worten der Person, die sonst als „nicht in Ihrer Frage“ markiert wurden (26.12.2026). Jede nennt Tag oder Uhrzeit eindeutig; eine Zahl mit Einheit („ab 5 Personen“) ist keine Uhrzeit.
_MONATSWORT = r"(?:januar|jänner|februar|feber|märz|april|mai|juni|juli|august|september|oktober|november|dezember)"
_KEINE_UHRZEIT = rf"(?![.,:]?\d)(?!\.?\s*(?:€|%|(?:euro|franken|prozent|tag\w*|woche\w*|monat\w*|jahr\w*|person\w*|leute\w*|stück|stk|mal|seiten|kg|km|zimmer|raten|og|stock|{_MONATSWORT})\b))"
_AB_UHR = re.compile(rf"(?i)\b(?:erst\s+ab|schon\s+ab|nicht\s+vor|nicht\s+nach)\s+(\d{{1,2}}){_KEINE_UHRZEIT}")
_VON_BIS = re.compile(rf"(?i)\bvon\s+(\d{{1,2}})\s+bis\s+(\d{{1,2}}){_KEINE_UHRZEIT}")
_TAGE_SPANNE = re.compile(rf"(?i)(?<![\d.,])(\d{{1,2}})\.\s*(?:bis|–|-)\s*(?:zum\s+)?\d{{1,2}}\.\s*(?:(\d{{1,2}})\.(\d{{4}})?|({_MONATSWORT})\b(?:\s+(\d{{4}}))?)")
_STATT_TAG = re.compile(rf"(?i)(?<![\d.,])\d{{1,2}}\.\s*(?:(\d{{1,2}})\.|({_MONATSWORT}))(?:\s+\d{{4}})?\s+statt\s+(?:wie\s+geplant\s+)?(?:am\s+|dem\s+)?(\d{{1,2}})\.(?!\s*(?:\d|{_MONATSWORT}))")


_SPANNE = re.compile(rf"(?i)(?<![\d.,])(\d{{1,2}})\.(?:\s?(\d{{1,2}})\.(?:\d{{4}}|\d{{2}})?|\s?({_MONATSWORT}))?(?:\s+\d{{4}})?\s*(?:bis|–|-)\s*(?:zum\s+|einschließlich\s+)?(?=(\d{{1,2}})\.\s?(?:(\d{{1,2}})\.|({_MONATSWORT})))")


def _spannen(text: str) -> set[tuple[int, int, int, int]]:
    """Jede Spanne „von Tag bis Tag“ als (Tag, Monat, Tag, Monat); „1. bis 5. März“ hat für beide den März."""
    def monat(zahl, wort):
        return int(zahl) if zahl else termine.MONATE[wort.lower()] if wort else 0
    return {(int(m[1]), monat(m[2], m[3]) or monat(m[5], m[6]), int(m[4]), monat(m[5], m[6])) for m in _SPANNE.finditer(text)}


def _kurzformen(worte: str) -> str:
    """Die Tage aus „1. bis 5. März 2027“ und „am 18. Januar statt am 11.“, einzeln ausgeschrieben."""
    aus = [f"{m[1]}.{m[2]}.{m[3] or ''}" if m[2] else f"{m[1]}. {m[4]} {m[5] or ''}" for m in _TAGE_SPANNE.finditer(worte)]
    aus += [f"{m[3]}.{m[1]}." if m[1] else f"{m[3]}. {m[2]}" for m in _STATT_TAG.finditer(worte)]
    return "".join(f"\n{t.strip()}" for t in aus)


_GROESSE = r"(?:Mio|Mrd|Tsd|Millionen|Tausend)\.?\s?"
_MIT_EINHEIT = re.compile(rf"\s?(?:(?:{_GROESSE})?{_WAEHRUNG}|{_ANDERE_EINHEIT})|{_BIS_UHR}", re.I)
_KEIN_GELD = re.compile(rf"\s?{_ANDERE_EINHEIT}|{_BIS_UHR}", re.I)
_STUECK = re.compile(r"(?<![\w+])(?:\+\d|0\d)[\d /()-]{5,}\d(?!\w)|(?:(?<![\d\w])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:,\d{1,2})?(?![\d\w]))|[^\s()\[\]„“\"*|;]*\d[^\s()\[\]„“\"*|;]*")
_REINE_ZAHL = re.compile(r"[+\-−–]?\d+(?:[.,'’ \u00a0\u202f]\d+)*(?:,-|\.-|,–|\.–)?")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[\dA-Z]{4}){2,7}(?: ?[\dA-Z]{1,4})?\b")
_ZELLE = re.compile(r"\$?[A-Z]{1,3}\$?\d{1,6}(?::\$?[A-Z]{1,3}\$?\d{1,6})?")
_FORMEL = re.compile(r"=[A-ZÄÖÜ][A-ZÄÖÜ.]*\([^\n]*\)")
_ZAHLWORT = r"(?:\w*(?:zwanzig|dreißig|dreissig|vierzig|fünfzig|sechzig|siebzig|achtzig|neunzig|hundert|tausend|million)\w*|zehn|elf|zwölf|\w+zehn|ein|eine[nr]?|zwei|drei|vier|fünf|sechs|sieben|acht|neun)"
_IN_WORTEN = re.compile(rf"\b{_ZAHLWORT}\s*(?:(?:Euro|EUR|Franken|CHF|Cent|Rappen|Prozent)\b|€|%)|\b(?!jahr|\w*fach|\w*mal\b)\w*(?:hundert|tausend)\w*\b|\b(?:zehn|elf|zwölf|\w+zehn|\w+(?:zig|ßig))\s+(?:zehn|zwanzig|dreißig|vierzig|fünfzig|sechzig|siebzig|achtzig|neunzig)\b|\b(?:ersten?|zweiten?|dritten?|vierten?|fünften?|sechsten?|siebten?|achten?|neunten?|zehnten?|elften?|zwölften?|\w+zehnten?|\w+(?:zig|ßig)sten?)\s+(?:Januar|Jänner|Februar|Feber|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\b", re.I)
_SPANNE_DAVOR = re.compile(r"(?<![\d.,])\d{1,2}\.(?:\d{1,2}\.)?\s?(?:–|-|/|bis|und|oder)\s?(?:zum\s+)?$")
_KENNWORT = re.compile(r"(?i)(?:\b(?:rechnung|nr|nummer|auftrag\w*|bestellung|angebot|offerte|vertrag\w*|kunde\w*|ring|gasse|platz|weg|str|straße|strasse|halle|raum|zimmer|büro|tor|top|tür|stiege|stock|haus|kw|seite|position|pos|punkt|artikel|\w*nummer|\w*nr|\w*stand|konto|kontonummer|dw|durchwahl|klappe|pin|code|tel|telefon|fax|mobil|rückfragen|zeile|spalte|version|baujahr|modell|typ)|\w+(?:straße|strasse|str|weg|gasse|platz|allee|ring))\.?\s*(?:nr\.?|nummer)?\s*(?:ist|war|lautet)?\s*:?\s*$")
_PREISWORT = re.compile(r"(?i)\b(?:\w*preis\w*|kost\w+|\w*betrag\w*|\w*gebühr\w*|summe\w*|zahl(?:en|ung|bar)\w*|überweis\w*|brutto|netto|gesamt\w*|pauschal\w*|honorar\w*|rabatt|nachlass|anzahlung|miete|\w*spesen|schadenersatz)\b[^.\n\d|]{0,25}$")
_HAUPTWORT = re.compile(r"\s+(?!Euro|EUR|CHF|Franken|Netto|Brutto|Mio|Tsd)[A-ZÄÖÜ][a-zäöüß]{2,}")

_GRUSS = re.compile(r"(?im)^\s*(?:(?:mit\s+)?(?:\w+\s+){0,2}gr(?:ü|ue|u)(?:ß|ss)\w*|mfg|vg|lg|hochachtungsvoll)\b[^\n]{0,40}$")
_ANREDE = re.compile(r"(?i)^\s*(?:betreff\b|(?:sehr\s+geehrte|liebe|werte|hallo|guten\s+(?:tag|morgen|abend)|servus|grüezi|moin|hi)\w*\b|[^\n]{2,60},\s*(?:\n|$))")
_AUSKUNFT = re.compile(r"(?i)^\W*(?:(?:und|aber|also|ok(?:ay)?|bitte|danke|ach|nur|so)\W+)*(?:was|wie|wieviel|wann|wer|wo|welche\w*|warum|wieso|bis\s+wann|ab\s+wann|um\s+wie|stimm\w*|reicht|ist|sind|hat|haben|habe|gibt|darf|dürfen|muss|müssen|kann\s+(?:ich|man|das)|können\s+wir|"
                       r"fass\w*|zusammenfass\w*|rechne\w*|berechne\w*|prüf\w*|vergleich\w*|erklär\w*|lies|zeig\w*|nenn\w*|liste\w*|such\w*)\b")
_SACHE = r"(?:e?-?mail|brief|schreiben|nachricht|sms|angebot|offerte|rechnung|\w*erinnerung|mahnung|antwort|absage|zusage|kündigung|\w*bestätigung|entwurf|text|einladung|reklamation)"
_SCHREIBSACHE = re.compile(rf"(?i)(?<!im )(?<!dem )(?<!das )(?<!vom )(?<!diesem )(?<!unserem )\b(?:schreib|formulier|verfass|entwirf|entwerf|antworte|beantworte|erstell|aufsetz)\w*|\b(?:mach|setz|bräucht|brauch|bereite|gib)\w*\b[^.?!]{{0,80}}\b{_SACHE}\b|"
                           rf"\b(?:mail|sag|schick|send|teil|gib)(?:e|en\s+sie)?\b[^.?!]{{0,80}}\b(?:ihm|ihr|ihnen|dem|der|den|herrn?|frau|mit)\b|^\W*(?:(?:bitte|noch|und|eine?n?|kurze?|nette?|freundliche?)\s+)*{_SACHE}\s+(?:an|für)\b")
_ZUM_WEITERGEBEN = re.compile(rf"(?i)\b(?:text|satz|sätze|worte|formulierung|vorschlag|entwurf|whatsapp|sms|mail|e-mail|nachricht|brief)\b|\b(?:schicken|senden|schreiben|mitteilen|antworten|weitergeben|mahnen|anmahnen|abmahnen|erinnern|auffordern|informieren|bescheid)\b|\b(?:angebot|offerte|rechnung|mahnung)\s+(?:für|an)\b")
_FUER_MICH = re.compile(r"(?i)rechnen\b|zusammenfass|\bnach(?:sehen|schau)|\bprüfen\b|\berklären\b|\bübersicht\b|\büberblick\b")


def _glatt(t: str) -> str:
    return re.sub(r"(?<=\d)[:.](?=\d{2}(?!\d))", ":", re.sub(r"[\s\u00a0\u202f]+", " ", t)).casefold()


_EINER = {w: i for i, w in enumerate("null ein zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn".split())} | {"eins": 1}
_ZEHNER = {"zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}


def _wortzahl(wort: str) -> int | None:
    """„zweihundertfünfzig“ → 250; None, wenn das Wort keine Zahl ist."""
    def bis_99(w: str) -> int | None:
        if w in _EINER or w in _ZEHNER:
            return _EINER.get(w, _ZEHNER.get(w))
        m = re.fullmatch(r"(\w+?)und(\w+)", w)
        return _ZEHNER[m[2]] + _EINER[m[1]] if m and m[2] in _ZEHNER and _EINER.get(m[1], 99) < 10 else None

    m = re.fullmatch(r"(?:(?P<t>\w*?)tausend)?(?:und)?(?:(?P<h>\w*?)hundert)?(?:und)?(?P<r>\w*)", wort.lower())
    if not m or not wort:
        return None
    tausend = 0 if m["t"] is None else 1 if m["t"] == "" else _wortzahl(m["t"])
    hundert = 0 if m["h"] is None else 1 if m["h"] == "" else _EINER.get(m["h"])
    rest = bis_99(m["r"]) if m["r"] else 0 if m["t"] is not None or m["h"] is not None else None
    return None if None in (tausend, hundert, rest) else tausend * 1000 + hundert * 100 + rest


def _in_ziffern(text: str, ab: int = 13) -> str:
    """Derselbe Text mit Ziffern statt Zahlwörtern („zweihundert Euro“ → „200 Euro“)."""
    return re.sub(r"[A-Za-zÄÖÜäöüß]{4,}", lambda m: str(w) if (w := _wortzahl(m[0])) is not None and w >= ab else m[0], text)


NUR_NEUES: ContextVar[bool] = ContextVar("nur_neues", default=False)  # die Nachricht ändert die Sache („aber ohne Umsatzsteuer“): Beträge früherer Antworten belegen in diesem Zug nichts
UNBELEGT: ContextVar[frozenset] = ContextVar("unbelegt", default=frozenset())  # Beträge, die eine frühere Antwort des Modells ohne Quelle nannte („ein Bürostuhl kostet etwa 250 Euro“); dialog.antworte setzt sie je Zug

_NACH_GELD = re.compile(r"(?i)\s*(?:$|[,;:!?)\n+]|\.(?!\s*[a-zäöü\d])|(?:netto|brutto|plus|und|oder|zzgl|zuzüglich|inkl|inklusive|für|bis|am|zum|an|auf|bei|pro|je|mit|ohne|offen\w*|insgesamt|zusammen|im|in|von|vom|ab|abzüglich|minus|aus|ist|sind|war|waren|zurück|statt|seit|noch|mehr|weniger|schuldig|fällig|überweis\w*|zahl\w*|bezahl\w*|bekomm\w*|gutschreib\w*|"
                        r"anzahlung|mahnspesen|spesen|mahngebühr\w*|gebühr\w*|rabatt|nachlass|versand\w*|porto|kaution|miete|skonto|trinkgeld|vorschuss|rest\w*)\b)")
_JE_STUECK_DAVOR = re.compile(r"(?i)(?:\b(?:je|jeweils|à|zu|zum\s+preis\s+von|pro\s+\w+)|\w*satz)\s*(?:von\s+|:\s*)?$")
_JE_STUECK_DANACH = re.compile(rf"(?i)\s?{_WAEHRUNG}?\s*(?:netto\s+|brutto\s+)?(?:je\b|pro\b|/|das\s+stück|die\s+stunde|der\s+stück)")
_KEINE_GELDSPALTE = re.compile(r"(?i)stelle|satz|%|stunden|gruppe|menge|anzahl|nummer|\bnr\b|datum|fällig|status|tage")
_GELDSPALTE = re.compile(r"(?i)forderung|saldo|\bvk\b|\bek\b|\bwert\b|\brate\b|guthaben|pauschale|betrag|preis|summe|offen|netto|brutto|gesamt|kosten|umsatz|ansatz|honorar|miete|lohn|gehalt|gebühr|total|\beur\b|€|\bchf\b|steuer|mwst|ust")


# „§ 286 BGB“, „§§ 286, 288 Abs. 2“, „Art. 82 DSGVO“: die Nummer einer Vorschrift, kein Betrag. Bis zum 01.01.2027 hielt sie das ganze Schreiben an. Die Kette muss unmittelbar vor der Zahl enden; steht eine Währung dabei oder hat die Zahl Cent oder Tausenderpunkt, bleibt sie Geld.
_FUNDSTELLE_DAVOR = re.compile(r"(?:§§?|\bArt(?:\.|ikel[ns]?)|\bParagra(?:f|ph)(?:en)?)\s*(?:\d+\s?[a-z]?\b\s*(?:,|und|oder|bis|–|-|ff?\.|Abs\.|Absatz|Satz|S\.|Nr\.|Ziffer|Ziff\.|lit\.)\s*(?:§§?\s*)?)*$")
_NUMMER_EINER_VORSCHRIFT = re.compile(r"\d{1,4}[a-z]?")


def _geldzahlen(text: str, heute: str, person: bool = False) -> set[Decimal]:
    """Die Zahlen einer Quelle, die Geld sind: mit Währung oder zwei Nachkommastellen, in den Worten der Person auch ohne („sie schuldet uns noch 480“, „200 Anzahlung“), solange nichts anderes dabeisteht. „Rechnung 118 vom
    15.11.“, „Kundennummer 480“, „38,5 Stunden“ und „12 Stühle“ sind keines."""
    tage, aus = [(a, b) for _, a, b in termine.tage_im_text(text, heute)], set()
    for m in Z.ZAHL.finditer(text):
        wert, danach, davor = Z.parse(m.group(0)), text[m.end():m.end() + 40], text[max(0, m.start() - 40):m.start()]
        if wert is None or any(a <= m.start() < b for a, b in tage) or re.search(r"[\w/:]$", davor):
            continue
        if not re.match(rf"\s?{_WAEHRUNG}", danach, re.I) and (wert <= 24 and re.search(r"(?i)\bum\s+$|\btisch\s+für\s+$", davor) or 1990 <= wert <= 2040 and re.search(r"(?i)\b(?:seit|jahr|ab|in|von|bis|anno|ende|anfang|mitte|" + "|".join(termine.MONATE) + r")\s+$", davor)):  # „um 14 am Montag“, „seit 2019“
            continue
        waehrung = re.match(rf"\s?{_WAEHRUNG}|,-|\.-", danach, re.I) or re.search(rf"{_WAEHRUNG}\s?$", davor, re.I)
        if waehrung or not _KEIN_GELD.match(danach) and not re.match(r"[\w/:]", danach) and (re.search(r",\d{2}$", m.group(0)) or person and not _KENNWORT.search(davor) and (_NACH_GELD.match(danach) or re.search(r"(?i)(?:preis|satz|kosten|gebühr|miete|honorar)\s+(?:von\s+|ist\s+)?$", davor))):
            aus.add(wert)
    return aus


_KEIN_NAME = re.compile(r"(?i)\bort\b|stadt|land|status|datum|fällig|zahlung|notiz|bemerkung|kategorie|art\b|typ")


def _falte(t: str) -> str:
    return t.lower().translate(str.maketrans("äöü", "aou")).replace("ß", "ss")


def _tabellenzeilen(text: str) -> list[tuple[set[Decimal], set[str]]]:
    """(Beträge der Geldspalten, kennzeichnende Wörter) jeder Zeile der gelesenen Tabellen. Mengen, Zeilennummern und Kundennummern sind keine Beträge. Ein Wort kennzeichnet eine Zeile, wenn es in höchstens einem Drittel der
    Zeilen vorkommt; Ort, Status und Tage zählen nicht. Eine Summenzeile hat nur das Wort „summe“."""
    aus = []
    for t in termine._zelltabellen(text):
        spalten = [i for i, z in enumerate(t[0]) if _GELDSPALTE.search(z) and not _KEINE_GELDSPALTE.search(z)]
        namen = [i for i, z in enumerate(t[0]) if i not in spalten and not _KEIN_NAME.search(z)]
        zeilen = []
        for zeile in t[1:]:
            geld = {_cent(w) for i in spalten if i < len(zeile) and (w := termine._betrag(zeile[i])) is not None}
            if termine._SUMMENZEILE.fullmatch(next((z for z in zeile if z), "")):
                zeilen.append((geld, {"summe"} if any(re.search(r"(?i)kunde|name|firma|mieter|mitarbeiter|rechnung|debitor|schuldner", z) for z in t[0]) else set()))  # das Total einer einzelnen Rechnung ist ihr Betrag
                continue
            zellen = " ".join(_falte(zeile[i]) for i in namen if i < len(zeile) and not termine._DATUM.fullmatch(zeile[i]))
            zeilen.append((geld, {w for w in re.findall(r"[\w/-]*\d[\w/-]*[a-z\d]|[a-z]{3,}", zellen) if len(w) > 2 and not re.fullmatch(r"(?:19|20)\d\d|\d{1,3}", w)}))
        haeufig = Counter(w for _, worte in zeilen for w in worte)
        aus += [(geld, {w for w in worte if w == "summe" or haeufig[w] <= max(1, len(zeilen) // 3)}) for geld, worte in zeilen]
    return aus


def _cent(x: Decimal) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


_VERGANGEN = re.compile(r"(?i)\b(?:war|waren|wurde|wurden|seit|vom|kam|kamen|hatte|hatten|hat|habe|haben|gewesen|letzte[nrms]?|ging|bezahlt|geliefert|gekauft|bestellt|überfällig|vergangene[nrms]?)\b")


class _Quellen:
    """Alles, was der Text belegen darf: Frage, Gespräch (ohne die Klammern), Ergebnisse der Werkzeuge, Rechnungen des Programms. Ein Geldbetrag braucht einen Geldbetrag als Quelle: aus den Worten der Person, aus ihren
    Dateien, aus einer Rechnung mit so einem Betrag. Was das Modell selbst früher ohne Quelle nannte, ist keine."""

    def __init__(self, lauf) -> None:
        text = self._ohne_erfundene_tage(V.ohne_ungeprueftes(f"{lauf.kontext}\n{lauf.anfrage}\n{lauf.daten}"), lauf)
        self.text, self.heute = _glatt(text), str(lauf.heute)
        alles = f"{text}\n{_in_ziffern(text)}\n{A.zahlwoerter(text)}"
        self.zahlen = set(Z.zahlen(alles)) | {_cent(w) for w in lauf.rechnungen.values()} | {Decimal(w).quantize(Decimal(1), ROUND_HALF_UP) for w in lauf.rechnungen.values() if abs(w) >= 10}
        self._geld(lauf)
        self._zeit(alles, lauf)

    def _geld(self, lauf) -> None:
        from . import geschuetzt as G

        person = V.ohne_ungeprueftes(f"{getattr(lauf, 'menschlich', '')}\n{lauf.anfrage}")
        person = f"{person}\n{_in_ziffern(person)}\n{A.zahlwoerter(person)}"
        anfang = f"{lauf.kontext}\n{lauf.anfrage}".strip()
        rest = lauf.daten[len(anfang):] if lauf.daten.startswith(anfang) else lauf.daten
        rest = "\n".join(z for z in V.ohne_ungeprueftes(rest).split("\n") if not re.match(r"\s*\w+ = |\s*Geprüfte Rechtsquelle", z))  # „preis = 12*100 = 1.200“ ist das Ergebnis einer Rechnung, keine Quelle
        selbst = _geldzahlen(person, self.heute, person=True)
        gezaehlt = _in_ziffern(lauf.anfrage if NUR_NEUES.get() else person, ab=2)  # „es sind jetzt aber sieben“: Mit der alten Menge wird nicht mehr gerechnet
        mengen = {Decimal(n) for n in re.findall(r"(?<![\d.,/-])(\d{1,3})\s+(?:[a-zäöüß]{3,}\s+){0,2}?(?:(?i:stück|stk|std|stunden|positionen|nächte|tage|monate|personen|mal)\b|(?!Prozent|Euro|Franken|Uhr)[A-ZÄÖÜ][a-zäöüß]{2,})", gezaehlt)} | {Decimal(n) for n in re.findall(r"(?<![\d.,/-])(\d{1,3})\s*[x×à]\s", gezaehlt)}
        einzeln = {w for m in Z.ZAHL.finditer(person) if (w := Z.parse(m.group(0))) in selbst and (_JE_STUECK_DAVOR.search(re.sub(rf"(?i){_WAEHRUNG}\s?$", "", person[max(0, m.start() - 40):m.start()])) or _JE_STUECK_DANACH.match(person[m.end():m.end() + 40]))}
        produkte = {a * n for a in einzeln for n in mengen}  # „12 Stühle für zusammen 480 Euro“ ergibt nicht 5.760
        self.zeilen = _tabellenzeilen(rest)
        dateien = _geldzahlen(rest, self.heute) | {w for g, _ in self.zeilen for w in g}
        gespraech = set() if NUR_NEUES.get() else _geldzahlen(V.ohne_ungeprueftes(lauf.kontext), self.heute) - UNBELEGT.get()
        gerechnet, namen, bekannt = set(), set(), selbst | dateien | gespraech | produkte
        for x in lauf.rechenlog:  # „rechne(preis, 12*100)“ macht aus einer Stückzahl keinen Preis: Eine Rechnung ist nur ein Betrag, wenn einer hineingeht
            if len(x) < 3 or not x[1]:
                continue
            name, ausdruck = (x[1][3] if len(x[1]) > 3 else "", str(x[1][1])) if x[0] == "prozent" and len(x[1]) > 1 else (x[1][0], str(x[1][-1]))
            name = re.sub(r"\W", "", str(name).lower())
            zahlen = {Decimal(z.replace(",", ".")) for z in re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)?", ausdruck)}
            if zahlen & (bekannt | gerechnet) or any(w.lower() in namen for w in re.findall(r"[A-Za-zÄÖÜäöüß_]\w*", ausdruck)):
                namen.add(name)
                ergebnis = re.findall(r"\d[\d.]*(?:,\d+)?", str(x[2]).split("=")[-1])
                gerechnet |= {w for w in (lauf.rechnungen.get(name), Z.parse(ergebnis[-1]) if ergebnis else None) if w is not None}
        for paar in (nb for x in lauf.rechenlog if x and len(x) > 2 and (nb := G.netto_brutto(x, person, lauf.rechnungen))):  # die Steuerrechnung eines früheren Zuges: Steht ihr Brutto im Gespräch, gehört ihr Netto dazu
            if {_cent(w) for w in paar} & {_cent(w) for w in bekannt | gerechnet}:
                gerechnet |= {*paar, paar[1] - paar[0]}
        saetze = [Decimal(x.replace(",", ".")) / 100 for x in A.PROZENTSATZ.findall(f"{person}\n{rest}")]
        saetze = [p for p in saetze if 0 < p <= 1]
        frei = {_cent(x) for x in selbst | gerechnet | produkte if x}
        self.geld = {_cent(x) for x in selbst | dateien | gespraech} | frei | {_cent(a * f) for a in frei for p in saetze for f in (p, 1 + p, 1 - p, 1 / (1 + p), p / (1 + p))} | {x.quantize(Decimal(1), ROUND_HALF_UP) for x in map(Decimal, gerechnet) if abs(x) >= 10} | {_cent(x) for x in nachrechnung.BELEGZAHLEN.get()}
        if len(frei) <= 10:  # Summe und Unterschied der wenigen Beträge, um die es geht; bei einer Liste mit 25 Beträgen ergäbe sich so fast jede runde Zahl
            self.geld |= {_cent(abs(a + v * b)) for a in frei for b in frei if a < b for v in (1, -1)}
        self.nur_tabelle = {_cent(w) for g, _ in self.zeilen for w in g} - {_cent(x) for x in selbst | gerechnet | gespraech | _geldzahlen(re.sub(r"(?m)^.* \| .*$", " ", rest), self.heute)}

    def _zeit(self, alles: str, lauf) -> None:
        heute = dt.date.fromisoformat(self.heute)
        worte = f"{getattr(lauf, 'menschlich', '')}\n{lauf.anfrage}"
        self.spannen = _spannen(alles)
        alles += _kurzformen(worte)
        probe = copy.copy(lauf)
        probe.daten, probe.kontext = alles, ""
        fest, offen = set(), []
        for t, mo, jahr, von, bis in termine._alle_tage(alles, self.heute):
            try:
                if jahr:
                    fest.add(dt.date(int(jahr) + (2000 if len(jahr) == 2 else 0), mo, t))
                else:
                    offen.append((t, mo, "" if re.search(r"(?i)\bbis\s+(?:zum\s+|spätestens\s+|am\s+)?$", alles[max(0, von - 25):von]) else alles[max(0, von - 30):von] + " | " + re.split(r"[,.;\n]", alles[bis:bis + 25])[0]))
            except ValueError:
                continue
        for t, mo, umfeld in offen:  # „bis 15.1.“ meint den nächsten; einen vergangenen nur, wenn direkt daneben von Vergangenem die Rede ist („vom 15.11.“); vor einem festen Tag („Feier am 18.12.2027, Anmeldung bis 1.12.“) auch den kurz davor
            for jahr in (heute.year - 1, heute.year, heute.year + 1, *{f.year for f in fest}):
                try:
                    d = dt.date(jahr, mo, t)
                except ValueError:
                    continue
                if heute <= d <= heute + dt.timedelta(days=365) or (heute - dt.timedelta(days=365) <= d < heute and _VERGANGEN.search(umfeld)) or any(0 <= (f - d).days <= 120 for f in fest if f > heute):
                    fest.add(d)
        self.tage = {d.isoformat() for d in fest} | V.daten_nachgerechnet(probe) | {self.heute}
        self.tage |= {d.isoformat() for d in T.date_cues(f"{getattr(lauf, 'menschlich', '')}\n{lauf.anfrage}", heute) if d >= heute}  # „morgen“, „nächsten Montag“
        self.tag_und_monat = {t[5:] for t in self.tage} | {f"{mo:02d}-{t:02d}" for t, mo, _ in offen}
        self.jahre = {t[:4] for t in self.tage} | {str(heute.year), str(heute.year + 1)}
        self.monate = {mo for mo in termine.MONATE.values() if any(int(t[5:7]) == mo for t in self.tage)} | {n for w, n in termine.MONATE.items() if re.search(rf"(?i)\b{w}\b", alles)}
        self.zeiten = {f"{int(a)}:{b or '00'}" for a, b in re.findall(r"(?i)(?<![\d.,:])(\d{1,2})(?:[:.](\d{2}))?\s*(?:uhr|h)\b", alles)} | {f"{int(a)}:{b}" for a, b in re.findall(r"(?<![\d.,:])(\d{1,2}):(\d{2})(?!\d)", alles)}
        self.zeiten |= {f"{int(a)}:{b or '00'}" for a, b in re.findall(r"(?i)\bum\s+(\d{1,2})(?:[:.](\d{2}))?(?!\d|[.,]\d|\s*(?:€|euro|prozent|%|tage|wochen|personen))", alles)}  # „am Dienstag um 10“
        self.zeiten |= {f"{int(a)}:{b or '00'}" for a, b in re.findall(rf"(?i)(?<![\d.,:])(\d{{1,2}})(?:[:.](\d{{2}}))?(?={_BIS_UHR})", alles)}
        self.zeiten |= {f"{int(a)}:00" for a in _AB_UHR.findall(worte) if int(a) <= 24} | {f"{int(x)}:00" for a, b in _VON_BIS.findall(worte) if int(a) < int(b) <= 24 for x in (a, b)}
        dauern = alles + "\n" + re.sub(r"(?i)\beine[rnms]?\s+(?=woche)", "1 ", alles)
        for n, einheit in re.findall(r"(?i)\b(\d{1,2})\s+(woche|tag)", dauern):  # „binnen einer Woche“ sind 7 Tage
            n = int(n)
            self.zahlen |= {Decimal(7 * n)} if einheit.lower() == "woche" else {Decimal(n // 7)} if n % 7 == 0 else set()

    @staticmethod
    def _ohne_erfundene_tage(text: str, lauf) -> str:
        """Das Datumswerkzeug bestätigt jeden Tag, den das Modell ihm gibt („Mittwoch, 17.03.2027, Kalenderwoche 11“), auch einen erfundenen: Sein Ergebnis belegt nur, was mit einem Tag aus den Quellen gerechnet ist."""
        ergebnisse = [(k.partition("|")[2], str(v)) for k, v in (getattr(lauf, "cache", None) or {}).items() if k.startswith(("datum|", "zeit|"))]
        ohne = text
        for _, ergebnis in ergebnisse:
            ohne = ohne.replace(ergebnis, " ")
        bekannt = {d for d, _, _ in termine.tage_im_text(ohne, str(lauf.heute))} | {dt.date.fromisoformat(str(lauf.heute))}
        for argument, ergebnis in ergebnisse:
            if any(d not in bekannt for d, _, _ in termine.tage_im_text(argument, str(lauf.heute))):
                text = text.replace(ergebnis, " ")
        return text

    def hat_wort(self, wort: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(_glatt(wort))}(?!\w)", self.text) is not None

    def nennt(self, anfang: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(_glatt(anfang))}", self.text) is not None

    def hat_zahl(self, stueck: str, geld: bool = False) -> bool:
        z = re.sub(r"[,.][-–]$", "", stueck.lstrip("+-−–"))
        wert = Decimal(z) if re.fullmatch(r"\d+\.\d{1,2}", z) else Z.parse(z)  # „1384.20“ ohne Währung läse der Zahlenleser als 1384
        return wert is not None and (wert.quantize(Decimal("0.01"), ROUND_HALF_UP) in self.geld if geld else wert in self.zahlen)


def _pruefe(text: str, lauf, trotzdem: bool = False) -> tuple[list[tuple[int, int, bool]], str]:
    """(Anfang, Ende, ist ein Geldbetrag) jeder unbelegten Angabe; dazu der Grund, aus dem der Text gar nicht gezeigt werden darf, oder leer."""
    q = _Quellen(lauf)
    belegt = [(m.start(), m.end()) for m in V.UNGEPRUEFT.finditer(text)]  # schon markiert
    if not trotzdem and any(not q.hat_wort(m[0]) for m in _IBAN.finditer(text)):
        return [], "Bankverbindung"
    if not trotzdem and any(not q.hat_wort(m[0]) and not ((w := Z.zahlen(_in_ziffern(m[0])) or Z.zahlen(A.zahlwoerter(m[0]))) and set(w) <= (q.geld if re.search(rf"(?i){_WAEHRUNG}", m[0]) else q.zahlen)) for m in _IN_WORTEN.finditer(text)):
        return [], IN_WORTEN
    for m in _FORMEL.finditer(text):
        if any(w not in q.zahlen and abs(w) > 1 for z in re.findall(r"(?<![A-Za-z$\d])\d+(?:,\d+)?(?!\d)", m[0]) if (w := Z.parse(z)) is not None):
            return [], "Zahl in einer Formel"
        belegt.append((m.start(), m.end()))
    aus: list[tuple[int, int, bool]] = []
    for d, von, bis in termine.tage_im_text(text, q.heute):
        if any(a <= von < b for a, b in belegt):
            continue
        davor = _SPANNE_DAVOR.search(text[:von])
        ohne_jahr = not V._dates(text[von:bis])
        ok = d.isoformat()[5:] in q.tag_und_monat if ohne_jahr else d.isoformat() in q.tage
        if davor and not q.hat_wort(text[davor.start():bis]) and not (_spannen(text[davor.start():bis]) & q.spannen):  # die Spanne selbst muss dastehen, wörtlich oder in anderer Schreibweise; zwei bekannte Tage allein sind keine
            von, ok = davor.start(), False
        belegt.append((von, bis))
        if not ok:
            aus.append((von, bis, False))
    for m in re.finditer(rf"\b({'|'.join(termine.MONATE)})\s+20\d\d\b", text, re.I):  # „im März 2027“
        if not any(a <= m.start() < b for a, b in belegt):
            belegt.append((m.start(), m.end()))
            if termine.MONATE[m[1].lower()] not in q.monate:
                aus.append((m.start(), m.end(), False))
    for m in _STUECK.finditer(text):
        von, bis = m.start(), m.end()
        stueck = m[0].rstrip(".,:!?") if not re.search(r"[,.][-–]$", m[0]) else m[0]
        links = len(stueck) - len(stueck.lstrip("+'‚‘’>"))
        von, bis, stueck = von + links, von + len(stueck), stueck[links:]
        if not re.search(r"\d", stueck) or any(a < bis and von < b for a, b in belegt):
            continue
        danach = text[bis:]
        rein = _REINE_ZAHL.fullmatch(re.sub(rf"(?i)^(?:€|chf|eur)|(?:€|chf|eur|%)$", "", stueck))
        if re.fullmatch(r"\s*[\W_]*", text[text.rfind("\n", 0, von) + 1:von]) and re.fullmatch(r"\d{1,2}\)?", stueck) and re.match(r"[.)]\s|\s", danach) and (stueck.endswith(")") or danach[:1] == "."):  # „1.“ und „2)“ am Zeilenanfang
            continue
        if (u := re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?", stueck)) and (":" in stueck or re.match(rf"(?i)\s?(?:uhr|h)\b|{_BIS_UHR}", danach)) and f"{int(u[1])}:{u[2] or '00'}" in q.zeiten:
            continue
        davor = text[max(0, von - 45):von]
        waehrung = re.match(rf"\s?(?:{_GROESSE})?{_WAEHRUNG}", danach, re.I) or re.search(rf"(?<!\d)(?<!\d\s){_WAEHRUNG}\s?$", davor, re.I) or re.search(r"(?i)€|[,.][-–]$|^(?:chf|eur)|(?:chf|eur)$", stueck)
        kennung = bool(_KENNWORT.search(davor)) or bool(_NUMMER_EINER_VORSCHRIFT.fullmatch(stueck) and _FUNDSTELLE_DAVOR.search(davor)) or re.fullmatch(r"\d{4,5}", stueck) and _HAUPTWORT.match(danach)  # „Halle 14“, „1010 Wien“
        betrag = bool(rein) and (waehrung or not kennung and not _KEIN_GELD.match(danach) and "%" not in stueck and (re.search(r"[.,]\d{2}$", rein[0]) or (_PREISWORT.search(davor) and not _HAUPTWORT.match(danach))))
        if _ZELLE.fullmatch(stueck) or (q.hat_zahl(rein[0], geld=True) and not re.match(rf"\s?{_GROESSE}", danach) if betrag else q.hat_wort(stueck) or (rein and q.hat_zahl(rein[0]))):
            continue
        if rein and not betrag and re.fullmatch(r"\d", stueck) and not _MIT_EINHEIT.match(danach) and "|" not in text[text.rfind("\n", 0, von) + 1:von]:  # „in 3 Punkten“, außer in einer Tabelle
            continue
        jahr = re.fullmatch(r"(?:19|20)\d\d", stueck) is not None and not re.match(rf"\s?{_WAEHRUNG}", danach, re.I)
        if jahr and stueck in q.jahre:
            continue
        geld = bool(rein) and (bool(betrag) or not jahr and not kennung and not _KEIN_GELD.match(danach) and not _HAUPTWORT.match(danach) and "%" not in stueck and ":" not in stueck)
        if e := _MIT_EINHEIT.match(danach):
            bis += 0 if re.match(_BIS_UHR, danach, re.I) else e.end()
        if (v := re.search(rf"(?<!\d)(?<!\d\s){_WAEHRUNG}\s?$", text[:von], re.I)) and not any(a < von and v.start() < b for a, b, _ in aus):
            von = v.start()
        aus.append((von, bis, geld))
    if _ANREDE.search(text) or _GRUSS.search(text):  # nur in Schreiben: Was jemand anderem zugesagt oder abverlangt wird, muss verlangt sein
        aus += [f for f in _fristen_in_worten(text, q) if not any(a < f[1] and f[0] < b for a, b, _ in aus)]
    return sorted(aus), ""


_TAGWORT = r"(?:werktage?s?|arbeitstage?s?|tage?s?|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|wochenendes?|woche|monats?|monatsendes?|jahres|jahresendes?|quartals)"
_FRIST_IN_WORTEN = re.compile(rf"(?i)\b(?:bis\s+(?:spätestens\s+)?(?:zum\s+|zur\s+)?(?:(?:nächste|kommende|übernächste|folgende|diese)[nrsm]?\s+(?P<a>{_TAGWORT})|(?P<b>morgen|übermorgen)(?!\s+(?:früh|abend))|(?:ende|anfang|mitte)\s+(?:(?:der|des|dieser|dieses|nächster|nächsten|kommender|kommenden)\s+)?(?P<c>{_TAGWORT}))"
                              rf"|innerhalb\s+(?:von\s+)?(?:einer|eines)\s+(?P<d>woche|monats|tages|werktags))\b")


def _fristen_in_worten(text: str, q: _Quellen) -> list[tuple[int, int, bool]]:
    """„bis zum nächsten Werktag“ (Lauf 51491830897, k13), wo niemand eine Frist genannt hat. Steht das Tagwort in der Quelle, gilt die Frist als verlangt."""
    return [(m.start(), m.end(), False) for m in _FRIST_IN_WORTEN.finditer(text) if not any(q.nennt(g[:5]) for g in m.groupdict().values() if g) and not _jahresende_genannt(m, text, q)]


def _jahresende_genannt(m: re.Match, text: str, q: _Quellen) -> bool:
    """„bis zum Ende des Jahres 2027“ zur Vorgabe „bis Ende 2027“; ein anderes Jahr dahinter bleibt markiert."""
    if not (m["c"] or "").lower().startswith("jahres"):
        return False
    jahr = re.match(r"\s*(20\d\d)", text[m.end():])
    return re.search(rf"\bende\s+{jahr[1]}\b" if jahr else r"\bjahresende\b|\bende\s+(?:des\s+jahres|20\d\d)\b", q.text) is not None


def merke(text: str, lauf) -> None:
    """Der Text, den der Kern gerade prüft, mit seinen unbelegten Stellen; geht mit den Messwerten des Laufs an den Aufrufer. Der Kern selbst gibt nur die Beanstandungen zurück."""
    if (zeiten := getattr(lauf, "zeiten", None)) is None:
        return
    stellen, sperre = _pruefe(text, lauf)
    ohne_quelle = _pruefe(text, lauf, trotzdem=True)[0] if sperre else stellen
    in_worten = {str(w) for m in _IN_WORTEN.finditer(text) for w in Z.zahlen(_in_ziffern(m[0]))} if sperre else set()
    zeiten["entwurf"] = {"text": text, "stellen": stellen, "sperre": sperre, "unbelegt": sorted(in_worten | {str(w) for a, b, geld in ohne_quelle if geld for w in Z.zahlen(text[a:b])}),
                         "heute": str(lauf.heute), "modell_tage": _tage_vom_modell(lauf)}


def _tage_vom_modell(lauf) -> list[str]:
    """Tage aus dem Datums- oder Zeitwerkzeug, die keine Quelle kennt: Das Modell hat sie selbst hineingegeben, und das Werkzeug bestätigt jeden."""
    ergebnisse = [str(v) for k, v in (getattr(lauf, "cache", None) or {}).items() if k.startswith(("datum|", "zeit|"))]
    if not ergebnisse:
        return []
    genannt = {d.isoformat() for e in ergebnisse for d, _, _ in termine.tage_im_text(e, str(lauf.heute))}
    return sorted(genannt - _Quellen(lauf).tage)


def markiere_modell_tage(text: str, kern: dict) -> str | None:
    """Die Antwort mit jedem Tag, den nur das Modell genannt hat, in der Klammer „nicht geprüft“; None, wenn keiner darin steht."""
    stand = (kern.get("zeiten") or {}).get("entwurf") or {}
    tage = set(stand.get("modell_tage") or [])
    if not tage:
        return None
    ohne_jahr = {t[5:] for t in tage}
    schon = [(m.start(), m.end()) for m in V.UNGEPRUEFT.finditer(text)]
    marken = [(von, bis, "nicht geprüft") for d, von, bis in termine.tage_im_text(text, stand["heute"])
              if (d.isoformat() in tage if V._dates(text[von:bis]) or re.search(r"20\d\d", text[von:bis]) else d.isoformat()[5:] in ohne_jahr) and not any(a <= von < b for a, b in schon)]
    return "\n\n".join([_mit_klammern(text, marken).strip(), SCHLUSS]) if marken else None


def formel_hinweis(text: str, rechenlog: list) -> str | None:
    """Die Rechnung hinter einer Zahl der Antwort, wenn das Modell den Ausdruck selbst geschrieben hat: Der Rechner rechnet jede Formel richtig, auch die falsche. Die festen Arten von „prozent“ sind nicht gemeint."""
    genannt = {_cent(w) for w in Z.zahlen(text)}
    frei = [(str(x[1][0]).lower(), str(x[1][-1]), str(x[2])) for x in rechenlog if len(x) > 2 and x[0] == "rechne" and re.search(r"[-+*/]", str(x[1][-1]))]
    zeigen = {i for i, (_, _, zeile) in enumerate(frei) if (w := Z.parse(zeile.split("=")[-1].strip())) is not None and _cent(w) in genannt and zeile not in text}
    for i in sorted(zeigen):
        namen = set(re.findall(r"[A-Za-zÄÖÜäöüß_]\w*", frei[i][1].lower()))
        zeigen |= {j for j, (name, _, _) in enumerate(frei[:i]) if name in namen}
    if not zeigen:
        return None
    zeilen = [frei[i][2] if len(zeigen) > 1 else frei[i][2].split("=", 1)[1] for i in sorted(zeigen)]
    zeilen = [re.sub(r"\s+", " ", z.replace("*", " × ").replace("+", " + ").replace("-", " − ")).strip() for z in zeilen]
    return f"So gerechnet: {'; '.join(zeilen)}. {FORMEL_OFFEN}"


def ist_brief(text: str, frage: str) -> bool:
    """Ein Schreiben an jemand anderen: Die Person verlangt eines, oder der Text hat Anrede oder Gruß."""
    return bool(_SCHREIBSACHE.search(frage.split("\n\n„")[0]) or _ANREDE.search(text) or _GRUSS.search(text) or P._GRUSS.search(text) or P._ANREDE.search(text))


def ist_schreiben(text: str, frage: str) -> bool:
    """Könnte der Text an jemand anderen gehen? Nur ein klarer Auskunftswunsch der Person ohne Anrede und Gruß im Text gilt als Auskunft für sie selbst."""
    worte = frage.split("\n\n„")[0]
    return ist_brief(text, frage) or bool(_ZUM_WEITERGEBEN.search(worte)) or not (_AUSKUNFT.search(worte) or _FUER_MICH.search(worte) or worte.rstrip().endswith("?"))


def _worte_in(text: str) -> set[str]:
    return {_falte(w) for w in re.findall(r"[\w/-]*\d[\w/-]*|[^\W\d_]{3,}", text)}


def _trifft(worte: set[str], da: set[str]) -> bool:
    """„Stuhl“ aus der Liste trifft „Stühle“ im Text."""
    return any(d == w or (len(w) > 3 and w.isalpha() and d.startswith(w[:max(4, len(w) - 2)])) for w in worte for d in da)


def _aus_fremder_zeile(text: str, lauf) -> str:
    """„Schreib Frau Lohr eine Mahnung“ mit dem Betrag, der in der Liste bei Beck steht. Nennt die Person etwas aus der Liste (Lohr), zählen nur diese Zeilen; sonst muss der Brief selbst die Zeile nennen (Name, Rechnungsnummer,
    Ware). Eine Gesamtsumme nur, wenn die Person nach ihr fragt."""
    q = _Quellen(lauf)
    if not q.nur_tabelle:
        return ""
    frage, brief = _worte_in(lauf.anfrage), _worte_in(text)
    summe = re.search(r"(?i)\binsgesamt|\bzusammen|\bsumme|\bgesamt|\balle\b", lauf.anfrage)
    genannt = [z for z in q.zeilen if z[1] != {"summe"} and _trifft(z[1], frage)]
    for m in Z.ZAHL.finditer(text):
        w = Z.parse(m.group(0))
        if w is None or _cent(w) not in q.nur_tabelle:
            continue
        if re.match(r"(?i)\s?(?:tage?n?|werktage?n?|wochen?|monate?n?|jahre?n?|uhr|%|prozent)\b", text[m.end():]):  # „Überweisung innerhalb von 14 Tagen“
            continue
        geld = re.match(rf"\s?{_WAEHRUNG}", text[m.end():], re.I) or re.search(rf"{_WAEHRUNG}\s?$", text[:m.start()], re.I) or re.search(r"[.,]\d{2}$", m.group(0)) or _PREISWORT.search(text[max(0, m.start() - 45):m.start()])
        zeilen = [z for z in q.zeilen if _cent(w) in z[0]]
        if not geld or not zeilen or any(not z[1] for z in zeilen):
            continue
        if not any((z[1] == {"summe"} and summe) or (z in genannt if genannt else z[1] != {"summe"} and _trifft(z[1], brief)) for z in zeilen):
            return m.group(0)
    return ""


_UNGEFAEHR = re.compile(r"(?i)\b(?:rund|etwa|ca\.?|circa|ungefähr|knapp|gut|fast)\s*(?:€|eur|chf)?\s*$")


def _mit_anderer_zahl(zahlen: set[Decimal], saetze: set[Decimal]) -> set[Decimal]:
    """„3 Stunden statt 3,5: 222,00 statt 259,00 Euro, gesamt 436,00“: Eine Zeile des Belegs mit einer anderen Menge oder einem anderen Preis, der Unterschied, und was dann unter dem Strich steht."""
    aus: set[Decimal] = set()
    for p, ende in nachrechnung.BELEGPOSTEN.get():
        neu = {_cent(z * w) for z in zahlen for w in (p.preis, p.menge) if w and 1 not in (w, z)} | {_cent(p.betrag * s) for s in saetze}
        aus |= neu | {abs(p.betrag - n) for n in neu}
        if not nachrechnung.BELEGSUMMEN.get():  # mit Steuer ändert sich der Endbetrag um mehr als die Zeile
            aus |= {ende - p.betrag + n for n in neu if ende is not None}
        for netto, _, _ in nachrechnung.BELEGSUMMEN.get():
            aus |= {w for n in neu for w in (netto - p.betrag + n, *(_cent((netto - p.betrag + n) * (1 + s)) for s in saetze))}
    return aus


def _im_text_gerechnet(text: str, lauf, q: _Quellen) -> set[Decimal]:
    """Was die Antwort vor den Augen der Person ausrechnet: „14 Stunden zu 50,00 Euro sind 700,00 Euro, dazu 40,00 Euro Anfahrt, zusammen 740,00 Euro netto“. Jede Zahl muss aus zwei belegten Zahlen desselben oder des vorigen
    Satzes, der Frage oder der genannten Zeile folgen; was so belegt ist, belegt die nächste. „rund 22 Euro“ darf gerundet sein."""
    saetze = {w / 100 for x in A.PROZENTSATZ.findall(f"{lauf.anfrage}\n{lauf.daten}") if 0 < (w := Decimal(x.replace(",", "."))) < 100}
    frage = {w for w in Z.zahlen(lauf.anfrage.split("\n\n„")[0]) if w}
    anker = {w for netto, _, gesamt in nachrechnung.BELEGSUMMEN.get() for w in (netto, gesamt)}  # Netto und Gesamtbetrag gehören zu jeder Aussage über den Beleg
    befund = {w for b in nachrechnung.AKTUELL.get() for p in [*b.punkte, *b.gleich] for w in (*p.zahlen, p.soll, p.ist) if w}
    allerwelt = nachrechnung.worte("Euro Franken netto brutto insgesamt gesamt Summe Betrag Steuer Umsatzsteuer Mehrwertsteuer Rechnung Angebot Zeile Datum Stück Stunden Menge Preis Einzelpreis")
    zeilen = [(nachrechnung._kernworte(z) - allerwelt, {w for w in Z.zahlen(z) if w}) for z in lauf.daten.split("\n") if re.search(r"\d", z) and len(z) < 160 and "Vom Programm geprüft" not in z]
    folgt, davor, vorher = set(), set(), []
    for satz in P._saetze(text.replace("**", "")):
        kern = nachrechnung._kernworte(satz)
        da = {w for w in Z.zahlen(satz) if w and (w in q.zahlen or _cent(w) in q.geld or w in befund)}
        eigene = [w for m in Z.ZAHL.finditer(satz) if (w := Z.parse(m.group(0))) is not None]
        nah = set(da)
        nah |= {w for w in eigene if w and w not in nah and _cent(w) in _mit_anderer_zahl({x for x in [*eigene, *vorher] if x and x != w}, saetze)}  # die Zahl darf sich nicht selbst belegen
        folgt |= nah - da
        for _ in range(3):
            basis = nah | davor | (frage if len(frage) <= 6 else set())
            genannte = [ws for ks, ws in zeilen if ks & kern and len(ws) <= 5] if len(basis) <= 6 and basis else []  # die Zeile des genannten Artikels, aber nur zusammen mit einer Zahl, die schon dasteht
            basis |= genannte[0] if len(genannte) == 1 else set()
            basis |= anker if basis and len(basis | anker) <= 12 else set()
            if not 1 <= len(basis) <= 16:
                break
            eins = {_cent(f(a, b)) for a in basis for b in basis if a != b for f in (lambda x, y: x + y, lambda x, y: abs(x - y), lambda x, y: x * y)}
            alle = eins | {_cent(x * f) for x in basis | {_cent(abs(a - b)) for a in basis for b in basis if a != b} for p in saetze for f in (p, 1 + p, 1 - p)}
            neu = {w for w in eigene if _cent(w) in alle} - nah
            for m in Z.ZAHL.finditer(satz):
                if (w := Z.parse(m.group(0))) is not None and w not in nah and _UNGEFAEHR.search(satz[: m.start()]) and any(abs(x - w) < 1 for x in alle | basis | q.geld):
                    neu.add(w)
            if not neu:
                break
            nah |= neu
            folgt |= neu
        davor, vorher = nah if len(nah) <= 8 else set(), [*vorher, *eigene][-8:]
    return folgt


def ungepruefter_betrag(text: str, lauf) -> list[str]:
    """Ein Schreiben nennt einen Geldbetrag, den weder die Person noch ihre Unterlagen noch eine Rechnung hergeben. Der Kern übersah das, wenn die Frage keine Zahl enthielt („Schreib Frau Lohr eine Zahlungserinnerung“ →
    „bitte überweisen Sie 1.384,20 Euro“, als geprüft gezeigt; Durchsicht 23.12.2026)."""
    brief = ist_schreiben(text, lauf.anfrage)
    if nachrechnung.AKTUELL.get():
        brief = brief and ist_brief(text, lauf.anfrage)  # „schau mal, ob die Umsätze passen“ ist eine Frage, auch ohne Fragezeichen
    elif not brief:
        return []
    stellen, sperre = _pruefe(text, lauf)
    if not brief:  # eine Auskunft über Belege, die das Programm nachgerechnet hat: Dort genügt es nicht, dass eine Zahl zufällig aus zwei anderen folgt („6 Stück à 48,00 sind 388,00“)
        q, quelle = _Quellen(lauf), V.ohne_ungeprueftes(f"{lauf.kontext}\n{lauf.anfrage}\n{lauf.daten}")
        als_zahl = {w for m in re.finditer(r"(?<![\w/.,'-])(?!0\d)\d[\d.,']*\d|(?<![\w/.,'-])\d(?!\d)", quelle) if not re.match(r"[\w/-]", quelle[m.end():m.end() + 1]) and (w := nachrechnung._zahl(m[0].rstrip(".,"))) is not None}  # „39750“ in einer Spalte, nicht die 388 aus „2026/0388“
        als_zahl |= nachrechnung.BELEGZAHLEN.get() | {w * 100 for w in als_zahl if w < 1} | _im_text_gerechnet(text, lauf, q) | {w for x in nachrechnung.AKTUELL.get() for p in [*x.punkte, *x.gleich] for w in (*p.zahlen, p.soll, p.ist) if w is not None}
        offen = list(dict.fromkeys(text[a:b] for a, b, geld in stellen if geld and re.search(rf"(?i){_WAEHRUNG}|cent|[.,]\d{{2}}\b", text[a:b]) and not set(Z.zahlen(text[a:b])) <= als_zahl and nachrechnung._zahl(re.sub(r"[^\d.,']", "", text[a:b]).strip(".,")) not in als_zahl))  # „2.75“ in einem Schweizer Beleg ist zwei drei viertel
        return [f"Angaben ohne Quelle: {', '.join(offen[:4])}. Nenne nur Beträge aus der Anfrage, den Unterlagen, der Nachrechnung des Programms oder einer eigenen Rechnung mit dem Werkzeug"] if offen else []
    if not any(b.thema == "beleg" for b in nachrechnung.AKTUELL.get()) and (fremd := _aus_fremder_zeile(text, lauf)):  # die Zeilen einer Rechnung gehören alle demselben
        return [f"Der Betrag {fremd} steht in der Datei bei jemand anderem: nenne nur Beträge aus der Zeile, um die es geht, oder schreibe [Betrag]"]
    offen = [x for a, b, geld in stellen if geld for x in [text[a:b]]]
    if offen and (q := _Quellen(lauf)).nur_tabelle:  # zwei Rechnungen derselben Kundin: ihre Summe
        eigene = [z for z in q.zeilen if z[1] != {"summe"} and _trifft(z[1], _worte_in(lauf.anfrage))]
        summen = {sum(x) for x in zip(*[sorted(z[0]) for z in eigene])} if 1 < len(eigene) <= 10 and len({len(z[0]) for z in eigene}) == 1 else set()
        offen = [x for x in offen if not {_cent(w) for w in Z.zahlen(x)} <= summen]
    if offen and not ist_brief(text, lauf.anfrage):  # keine Frage, aber auch kein Brief („Drei Dienstreisen: 210, 340 und 95 km, 0,30 Euro je Kilometer.“): Was mit jeder Zahl der Nachricht nachzurechnen ist, stimmt
        probe = copy.copy(lauf)
        probe.prozente, probe.genutzt = list(lauf.prozente), set(lauf.genutzt)
        werte = {w for x in offen for w in Z.zahlen(x)}
        offen = [x for x in offen if not set(Z.zahlen(x)) <= V.nachgerechnet(werte, probe, mit_daten=True)]
    offen = list(dict.fromkeys(offen)) or ([sperre] if sperre in ("Bankverbindung", IN_WORTEN) else [])
    return [f"Angaben ohne Quelle: {', '.join(offen[:4])}. Nenne in einem Schreiben nur Beträge aus der Anfrage, den Unterlagen oder einer Rechnung; fehlt einer, schreibe [Betrag]"] if offen else []


def _mit_klammern(text: str, marken: list[tuple[int, int, str]]) -> str:
    for a, b, art in sorted(marken, reverse=True):
        text = f"{text[:a]}[{art}: {text[a:b]}]{text[b:]}"
    return text


def markiere_brief(antwort: str, kern: dict, frage: str, mit_datei: bool = False) -> str | None:
    """Ein Schreiben, das der Kern durchließ, mit unbelegten Tagen, Fristen und Nummern („innerhalb von 14 Tagen“, die niemand verlangt hat): Auch dort stehen sie in Klammern. None, wenn nichts zu markieren ist. Geldbeträge
    kommen hier nicht vor, sie hält schon `ungepruefter_betrag` an."""
    entwurf = (kern.get("zeiten") or {}).get("entwurf") or {}
    roh, stellen = str(entwurf.get("text") or ""), [tuple(s) for s in entwurf.get("stellen") or []]
    if not roh or not stellen or not antwort.startswith(roh) or not ist_brief(roh, frage):
        return None
    if len({roh[a:b] for a, b, _ in stellen}) > HOECHSTENS:
        return ZU_VIELE
    text = _mit_klammern(roh, [(a, b, "nicht geprüft") for a, b, _ in stellen])
    return "\n\n".join([text.strip(), SCHLUSS + (" In der Datei stehen diese Stellen ohne Klammer." if mit_datei else "")])


_FUND = re.compile(r"Gefunden habe ich:\n[\s\S]*\d")  # die Auskunft des Kerns mit dem, was seine Werkzeuge gelesen haben
_DATEINAME = re.compile(r"[^\s„“\"]+\.(?:pdf|docx?|xlsx?|xlsm|csv|xml|txt|eml|jpe?g|png|tiff?)\b", re.I)


def zeige(text: str, kern: dict, frage: str, rechtsquellen: list | None = None) -> tuple[str, str] | None:
    """(was die Person sieht, „gezeigt“ oder „angehalten“) zum letzten beanstandeten Text des Kerns; None, wenn es bei seiner Auskunft bleibt."""
    entwurf = (kern.get("zeiten") or {}).get("entwurf") or {}
    roh, probleme = str(entwurf.get("text") or ""), [p for p in kern.get("probleme") or [] if not p.startswith(FORM)]
    umstaende = [m[1] for p in probleme if (m := _UMSTAND.match(p))]
    if not roh.strip() or not probleme or any(not p.startswith(OHNE_QUELLE) and not _UMSTAND.match(p) for p in probleme) or re.search(r"\{[=\w]", roh):
        return None
    schreiben = ist_schreiben(roh, frage)
    if entwurf.get("sperre") or ROHER_AUFRUF.search(roh) or QP.thema(frage) or (rechtsquellen and not ist_brief(roh, frage)):
        return None
    stellen = [tuple(s) for s in entwurf.get("stellen") or []]
    if not stellen and not umstaende and ist_brief(roh, frage) and re.search(r"\d", roh):  # der Kern vermisste eine Quelle („15.01.2027“ für „bis 15.1.“, der Steuerbetrag neben Netto und Brutto), die strengere Prüfung hier findet sie
        return roh.strip(), "belegt"
    if len(probleme) > len(umstaende) and not stellen or len({roh[a:b] for a, b, _ in stellen}) > HOECHSTENS:  # was sich nicht markieren lässt, wird nicht gezeigt
        return None
    if schreiben and any(geld for _, _, geld in stellen):
        return ANGEHALTEN + (f"\n\n{text[text.index('Gerechnet habe ich'):]}" if "Gerechnet habe ich" in text else ""), "angehalten"
    if not schreiben and stellen and _FUND.search(text) and not re.search(r"\d", _DATEINAME.sub("", "".join(c for i, c in enumerate(roh) if not any(a <= i < b for a, b, _ in stellen)))):
        return None  # eine Auskunft, in der keine einzige Zahl belegt ist, hilft niemandem: Dann steht da, was das Programm in der Datei gefunden hat
    marken = [(a, b, "nicht geprüft") for a, b, _ in stellen]
    worte = [(m.start(), m.end(), "steht nicht im Auftrag") for u in umstaende for m in re.finditer(rf"\b{re.escape(u)}\b", roh)]
    if not (marken or worte):
        return None
    return "\n\n".join([_mit_klammern(roh, [*marken, *worte]).strip(), *([SCHLUSS] if marken else []), *([SCHLUSS_UMSTAND] if worte else [])]), "gezeigt"
