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
from contextvars import ContextVar
from decimal import ROUND_HALF_UP, Decimal

from . import angaben as A
from . import antwortpruefung as P
from . import quellenpflicht as QP
from . import termine
from . import tools as T
from . import verify as V
from . import zahlformat as Z

OHNE_QUELLE = ("Angaben ohne Quelle:", "Das ist eine Rechnung mit Zahlen der Anfrage", "Der Text nennt Zahlen, die nicht in der Anfrage stehen")
_UMSTAND = re.compile(r"^Von „([^“]+)“ steht nichts im Auftrag")
FORM = ("Anrede mit", "Ein Brief", "Für die Datei", "Der Text lässt Angaben", "Der Dateiname")  # die zeigt der Kern auch ohne Klammer
IN_WORTEN = "Betrag oder Tag in Worten"
HOECHSTENS = 12  # mehr Klammern liest niemand mehr nach
SCHLUSS = "Was in eckigen Klammern als „nicht geprüft“ markiert ist, steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte es nicht nachrechnen. Bitte prüfen Sie es, bevor Sie den Text verwenden."
SCHLUSS_UMSTAND = "Was als „steht nicht im Auftrag“ markiert ist, hat die KI ergänzt. Bitte streichen Sie es, wenn es nicht stimmt."
ANGEHALTEN = "Diesen Text zeige ich nicht: Ein Geldbetrag darin steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte ihn nicht nachrechnen. Nennen Sie mir den richtigen Betrag, dann mache ich weiter."

ZU_VIELE = "Diesen Text zeige ich nicht: Er enthält zu viele Angaben, die weder in Ihrer Frage noch in Ihren Dateien stehen. Nennen Sie mir die Tage, Fristen und Nummern, dann schreibe ich ihn neu."

_WAEHRUNG = r"(?:€|(?:euro?|chf|franken|rappen|cent)\b|fr\.)"
_ANDERE_EINHEIT = r"(?:%|(?:prozent|uhr|h|tage?n?|wochen?|monate?n?|jahre?n?|stunden?|std|minuten?|min|stück|personen|mitarbeiter\w*|gäste|seiten|mal|km|kg|liter|quadratmeter|qm|m²|m|raten?|stühle|geräte|positionen)\b)"
_BIS_UHR = r"(?:\s?(?:–|-|bis|und|oder)\s?\d{1,2}(?:[:.]\d{2})?\s?uhr\b)"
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
_KENNWORT = re.compile(r"(?i)(?:\b(?:rechnung|nr|nummer|auftrag\w*|bestellung|angebot|offerte|vertrag\w*|kunde\w*|ring|gasse|platz|weg|str|straße|strasse|halle|raum|zimmer|büro|tor|tisch|top|tür|stiege|stock|haus|kw|seite|position|pos|punkt|artikel|\w*nummer|\w*nr|zählerstand|tel|telefon|fax|mobil|rückfragen|zeile|spalte|version|baujahr|modell|typ)|\w+(?:straße|strasse|str|weg|gasse|platz|allee|ring))\.?\s*(?:nr\.?|nummer)?\s*:?\s*$")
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


UNBELEGT: ContextVar[frozenset] = ContextVar("unbelegt", default=frozenset())  # Beträge, die eine frühere Antwort des Modells ohne Quelle nannte („ein Bürostuhl kostet etwa 250 Euro“); dialog.antworte setzt sie je Zug

_GELDWORT = re.compile(r"(?i)\b(?:\w*preis\w*|kost\w+|\w*betrag\w*|\w*gebühr\w*|summe\w*|zahl(?:en|ung|bar)\w*|überweis\w*|brutto|netto|pauschal\w*|honorar\w*|rabatt|nachlass|anzahlung|miete|spesen|schulde\w*|offen|über|à|je|zu|für|um|plus|zuzüglich|zzgl)\.?\s+(?:nur\s+|noch\s+|rund\s+|etwa\s+|ca\.?\s+|von\s+|ist\s+|sind\s+|beträgt\s+|:\s*)?$")
_NACH_GELD = re.compile(r"(?i)\s*(?:$|[.,;:!?)\n]|(?:netto|brutto|plus|und|zzgl|zuzüglich|inkl|inklusive|für|bis|am|zum|an|pro|je|mit|offen|insgesamt|im|in|von|abzüglich|minus|aus|ist|sind|ab)\b)")
_GELDSPALTE = re.compile(r"(?i)betrag|preis|summe|offen|netto|brutto|gesamt|kosten|umsatz|ansatz|honorar|miete|lohn|gehalt|gebühr|total|\beur\b|€|\bchf\b|steuer|mwst|ust")


def _geldzahlen(text: str, heute: str, person: bool = False) -> set[Decimal]:
    """Die Zahlen einer Quelle, die ausdrücklich Geld sind: mit Währung oder zwei Nachkommastellen, in den Worten der Person auch nach einem Preiswort („Zahlungserinnerung über 1250“). „Rechnung 118 vom 15.11.“, „Kundennummer 480“,
    „38,5 Stunden“ und „12 Stühle“ sind keines."""
    tage, aus = [(a, b) for _, a, b in termine.tage_im_text(text, heute)], set()
    for m in Z.ZAHL.finditer(text):
        wert, danach, davor = Z.parse(m.group(0)), text[m.end():m.end() + 40], text[max(0, m.start() - 40):m.start()]
        if wert is None or any(a <= m.start() < b for a, b in tage) or re.search(r"[\w/:]$", davor):
            continue
        waehrung = re.match(rf"\s?{_WAEHRUNG}|,-|\.-", danach, re.I) or re.search(rf"{_WAEHRUNG}\s?$", davor, re.I)
        if waehrung or not _KEIN_GELD.match(danach) and not re.match(r"[\w/:]", danach) and (re.search(r",\d{2}$", m.group(0)) or person and _GELDWORT.search(davor) and not _KENNWORT.search(davor) and _NACH_GELD.match(danach)):
            aus.add(wert)
    return aus


def _tabellenzeilen(text: str) -> list[tuple[set[Decimal], str]]:
    """(Beträge der Geldspalten, übrige Zellen) jeder Zeile der gelesenen Tabellen. Mengen, Zeilennummern und Kundennummern sind keine Beträge."""
    aus = []
    for t in termine._zelltabellen(text):
        spalten = [i for i, z in enumerate(t[0]) if _GELDSPALTE.search(z)]
        for zeile in t[1:]:
            geld = {w for i in spalten if i < len(zeile) and (w := termine._betrag(zeile[i])) is not None}
            aus.append((geld, " ".join(z for i, z in enumerate(zeile) if i not in spalten and re.search(r"[A-Za-zÄÖÜäöüß]{3}|[A-Za-z/-]\d|\d[/-]|\d{4}", z))))
    return aus


def _cent(x: Decimal) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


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
        rest = "\n".join(z for z in V.ohne_ungeprueftes(rest).split("\n") if not re.match(r"\s*\w+ = ", z))  # „preis = 12*100 = 1.200“ ist das Ergebnis einer Rechnung, keine Quelle
        selbst = _geldzahlen(person, self.heute, person=True)
        gezaehlt = _in_ziffern(person, ab=2)
        mengen = {Decimal(n) for n in re.findall(r"(?<![\d.,/-])(\d{1,3})\s+(?:[a-zäöüß]{3,}\s+){0,2}?(?:(?i:stück|stk|std|stunden|positionen|nächte|tage|monate|personen|mal)\b|(?!Prozent|Euro|Franken|Uhr)[A-ZÄÖÜ][a-zäöüß]{2,})", gezaehlt)} | {Decimal(n) for n in re.findall(r"(?<![\d.,/-])(\d{1,3})\s*[x×à]\s", gezaehlt)}
        self.zeilen = _tabellenzeilen(rest)
        dateien = _geldzahlen(rest, self.heute) | {w for g, _ in self.zeilen for w in g}
        gespraech = _geldzahlen(V.ohne_ungeprueftes(lauf.kontext), self.heute) - UNBELEGT.get()
        gerechnet, namen, bekannt = set(), set(), selbst | dateien | gespraech | {a * n for a in selbst for n in mengen}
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
        frei = {_cent(x) for x in selbst | gerechnet | {a * n for a in selbst for n in mengen} if x}
        self.geld = {_cent(x) for x in selbst | dateien | gespraech} | frei | {_cent(a * f) for a in frei for p in saetze for f in (p, 1 + p, 1 - p, 1 / (1 + p), p / (1 + p))} | {x.quantize(Decimal(1), ROUND_HALF_UP) for x in map(Decimal, gerechnet) if abs(x) >= 10}
        if len(frei) <= 10:  # Summe und Unterschied der wenigen Beträge, um die es geht; bei einer Liste mit 25 Beträgen ergäbe sich so fast jede runde Zahl
            self.geld |= {_cent(abs(a + v * b)) for a in frei for b in frei if a < b for v in (1, -1)}
        self.nur_tabelle = {_cent(w) for g, _ in self.zeilen for w in g} - {_cent(x) for x in selbst | gerechnet | gespraech | _geldzahlen(re.sub(r"(?m)^.* \| .*$", " ", rest), self.heute)}

    def _zeit(self, alles: str, lauf) -> None:
        heute = dt.date.fromisoformat(self.heute)
        tage = termine.tage_im_text(alles, self.heute)
        probe = copy.copy(lauf)
        probe.daten, probe.kontext = alles, ""
        self.tage = {d.isoformat() for d, _, _ in tage} | V.daten_nachgerechnet(probe) | {self.heute}
        self.tage |= {d.isoformat() for d in T.date_cues(f"{getattr(lauf, 'menschlich', '')}\n{lauf.anfrage}", heute)}  # „morgen“, „nächsten Montag“
        self.tag_und_monat = {t[5:] for t in self.tage}
        self.jahre = {t[:4] for t in self.tage} | {str(heute.year), str(heute.year + 1)}
        self.ohne_jahr = {d.isoformat()[5:] for d, von, bis in tage if not V._dates(alles[von:bis])}
        self.zeiten = {f"{int(a)}:{b or '00'}" for a, b in re.findall(r"(?i)(?<![\d.,:])(\d{1,2})(?:[:.](\d{2}))?\s*(?:uhr|h)\b", alles)} | {f"{int(a)}:{b}" for a, b in re.findall(r"(?<![\d.,:])(\d{1,2}):(\d{2})(?!\d)", alles)}
        self.zeiten |= {f"{int(a)}:{b or '00'}" for a, b in re.findall(rf"(?i)(?<![\d.,:])(\d{{1,2}})(?:[:.](\d{{2}}))?(?={_BIS_UHR})", alles)}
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

    def hat_zahl(self, stueck: str, geld: bool = False) -> bool:
        z = re.sub(r"[,.][-–]$", "", stueck.lstrip("+-−–"))
        wert = Decimal(z) if re.fullmatch(r"\d+\.\d{1,2}", z) else Z.parse(z)  # „1384.20“ ohne Währung läse der Zahlenleser als 1384
        return wert is not None and (wert.quantize(Decimal("0.01"), ROUND_HALF_UP) in self.geld if geld else wert in self.zahlen)


def _pruefe(text: str, lauf) -> tuple[list[tuple[int, int, bool]], str]:
    """(Anfang, Ende, ist ein Geldbetrag) jeder unbelegten Angabe; dazu der Grund, aus dem der Text gar nicht gezeigt werden darf, oder leer."""
    q = _Quellen(lauf)
    belegt = [(m.start(), m.end()) for m in V.UNGEPRUEFT.finditer(text)]  # schon markiert
    if any(not q.hat_wort(m[0]) for m in _IBAN.finditer(text)):
        return [], "Bankverbindung"
    if any(not q.hat_wort(m[0]) and not ((w := Z.zahlen(_in_ziffern(m[0])) or Z.zahlen(A.zahlwoerter(m[0]))) and set(w) <= (q.geld if re.search(rf"(?i){_WAEHRUNG}", m[0]) else q.zahlen)) for m in _IN_WORTEN.finditer(text)):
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
        ok = d.isoformat()[5:] in q.tag_und_monat if ohne_jahr else d.isoformat() in q.tage or (d.isoformat()[5:] in q.ohne_jahr and str(d.year) in q.jahre)
        if davor and not q.hat_wort(text[davor.start():bis]):
            von, ok = davor.start(), False
        belegt.append((von, bis))
        if not ok:
            aus.append((von, bis, False))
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
        kennung = bool(_KENNWORT.search(davor)) or re.fullmatch(r"\d{4,5}", stueck) and _HAUPTWORT.match(danach)  # „Halle 14“, „1010 Wien“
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
    return sorted(aus), ""


def merke(text: str, lauf) -> None:
    """Der Text, den der Kern gerade prüft, mit seinen unbelegten Stellen; geht mit den Messwerten des Laufs an den Aufrufer. Der Kern selbst gibt nur die Beanstandungen zurück."""
    if (zeiten := getattr(lauf, "zeiten", None)) is None:
        return
    stellen, sperre = _pruefe(text, lauf)
    zeiten["entwurf"] = {"text": text, "stellen": stellen, "sperre": sperre}


def ist_brief(text: str, frage: str) -> bool:
    """Ein Schreiben an jemand anderen: Die Person verlangt eines, oder der Text hat Anrede oder Gruß."""
    return bool(_SCHREIBSACHE.search(frage.split("\n\n„")[0]) or _ANREDE.search(text) or _GRUSS.search(text) or P._GRUSS.search(text) or P._ANREDE.search(text))


def ist_schreiben(text: str, frage: str) -> bool:
    """Könnte der Text an jemand anderen gehen? Nur ein klarer Auskunftswunsch der Person ohne Anrede und Gruß im Text gilt als Auskunft für sie selbst."""
    worte = frage.split("\n\n„")[0]
    return ist_brief(text, frage) or bool(_ZUM_WEITERGEBEN.search(worte)) or not (_AUSKUNFT.search(worte) or _FUER_MICH.search(worte) or worte.rstrip().endswith("?"))


def _aus_fremder_zeile(text: str, lauf) -> str:
    """„Schreib Frau Lohr eine Mahnung“ mit dem Betrag, der in der Liste bei Beck steht: Ein Betrag, den nur eine Tabellenzeile belegt, braucht im Brief oder in der Frage auch etwas aus dieser Zeile (Name, Rechnungsnummer, Ware)."""
    q = _Quellen(lauf)
    umfeld = f"{lauf.anfrage}\n{text}".lower()
    for m in Z.ZAHL.finditer(text):
        w = Z.parse(m.group(0))
        if w is None or _cent(w) not in q.nur_tabelle or not (re.match(rf"\s?{_WAEHRUNG}", text[m.end():], re.I) or re.search(rf"{_WAEHRUNG}\s?$", text[:m.start()], re.I)):
            continue
        worte = [x for g, rest in q.zeilen if _cent(w) in {_cent(y) for y in g} for x in re.findall(r"[\w/-]*\d[\w/-]*|[a-zäöüß]{4,}", rest.lower()) if len(x) > 2]
        if worte and not any(x in umfeld for x in worte):
            return m.group(0)
    return ""


def ungepruefter_betrag(text: str, lauf) -> list[str]:
    """Ein Schreiben nennt einen Geldbetrag, den weder die Person noch ihre Unterlagen noch eine Rechnung hergeben. Der Kern übersah das, wenn die Frage keine Zahl enthielt („Schreib Frau Lohr eine Zahlungserinnerung“ →
    „bitte überweisen Sie 1.384,20 Euro“, als geprüft gezeigt; Durchsicht 23.12.2026)."""
    if not ist_schreiben(text, lauf.anfrage):
        return []
    stellen, sperre = _pruefe(text, lauf)
    if fremd := _aus_fremder_zeile(text, lauf):
        return [f"Der Betrag {fremd} steht in der Datei bei jemand anderem: nenne nur Beträge aus der Zeile, um die es geht, oder schreibe [Betrag]"]
    offen = [x for a, b, geld in stellen if geld for x in [text[a:b]]]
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


def zeige(text: str, kern: dict, frage: str, rechtsquellen: list | None = None) -> tuple[str, str] | None:
    """(was die Person sieht, „gezeigt“ oder „angehalten“) zum letzten beanstandeten Text des Kerns; None, wenn es bei seiner Auskunft bleibt."""
    entwurf = (kern.get("zeiten") or {}).get("entwurf") or {}
    roh, probleme = str(entwurf.get("text") or ""), [p for p in kern.get("probleme") or [] if not p.startswith(FORM)]
    umstaende = [m[1] for p in probleme if (m := _UMSTAND.match(p))]
    if not roh.strip() or not probleme or any(not p.startswith(OHNE_QUELLE) and not _UMSTAND.match(p) for p in probleme) or re.search(r"\{[=\w]", roh):
        return None
    schreiben = ist_schreiben(roh, frage)
    if entwurf.get("sperre") or QP.thema(frage) or (rechtsquellen and not schreiben):
        return None
    stellen = [tuple(s) for s in entwurf.get("stellen") or []]
    if not stellen and not umstaende and ist_brief(roh, frage) and re.search(r"\d", roh):  # der Kern vermisste eine Quelle („15.01.2027“ für „bis 15.1.“, der Steuerbetrag neben Netto und Brutto), die strengere Prüfung hier findet sie
        return roh.strip(), "belegt"
    if len(probleme) > len(umstaende) and not stellen or len({roh[a:b] for a, b, _ in stellen}) > HOECHSTENS:  # was sich nicht markieren lässt, wird nicht gezeigt
        return None
    if schreiben and any(geld for _, _, geld in stellen):
        return ANGEHALTEN + (f"\n\n{text[text.index('Gerechnet habe ich'):]}" if "Gerechnet habe ich" in text else ""), "angehalten"
    marken = [(a, b, "nicht geprüft") for a, b, _ in stellen]
    worte = [(m.start(), m.end(), "steht nicht im Auftrag") for u in umstaende for m in re.finditer(rf"\b{re.escape(u)}\b", roh)]
    if not (marken or worte):
        return None
    return "\n\n".join([_mit_klammern(roh, [*marken, *worte]).strip(), *([SCHLUSS] if marken else []), *([SCHLUSS_UMSTAND] if worte else [])]), "gezeigt"
