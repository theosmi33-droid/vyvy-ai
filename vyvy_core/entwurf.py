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

import re
from decimal import ROUND_HALF_UP, Decimal

from . import angaben as A
from . import antwortpruefung as P
from . import quellenpflicht as QP
from . import termine
from . import verify as V
from . import zahlformat as Z

OHNE_QUELLE = ("Angaben ohne Quelle:", "Das ist eine Rechnung mit Zahlen der Anfrage", "Der Text nennt Zahlen, die nicht in der Anfrage stehen")
_UMSTAND = re.compile(r"^Von „([^“]+)“ steht nichts im Auftrag")
FORM = ("Anrede mit", "Ein Brief", "Für die Datei", "Der Text lässt Angaben", "Der Dateiname")  # die zeigt der Kern auch ohne Klammer
HOECHSTENS = 12  # mehr Klammern liest niemand mehr nach
SCHLUSS = "Was in eckigen Klammern als „nicht geprüft“ markiert ist, steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte es nicht nachrechnen. Bitte prüfen Sie es, bevor Sie den Text verwenden."
SCHLUSS_UMSTAND = "Was als „steht nicht im Auftrag“ markiert ist, hat die KI ergänzt. Bitte streichen Sie es, wenn es nicht stimmt."
ANGEHALTEN = "Das Schreiben zeige ich nicht: Ein Geldbetrag darin steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte ihn nicht nachrechnen. Nennen Sie mir den richtigen Betrag, dann schreibe ich es fertig."

_WAEHRUNG = r"(?:€|(?:euro?|chf|franken|rappen|cent)\b|fr\.)"
_ANDERE_EINHEIT = r"(?:%|(?:prozent|uhr|h|tage?n?|wochen?|monate?n?|jahre?n?|stunden?|std|minuten?|min|stück|personen|mitarbeiter\w*|gäste|seiten|mal|km|kg|liter|quadratmeter|qm|m²|m|raten?|stühle|geräte|positionen)\b)"
_BIS_UHR = r"(?:\s?(?:–|-|bis|und|oder)\s?\d{1,2}(?:[:.]\d{2})?\s?uhr\b)"
_MIT_EINHEIT = re.compile(rf"\s?(?:{_WAEHRUNG}|{_ANDERE_EINHEIT})|{_BIS_UHR}", re.I)
_KEIN_GELD = re.compile(rf"\s?{_ANDERE_EINHEIT}|{_BIS_UHR}", re.I)
_STUECK = re.compile(r"(?<![\w+])(?:\+\d|0\d)[\d /()-]{5,}\d(?!\w)|(?:(?<![\d\w])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:,\d{1,2})?(?![\d\w]))|[^\s()\[\]„“\"*|;]*\d[^\s()\[\]„“\"*|;]*")
_REINE_ZAHL = re.compile(r"[+\-−–]?\d+(?:[.,'’ \u00a0\u202f]\d+)*(?:,-|\.-|,–|\.–)?")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[\dA-Z]{4}){2,7}(?: ?[\dA-Z]{1,4})?\b")
_ZELLE = re.compile(r"\$?[A-Z]{1,3}\$?\d{1,6}(?::\$?[A-Z]{1,3}\$?\d{1,6})?")
_FORMEL = re.compile(r"=[A-ZÄÖÜ][A-ZÄÖÜ.]*\([^\n]*\)")
_ZAHLWORT = r"(?:\w*(?:zwanzig|dreißig|dreissig|vierzig|fünfzig|sechzig|siebzig|achtzig|neunzig|hundert|tausend|million)\w*|zehn|elf|zwölf|\w+zehn|ein|eine[nr]?|zwei|drei|vier|fünf|sechs|sieben|acht|neun)"
_IN_WORTEN = re.compile(rf"\b{_ZAHLWORT}\s+(?:Euro|Franken|Cent|Rappen|Prozent)\b|\b(?:ersten?|zweiten?|dritten?|vierten?|fünften?|sechsten?|siebten?|achten?|neunten?|zehnten?|elften?|zwölften?|\w+zehnten?|\w+(?:zig|ßig)sten?)\s+(?:Januar|Jänner|Februar|Feber|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\b", re.I)
_SPANNE_DAVOR = re.compile(r"(?<![\d.,])\d{1,2}\.(?:\d{1,2}\.)?\s?(?:–|-|bis|und)\s?(?:zum\s+)?$")

_GRUSS = re.compile(r"(?im)^\s*(?:(?:mit\s+)?(?:\w+\s+){0,2}gr(?:ü|ue|u)(?:ß|ss)\w*|mfg|vg|lg|hochachtungsvoll)\b[^\n]{0,40}$")
_ANREDE = re.compile(r"(?i)^\s*(?:betreff\b|(?:sehr\s+geehrte|liebe|werte|hallo|guten\s+(?:tag|morgen|abend)|servus|grüezi|moin|hi)\w*\b|[^\n]{2,60},\s*(?:\n|$))")
_AUSKUNFT = re.compile(r"(?i)^\W*(?:(?:und|aber|also|ok(?:ay)?|bitte|danke|ach|nur|so)\W+)*(?:was|wie|wieviel|wann|wer|wo|welche\w*|warum|wieso|bis\s+wann|ab\s+wann|um\s+wie|stimm\w*|reicht|ist|sind|hat|haben|habe|gibt|darf|dürfen|muss|müssen|kann\s+(?:ich|man|das)|können\s+wir|"
                       r"fass\w*|zusammenfass\w*|rechne\w*|berechne\w*|prüf\w*|vergleich\w*|erklär\w*|lies|zeig\w*|nenn\w*|liste\w*|such\w*)\b")
_SACHE = r"(?:e?-?mail|brief|schreiben|nachricht|sms|angebot|offerte|rechnung|\w*erinnerung|mahnung|antwort|absage|zusage|kündigung|\w*bestätigung|entwurf|text|einladung|reklamation)"
_SCHREIBSACHE = re.compile(rf"(?i)(?<!im )(?<!dem )(?<!das )(?<!vom )(?<!diesem )(?<!unserem )\b(?:schreib|formulier|verfass|entwirf|entwerf|antworte|beantworte|erstell|aufsetz)\w*|\b(?:mach|setz|bräucht|brauch|bereite|gib)\w*\b[^.?!]{{0,80}}\b{_SACHE}\b|"
                           rf"\b(?:mail|sag|schick|send|teil|gib)(?:e|en\s+sie)?\b[^.?!]{{0,80}}\b(?:ihm|ihr|ihnen|dem|der|den|herrn?|frau|mit)\b|^\W*(?:(?:bitte|noch|und|eine?n?|kurze?|nette?|freundliche?)\s+)*{_SACHE}\s+(?:an|für)\b")
_FUER_MICH = re.compile(r"(?i)rechnen\b|zusammenfass|\bnach(?:sehen|schau)|\bprüfen\b|\berklären\b|\bübersicht\b|\büberblick\b")


def _glatt(t: str) -> str:
    return re.sub(r"(?<=\d)[:.](?=\d{2}(?!\d))", ":", re.sub(r"[\s\u00a0\u202f]+", " ", t)).casefold()


class _Quellen:
    """Alles, was der Text belegen darf: Frage, Gespräch (ohne die Klammern), Ergebnisse der Werkzeuge, Rechnungen des Programms."""

    def __init__(self, lauf) -> None:
        text = V.ohne_ungeprueftes(f"{lauf.kontext}\n{lauf.anfrage}\n{lauf.daten}")
        self.text, self.heute = _glatt(text), str(lauf.heute)
        self.zahlen = set(Z.zahlen(f"{text}\n{A.zahlwoerter(text)}"))
        for w in lauf.rechnungen.values():
            self.zahlen |= {Decimal(w).quantize(Decimal("0.01"), ROUND_HALF_UP)} | ({Decimal(w).quantize(Decimal(1), ROUND_HALF_UP)} if abs(w) >= 10 else set())
        tage = termine.tage_im_text(text, self.heute)
        self.tage = {d.isoformat() for d, _, _ in tage} | V.daten_nachgerechnet(lauf) | {self.heute}
        self.tag_und_monat, jahr = {t[5:] for t in self.tage}, int(self.heute[:4])
        self.jahre = {t[:4] for t in self.tage} | {str(jahr), str(jahr + 1)}

    def hat_wort(self, wort: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(_glatt(wort))}(?!\w)", self.text) is not None

    def hat_zahl(self, stueck: str) -> bool:
        z = re.sub(r"[,.][-–]$", "", stueck.lstrip("+-−–"))
        wert = Decimal(z) if re.fullmatch(r"\d+\.\d{1,2}", z) else Z.parse(z)  # „1384.20“ ohne Währung läse der Zahlenleser als 1384
        return wert is not None and wert in self.zahlen


def _pruefe(text: str, lauf) -> tuple[list[tuple[int, int, bool]], str]:
    """(Anfang, Ende, ist ein Geldbetrag) jeder unbelegten Angabe; dazu der Grund, aus dem der Text gar nicht gezeigt werden darf, oder leer."""
    q = _Quellen(lauf)
    belegt = [(m.start(), m.end()) for m in V.UNGEPRUEFT.finditer(text)]  # schon markiert
    if any(not q.hat_wort(m[0]) for m in _IBAN.finditer(text)):
        return [], "Bankverbindung"
    if any(not q.hat_wort(m[0]) and not ((w := Z.zahlen(A.zahlwoerter(m[0]))) and set(w) <= q.zahlen) for m in _IN_WORTEN.finditer(text)):
        return [], "Betrag oder Tag in Worten"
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
        if _ZELLE.fullmatch(stueck) or q.hat_wort(stueck) or (rein and q.hat_zahl(rein[0])):
            continue
        if rein and re.fullmatch(r"\d", stueck) and not _MIT_EINHEIT.match(danach) and "|" not in text[text.rfind("\n", 0, von) + 1:von]:  # „in 3 Punkten“, außer in einer Tabelle
            continue
        jahr = re.fullmatch(r"(?:19|20)\d\d", stueck) is not None and not re.match(rf"\s?{_WAEHRUNG}", danach, re.I)
        if jahr and stueck in q.jahre:
            continue
        geld = bool(rein) and not jahr and not _KEIN_GELD.match(danach) and "%" not in stueck and ":" not in stueck
        if e := _MIT_EINHEIT.match(danach):
            bis += 0 if re.match(_BIS_UHR, danach, re.I) else e.end()
        if (v := re.search(rf"(?<![\d,.–-])(?<![\d,.–-]\s){_WAEHRUNG}\s?$", text[:von], re.I)) and not any(a < von and v.start() < b for a, b, _ in aus):
            von = v.start()
        aus.append((von, bis, geld))
    return sorted(aus), ""


def merke(text: str, lauf) -> None:
    """Der Text, den der Kern gerade prüft, mit seinen unbelegten Stellen; geht mit den Messwerten des Laufs an den Aufrufer. Der Kern selbst gibt nur die Beanstandungen zurück."""
    if (zeiten := getattr(lauf, "zeiten", None)) is None:
        return
    stellen, sperre = _pruefe(text, lauf)
    zeiten["entwurf"] = {"text": text, "stellen": stellen, "sperre": sperre}


def ist_schreiben(text: str, frage: str) -> bool:
    """Geht der Text an jemand anderen? Nur ein klarer Auskunftswunsch der Person ohne Anrede und Gruß im Text gilt als Auskunft für sie selbst."""
    frage = frage.split("\n\n„")[0]
    return bool(_SCHREIBSACHE.search(frage) or not (_AUSKUNFT.search(frage) or _FUER_MICH.search(frage) or frage.rstrip().endswith("?")) or _ANREDE.search(text) or _GRUSS.search(text) or P._GRUSS.search(text) or P._ANREDE.search(text))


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
    if len(probleme) > len(umstaende) and not stellen or len({roh[a:b] for a, b, _ in stellen}) > HOECHSTENS:  # was sich nicht markieren lässt, wird nicht gezeigt
        return None
    if schreiben and any(geld for _, _, geld in stellen):
        return ANGEHALTEN + (f"\n\n{text[text.index('Gerechnet habe ich'):]}" if "Gerechnet habe ich" in text else ""), "angehalten"
    marken = [(a, b, "nicht geprüft") for a, b, _ in stellen]
    worte = [(m.start(), m.end(), "steht nicht im Auftrag") for u in umstaende for m in re.finditer(rf"\b{re.escape(u)}\b", roh)]
    if not (marken or worte):
        return None
    for a, b, art in sorted([*marken, *worte], reverse=True):
        roh = f"{roh[:a]}[{art}: {roh[a:b]}]{roh[b:]}"
    return "\n\n".join([roh.strip(), *([SCHLUSS] if marken else []), *([SCHLUSS_UMSTAND] if worte else [])]), "gezeigt"
