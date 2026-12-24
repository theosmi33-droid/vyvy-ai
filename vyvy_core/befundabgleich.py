"""Hält die Antwort des Modells an das, was das Programm in diesem Zug an Belegen, Tabellen und Mengen nachgerechnet hat (vyvy_core/nachrechnung.py).

Verglichen werden Aussagen, keine Formulierungen. Eine Aussage besteht aus dem, was sie nennt (ein Artikel, eine Zeile, der ganze Beleg), ihren Zahlen und ihrer Richtung (zu viel, zu wenig, in Ordnung). Beanstandet wird:

  1. auf eine Prüffrage fehlt die Abweichung, oder der Beleg wird trotz einer Abweichung bestätigt
  2. eine Zahl steht beim falschen Artikel, bestellt und geliefert sind vertauscht, oder die Richtung ist falsch („zu billig“ statt zu teuer)
  3. etwas gilt als falsch, was das Programm nachgerechnet und richtig gefunden hat

Wer nur nach den Schrauben fragt, muss nicht hören, dass Dübel fehlen. Eine richtige Antwort zurückzuweisen kostet den Nutzer eine Minute, eine falsche durchzulassen kostet ihn Geld; im Zweifel bleibt die Antwort stehen, wenn sie die
Abweichung wenigstens nennt."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from . import nachrechnung as N
from . import tools as T

D = Decimal
_ZAHL = r"(?:\d{1,3}(?:[.']\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_VIEL = re.compile(r"(?i)\bzu\s?(?:viel|hoch|teuer)\b|\bmehr\b|\bhöher\b|\bteurer\b|\büberhöht|\büberzählig")
_WENIG = re.compile(r"(?i)\bfehl(?:t|en|te|ten|end\w*|menge\w*)\b|\bzu\s?(?:wenig|niedrig|gering|billig)\b|\bweniger\b|\bniedriger\b|\bgünstiger\b|\bbilliger\b")
_NEGATIV = re.compile(rf"(?i)\bnicht\b|\bnein\b|\bfalsch\w*|\bfehler\w*|\brechenfehler\w*|\bunvollständig|\bstatt\b|\bdifferenz|\babweich\w*|\bunterschied\w*|\bunstimmig\w*|\bmüsste\w*|\bzahlendreher|\bbis\s+auf\b|\baußer\b|\bkeine?n?\s+(?:\d+|\w+)\s+(?:geliefert|gekommen)|{_VIEL.pattern[4:]}|{_WENIG.pattern[4:]}")
_GANZES = r"(?:rechnung\w*|angebot\w*|beleg\w*|lieferung\w*|lieferschein\w*|bestellung\w*|aufstellung\w*|tabelle\w*|liste\w*|alles|abrechnung\w*|kalkulation|zahlen|beträge|mengen|werte|bestände|berechnung\w*|alle\s+\w+(?:\s+\w+)?|fahrten|stunden|preise|posten|positionen|einträge|sie|das|es)"
_TEIL = r"(?:netto\w*|brutto\w*|summe\w*|zwischensumme|gesamt\w*|end(?:betrag|summe)|steuer\w*|umsatzsteuer|mehrwertsteuer|mwst|betrag|total)"
_GUT = r"(?:stimm(?:t|en)|pass(?:t|en)|korrekt|richtig|in\s+ordnung|fehlerfrei|vollständig|komplett|sauber|stimmig|schlüssig|einwandfrei|unauffällig|übereinstimm\w*|überein|identisch|deckungsgleich|aufgeht|geht\s+auf|entspr(?:icht|echen)\s+(?:\w+\s+)?(?:angebot|offerte|bestellung|lieferschein|auftrag|vereinbarung|vertrag|preisliste)\w*|wie\s+(?:bestellt|vereinbart|angeboten|geliefert)|laut\s+(?:liste|preisliste|angebot|bestellung|offerte))"
_BESTAETIGT = re.compile(rf"(?i)\b(?P<ganz>{_GANZES})\b[^.;:]{{0,60}}?\b{_GUT}\b|\b{_GUT}\s+(?:\w+\s+){{0,2}}(?P<ganz2>{_GANZES})\b|\bnichts\s+(?:zu\s+beanstanden|auffällig\w*|falsch\w*)|\bkeine?n?\s+(?:\w+\s+)?(?:abweichung\w*|fehler\w*|rechenfehler\w*|unstimmigkeit\w*|differenz\w*|unterschied\w*|auffälligkeit\w*)\b|\brechnerisch\s+(?:korrekt|richtig|in\s+ordnung|sauber|einwandfrei)|\bfehlt\s+nichts\b|\balles\s+(?:da|geliefert|gekommen|stimmig)\b")
_TEIL_BESTAETIGT = re.compile(rf"(?i)\b(?P<teil>{_TEIL})\b[^.;:]{{0,40}}?\b{_GUT}\b")
_EINGESCHRAENKT = re.compile(r"(?i)\bnicht\b(?!\s+(?:falsch|zu\s+beanstanden))|\bfalsch\w*|\bstatt\b|\bwäre\w*|\bwürde\w*|\bwenn\b|\bfalls\b|\bsofern\b|\bsobald\b|\brichtig\s+(?:sind|ist|wäre)|\bbis\s+auf\b|\baußer\b|\babgesehen\b|\bansonsten\b|\bsonst\b|\bübrigen?\b|\brest(?:lich\w*)?\b|\banderen?\b|\bob\b|\bbitte\b|\berst\b|\?|\bdatum\b|\badresse\b|\banschrift\b|\bname\w*\b|\biban\b")
_JA = re.compile(r"(?i)\W*(?:ja|passt|stimmt|korrekt|richtig|genau|jawohl|alles\s+\w+)\b(?!\s*,?\s*(?:aber|nicht|bis|außer))")
_FALSCH_GERECHNET = re.compile(rf"(?i)\brechenfehler|\b(?:sich|euch|uns)\s+(?:\w+\s+)?verrechnet\b|\bfalsch\s+(?:addiert|gerechnet|berechnet|zusammengerechnet|zusammengezählt|multipliziert|summiert|ausgerechnet)|\b(?:multiplikation|addition|rechnung|{_TEIL})\b[^.;]{{0,40}}\b(?:stimmt|stimmen|passt|passen)\s+(?:\w+\s+)?nicht\b|\b(?:stimmt|passt)\s+(?:etwas|die\s+(?:multiplikation|addition|rechnung|summe|steuer))\s+nicht|"
                               rf"\b(?:rechnung|{_TEIL})\b[^.;]{{0,40}}\b(?:zu\s+(?:hoch|niedrig)|falsch)\b|\b(?:rechnung|{_TEIL})\b[^.;]{{0,25}}\bmüsste\w*\b|\bmüsste\w*\b[^.;]{{0,40}}(?:€|\beuro\b|\bchf\b|\bfranken\b)")
_NICHT_DRIN = re.compile(r"(?i)\bnicht\s+(?:in\s+[^.;]{0,40})?(?:eingerechnet|mitgerechnet|mitgezählt|enthalten|berücksichtigt|addiert|abgezogen)\b")
_VERNEINT = re.compile(r"(?i)\bkeine?n?\b|\bnichts\b|\bnicht\s+(?:falsch|zu\s+(?:hoch|niedrig|viel|wenig))|\bob\b|\bfalls\b|\bwenn\b|\?")
_BEMAENGELT = re.compile(rf"(?i){_VIEL.pattern[4:]}|{_WENIG.pattern[4:]}|\bnicht\s*[:.,;]|\bnicht\s+(?:geliefert|gekommen|da|dabei|vollständig|richtig|mitgeliefert)|\b(?:stimmt|stimmen|passt|passen)\s+(?:\w+\s+)?nicht|\bfalsch\b|\bbis\s+auf\b|\baußer\b|\bmüsste\w*")
_FALSCHE_ZEILE = re.compile(r"(?i)\bnicht\s*[:.,;]|\b(?:stimmt|stimmen|passt|passen)\s+(?:\w+\s+)?nicht|\bfalsch\b|\bmüsste\w*")
_KENNUNG = re.compile(r"(?:\b[A-Z]{1,3}\s?)$|(?i:lieferschein|rechnung|bestellung|auftrag|angebot|beleg|\bnr|nummer|\bvom|\bam|\bbis|\bbis\s+zum|\bzum|\btel\w*|unter|kw|zeile|position|pos)\.?\s*(?i:nr\.?|nummer)?\s*:?\s*$")
_MENGE = re.compile(rf"(?<![\w.,/§'-])({_ZAHL})(?![\d%]|[.,']\d|\s*(?:%|€|(?:euro?|chf|franken|uhr|prozent|tage?n?|wochen?|monate?n?|jahre?n?|artikel\w*|position\w*|sorten?|dinge|sachen|chargen?|lieferungen|teile?n?|mal|belege|rechnungen|punkte|fehler|abweichungen|unterschiede)\b|\.\s?(?:\d|[A-ZÄÖÜ][a-zä]+\b)))", re.I)
_WOCHENTAG = {"mo": "montag", "di": "dienstag", "mi": "mittwoch", "do": "donnerstag", "fr": "freitag", "sa": "samstag", "so": "sonntag"}
_TATEN = {"bestellt": r"bestellt\w*", "geliefert": r"geliefert\w*|gekommen|angekommen|erhalten|bekommen", "berechnet": r"berechnet\w*|abgerechnet|in\s+rechnung|auf\s+der\s+rechnung", "angeboten": r"angeboten\w*|im\s+angebot", "beauftragt": r"beauftragt\w*|im\s+auftrag", "aufgeschrieben": r"aufgeschrieben|auf\s+dem\s+zettel|eingetragen|notiert"}


_KEIN_SATZANFANG = r"(?:Januar|Jänner|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember|Stock|Etage|Obergeschoss|Quartal|Halbjahr|Rate|Mahnung|Woche)\b"


@dataclass(frozen=True)
class _Satz:
    text: str
    worte: frozenset[str]
    zahlen: frozenset[Decimal]


def _saetze(text: str) -> list[_Satz]:
    from . import entwurf
    from .antwortpruefung import _saetze as teile

    ohne_marken = re.sub(r"(?m)^\s*(?:[-–•*]|\d{1,2}[.)])\s+", "", text.replace("**", ""))
    ohne_marken = re.sub(r"\b(Gr|Stk|Std|Art|Pos|Nr|Fa|St)\.\s", r"\1 ", ohne_marken)
    aus = []
    for s in (x for t in teile(ohne_marken) for x in re.split(rf"(?<=\d\.)\s+(?=(?!{_KEIN_SATZANFANG})[A-ZÄÖÜ][a-zäöüß]+\s)", t)):  # „… 50, 12 und 200. Es fehlen …“
        s = re.sub(rf"\b(?:eine?|einen)\b(?=\s+{N._EINHEITEN}(?![a-zäöüß]))", "1", entwurf._in_ziffern(s, ab=2))  # „fehlt eine Stunde“, aber nicht „eine Gutschrift“
        aus.append(_Satz(s, _worte(s), frozenset(T.numbers_in_text(s) | T.numbers_in_text(s.replace("'", "").replace("’", "")))))
    return aus


_KLEIN = {"zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12}


_ALLERWELT = frozenset({"mwst", "ust", "steuer", "umsatzsteuer", "rechnung", "netto", "brutto", "summe", "betrag", "gesamt"})  # „MWST-Abrechnung“ ist ein Posten, „die MWST“ keiner


def _worte(text: str) -> frozenset[str]:
    w = N.worte(text)
    return w | {k for k, tag in _WOCHENTAG.items() if tag in w}


_OHNE_UMLAUT = str.maketrans("äöü", "aou")


def _gleich(a: str, b: str) -> bool:
    """„dübel“ und „dübeln“, „schaum“ und „montageschaum“, „kerzenhalter“ und „halter“."""
    a, b = a.translate(_OHNE_UMLAUT), b.translate(_OHNE_UMLAUT)  # „Hämmer“ und „Schlosserhammer“
    return a == b or len(min(a, b, key=len)) >= 5 and not a[0].isdigit() and (a.startswith(b) or b.startswith(a) or a.endswith(b) or b.endswith(a))


def _treffer(satz: frozenset[str], punkte: list[N.Punkt]) -> tuple[list[N.Punkt], list[N.Punkt]]:
    """Welche Artikel oder Zeilen der Satz sicher nennt, und welche vielleicht. „Teelichter rot“ meint nicht „Teelichter weiß“; „Teelichter“ allein kann beide meinen."""
    namen = {p.name: (ws - _ALLERWELT or ws) for p in punkte if p.name for ws in [{w for w in _worte(p.name) if len(w) > 1 or w.isdigit()}]}
    sicher, vielleicht = [], []
    for p in punkte:
        if not (eigene := namen.get(p.name)):
            continue
        da = {w for w in eigene if any(_gleich(w, x) for x in satz)}
        if not da or not any(not w[0].isdigit() for w in da) and da != eigene:
            continue
        fremd = set().union(*(w for n, w in namen.items() if n != p.name))
        nur_hier = {w for w in da if not w[0].isdigit() and not any(_gleich(w, x) for x in fremd)}
        besser = any(n != p.name and len({w for w in andere if any(_gleich(w, x) for x in satz)}) > len(da) for n, andere in namen.items() if andere & eigene)
        (sicher if nur_hier or da == eigene and not besser else vielleicht if not besser else []).append(p)
    return sicher, vielleicht


def _frage(lauf) -> str:
    """Die Worte der Person ohne den mitgeschickten Text und ohne das, was das Programm dazuschrieb."""
    return re.sub(r"(?m)^\(.*(?:geprüft|gerichtet).*\)$", "", lauf.anfrage.split("\n\n„")[0])


def _unterschied(p: N.Punkt) -> Decimal | None:
    return None if p.soll is None or p.ist is None else p.ist - p.soll


def _werte(p: N.Punkt) -> set[Decimal]:
    return {*p.zahlen, *(x for x in (p.soll, p.ist) if x is not None), *({abs(_unterschied(p))} if _unterschied(p) is not None else set())}


def uebergangen(text: str, lauf) -> list[str]:
    """Die Abweichung fehlt auf eine Prüffrage, oder die Antwort bestätigt den Beleg trotzdem."""
    from .antwortpruefung import ist_schreiben

    alle = N.AKTUELL.get()
    offen = [b for b in alle if (not b.stimmt or b.auffaellig) and b.punkte]
    if not offen and not any(b.offen for b in alle):
        return []
    saetze, frage, funde = _saetze(text), _frage(lauf), []
    ganze_worte, zahlen = frozenset().union(*(s.worte for s in saetze)), frozenset().union(*(s.zahlen for s in saetze))
    prueft = N.fragt_nach_pruefung(frage) and not ist_schreiben(text, lauf.anfrage)
    teile = [t for s in saetze for t in re.split(r"[,;](?!\d)|\s(?:und|aber|jedoch)\s", s.text)]
    negativ = any(_NEGATIV.search(t) and not (_BESTAETIGT.search(t) and not _EINGESCHRAENKT.search(t)) for t in teile)
    bestaetigt = any(_BESTAETIGT.search(t) and not _EINGESCHRAENKT.search(t) for t in teile)
    ja = bool(saetze) and prueft and _JA.match(saetze[0].text) is not None and not negativ
    if (bestaetigt or ja) and not negativ:
        funde += [f"Nicht alles ließ sich zuordnen: {b.text} Sage das dazu" for b in alle if b.offen and not _treffer(ganze_worte, [N.Punkt(n, ()) for n in b.offen])[0] and not _treffer(ganze_worte, [N.Punkt(n, ()) for n in b.offen])[1]]
    gemeint = _worte(frage)
    for b in offen:
        punkte = [*b.punkte, *b.gleich]
        sicher, vielleicht = _treffer(ganze_worte, punkte)
        fehlt = [p for p in b.punkte if p not in sicher and p not in vielleicht and not (_unterschied(p) is not None and {p.soll, abs(_unterschied(p))} & zahlen) and p.zahlen[0] not in zahlen]
        gefragt = _treffer(gemeint, punkte)[0]
        nur_andere = bool(gefragt) and not any(p in b.punkte for p in gefragt)  # „Sind die Schrauben da?“, es fehlen aber Dübel
        teil_falsch = any(m["teil"].lower()[:5] in b.punkte[0].taten[1].lower() for t in teile if (m := _TEIL_BESTAETIGT.search(t)) and not _EINGESCHRAENKT.search(t) and b.punkte[0].taten[1])
        if b.auffaellig:
            if (bestaetigt or ja) and not negativ and not nur_andere and not any({p.soll, abs(_unterschied(p) or 0)} & zahlen for p in b.punkte if p.soll is not None):
                funde.append(f"Dem Programm ist etwas aufgefallen, das in der Antwort fehlt: {b.text} Erwähne es")
        elif (bestaetigt and not (negativ and not fehlt) or ja) and not nur_andere and (b.thema != "bestand" or re.search(r"(?i)nachbestell|auffüll|bestell", frage)) or teil_falsch:
            funde.append(f"Das Programm hat nachgerechnet und eine Abweichung gefunden, der Beleg ist also nicht in Ordnung: {b.text} Nenne sie und bestätige den Beleg nicht")
        elif prueft and fehlt and b.thema != "bestand" and not nur_andere and not (len(b.punkte) == 1 and negativ and not sicher):
            ueber_summe = b.thema == "preise" and any(x.thema == "gesamt" and _zahlen_im(x.text) & zahlen for x in alle)  # „Wie viel teurer ist es geworden?“ beantwortet der Unterschied der Gesamtbeträge
            if not ueber_summe:
                funde.append(f"Das Programm hat nachgerechnet und eine Abweichung gefunden, die in der Antwort fehlt: {b.text} Nenne sie und bestätige den Beleg nicht")
    return list(dict.fromkeys(funde))[:2]


def _zahlen_im(text: str) -> set[Decimal]:
    return {x for m in re.finditer(_ZAHL, text) if (x := N._zahl(m[0])) is not None}


def betroffene_betraege(text: str, lauf) -> list[str]:
    """Die Antwort nennt einen Betrag, der auf der gefundenen Abweichung beruht („zu zahlen sind 823,48 Euro“), ohne ein Wort davon. Oder sie nennt mit Skonto den vollen Betrag."""
    saetze = _saetze(text)
    zahlen = {N._zahl(m[0]) for m in re.finditer(_ZAHL, text)}
    worte = frozenset().union(*(s.worte for s in saetze))
    for b in N.AKTUELL.get():
        if (not b.stimmt or b.auffaellig and " statt " in b.text) and b.punkte and b.thema != "bestand":
            paare = [(N._zahl(m[1].strip(".,")), N._zahl(m[2].strip(".,"))) for m in re.finditer(r"([\d.,']+)(?: \(auf fünf Rappen gerundet [\d.,']+\))? statt ([\d.,']+)", b.text)]
            falsch = {y for _, y in paare} | {p.ist for p in b.punkte if p.ist is not None and not p.name}
            richtig = {x for x, _ in paare} | {w for p in b.punkte for w in (p.soll, abs(_unterschied(p) or 0)) if w}
            if zahlen & falsch and not zahlen & richtig and not _treffer(worte, list(b.punkte))[0] and not any(_NEGATIV.search(s.text) for s in saetze):
                return [f"Der Betrag {N._stil(b.text).geld(next(iter(zahlen & falsch)))} beruht auf einer Abweichung, die in der Antwort fehlt: {b.text} Sage das dazu"]
        if b.thema == "skonto" and b.gleich:
            zahlbar, abzug, voll = b.gleich[0].zahlen
            for s in saetze:
                if re.search(r"(?i)\bmit\s+(?:dem\s+)?(?:\d+\s*%\s*)?skonto\b", s.text) and not re.search(r"(?i)\bspar|ersparnis|\babzug|\bvorteil|\bweniger\b", s.text) and zahlbar not in zahlen and {N._zahl(m[0]) for m in re.finditer(_ZAHL, s.text)} & {abzug, voll}:
                    return [f"Mit Skonto zu zahlen ist weder der volle Betrag noch der Abzug: {b.text}"]
    return []


def falsches_etikett(text: str, lauf) -> list[str]:
    """Der Beleg nennt Netto und Gesamtbetrag. Die Antwort nennt das Netto als Zahlbetrag oder „inklusive MwSt.“, oder den Gesamtbetrag „netto“."""
    summen, frage = N.BELEGSUMMEN.get(), _frage(lauf)
    if len({g for _, _, g in summen}) != 1:  # ein Beleg, oder zwei mit demselben Gesamtbetrag
        return []
    netto, zwischen, gesamt = summen[0]
    zahlen = {N._zahl(m[0]) for m in re.finditer(_ZAHL, text)}
    g = N._stil(lauf.daten or "").geld
    for s in _saetze(text):
        for m in re.finditer(rf"({_ZAHL})\s*(?:€|euro|chf|franken|eur)?\s*(netto|brutto|inklusive|inkl\.|einschließlich|ohne\s+(?:mwst|ust|umsatzsteuer|steuer))\b", s.text, re.I):
            x, wort = N._zahl(m[1]), m[2].lower()
            if x == gesamt != netto and wort.startswith(("netto", "ohne")):
                return [f"{g(gesamt)} ist der Gesamtbetrag mit Steuer, netto sind es {g(netto)}"]
            if x == netto != gesamt and wort.startswith(("brutto", "inkl", "einschl")) and re.match(r"(?i)[^.;,]{0,25}(?:mwst|ust|steuer|$)|", s.text[m.end():]) and (wort == "brutto" or re.search(r"(?i)mwst|ust\b|steuer", s.text[m.end(): m.end() + 30])):
                return [f"{g(netto)} ist der Nettobetrag, mit Steuer sind es {g(gesamt)}"]
        falsch = {N._zahl(m[0]) for m in re.finditer(_ZAHL, s.text) if not re.search(r"(?i)\b(?:auf|aus|von)\s+(?:chf|eur|€)?\s*$", s.text[: m.start()]) or re.search(r"(?i)(?:betrag|rechnung|summe)\s+von\s+(?:chf|eur|€)?\s*$", s.text[: m.start()])} & ({netto, *zwischen} - {gesamt})  # „19 % auf 340,10“ nennt die Grundlage
        if falsch and gesamt not in zahlen and re.search(r"(?i)\bzu\s+(?:be)?zahlen|überweis|\bzahl(?:en|t|e|bar)\b|\bfällig|\bbegleich|rechnung(?:sbetrag)?\s+(?:über|von|beläuft)|\bkostet?\b[^.]{0,25}\binsgesamt|\binsgesamt\b", f"{s.text} {frage}") and not re.search(r"(?i)\bnetto|\bohne\s+(?:mwst|ust|steuer|umsatz|mehrwert)|\bexkl|\bzzgl|\bzuzüglich|\bvor\s+steuer|zwischen|\bposition|\bware|\bmaterial|\brabatt|\bnachlass|\bskonto", f"{s.text} {frage}"):
            x = next(iter(falsch))
            return [f"{g(x)} ist {'der Nettobetrag' if x == netto else 'eine Zwischensumme'}, zu zahlen ist der Gesamtbetrag {g(gesamt)}"]
    return []


def _verben(satz: str, p: N.Punkt) -> list[tuple[int, str, object]]:
    """Zahlen und Verben des Satzes der Reihe nach, um zu sehen, welche Zahl zu „bestellt“ und welche zu „geliefert“ gehört."""
    aus = [(m.start(), "N", N._zahl(m[1])) for m in re.finditer(rf"(?<![\w.,])({_ZAHL})(?![\d])", satz) if N._zahl(m[1]) in (p.soll, p.ist)]
    for k, tat in enumerate(p.taten):
        if tat in _TATEN:
            aus += [(m.start(), "V", k) for m in re.finditer(rf"(?i)\b(?:{_TATEN[tat]})", satz)]
    return sorted(aus, key=lambda x: x[0])


def widersprueche(text: str, lauf) -> list[str]:
    """Zahlen beim falschen Artikel, vertauschte Mengen, die falsche Richtung."""
    funde, saetze = [], _saetze(text)
    frage = _frage(lauf)
    frei = T.numbers_in_text(frage) | {x for m in re.finditer(r"\b(?:zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn)\b", frage) if (x := D(_KLEIN[m[0].lower()]))}
    daten = T.numbers_in_text(lauf.daten) if lauf.daten else set()
    alle_punkte = [p for x in N.AKTUELL.get() for p in [*x.punkte, *x.gleich]]
    zahlen = frozenset().union(*(s.zahlen for s in saetze)) if saetze else frozenset()
    ganze_worte = frozenset().union(*(s.worte for s in saetze)) if saetze else frozenset()
    echte = [p for x in N.AKTUELL.get() if not x.stimmt or x.auffaellig for p in x.punkte]
    fehler_genannt = any({p.soll, abs(_unterschied(p) or 0)} & zahlen for p in echte if p.soll is not None and not p.name) or any(p in echte for p in _treffer(ganze_worte, alle_punkte)[0])  # der wirkliche Fehler steht da, dann ist „X stimmt nicht“ daneben keine Verwechslung
    for b in N.AKTUELL.get():
        punkte = [*b.punkte, *b.gleich]
        fehler = lambda was, b=b: funde.append(f"{was} Das passt nicht zu dem, was das Programm gerechnet hat: {b.text}")  # noqa: E731
        if b.thema == "stunden":
            for s in saetze:
                for m in re.finditer(rf"(?i)(?<![\w.,])({_ZAHL})\s*(?:stunden?|std\.?|h)\b(\s+(?:zu\s?viel|zu\s?wenig|mehr|weniger))?", s.text):
                    x = N._zahl(m[1])
                    if not b.punkte and m[2] and "zu" in m[2].lower() and not _VERNEINT.search(s.text):
                        fehler(f"„{m[0].strip()}“:")
                    if x in frei or not b.punkte and m[2]:
                        continue
                    if m[2] and x not in b.punkte[0].zahlen[:1] or not m[2] and x not in daten and x not in {w for p in punkte for w in _werte(p)}:
                        fehler(f"„{m[0].strip()}“:")
        for s in saetze:
            sicher, vielleicht = _treffer(s.worte, punkte)
            falsche = [p for p in sicher if p in b.punkte]
            eigene = falsche or [p for p in vielleicht if p in b.punkte]
            gemeint = eigene[0] if len(eigene) == 1 else b.punkte[0] if len(b.punkte) == 1 and not sicher and not vielleicht and b.thema in ("stunden", "beleg", "tabelle") and len([x for x in N.AKTUELL.get() if x.punkte]) == 1 else None
            if b.punkte and gemeint is not None and _unterschied(gemeint):
                p, d = gemeint, _unterschied(gemeint)
                # „richtig wären 220,00“ nennt die gedruckte Zahl statt der gerechneten
                richtig = {p.soll, *p.zahlen[:1], abs(d)} | {w for m in re.finditer(rf"({_ZAHL})(?: \(auf fünf Rappen gerundet ({_ZAHL})\))? statt", b.text) for g in m.groups() if g and (w := N._zahl(g)) is not None}
                if b.thema in ("beleg", "tabelle", "stunden") and (m := re.search(rf"(?i)\b(?:müsste\w*|richtig\s+(?:wären?|sind|ist)|korrekt\s+(?:wären?|sind|ist)|sollte\w*)\b[^\d.;]{{0,45}}(?<![A-Za-z\d.,])({_ZAHL})(?!\d|[.,]\d|\s*%)", s.text)) and (x := N._zahl(m[1])) is not None and x not in richtig and x not in frei and not b.auffaellig and not re.match(r"\s*(?:position|zeile|artikel)", s.text[m.end():], re.I):
                    fehler(f"„{m[0].strip()}“:")
                    continue
                umgekehrt = bool(re.search(r"(?i)\b(?:mehr|weniger|höher|niedriger)\b,?\s+als\b[^.;]{0,40}\b(?:" + (_TATEN.get(p.taten[1]) or r"berechnet|angegeben|eingetragen|gedruckt|dasteht|steht") + r")\b", s.text))  # „die Rechnung ergibt 2 Euro mehr, als Sie berechnet haben“
                teil = re.sub(r"(?i)\bals\s+(?:\w+\s+){0,3}(?:bestellt|geliefert|berechnet|angeboten|aufgeschrieben)\b|\bals\s+(?:im|in|auf)\s+\w+(?:\s+\w+)?", "", s.text)
                teile = [t for t in re.split(r"[;:](?!\d)|,(?!\d)(?=\s*(?:dafür|dagegen|aber|bei)\b)", teil)]
                for t in teile:
                    if _VERNEINT.search(t):
                        continue
                    viel, wenig = bool(_VIEL.search(t)), bool(_WENIG.search(t))
                    if b.thema in ("beleg", "tabelle") and not re.search(r"(?i)\bzu\s?(?:viel|wenig|hoch|niedrig|teuer|billig|gering)|\bfehl", t):  # „also 9,00 Euro weniger“ kann das Berichtigte oder das Gedruckte meinen
                        continue
                    if viel == wenig:
                        continue
                    da = [bool(p.taten[k] in _TATEN and re.search(rf"(?i)\b(?:{_TATEN[p.taten[k]]})", t)) for k in (0, 1)]
                    fehlt = bool(re.search(r"(?i)\bfehl", t))
                    gegen = umgekehrt or da[0] and not da[1] or fehlt and p.taten[0] == "geliefert" or fehlt and p.taten[1] == "berechnet" and p.taten[0] in ("geliefert", "aufgeschrieben")  # „10 zu wenig geliefert“ sagt dasselbe wie „10 zu viel berechnet“
                    if (d > 0) == (wenig if not gegen else viel) and len(_treffer(_worte(t), punkte)[0]) <= 1:
                        fehler(f"„{t.strip()[:90]}“ hat die falsche Richtung.")
                        break
                folge = _verben(s.text, p)
                arten = "".join(a for _, a, _ in folge)
                if arten in ("NVNV", "VNVN") and {folge[0][2], folge[1][2], folge[2][2], folge[3][2]} >= {p.soll, p.ist, 0, 1} - ({0} & {p.soll}):
                    paar = [(folge[0], folge[1]), (folge[2], folge[3])]
                    if any((n[2] if n[1] == "N" else v[2]) != (p.soll, p.ist)[v[2] if v[1] == "V" else n[2]] for n, v in paar):
                        fehler(f"„{s.text.strip()[:90]}“ vertauscht die beiden Zahlen.")
            # Zahlen beim falschen Artikel
            if b.thema in ("mengen", "bestand", "preise") and (sicher or vielleicht):
                namen = {p.name for p in [*sicher, *vielleicht]}
                erlaubt = {x for bb in N.AKTUELL.get() for p in [*bb.punkte, *bb.gleich] if p.name in namen for x in _werte(p)} | {x for p in [*sicher, *vielleicht] for x in _werte(p)} | {x for p in punkte for x in T.numbers_in_text(p.name)} | frei
                trenner = r",(?!\d)|;|:\s|\s(?:und|sowie|plus)\s"
                teile = [t for t in re.split(trenner, s.text) if _MENGE.search(t)]
                aufzaehlung = "|" not in s.text and sum(bool(re.search(rf"{_ZAHL}\s+(?:[A-Za-zäöüß.]+\s+)?[A-ZÄÖÜ]", t)) for t in teile) > 1  # „40 Rollen Mull, 25 Pkg Wundauflagen, 30 Flaschen Desinfektion“
                for m in _MENGE.finditer(s.text):
                    x = N._zahl(m[1])
                    danach = s.text[m.end():]
                    als_menge = re.match(rf"\s*(?:{N._EINHEITEN})(?![a-zäöüß])", danach, re.I) or (wort := re.match(r"\s+(?:[a-zäöüß]+\s+)?([A-ZÄÖÜ][a-zäöüß]+)", danach)) and any(_gleich(w, v) for w in _worte(wort[1]) for p in punkte for v in _worte(p.name))
                    if x is not None and not als_menge and x not in {w for p in punkte for w in _werte(p)} and (x in daten or x != x.to_integral_value()):  # Hausnummer, Belegnummer, Preis: steht im Beleg, ist aber keine Menge
                        continue
                    if x is None or _KENNUNG.search(s.text[: m.start()]) or b.thema == "preise" or re.search(r"(?i)(?:€|chf|eur|fr\.|betrag|total|brutto|netto|gesamt|zu|à|je)\s*$", s.text[: m.start()]):
                        continue
                    if aufzaehlung:
                        teil = re.split(trenner, s.text[: m.start()])[-1] + re.split(trenner, s.text[m.start():])[0]
                        dort = _treffer(_worte(teil), punkte)
                        if not dort[0] or dort[1] or x in {w for p in dort[0] for w in _werte(p)} | {w for bb in N.AKTUELL.get() for p in [*bb.punkte, *bb.gleich] if p.name in {q.name for q in dort[0]} for w in _werte(p)} | {w for p in dort[0] for w in T.numbers_in_text(p.name)} | frei:
                            continue
                        fehler(f"Die Menge {m[1]}:")
                        break
                    if x not in erlaubt:
                        fehler(f"Die Menge {m[1]}:")
                        break
                    if len(sicher) == 1 and not vielleicht and sicher[0] in b.punkte and b.thema == "mengen" and x != abs(_unterschied(sicher[0]) or 0) and re.search(r"(?i)\bfehl\w*\s+(?:(?:noch|uns|also|hier|immer)\s+)*$", s.text[: m.start()]):
                        fehler(f"Es fehlen nicht {m[1]}.")
                        break
                    if b.thema == "bestand" and not any(x in T.numbers_in_text(p.name) for p in sicher) and len(sicher) >= 1 and re.search(r"(?i)nachbestell|bestell|auffüll|einkauf", frage) and not re.search(r"(?i)bestand|vorhanden|lager|mindest|minimum|\bsoll|maximum|\bvon\b|\bauf\b|\bstatt\b|\bnoch\b|\bnur\b|\bda\b|\bsind\b", s.text):
                        am_artikel = [p for p in sicher if p in b.punkte]
                        if am_artikel and not any(x in {(p.soll - p.ist) if p.soll is not None else None, *p.zahlen[:2]} for p in am_artikel):
                            fehler(f"Nachzubestellen sind nicht {m[1]}.")
                            break
                if b.thema == "preise" and falsche and (m := re.search(rf"({_ZAHL})\s*(?:€|euro|chf|franken)[^.;]{{0,25}}\b(?:mehr|teurer|weniger|billiger|günstiger)\b", s.text, re.I)) and N._zahl(m[1]) not in {*_werte(falsche[0]), *_zahlen_im(b.text)}:
                    fehler(f"„{m[0]}“:")
            # etwas Richtiges gilt als falsch
            if b.thema in ("mengen", "bestand") and _WENIG.search(s.text) and not _VERNEINT.search(s.text):
                for t in re.split(r",(?!\d)|;|\s(?:und|sowie|aber|dafür)\s", s.text) if b.thema == "mengen" else [s.text]:
                    da = _treffer(_worte(t), punkte)[0]
                    x = next((N._zahl(m[1]) for m in _MENGE.finditer(t)), None)
                    if da and x is not None and all(p in b.gleich for p in da) and not re.search(rf"(?i)\b{_GUT}\b|\bda\b|gekommen|geliefert|\bmehr\b", t.replace(" da fehl", " ")) and (b.thema == "mengen" or x != abs(_unterschied(da[0]) or 0)):
                        fehler(f"Von {da[0].name} fehlt nichts." if b.thema == "mengen" else f"{da[0].name} liegt nicht unter dem Mindestbestand.")
                        break
            if not fehler_genannt and sicher and not falsche and all(p in b.gleich for p in sicher) and (_BEMAENGELT if b.thema in ("mengen", "preise") else _FALSCHE_ZEILE).search(s.text) and not _VERNEINT.search(s.text) and not vielleicht and b.thema != "bestand" and not any(_treffer(s.worte, [*x.punkte, *(N.Punkt(n, ()) for n in x.offen)])[0] for x in N.AKTUELL.get() if x is not b):
                fehler(f"Bei {sicher[0].name} ist nichts zu beanstanden.")
    return list(dict.fromkeys(funde))[:2]


def zu_unrecht_beanstandet(text: str, lauf) -> list[str]:
    """Alles Nachgerechnete stimmt, die Antwort findet trotzdem einen Rechenfehler."""
    alle = N.AKTUELL.get()
    belege = [b for b in alle if b.thema in ("beleg", "tabelle") and " stimmt" in b.text]
    if not belege or any(not b.stimmt or b.auffaellig or b.offen for b in alle):
        return []
    for s in _saetze(text):
        m = _FALSCH_GERECHNET.search(s.text) or (_NICHT_DRIN.search(s.text) if _treffer(s.worte, [p for b in belege for p in b.gleich])[0] else None)
        if m and not _VERNEINT.search(s.text):
            return [f"„{m[0].strip()[:90]}“: Das Programm hat nachgerechnet und keinen Rechenfehler gefunden: {belege[-1].text}"]
    return []


_URTEIL_GUT = re.compile(r"(?i)^\W*(?:ja\b|(?:das\s+|alles\s+)?(?:passt|stimmt)\b)(?!\s*,?\s*(?:aber|nur|bis\s+auf|außer|mit\s+(?:einer|ein)))")
_URTEIL_SCHLECHT = re.compile(r"(?i)\b(?:ist|sind|war|wurde\w*)\s+(?:also\s+|damit\s+|somit\s+|daher\s+|leider\s+|jedoch\s+|aber\s+)*(?:falsch|fehlerhaft|nicht\s+(?:korrekt|richtig|in\s+ordnung))\b|\b(?:stimm|pass)(?:t|en)\s+(?:\w+\s+){0,2}nicht\b")
_SACHWORT = re.compile(r"[A-ZÄÖÜ][A-Za-zäöüß.]{2,}")


def selbstwiderspruch(text: str) -> list[str]:
    """„Ja, die MwSt. ist korrekt … Die MwSt.-Angabe ist also falsch“ (live gefunden am 24.12.2026): Dieselbe Sache ist im ersten Satz in Ordnung und später falsch. Wer nur den Anfang liest, bezahlt."""
    saetze = [s.text for s in _saetze(text)]
    if not saetze or not _URTEIL_GUT.match(saetze[0]) or not re.search(rf"(?i)\b{_GUT}\b", saetze[0]):
        return []
    kopf = re.split(r"[:,;](?!\d)", re.sub(r"(?i)^\W*ja\W+", "", saetze[0]))[0]
    sache = {w.rstrip(".").lower() for w in _SACHWORT.findall(kopf)}
    for s in saetze[1:]:
        if (m := _URTEIL_SCHLECHT.search(s)) and not re.search(r"(?i)\b(?:wenn|falls|wäre\w*|nichts|keine?\w*)\b", s) and any(w in re.split(r"[^a-zäöüß]+", s[: m.start()].lower()) for w in sache):
            return [f"Die Antwort sagt zuerst „{saetze[0][:90]}“ und später „{s[:90]}“. Beides zugleich geht nicht: Nenne im ersten Satz das richtige Ergebnis."]
    return []


_GELD = re.compile(rf"(?:{N._CUR}\s*)?(?<![\w.,'])(\d{{1,3}}(?:[.'’]\d{{3}})+(?:[.,]\d{{2}})?|\d+(?:[.,]\d{{2}})?)(?![\d%]|[.,]\d|\s*(?:%|prozent))(\s*{N._CUR})?", re.I)
_ART = re.compile(r"(?i)(?P<steuer>umsatzsteuer|mehrwertsteuer|mwst|ust\b|steuerbetrag)|(?P<brutto>brutto\w*|inklusive\s+steuer)|(?P<netto>netto\w*)")
_MEHR_IM_SPIEL = re.compile(r"(?i)rabatt|nachlass|skonto|anzahlung|abschlag|abzüglich|gutschrift|versand|pfand|spesen|trinkgeld|rundung|differenz|weniger|mehr\s+als|statt|%?\s*(?:und|\+)\s*\d+(?:[.,]\d+)?\s*%")


HOECHSTER_STEUERSATZ = D("0.27")  # der höchste in der EU (Ungarn); mehr gibt es in DE, AT und CH nirgends


def steuerprobe(text: str) -> list[str]:
    """Netto und Steuer ergeben brutto, und die Steuer ist nie höher als der höchste Satz (24.12.2026: „1480,00 € netto zzgl. 1761,20 € MwSt. = 3241,20 € brutto“ geht auf und ist falsch). Nennt eine Antwort alle drei und geht es nicht auf, ist eine der Zahlen falsch, auch wenn jede für sich „gerechnet“ ist (24.12.2026: 720 netto, 114 Steuer, 714 brutto: die Steuer der alten Menge)."""
    glatt = text.replace("**", "")
    zahlen = []
    for m in _GELD.finditer(glatt):
        if not (m[2] or re.match(rf"(?:{N._CUR})", m[0], re.I)) or (x := N._zahl(m[1])) is None:
            continue
        a, e = m.start(), m.end()
        links = re.split(r"[.;\n](?!\d)|,(?!\d)", glatt[max(0, a - 70):a])[-1]
        rechts = re.split(r"[.;:\n](?!\d)|,(?!\d)|\bund\b|\bplus\b|\bzuzüglich\b|\bzzgl", glatt[e:e + 40])[0]
        nah = [x for x in _ART.finditer(rechts)][:1]
        arten = [x.lastgroup for x in _ART.finditer(links)]
        zahlen.append((a, nah[0].lastgroup if nah and nah[0].start() <= 12 else arten[-1] if arten else nah[0].lastgroup if nah else "", x))
    for i, (a, art, n) in enumerate(zahlen):
        if art != "netto" or len(zahlen) < i + 3:
            continue
        (_, art2, s), (z, art3, b) = zahlen[i + 1], zahlen[i + 2]
        if (art2, art3) != ("steuer", "brutto") or _MEHR_IM_SPIEL.search(glatt[a:z]):
            continue
        zeige = lambda x: f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")  # noqa: E731
        if n > 0 and s > n * HOECHSTER_STEUERSATZ + D("0.06"):
            return [f"Umsatzsteuer {zeige(s)} auf netto {zeige(n)} ist höher als jeder Steuersatz, vermutlich steht dort der Bruttobetrag. Rechne Steuer und Brutto aus demselben Netto."]
        if abs(n + s - b) > D("0.06"):
            return [f"Netto {zeige(n)} und Umsatzsteuer {zeige(s)} ergeben {zeige(n + s)}, die Antwort nennt brutto {zeige(b)}. Rechne Steuer und Brutto aus demselben Netto."]
    return []


def beanstande(text: str, lauf) -> list[str]:
    return selbstwiderspruch(text) + steuerprobe(text) + _gegen_befunde(text, lauf)


def _gegen_befunde(text: str, lauf) -> list[str]:
    if not N.AKTUELL.get():
        return falsches_etikett(text, lauf) if N.BELEGSUMMEN.get() else []
    return (uebergangen(text, lauf) or betroffene_betraege(text, lauf) or falsches_etikett(text, lauf)) + widersprueche(text, lauf) + zu_unrecht_beanstandet(text, lauf)
