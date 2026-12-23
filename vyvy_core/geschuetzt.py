"""Geschützte Werte: Geldbeträge, die das Programm berechnet hat, setzt das Programm in den Text ein – das Modell nennt nur die Bedeutung.

Das Modell schreibt statt einer Zahl einen Platzhalter mit Bedeutung ({gesamt_brutto}, {gesamt_netto}, {steuer}, {vorher_gesamt_brutto}, {vorher_gesamt_netto}); das Programm setzt den Betrag ein, den
seine eigene Rechnung ergeben hat. Ein Wert hat Betrag, Währung, Bedeutung, Herkunft (die Rechnung), Fassung und Status (gilt oder ist durch eine Korrektur ersetzt).
Eine gültige Referenz beweist keine richtige Aussage: der fertige Text wird danach geprüft (Bedeutung im Satz, Währung, ersetzter Betrag als aktueller, unbekannte Referenz).
Texte aus Unterlagen und Werkzeugen tragen keine Platzhalter in das Modell: `entschaerfe` macht aus {name} dort ein ‹name›, ein Dokument kann keine Referenz einschleusen.
Ableitung nur aus Rechnungen dieses Laufs (Rechenlog) und dem Wortlaut der Anfrage; ohne Umsatzsteuerbezug entstehen keine Brutto-/Netto-Werte (ein Aufschlag kann auch eine Marge sein).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from . import tools as T

ROLLEN = ("gesamt_brutto", "gesamt_netto", "steuer", "vorher_gesamt_brutto", "vorher_gesamt_netto")
_KLAMMER = re.compile(r"\{(\w+)\}")
_STEUERBEZUG = re.compile(r"(?i)umsatzsteuer|mehrwertsteuer|\bmwst\b|\bust\b|\bbrutto\b|\bnetto\b")
_FRANKEN = re.compile(r"(?i)\bchf\b|franken|\bsfr\b")
_FRUEHER = re.compile(r"(?i)\b(?:vorher|zuvor|bisher\w*|ursprünglich\w*|früher\w*|frueher\w*|vorherig\w*|alt\w*|statt|anstatt|anstelle|ersetzt|korrigiert\w*|nicht\s+mehr|erste[mnrs]?\s+entwurf)\b")
_ZUSAMMEN = r"(?:(?:gesamt|rechnungs|end)?(?:betr[aä]g\w*|preis\w*|summe\w*))?"  # „Bruttobetrag“, „Nettosumme“; „Bruttolohn“ hat mit Umsatzsteuer nichts zu tun
_BEDEUTUNG_WORT = {"brutto": rf"\bbrutto{_ZUSAMMEN}\b|" + r"inklusive\s+(?:mehrwertsteuer|mwst|umsatzsteuer)|inkl\.?\s*(?:mwst|ust)", "netto": rf"\bnetto{_ZUSAMMEN}\b|" + r"ohne\s+(?:mehrwertsteuer|mwst|umsatzsteuer)|exklusive\s+(?:mehrwertsteuer|mwst)"}
_WAEHRUNG_NACH = re.compile(r"^\s*(€|eur\b|euro\b|chf\b|fr\.|franken\b)", re.I)


@dataclass(frozen=True)
class Wert:
    schluessel: str
    betrag: Decimal
    waehrung: str
    bedeutung: str  # brutto | netto | steuer
    herkunft: str
    fassung: int = 1
    gilt: bool = True


def _cent(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), ROUND_HALF_UP)


def zeige(x: Decimal) -> str:
    """Ein Geldbetrag mit zwei Nachkommastellen in deutscher Schreibweise (1.234,56)."""
    return f"{_cent(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def formen(x: Decimal) -> set[str]:
    """Die Schreibweisen eines Betrags im Text: mit Nachkommastellen und, bei ganzen Beträgen, ohne."""
    z = zeige(x)
    return {z, z[:-3]} if z.endswith(",00") else {z}


def waehrung_von(text: str) -> str:
    return "CHF" if _FRANKEN.search(text) else "EUR"


def _zahl(s: str) -> Decimal | None:
    t = str(s).strip().replace("%", "")
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?", t):
        t = t.replace(".", "")
    t = t.replace(",", ".")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


_STEUER_RECHNUNG = re.compile(r"^(.+?)\s*\*\s*\(\s*1\s*\+\s*(\d*\.?\d+)\s*\)$")
_STEUER_FAKTOR = re.compile(r"^(.+?)\s*\*\s*(1\.\d+)$")  # „Basis * 1.20“: der Faktor 1 + Satz/100 ausgeschrieben


def _ganz_geklammert(t: str) -> bool:
    """Die erste Klammer schließt erst am Ende: „(a * b)“ ja, „(a) * (b)“ nein."""
    if not (t.startswith("(") and t.endswith(")")):
        return False
    tiefe = 0
    for i, c in enumerate(t):
        tiefe += (c == "(") - (c == ")")
        if tiefe == 0 and i < len(t) - 1:
            return False
    return tiefe == 0


def netto_brutto(eintrag: list, bezug: str = "", rechnungen: dict | None = None) -> tuple[Decimal, Decimal] | None:
    """Netto und Brutto einer Rechnung des Laufs, nur wenn sie erkennbar eine Umsatzsteuerrechnung ist: eine Prozentrechnung „Aufschlag“ oder „ohne Aufschlag“, oder ein Ausdruck
    „Basis * (1 + Satz)“ mit einem Satz, der in der Anfrage steht (bei einem anderen Satz ist es keine Steuer). Die Bedeutung kommt aus der Form der Rechnung, nicht aus dem Namen, den das Modell wählt."""
    try:
        if eintrag[0] == "prozent" and len(eintrag[1]) >= 4 and eintrag[1][0] in ("aufschlag", "ohne_aufschlag"):
            basis = _zahl(eintrag[1][1])
            ergebnis = (rechnungen or {}).get(re.sub(r"\W", "", str(eintrag[1][3]).lower())) or _zahl(re.findall(r"\d[\d.]*(?:,\d+)?", str(eintrag[2]).split("=")[-1])[-1])
            if basis is None or ergebnis is None:
                return None
            return (basis, ergebnis) if eintrag[1][0] == "aufschlag" else (ergebnis, basis)
        ausdruck = str(eintrag[1][1]).strip() if eintrag[0] == "rechne" and len(eintrag[1]) >= 2 else ""
        while _ganz_geklammert(ausdruck):
            ausdruck = ausdruck[1:-1].strip()  # äußere Klammern
        faktor = _STEUER_FAKTOR.match(ausdruck)
        if eintrag[0] == "rechne" and len(eintrag[1]) >= 2 and ((m := _STEUER_RECHNUNG.match(ausdruck)) or faktor):
            m = m or faktor
            satz = (Decimal(m.group(2)) - 1) * 100 if m is faktor else Decimal(m.group(2)) * 100
            schreibweisen = (format(satz.normalize(), "f"), format(satz.normalize(), "f").replace(".", ","))  # nie „2E+1“ für 20
            if not any(re.search(rf"(?<![\d,.]){re.escape(f)}(?![\d])", bezug) for f in schreibweisen):
                return None
            netto = T.safe_eval(m.group(1), {}, T.numbers_in_text(m.group(1)))
            zahlen = re.findall(r"\d[\d.]*(?:,\d+)?", str(eintrag[2]).split("=")[-1])
            brutto = _zahl(zahlen[-1]) if zahlen else None
            return None if brutto is None else (netto, brutto)
    except (IndexError, ValueError, TypeError, InvalidOperation, ArithmeticError, SyntaxError):
        return None
    return None


def ableiten(lauf) -> dict[str, Wert]:
    """Die geschützten Werte dieses Laufs: aus der letzten Prozentrechnung mit Umsatzsteuerbezug (netto, brutto, Steuer) und den durch eine Korrektur ersetzten Beträgen (vorher_*)."""
    bezug = f"{lauf.kontext}\n{lauf.anfrage}"
    out: dict[str, Wert] = {}
    if not _STEUERBEZUG.search(bezug):
        return out
    waehr = waehrung_von(bezug)
    paar = next(((e, nb) for e in reversed(lauf.rechenlog) if e and (nb := netto_brutto(e, bezug, lauf.rechnungen)) is not None), None)
    if paar is None:
        return out
    eintrag, (netto, brutto) = paar
    herkunft = str(eintrag[2])[:120]
    fassung = 2 if getattr(lauf, "ersetzt", None) else 1
    out["gesamt_netto"] = Wert("gesamt_netto", _cent(netto), waehr, "netto", herkunft, fassung)
    out["gesamt_brutto"] = Wert("gesamt_brutto", _cent(brutto), waehr, "brutto", herkunft, fassung)
    out["steuer"] = Wert("steuer", _cent(brutto - netto), waehr, "steuer", herkunft, fassung)
    for schluessel, betrag in (getattr(lauf, "ersetzt", None) or {}).items():
        out[f"vorher_{schluessel}"] = Wert(f"vorher_{schluessel}", _cent(betrag), waehr, schluessel.split("_")[-1], "durch die Korrektur ersetzt", max(1, fassung - 1), False)
    return out


def hinweis(werte: dict[str, Wert]) -> str:
    """Eine Zeile für das Modell: welche Platzhalter es gibt und was sie bedeuten (ohne Zahl; die setzt das Programm ein)."""
    if not werte:
        return ""
    teile = []
    for w in werte.values():
        wort = {"brutto": "Gesamtbetrag brutto", "netto": "Gesamtbetrag netto", "steuer": "Umsatzsteuer"}[w.bedeutung]
        teile.append(f"{{{w.schluessel}}} = {'früherer ' if not w.gilt else ''}{wort}")
    return "Beträge für die Antwort, das Programm setzt die Zahl ein: " + "; ".join(teile) + "."


def entschaerfe(text: str) -> str:
    """Platzhalter aus Unterlagen und Werkzeugergebnissen werden nie zu Referenzen: {name} wird ‹name›."""
    return _KLAMMER.sub(lambda m: f"‹{m.group(1)}›", text or "")


def aufloesen(text: str, werte: dict[str, Wert]) -> tuple[str, list[str]]:
    """Setzt die Beträge ein. Eine Referenz, die es hier nicht gibt, bleibt stehen und wird gemeldet."""
    probleme: list[str] = []

    def ersetze(m: re.Match) -> str:
        w = werte.get(m.group(1).lower())
        if w is not None:
            return zeige(w.betrag)
        if m.group(1).lower() in ROLLEN:
            probleme.append(f"Die Referenz {{{m.group(1)}}} gibt es in dieser Rechnung nicht; verfügbar: {', '.join('{' + k + '}' for k in werte) or 'keine'}")
        return m.group(0)

    return _KLAMMER.sub(ersetze, text), probleme


def nahe_bedeutung(satz: str, m: re.Match) -> set[str]:
    """Die Bedeutungswörter (netto, brutto), die an dem Betrag m hängen: das Wort direkt dahinter (nach der Währung, bis Komma, Klammer oder nächster Zahl) und direkt davor (bis Komma oder Zahl).
    Ein Satz darf netto und brutto nennen, jeder Betrag trägt nur das Wort, das an ihm steht."""
    danach = re.split(r"[\d,;:()]", satz[m.end():], maxsplit=1)[0][:24]
    davor = re.split(r"[\d,;()]", satz[max(0, m.start() - 32):m.start()])[-1]
    nah = set()
    for rolle, muster in _BEDEUTUNG_WORT.items():
        if re.search(muster, danach + " " + davor, re.I):
            nah.add(rolle)
    return nah


def _saetze(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])(?<!\d\.)\s+|\n+", text) if s.strip()]


def _vorkommen(satz: str, betrag: Decimal) -> list[re.Match]:
    return [m for f in sorted(formen(betrag), key=len, reverse=True) for m in re.finditer(rf"(?<![\d.,]){re.escape(f)}(?![\d]|,\d)", satz)]


def repariere(text: str, ersetzt: dict[str, Decimal], neu: dict[str, Decimal], werte: dict[str, Wert]) -> tuple[str, list[str]]:
    """Ein durch die Korrektur ersetzter Betrag, der im Text als aktueller steht, wird durch den neuen Betrag ersetzt, den das PROGRAMM aus den Worten der Person gerechnet hat (`neu`, nie die letzte
    Rechnung des Modells im Lauf). Sicherheit vor Komfort: nichts wird ersetzt, wenn die Zuordnung nicht eindeutig ist: kein Programmbetrag, ein ersetzter Betrag, der zugleich ein geltender ist, eine
    eigene Rechnung des Laufs, die vom Programmbetrag abweicht, oder ein Satz, der den früheren Wert kennzeichnet („vorher“, „statt“, „ersetzt“) oder die andere Bedeutung (netto/brutto) am Betrag trägt."""
    if not ersetzt or not neu:
        return text, []
    geltend = {w.betrag for w in werte.values() if w.gilt} | set(neu.values())
    for rolle, betrag in neu.items():
        if (w := werte.get(rolle)) is not None and w.gilt and w.betrag != betrag:
            return text, []  # der Lauf hat selbst etwas anderes gerechnet: zwei geltende Beträge, kein Tausch
    getauscht: list[str] = []
    teile = re.split(r"((?<=[.!?])(?<!\d\.)\s+|\n+)", text)
    for i in range(0, len(teile), 2):
        satz = teile[i]
        if _FRUEHER.search(satz):
            continue
        for rolle, alt in ersetzt.items():
            neuer = neu.get(rolle)
            if neuer is None or alt == neuer or alt in geltend:
                continue
            bedeutung = rolle.split("_")[-1]
            gegenteil = "netto" if bedeutung == "brutto" else "brutto"
            for m in sorted(_vorkommen(satz, alt), key=lambda x: -x.start()):
                nah = nahe_bedeutung(satz, m)
                if gegenteil in nah and bedeutung not in nah:
                    continue
                satz = satz[:m.start()] + zeige(neuer) + satz[m.end():]
                getauscht.append(f"{zeige(alt)} → {zeige(neuer)}")
        teile[i] = satz
    return "".join(teile), getauscht


def pruefen(text: str, werte: dict[str, Wert], lauf) -> list[str]:
    """Der fertige Text gegen die Werte: ersetzter Betrag als aktueller, Bedeutung im Satz, Währung."""
    from . import antwortpruefung, entwurf

    if lauf is not None:
        entwurf.merke(text, lauf)
        lauf.werte = [({f for f in formen if re.fullmatch(r"\d{1,3}\.\d{3}", f)} | {f.replace(".", "") for f in formen if re.fullmatch(r"\d{1,3}\.\d{3}", f)}, tag) if re.search(r"netto|brutto", str(tag)) and any(re.fullmatch(r"\d{1,3}\.\d{3}", f) for f in formen) else (formen, tag)
                      for formen, tag in lauf.werte]  # „1.080“ ist tausendachtzig: Der Kern las auch 1,08 und 1 und fand die 1 in jedem „1.296“ wieder („ist brutto, der Satz sagt aber das Gegenteil“)
    probleme = antwortpruefung.beanstande(text, werte, lauf) if lauf is not None else []  # was das Programm darüber hinaus sicher weiß: genannte Summen und Unterschiede, erfundene Gespräche, Aufbau einer Excel-Formel
    if not werte:
        return probleme
    aktuell = {zeige(w.betrag) for w in werte.values() if w.gilt}
    for satz in _saetze(text):
        for w in werte.values():
            for m in _vorkommen(satz, w.betrag):
                if not w.gilt and zeige(w.betrag) not in aktuell and not _FRUEHER.search(satz):
                    probleme.append(f"Der Betrag {zeige(w.betrag)} ist durch die Korrektur ersetzt: nenne ihn nur als früheren Wert („{satz[:60]}“)")
                if w.gilt and w.bedeutung in _BEDEUTUNG_WORT:
                    gegenteil = "netto" if w.bedeutung == "brutto" else "brutto"
                    nah = nahe_bedeutung(satz, m)
                    if gegenteil in nah and w.bedeutung not in nah:
                        probleme.append(f"Der Betrag {zeige(w.betrag)} ist {w.bedeutung}, im Text steht {gegenteil} dabei („{satz[:60]}“)")
                nach = _WAEHRUNG_NACH.match(satz[m.end():])
                if nach:
                    gemeint = "CHF" if nach.group(1).lower() in ("chf", "fr.", "franken") else "EUR"
                    if gemeint != w.waehrung:
                        probleme.append(f"Der Betrag {zeige(w.betrag)} ist in {w.waehrung}, im Text steht {nach.group(1)}")
    return list(dict.fromkeys(probleme))
