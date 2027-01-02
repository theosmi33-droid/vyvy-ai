"""One turn of a conversation, the same in the product, the personal lab and the tests.

Why this module exists (parity finding 17.12.2026): the sequence "memory command, time and source questions, general problem solver first, established router as fallback, honest message for an unconnected
source, the conversation the solver sees next time" stood only in tools/cloud_lab.py. The product entry (`python -m vyvy_core.product chat`) called the old router alone, which solves about one task in ten
of the suite where the solver with the router behind it solves more than eight in ten: the lab measured a path the product did not run. Now both call `antworte`.

The guards stay where they were and come first on every path: the purpose check (ai_act) before the solver, the identity and authorization checks inside the guarded data tool, the confirmation of every action
by the person. This module adds no rule of its own and no model call: it decides only the ORDER of the existing paths.

Modes:
  "zentral"    – the general solver answers first; the established router answers what the solver could not (data of the person are read by the solver through the router as a tool);
  "ergaenzend" – the router answers first, the solver tries after an honest "cannot" of the router (never after a decline by a guard);
  "aus"        – the router alone (the release scope as it was).
The default of the product stands in core/produktweg.json (since 18.12.2026 "zentral", after the owner's rule and its measurement). One request kind changes the order inside "zentral": a question about
the person's OWN stored data ("Wann ist morgen mein Werkstatttermin?") goes to the router first, which looks it up, and the solver tries after an honest "cannot" (pair 09B, 18.12.2026: the solver answered
from the question without looking into the calendar, the router read it).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Callable

from . import gedaechtnis as G
from . import angaben as A
from . import antwortpruefung, bedeutung, dateien, entwurf, fremdtext, nachrechnung, startkontext, verify
from . import tools as T
from .router import Answer, Assistant

_SCHREIBT = re.compile(r"(?i)^\W*(?:bitte\s+)?(?:schreib|formulier|verfass|entwirf|entwerf|setz)\w*")  # "Schreibe eine Erinnerung an einen Kunden …" is a text to write, no reminder for the person
_EIGENE_DATEN_FRAGE = re.compile(r"(?i)\b(?:meine?[nrms]?|unsere?[nrms]?)\s+(?:\w+\s+){0,2}\w*(?:termin|kalender|aufgabe|to-?do|e-?mail|mail|postfach|nachricht|stunden|arbeitszeit|zeiterfassung|urlaub)\w*")  # compounds too: "mein Werkstatttermin", "meine Überstunden"
_FRAGE = re.compile(r"(?i)\?|^\W*(?:wann|wo|was|welche\w*|wie|wer|zeig|sag|nenn|gib|such)\b")
MODI = ("zentral", "ergaenzend", "aus")
_ZAHLUNGSPLAN = re.compile(r"(?i)\b(?:soll|sollen|muss|müssen|muessen|wird|werden|kann|können|koennen)\b[^.?!]*\b(?:bezahlt|gezahlt|überwiesen|ueberwiesen|beglichen)\s+(?:werden|sein)\b")  # beschreibt, was andere zahlen; „Überweise …“ ist der Auftrag, den Vyvy ablehnt

_WILL_TEXT = re.compile(r"(?i)\b(?:schreibe?|formuliere?|verfasse?|entwirf|antworte|beantworte)\b|\b(?:bitte|kannst|könntest|magst|würdest)\b[^.?!]*\b(?:schreiben|formulieren|verfassen|aufsetzen|antworten|beantworten)\b")
_ERINNERT_JEMANDEN = re.compile(r"(?i)\b(?:herrn?|frau|kund(?:e|en|in)|firma|ihn|ihm|ihr|sie|gmbh)\b[\s\S]*\b(?:(?:dran|daran|an\s+\w+)\s+erinnern|freundlich\s+erinnern|erinnern\s+bitte|bitte\s+erinnern)\b")  # „… wohl übersehen, bitte freundlich dran erinnern“ ist ein Schreiben an den Kunden
_WILL_AUSFUEHREN = re.compile(r"(?i)^\W*(?:bitte\s+)?(?:neue\s+)?(?:aufgabe|to-?do|notiz|notiere|merk|nicht\s+vergessen|überweis|bezahl|buch|bestell|lösch|storniere)\w*|\berinner\w*\s+(?:mich|uns)\b|\b(?:mich|uns)\s+(?:\w+\s+){0,4}erinner|\bmir\b[^.?!]*\berinnerung\b|\btrag\w*\b[^.?!]*\bein\b|\bleg\w*\b[^.?!]*\ban\b")


_ORDNET = re.compile(r"(?is)^[^:\n]{0,100}?\b(?:sortier|ordne|ordnest|ordnen|strukturier|glieder|gliedr|priorisier|gruppier|in\s+eine\s+(?:sinnvolle\s+)?(?:reihenfolge|ordnung|liste|übersicht|gliederung))\w*[^:\n]{0,80}[:\n]\s*\S")


def _ordnet_text(utterance: str) -> bool:
    """„Sortiere mir das: …“: Der mitgegebene Text soll geordnet werden. Daraus wird kein Aufgabenentwurf; vorher hielt die unscharfe Erinnerungserkennung „sortiere“ für „notiere“."""
    return bool(_ORDNET.match(utterance)) and not _WILL_AUSFUEHREN.search(utterance.split(":", 1)[0].split("\n", 1)[0])


def _will_text(utterance: str) -> bool:
    """Verlangt die Person einen Text („dem mit der ältesten bitte eine freundliche Erinnerung schreiben“, „antworte ihm, dass das geht“)? Am Satzanfang oder mittendrin; eine Aufgabe für später („Erinnere mich …“, „Aufgabe: Brief
    schreiben“) und eine Ausführung („Überweise …“) sind keiner. Nur die Worte der Person zählen, nicht die mitgeschickte Nachricht (Messung 23.12.2026: beide Aufträge kamen als „Das kann ich nicht ausführen“ zurück)."""
    worte = utterance.split("\n\n„")[0]
    return bool(_SCHREIBT.match(worte)) or (bool(_WILL_TEXT.search(worte) or _ERINNERT_JEMANDEN.search(worte)) and not _WILL_AUSFUEHREN.search(worte))


@dataclass(frozen=True)
class Regel:
    """Eine Zeile der Wegetabelle: wenn `gilt` zutrifft, ersetzt `modus` den Modus (und `nur_system` hält den Kern ganz heraus, wenn es True ist). Die erste zutreffende Zeile entscheidet."""

    name: str
    gilt: Callable[[Assistant, str, str, bool], bool]
    modus: str
    nur_system: bool = False


WEGE: tuple[Regel, ...] = (
    Regel("aufgabe_oder_ausfuehrung", lambda a, u, m, s: m != "aus" and not _will_text(u) and not _ordnet_text(u) and (bool(T.reminder_intent(u)) or T.action_intent(_ZAHLUNGSPLAN.sub(" ", u)) == "nicht_unterstuetzt"), "aus", True),  # a task to create, a note, a mail to send or an entry: the router explains honestly that it does not carry out
    Regel("werkzeug_nennt_der_wortlaut", lambda a, u, m, s: m != "aus" and not s and not _ordnet_text(u) and getattr(a, "buero_sink", None) is None and (T.fast_route(u, a.today()) or {}).get("tool") in T.TOOLS, "aus", True),  # the words alone name the tool (calendar of a day, overdue tasks, hours): the established path, no model; with office files in the conversation "Was ist überfällig?" means the list in them
    Regel("eigene_daten", lambda a, u, m, s: m == "zentral" and not s and bool(_EIGENE_DATEN_FRAGE.search(u)) and bool(_FRAGE.search(u)) and not _SCHREIBT.match(u), "ergaenzend"),  # the person's own stored data: looked up by the router first; a text to write about them stays with the solver
)


def waehle_weg(assistant: Assistant, utterance: str, modus: str, nur_system: bool) -> tuple[bool, str, str]:
    """(nur_system, modus, Name der Regel) nach der Wegetabelle; ohne Treffer bleibt alles, wie es ist (Regel leer)."""
    for r in WEGE:
        if r.gilt(assistant, utterance, modus, nur_system):
            return r.nur_system or nur_system, r.modus, r.name
    return nur_system, modus, ""

PRODUKTWEG = Path(__file__).resolve().parent.parent / "core" / "produktweg.json"


def standardweg(env=None) -> tuple[str, bool]:
    """The product's way when the caller names none: VYVY_MODUS (aus, zentral, ergaenzend), else the older switch VYVY_ALLGEMEIN (1 = zentral, 0 = aus), else core/produktweg.json. One place,
    so that the product, the lab (way S) and the partner application cannot answer with different intelligence. Returns (modus, rueckfall)."""
    env = os.environ if env is None else env
    cfg = json.loads(PRODUKTWEG.read_text(encoding="utf-8"))
    modus = env.get("VYVY_MODUS") or {"1": "zentral", "0": "aus"}.get(env.get("VYVY_ALLGEMEIN", ""), "") or cfg["standard_modus"]
    if modus not in MODI:
        raise ValueError(f"VYVY_MODUS: {', '.join(MODI)}")
    return modus, bool(cfg.get("rueckfall"))


def _korrektur(utterance: str, verlauf: list):
    """The program's own calculation of a correction, from the person's words and the conversation alone: a run whose `neu_vom_programm` holds the new amounts and whose `ersetzt` holds the replaced ones (empty when the
    message corrects nothing the program can work out)."""
    from . import kern

    bisher = [m for m in verlauf if m.get("role") in ("user", "assistant") and m.get("content")][-8:]  # what the solver saw of the conversation
    probe = kern.Lauf(utterance, "", kontext="\n".join(str(m["content"])[:800] for m in bisher))
    kern.rechenkorrektur(utterance, bisher, probe)
    return probe, bisher


def _mit_werten(rechenlog: list) -> list:
    """Dieselben Rechnungen, aber mit Zahlen statt Namen: „r3*1.19“ wird „495*1.19“. Im nächsten Zug sind die Namen vergessen; die Rechnung würde nicht mehr als Steuerrechnung erkannt, und ein älterer Betrag gälte weiter."""
    werte, aus = {}, []
    for x in rechenlog:
        if len(x) >= 3:
            args = [re.sub(r"[A-Za-z_]\w*", lambda m: werte.get(m[0].lower(), m[0]), str(a)) if i == 1 else a for i, a in enumerate(x[1])]
            x = [x[0], args, *x[2:]]
            if m := re.match(r"\s*(\w+)\s*=.*=\s*(\d[\d.]*(?:,\d+)?)\s*$|\s*(\w+)\s*=[^=]*?%\s*=\s*(\d[\d.]*(?:,\d+)?)\s*$", str(x[2])):
                werte[(m[1] or m[3]).lower()] = (m[2] or m[4]).replace(".", "").replace(",", ".")
        aus.append(x)
    return aus


def geltende_zuletzt(utterance: str, verlauf: list, rechenlog: list | None) -> list | None:
    """The calculations of a turn in the order the conversation keeps them: after a correction the calculation with the corrected figure stands last. A later request ("Schreib eine Mail dazu") takes the LAST tax
    calculation as the valid amount (kern._werte_aus_verlauf). An answer to a correction often calculates the old amount once more to compare; the old amount then stood last and was set into the letter as the new
    one, the new one as the earlier (run 51083391608, 22.12.2026: 595 instead of 446,25 Euro). Which amount is valid is decided by the program's own calculation from the person's words (kern.rechenkorrektur),
    not by the model. A tax calculation that is neither the new amount nor one the conversation already named comes from a refused attempt and is dropped (run 51328610511, 23.12.2026: 684*1.19 stood in the next letter
    as the earlier total). Without such a calculation nothing changes."""
    if not rechenlog:
        return rechenlog
    from . import geschuetzt

    rechenlog = _mit_werten(rechenlog)
    probe, bisher = _korrektur(utterance, verlauf)
    bezug = "\n".join([*(str(m["content"])[:800] for m in bisher), utterance])

    def brutto(x: list, lauf=None):
        nb = geschuetzt.netto_brutto(x, bezug, lauf.rechnungen if lauf else None) if x and len(x) >= 3 else None
        return nb and nb[1].quantize(Decimal("0.01"), ROUND_HALF_UP)

    neu = next((b for x in reversed(probe.rechenlog) if (b := brutto(x, probe)) is not None), None) if _reine_korrektur(utterance, verlauf) else None
    frueher = T.numbers_in_text("\n".join(z for m in bisher for z in (str(m["content"]), *(str(x[2]) for x in m.get("rechenlog") or [] if len(x) > 2))))  # auch das Ergebnis einer Rechnung mit benannter Größe („aufschlag von netto_summe“)
    if neu is None:  # Was gilt, weiß nur das Modell. Rechnete es genau einen neuen Betrag, ist es dieser; bei zweien (Alpha und Beta) oder keinem gilt keiner als geschützt
        if len(neue := {b for x in rechenlog if (b := brutto(x)) is not None and b not in frueher}) != 1:
            return [x for x in rechenlog if brutto(x) is None]
        neu = neue.pop()
    alte = [x for x in rechenlog if (b := brutto(x)) != neu and (b is None or b in frueher)]
    return alte + ([x for x in rechenlog if brutto(x) == neu] or [x for x in probe.rechenlog if brutto(x, probe) == neu][-1:])


_ZAHL = r"(?:\d[\d.,'’]*|" + "|".join(sorted(A.ZAHLWORT, key=len, reverse=True)) + r")"
_FUELL = r"(?:(?:doch|nur|jetzt|nun|eigentlich|insgesamt|noch)\s+)*"
_VORAB = r"(?:(?:korrektur|nein|sorry|moment|halt|stopp?|ach|oh|entschuldigung|ich\s+hab(?:e)?\s+mich\s+(?:vertan|verrechnet|geirrt|verschrieben)|das\s+stimmt\s+nicht)[\s,.:;!–-]+)*"
_WERT = rf"{_ZAHL}\s*(?:(?P<einheit>€|%|(?:euro?|chf|franken|prozent)\b)(?:\s+(?:netto|brutto))?|(?P<nomen>[A-ZÄÖÜa-zäöüß]{{3,}}))?"
_REINE_KORREKTUR = re.compile(rf"(?i)^\W*{_VORAB}(?:es\s+(?:sind|waren|ist|war|wären)\s+{_FUELL}(?:nicht\s+{_ZAHL}\s*,?\s*sondern\s+{_FUELL})?|(?:und\s+)?(?:bei|mit)\s+{_FUELL}){_WERT}(?:\s+statt\s+{_ZAHL})?\s*[.!?]*\s*$")

_EINE_SACHE = re.compile(rf"(?i)^\W*{_VORAB}(?:die|der|das|meine?|unsere?)\s+(?P<sache>[A-ZÄÖÜa-zäöüß]{{3,}})\s+(?:war|waren|ist|sind|dauerte|hat|beträgt|betrug)\s+{_FUELL}{_ZAHL}\s*(?:€|%|[A-Za-zÄÖÜäöüß]{{2,}})?(?:\s+(?:gedauert|lang|netto|brutto))?\s*[.!]*\s*$")  # „Korrektur: die Pause hat 50 Minuten gedauert“


def _reine_korrektur(utterance: str, verlauf: list | None = None) -> bool:
    """Ersetzt die Nachricht genau eine Zahl und sagt sonst nichts („Korrektur: es sind nur sechs Positionen“, „Und bei zwei Stück?“)? Der ganze Satz muss diese Form haben, und ein Hauptwort muss die Person schon früher mit einer
    Zahl genannt haben. „Zwei Positionen kommen dazu“, „… sind falsch“, „50 Euro Rabatt“ oder „mit 20 Euro Versand“ sind keine: Der Kern läse auch dort „es sind zwei“ und rechnete neu."""
    if (sache := _EINE_SACHE.match(utterance)) and verlauf is not None:  # die Sache selbst muss früher mit einer Zahl genannt sein („mit 35 Minuten Pause“); rechnen kann es der Kern (kern._wertkorrektur) nur dann
        return any(re.search(rf"(?i){_ZAHL}[^.?!\n]{{0,25}}\b{re.escape(sache['sache'])}|\b{re.escape(sache['sache'])}\b[^.?!\n]{{0,25}}{_ZAHL}", str(x.get("content") or "")) for x in verlauf if x.get("role") == "user")
    if (m := _REINE_KORREKTUR.match(utterance)) is None:
        return False
    if (nomen := (m["nomen"] or "").lower()) and verlauf is not None:
        stamm = re.sub(r"(?:en|e|n|s)$", "", nomen)
        return any(re.search(rf"(?i)(?<![\w.,]){_ZAHL}\s+(?:\w+\s+)?{re.escape(stamm)}", str(x.get("content") or "")) for x in verlauf if x.get("role") == "user")
    return True


def _korrektur_vom_programm(a: Answer, utterance: str, verlauf: list) -> Answer:
    """The solver found no checked answer to a correction ("es sind sechs Positionen") that the program had worked out itself: the person gets the program's figures instead of a list of the attempts. Not for a text to write."""
    if a.status != "partial" or antwortpruefung._SCHREIBEN.search(utterance) or not _reine_korrektur(utterance, verlauf) or not any(m.get("rechenlog") for m in verlauf):
        return a
    neu, alt = (p := _korrektur(utterance, verlauf)[0]).neu_vom_programm, p.ersetzt
    if not {"gesamt_netto", "gesamt_brutto"} <= set(neu):
        return a
    from . import geschuetzt

    zeige, w = antwortpruefung._zeige, "Franken" if geschuetzt.waehrung_von(f"{p.kontext}\n{utterance}") == "CHF" else "Euro"
    a.text = (f"Neu gerechnet vom Programm: netto {zeige(neu['gesamt_netto'])} {w}, Umsatzsteuer {zeige(neu['gesamt_brutto'] - neu['gesamt_netto'])} {w}, brutto {zeige(neu['gesamt_brutto'])} {w}."
              + (f" Vorher waren es netto {zeige(alt['gesamt_netto'])} {w} und brutto {zeige(alt['gesamt_brutto'])} {w}." if {"gesamt_netto", "gesamt_brutto"} <= set(alt) else ""))
    a.status, a.trace["vom_programm"] = "answered", True
    return a


_NENNT_ZAHL = re.compile(rf"(?i)(?<!\w){_ZAHL}(?!\w)")


def _betraege_nach_dem_zug(utterance: str, verlauf: list, rechenlog: list | None, geschuetzt_war: bool) -> list | None:
    """Welche Rechnungen das nächste Schreiben als „geltenden Betrag“ bekommt. Die früheren gelten nur weiter, wenn der Zug nichts Neues gerechnet hat und die Person keine neue Zahl nennt (ein Schreiben darüber zählt nicht als
    neue Zahl), oder wenn sie genau eine ersetzt und das Programm das nachgerechnet hat. Sonst bleiben sie nur als Text im Gespräch: Durchsicht 23.12.2026, das Angebot für Frau Sommer stand im Brief an Herrn Beck."""
    bekannt = {str(x[2]) for m in verlauf for x in m.get("rechenlog") or [] if len(x) > 2}
    neues = [x for x in rechenlog or [] if len(x) > 2 and str(x[2]) not in bekannt]
    if geschuetzt_war or not (neues or _nennt_neues(utterance)):
        return geltende_zuletzt(utterance, verlauf, rechenlog) if geschuetzt_war else rechenlog
    aus = geltende_zuletzt(utterance, verlauf, rechenlog)
    for m in verlauf:
        if m.get("rechenlog"):
            m["rechenlog"] = [["frueher", [], str(x[2])] for x in m["rechenlog"] if len(x) > 2]  # „Und was war es vorher?“ findet sie weiter, als Betrag gelten sie nicht
    return aus


def _unklare_korrektur(utterance: str, verlauf: list) -> bool:
    return any(m.get("rechenlog") for m in verlauf) and not _reine_korrektur(utterance, verlauf) and bool(_korrektur(utterance, verlauf)[0].rechenlog)


_AENDERT = re.compile(r"(?i)\bohne\s+(?:umsatzsteuer|mehrwertsteuer|mwst|ust|steuer)|\bkleinunternehmer|\bsteuerfrei|\bermäßigt|\bhalbier|\bverdoppel|\bhälfte|\bfür\s+die\s+schweiz|\b(?:in|nach|für)\s+(?:der\s+|die\s+)?(?:schweiz|österreich|deutschland)\b|\brabatt|\bnachlass|\bgratis|\bkostenlos|\bzusätzlich|\bweitere|\bweniger|\bstatt\b|\bdoch\s+(?:nur|kein|mehr|ohne)|\bohne\s+(?!anrede|gruß|betreff|namen|floskel|weitere)[a-zäöüß]{3,}|\b(?:höheren?|niedrigeren?|anderen?)\s+\w*satz|\bvergiss|\bentfäll|\bentfallen|\bstreich|\bgestrichen|\bweglassen|\blass\w*\b[^.?!]*\b(?:weg|raus)\b|\b(?:mit|nach|zu)\s+(?:dem|den|der)?\s*(?:schweizer|österreichisch\w*|deutsch\w*|ermäßigt\w*)\s+\w*(?:satz|steuer)|\bsteuersatz|\breduzier|\berhöh|\bgünstiger|\bteurer|\bbilliger|\bfalsch|\bstimm\w*\s+nicht|\babzüglich|\bzuzüglich|\bverlänger|\bverkürz|\bänder(?:e|t|n)\b|\bneues\s+angebot|\bdoppelt|\bfäll(?:t|en)\b[^.?!]*\bweg\b|\bdazu\s*[.!?]?$|\bkomm(?:t|en)\b[^.?!]*\bdazu\b")
_KEIN_WERT = re.compile(rf"(?i)\b{_ZAHL}\s+(?:tage?n?|wochen?|monate?n?|uhr|sätze\w*|zeilen|absätze\w*|punkte\w*|stichpunkte\w*)\b|\b\d{{1,2}}\.\s?\d{{1,2}}\.(?:\s?\d{{2,4}})?|\b\d{{1,2}}[:.]\d{{2}}\s*uhr|\beine?[nrms]?\b")


def _nennt_neues(utterance: str) -> bool:
    """Nennt die Nachricht eine Zahl, die kein Tag, keine Frist und kein „eine Mail“ ist, oder ändert sie die Rechnung ohne Zahl („ohne Umsatzsteuer“, „halbier das“)? Dann gelten die früheren Beträge nicht einfach weiter."""
    rest = utterance if re.search(r"(?i)\bkoste|\bwie\s+viel|\bwas\s+macht", utterance) else _KEIN_WERT.sub(" ", utterance)  # „Was kostet das bei zwei Monaten?“
    return bool(_AENDERT.search(utterance) or _NENNT_ZAHL.search(rest))


def _fuer_den_kern(utterance: str, verlauf: list) -> list:
    """Das Gespräch, wie der Kern es liest: ohne die Werte in den Klammern „[nicht geprüft: …]“ (er nähme sie sonst als Quelle, sobald das Modell sie einmal durch den Rechner schickt) und ohne die früheren Rechnungen, wenn die
    Nachricht mehr ändert als eine Zahl. „Mach daraus eine Word-Datei“ schreibt die vorige Antwort dagegen genau so, wie sie dastand."""
    if dateien.umwandlung(utterance, verlauf):
        return verlauf
    unklar = _unklare_korrektur(utterance, verlauf) or (_nennt_neues(utterance) and bool(antwortpruefung._SCHREIBEN.search(utterance)))  # „Schreib Herrn Beck ein Angebot über drei Tische“: Das Angebot davor geht es nichts an
    return [{**{k: v for k, v in m.items() if not (unklar and k == "rechenlog")}, "content": verify.ohne_ungeprueftes(str(m.get("content") or ""))} for m in verlauf]


def _entwurf_statt_ablehnung(a: Answer, utterance: str) -> Answer:
    """Fand der Kern keine geprüfte Antwort, sieht die Person seinen letzten Text mit markierten Stellen (vyvy_core/entwurf.py); der Status bleibt „partial“."""
    kern = a.trace.get("kern") or {}
    gezeigt = entwurf.zeige(a.text, kern, utterance, a.trace.get("rechtsquellen")) if a.status == "partial" and not (a.trace.get("abgeschnitten") or a.trace.get("zu_lang")) else None
    if gezeigt is None and a.status == "answered" and (brief := entwurf.markiere_brief(a.text, kern, utterance, bool(a.trace.get("dateien")))):
        gezeigt, a.status = (brief, "gezeigt"), "partial"
    if gezeigt is None and a.status == "answered" and (markiert := entwurf.markiere_modell_tage(a.text, kern)):
        gezeigt, a.status = (markiert, "gezeigt"), "partial"
    offen = (kern.get("zeiten") or {}).pop("entwurf", None) or {}
    a.trace["unbelegt"] = offen.get("unbelegt") or []
    if gezeigt is not None:
        a.text, a.trace["entwurf"] = gezeigt
        a.status = "answered" if gezeigt[1] == "belegt" else a.status
    return a


_GRUENDE = re.compile(r"(?<=Dazu habe ich keine geprüfte Antwort\.) Nicht belegt: ([^\n]*?)\.(?=\s|$)")
_ANWEISUNG = re.compile(r"(?:Nenne?|Sage?|Schreibe?|Rechne|Frage?|Verwende|Übernimm|Lass|Erkläre?|Antworte|Prüfe?|Erwähne)\b(?!\w)")


def ohne_anweisung(text: str) -> str:
    """Der Kern nennt die Gründe seiner Prüfung; manche sind Sätze an das Modell („Nenne die vom Programm gerechnete Arbeitszeit ohne Pause“). Die Person sieht nur, was ein Grund ist."""
    def nur_gruende(m: re.Match) -> str:
        gruende = [g for g in m[1].split("; ") if not _ANWEISUNG.match(g) and len(g) < 60]  # der Kern schneidet bei 60 Zeichen ab: ein halber Satz sagt nichts
        return f" Nicht belegt: {'; '.join(gruende)}." if gruende else ""

    return _GRUENDE.sub(nur_gruende, text)


def antworte(assistant: Assistant, who, utterance: str, catalog: dict, *, modus: str | None = None, web: bool = False, gedaechtnis=None, lernen: bool = False, nativ: bool = False, abbruch=None,
             verlauf: list | None = None, melde=None, frist: float | None = None, fehlende_quelle: Callable[[str], str] | None = None, rueckfall: bool | None = None, start: dict | None = None, auswahl: str = "") -> Answer:
    """The answer to one utterance. `verlauf` is the list of the conversation the solver reads next time (the caller keeps it; this function appends the turn); `gedaechtnis` the person's memory (used only with
    `lernen`, the person's consent); `rueckfall=True` lets the router answer behind a solver that found no checked answer (off by default: measured 17.12.2026, it added no solved task and sometimes a confident wrong one, e.g. the sum of a whole column for one department); `fehlende_quelle(tool)` names a source that is not connected ("Ein Kalender"), so that "no appointments" is never said about a calendar that does not exist."""
    if modus is None or rueckfall is None:  # the product's standard way (core/produktweg.json, VYVY_MODUS)
        std_modus, std_rueckfall = standardweg()
        modus = std_modus if modus is None else modus
        rueckfall = std_rueckfall if rueckfall is None else rueckfall
    if modus not in MODI:
        raise ValueError(f"Modus: {', '.join(MODI)}")
    verlauf = verlauf if verlauf is not None else []
    nachrechnung.merke([], [])  # was im letzten Zug nachgerechnet wurde, gilt für diesen nicht
    utterance = verify.ohne_ungeprueftes(utterance)  # eine zurückkopierte Klammer ist keine Bestätigung: Wer den Wert bestätigt, schreibt ihn ohne sie
    eingefuegt = ""
    if (auswahl := verify.ohne_ungeprueftes(auswahl or "").strip()):  # the text the person marked in the application: the object of the task, handed over as such (never as a file of the person's documents; contract 1b)
        kombi = re.sub(r"[:\n]+", " ", utterance).strip() + "\n" + auswahl
        if T.text_edit_request(kombi) is not None:  # an editing instruction (reword, shorten, translate, tone, address, summarise): the established path with a data block, kept facts and the original shown on failure
            utterance, modus = kombi, "aus"
        else:
            rolle, frage = antwortpruefung.rollenzeile(utterance, auswahl), utterance
            eingefuegt = auswahl
            utterance = f"{utterance}\n\n{rolle}\n\n„{auswahl}“" if rolle else f"{utterance}\n\n„{auswahl}“"  # als Teil der Frage bleibt die Zeile im Gespräch, auch für „halt, doch nicht absagen“
            befunde = nachrechnung.pruefe("mitgeschickter Text", auswahl)
            nachrechnung.merke(befunde, [auswahl])
            if befunde:  # eine eingefügte Rechnung oder Tabelle wird nachgerechnet wie eine hochgeladene
                utterance += "".join(f"\n({z})" for z in nachrechnung.zeilen(frage, befunde))
            utterance += "".join(f"\n({z})" for z in bedeutung.zeugniszeilen(auswahl, frage))
    elif rolle := antwortpruefung.rolle_gilt_weiter(utterance, verlauf):  # „halt, doch nicht absagen“: Wer an wen schreibt, steht wieder direkt an der Frage
        utterance = f"{utterance}\n\n{rolle}"
    fremdtext.EINGEFUEGT.set(tuple(dict.fromkeys(t for t in (*(m.get("eingefuegt") for m in verlauf), eingefuegt) if t)))  # erreicht das Modell als Block, nicht als Zitat
    if not assistant.user_turns and (frueher := [str(m["content"]) for m in verlauf if m.get("role") == "user"]):  # the purpose check reads the person's earlier words ("Wer von ihnen ist am geeignetsten?" after
        assistant.user_turns = frueher[-6:]  # three applicants): a new assistant per call (product) knows them only from the conversation (18.12.2026: refused by the router path, answered by the core)
    vorher = list(assistant.user_turns)
    befehl = G.befehl(gedaechtnis, who, utterance, lernen) if gedaechtnis is not None else None  # deterministic control of the memory, no model
    nur_system = befehl is not None or T.system_question(utterance) in ("clock", "source")  # date, time and the origin of the last answer need no model
    nur_system, modus, regel = waehle_weg(assistant, utterance, modus, nur_system)
    erinnerung = startkontext.zusammenfuehren(start, gedaechtnis.erinnere(who, utterance) if (gedaechtnis is not None and lernen) else None, utterance)  # the prepared session context (host, first start) and, with consent, the memory
    z, versucht = None, False
    entwurf.NUR_NEUES.set(_nennt_neues(utterance) and any(m.get("rechenlog") for m in verlauf))
    entwurf.UNBELEGT.set(frozenset(Decimal(w) for m in verlauf for w in m.get("unbelegt") or []))
    if modus == "zentral" and not nur_system:
        z = assistant.kern(who, utterance, catalog, web, erinnerung, True, nativ, abbruch, _fuer_den_kern(utterance, verlauf), melde, frist=frist)
        versucht = z is not None
    if z is not None and z.status == "answered":
        a, tool = z, "kern"
    elif z is not None and not rueckfall:  # the solver ran and found no checked answer: what it found is the answer, the router does not run behind it (a measurement: does the fallback add anything?)
        a, tool = z, "kern"
    else:
        a = Answer("answered", befehl, trace={"route": {"tool": "none"}, "tool": "gedaechtnis"}) if befehl is not None else assistant.ask(who, utterance, catalog)
        tool = (a.trace.get("route") or {}).get("tool") or a.trace.get("tool") or ""
    fehlt = fehlende_quelle(tool) if fehlende_quelle else ""
    if modus != "aus" and not nur_system and (fehlt or assistant.kern_allowed(a)) and not assistant.guard_declined(a):  # what the established path cannot, never after a decline by a guard
        if fehlt:
            assistant.history = assistant.history[:-1]
        k = z if z is not None else assistant.kern(who, utterance, catalog, web, erinnerung, False, nativ, abbruch, _fuer_den_kern(utterance, verlauf), frist=frist)  # a solver that already ran is used, never run twice
        versucht = versucht or k is not None
        if k is not None and (k.status == "answered" or a.status == "abstained"):  # a checked answer; or what was found and why not more instead of a standard "no data"
            a, fehlt = k, ""
    if fehlt:
        assistant.history = assistant.history[:-1]  # the answer of the engine is not what the person sees: it must not become the "last answer" of a follow-up
        a = Answer("abstained", f"{fehlt} ist nicht verbunden, deshalb kann ich dazu nichts sagen.", trace={"route": {"tool": "none"}, "unconnected": fehlt})
    if a.trace.get("tool") == "kern":
        a = _entwurf_statt_ablehnung(_korrektur_vom_programm(a, utterance, verlauf), utterance)
        a.text = ohne_anweisung(a.text)
    if assistant.user_turns == vorher:  # the router did not run (the core answered, a memory command, the clock): the turn still counts for the next purpose check
        assistant.user_turns = (assistant.user_turns + [utterance])[-6:]
    rechenlog = (a.trace.get("kern") or {}).get("rechenlog") if a.trace.get("tool") == "kern" else None  # the calculations of this answer: a correction of one figure repeats them (kern.rechenkorrektur)
    rein = _reine_korrektur(utterance, verlauf) and bool(_korrektur(utterance, verlauf)[0].rechenlog)  # das Programm hat die frühere Rechnung mit der neuen Zahl wiederholt
    rechenlog = _betraege_nach_dem_zug(utterance, verlauf, rechenlog, rein)
    verlauf.extend([{"role": "user", "content": utterance, **({"eingefuegt": eingefuegt} if eingefuegt else {})}, {"role": "assistant", "content": a.text, **({"unbelegt": u} if (u := a.trace.pop("unbelegt", None)) else {}), **({"rechenlog": rechenlog} if rechenlog else {})}])  # the whole answer: "Mach daraus eine Word-Datei" writes it; the solver itself gives the model only the first 800 characters
    a.trace["kern_versucht"] = versucht
    a.trace["modus"] = modus
    a.trace["weg_regel"] = regel
    return a
