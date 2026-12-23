"""Der Entwurf statt der Ablehnung (Entscheid des Eigentümers, 23.12.2026): Findet der Kern nach zwei Versuchen noch Angaben, die in keiner Quelle stehen, bekam die Person bisher gar nichts, auch wenn der Text
sonst fertig war. Jetzt sieht sie ihn, und jede ungeprüfte Angabe steht in einer Klammer, die sie vor dem Verwenden selbst auflösen muss: „fällig am [nicht geprüft: 29.12.2026]“.

Angehalten wird weiter:
  - ein Schreiben mit einem ungeprüften Geldbetrag;
  - alles, von dem das Programm weiß, dass es falsch ist (antwortpruefung), und jede andere Beanstandung als eine fehlende Quelle;
  - eine Auskunft zu Recht, Steuern und gesetzlichen Fristen (quellenpflicht).
Die Klammer schützt auch das weitere Gespräch: Was darin steht, gilt in der nächsten Frage nicht als Quelle (verify.ohne_ungeprueftes)."""

from __future__ import annotations

import copy
import re
from decimal import Decimal

from . import angaben as A
from . import antwortpruefung as P
from . import quellenpflicht as QP
from . import termine
from . import verify as V
from . import zahlformat as Z

OHNE_QUELLE = ("Angaben ohne Quelle:", "Das ist eine Rechnung mit Zahlen der Anfrage", "Der Text nennt Zahlen, die nicht in der Anfrage stehen")
_UMSTAND = re.compile(r"^Von „([^“]+)“ steht nichts im Auftrag")
FORM = ("Anrede", "Ein Brief", "Für die Datei", "Der Text lässt Angaben", "Der Dateiname")  # die zeigt der Kern auch ohne Klammer
HOECHSTENS = 12  # mehr Klammern liest niemand mehr nach
SCHLUSS = "Was in eckigen Klammern als „nicht geprüft“ markiert ist, steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte es nicht nachrechnen. Bitte prüfen Sie es, bevor Sie den Text verwenden."
SCHLUSS_UMSTAND = "Was als „steht nicht im Auftrag“ markiert ist, hat die KI ergänzt. Bitte streichen Sie es, wenn es nicht stimmt."
ANGEHALTEN = "Das Schreiben zeige ich nicht: Ein Geldbetrag darin steht weder in Ihrer Frage noch in Ihren Dateien, und das Programm konnte ihn nicht nachrechnen. Nennen Sie mir den richtigen Betrag, dann schreibe ich es fertig."
_WAEHRUNG = r"(?:€|(?:euro?|chf|franken|rappen|cent)\b|fr\.)"
_EINHEIT = re.compile(rf"\s?(?:{_WAEHRUNG}|%|prozent\b)", re.I)
_MIT_EINHEIT = re.compile(rf"\s?(?:{_WAEHRUNG}|%|(?:prozent|uhr|tage?n?|wochen?|monate?n?|jahre?n?|stunden?|std|minuten?|stück|personen|mal|km|kg|liter|quadratmeter|m²|raten?)\b)|\s?(?:–|-|bis|und|oder)\s?\d{{1,2}}(?:[:.]\d{{2}})?\s?uhr\b", re.I)


def _einstellig(text: str, lauf) -> set[Decimal]:
    """Die Prüfung sieht einstellige Zahlen nicht an (Aufzählungen, „zwei Punkte“). In einem Entwurf zählt eine mit Einheit wie jede andere: „zwischen 9 und 11 Uhr“, „binnen 5 Tagen“."""
    quelle = V.ohne_ungeprueftes(f"{lauf.kontext}\n{lauf.anfrage}\n{lauf.daten}")
    bekannt = set(Z.zahlen(f"{quelle}\n{A.zahlwoerter(quelle)}"))
    return {w for m in Z.ZAHL.finditer(text) if (w := Z.parse(m.group(0))) is not None and len(m.group(0)) == 1 and w not in bekannt and _MIT_EINHEIT.match(text[m.end():])}


def merke(text: str, lauf) -> None:
    """Der Text, den der Kern gerade prüft, und was darin ohne Quelle ist; geht mit den Messwerten des Laufs an den Aufrufer. Der Kern selbst gibt nur die Beanstandungen zurück."""
    if (zeiten := getattr(lauf, "zeiten", None)) is None:
        return
    probe = copy.copy(lauf)  # das Nachrechnen vermerkt im Lauf, was es benutzt hat: hier nur zur Probe
    probe.prozente, probe.genutzt = list(lauf.prozente), set(lauf.genutzt)
    zahlen, tage = V.fraglich(text, probe)
    if zahlen or tage:
        zahlen |= _einstellig(V.UNGEPRUEFT.sub(" ", text), lauf)
    zeiten["entwurf"] = {"text": text, "zahlen": [str(x) for x in sorted(zahlen)], "tage": sorted(tage)}


def _stellen(text: str, zahlen: set[Decimal], tage: set[str], heute: str) -> tuple[list[tuple[int, int]], bool]:
    """Wo die fraglichen Angaben stehen, und ob jede gefunden wurde."""
    frei = [(m.start(), m.end()) for m in V.UNGEPRUEFT.finditer(text)]
    aus, offen_z, offen_t = [], set(zahlen), set(tage)
    alle_tage = termine.tage_im_text(text, heute)
    for d, von, bis in alle_tage:
        ohne_jahr = set() if V._dates(text[von:bis]) else {x for x in Z.zahlen(text[von:bis]) if x in zahlen}  # „29.12.“ liest die Prüfung als zwei Zahlen
        if (d.isoformat() in tage or ohne_jahr) and not any(a <= von < b for a, b in frei):
            aus.append((von, bis))
            offen_t.discard(d.isoformat())
            offen_z -= ohne_jahr
    for m in Z.ZAHL.finditer(text):
        wert = Z.parse(m.group(0))
        if wert is None or wert not in zahlen or any(a <= m.start() < b for a, b in [*frei, *((v, b) for _, v, b in alle_tage)]):
            continue
        if len(m.group(0)) == 1 and not _MIT_EINHEIT.match(text[m.end():]):  # die Nummer einer Aufzählung
            continue
        bis = m.end() + (e.end() if (e := _EINHEIT.match(text[m.end():])) else 0)
        von = m.start() - (len(v.group(0)) if (v := re.search(rf"{_WAEHRUNG}\s?$", text[:m.start()], re.I)) else 0)
        aus.append((von, bis))
        offen_z.discard(wert)
    return sorted(aus), not (offen_z or offen_t)


def _geld(text: str, von: int, bis: int) -> bool:
    """Ist die Zahl ein Geldbetrag? Im Zweifel ja: ein Betrag mit zwei Nachkommastellen, eine Währung in derselben Zeile oder Zelle."""
    zeile = text[text.rfind("\n", 0, von) + 1:(text.find("\n", bis) if "\n" in text[bis:] else len(text))]
    return bool(re.search(r"[.,]\d{2}(?!\d)", text[von:bis]) and not re.search(r"\d\.\d{1,2}\.", text[von:bis])) or bool(re.search(_WAEHRUNG, zeile, re.I))


def _schreiben(text: str, frage: str) -> bool:
    return bool(P._SCHREIBEN.search(frage) or P._ANREDE.search(text) or P._GRUSS.search(text))


def zeige(text: str, kern: dict, frage: str, heute: str) -> tuple[str, str] | None:
    """(was die Person sieht, „gezeigt“ oder „angehalten“) zum letzten beanstandeten Text des Kerns; None, wenn es bei seiner Auskunft bleibt."""
    entwurf = (kern.get("zeiten") or {}).get("entwurf") or {}
    roh, probleme = str(entwurf.get("text") or "").strip(), [p for p in kern.get("probleme") or [] if not p.startswith(FORM)]
    umstaende = [m[1] for p in probleme if (m := _UMSTAND.match(p))]
    if not roh or not probleme or any(not p.startswith(OHNE_QUELLE) and not _UMSTAND.match(p) for p in probleme) or re.search(r"\{[=\w]", roh) or QP.thema(frage):
        return None
    zahlen, tage = {Decimal(x) for x in entwurf.get("zahlen") or []}, set(entwurf.get("tage") or [])
    stellen, vollstaendig = _stellen(roh, zahlen, tage, heute)
    if len(probleme) > len(umstaende) and not (zahlen or tage) or not vollstaendig:  # was sich nicht markieren lässt, wird nicht gezeigt
        return None
    if _schreiben(roh, frage) and any(_geld(roh, a, b) for a, b in stellen):
        return ANGEHALTEN + (f"\n\n{text[text.index('Gerechnet habe ich'):]}" if "Gerechnet habe ich" in text else ""), "angehalten"
    worte = [(m.start(), m.end()) for u in umstaende for m in re.finditer(rf"\b{re.escape(u)}\b", roh)]
    if not stellen and not worte or len({roh[a:b] for a, b in stellen}) > HOECHSTENS:
        return None
    for a, b, art in sorted([(a, b, "nicht geprüft") for a, b in stellen] + [(a, b, "steht nicht im Auftrag") for a, b in worte], reverse=True):
        roh = f"{roh[:a]}[{art}: {roh[a:b]}]{roh[b:]}"
    return "\n\n".join([roh, *([SCHLUSS] if stellen else []), *([SCHLUSS_UMSTAND] if worte else [])]), "gezeigt"
