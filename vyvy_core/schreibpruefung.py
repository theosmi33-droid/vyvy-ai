"""Drei Prüfungen für ein Schreiben aus Vorgaben, ohne Fallnummern (Eigentümer 25.12.2026): Ist es ein Schreiben mit Anrede? Antwortet es dem Richtigen, ohne dessen Sätze über sich selbst zu übernehmen? Stehen die
Zahlen und Termine der Vorgabe darin? Dazu die Schweizer Schreibweise, wo die Person sie will.

Jede Beanstandung beginnt mit „Ein Brief“ oder „Der Text lässt Angaben“: Diese zeigt der Kern auch dann, wenn zwei Korrekturen nichts geändert haben (vyvy_core/kern.py); aus einem Schreiben wird so nie eine
Ablehnung. Verdrehten Sinn findet keine dieser Prüfungen."""

from __future__ import annotations

import re

from . import antwortpruefung as A
from . import entwurf as E

_VERB = re.compile(r"(?i)\b(?:schreib\w*|formulier\w*|verfass\w*|entwirf|entwerf\w*|beantwort\w*|antwort\w*|kündige\b|setz\w*\s+\w+\s+auf|mach\s+(?:ihr|ihm|denen|mir|daraus|draus))")
_SCHREIBVERB = re.compile(r"(?i)\b(?:schreib\w*|formulier\w*|verfass\w*|entwirf|entwerf\w*|mach\s+(?:ihr|ihm|denen|mir|daraus|draus))\b")
_FRAGEWORT = re.compile(r"(?i)^\W*(?:(?:und|aber|also|ok(?:ay)?)\W+)?(?:bis\s+wann|ab\s+wann|wann|wie|was|wer|wo|wenn|warum|können|könnt\w*|dürfen|darf|kann|muss|müssen)\b")
_KEIN_SCHREIBEN = re.compile(r"(?i)\b(?:excel|formel|höflicher|kürzer|zu lang|übersetz\w*|englisch|umformulier\w*)\b")
_BRAUCHT_ANREDE = re.compile(r"(?i)\b(?:\w*mail|brief|antwort\w*|absag\w*|zusag\w*|zurück\w*|\w*mahnung|\w*erinnerung|reklamation|kündig\w*|angebot)\b")
_OHNE_ANREDE = re.compile(r"(?i)\b(?:notiz|aushang|karte|sms|liste|whatsapp|text|zeilen)\b")
_ANREDE = re.compile(r"(?i)(?:^|\n|[.:!]\s+)\W{0,3}(?:sehr\s+geehrte\w*|liebe\w*|hallo|hi\b|guten\s+(?:tag|morgen|abend)|servus|grüezi|moin|dear|werte\w*|an\s+das\s+team)")
_SCHWEIZ = re.compile(r"(?i)\bschweizer\s+(?:schreib|rechtschreib|deutsch|schreibung)\w*|\bschweizerisch\b")
_VERSCHWIEGEN = re.compile(r"(?i)\b(?:nicht|kein\w*|niemals|auf\s+(?:gar\s+)?keinen\s+fall)\b[^.!?;]{0,30}\b(?:dazu)?(?:schreib|erwähn|nenn|sag|rein)\w*[^!?;]*?(?=(?<=[a-zäöü])\.\s|[!?;]|$)|\b(?:nicht|kein\w*)\b[^.!?;]{0,40}\b(?:erwähnen|reinschreiben|nennen)\b")
_STUECKPREIS = re.compile(r"(?i)(?:\bzu\s+)?\b(?:je|à)\s+\d+(?:[.,]\d+)*\s*(?:€|euro\b|chf\b|franken\b)?")
_STEUERSATZ = re.compile(r"(?i)\d+(?:,\d+)?\s*(?:%|prozent)\s*(?:umsatzsteuer|mehrwertsteuer|mwst|ust)\b")
_STIL = re.compile(r"(?i)\b(?:max\.?|höchstens|mindestens)?\s*\d+(?:\s*(?:-|–|bis)\s*\d+)?\s*(?:sätze?n?|zeilen)\b")
_MONATE = {"jan": 1, "jän": 1, "feb": 2, "mär": 3, "apr": 4, "mai": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "okt": 10, "nov": 11, "dez": 12}
_MONAT = re.compile(r"(?i)(?<=\d\.\s)(januar|jänner|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember)")
_DATUM = re.compile(r"(?<![\d.,])(\d{1,2})\.\s?(0?[1-9]|1[0-2])(?:\.\s?(?:\d{4}|\d{2})(?!\d)|\.|(?![\d.]))")
_UHR = re.compile(r"\b([01]?\d|2[0-3])[.:]([0-5]\d)\b")
_DAUER = re.compile(r"(?i)\b(\d+(?:,5)?)\s*(min(?:uten)?|h\b|std|stunden?)\b")


def _teile(anfrage: str) -> tuple[str, str]:
    """(die Worte der Person, die mitgeschickte Nachricht)."""
    worte, _, rest = anfrage.partition("\n\n„")
    return "\n".join(z for z in worte.split("\n") if not z.startswith("(")), rest[: rest.rfind("“")] if "“" in rest else rest


def ist_auftrag(worte: str) -> bool:
    """Verlangt die Person, dass etwas geschrieben wird? Ein Schreibverb, oder eine Schreibsache ohne Frage („zusage bitte“, „freundliche Zahlungserinnerung an …“). „Wie hoch ist der Betrag im Angebot?“ ist keiner."""
    if _KEIN_SCHREIBEN.search(worte):
        return False
    if _SCHREIBVERB.search(worte):
        return True
    if worte.rstrip().endswith("?") or _FRAGEWORT.search(worte):  # „bis wann könnten wir noch gratis absagen“ und „wenn ich vor Silvester kündige, wann …“ fragen, sie verlangen nichts Geschriebenes (25.12.2026, u08, u09)
        return False
    if _VERB.search(worte) or A._ANTWORT_VERLANGT.search(worte):
        return True
    ohne_bitte = re.sub(r"(?i)\bsag\w*\s+(?:mir|uns)\b", " ", worte)  # „sag mir den richtigen Betrag“ will eine Auskunft, kein Schreiben (25.12.2026, v03)
    return bool(E._SCHREIBSACHE.search(ohne_bitte) and not worte.rstrip().endswith("?") and not re.search(r"(?i)\bwie\s+(?:hoch|viel)|^\W*(?:was|wann|wer|wo|wie)\b", worte))


def schweizer(frage: str, land: str) -> bool:
    """Nur auf ausdrücklichen Wunsch oder bei gewähltem Land CH, nie bei DE oder AT; ein Ortsname allein genügt nicht."""
    return land == "CH" or land not in ("DE", "AT") and bool(_SCHWEIZ.search(frage))


def ohne_scharfes_s(text: str, quellen: str) -> str:
    """ß zu ss; Wörter, die die Person oder ihre Unterlagen selbst mit ß schreiben (Namen), bleiben."""
    bleibt = set(re.findall(r"\w*ß\w*", quellen)) - {"Grüße", "Grüßen", "Gruß", "heißt", "außer", "schließen", "Straße"}
    return re.sub(r"\w*ß\w*", lambda m: m[0] if m[0] in bleibt else m[0].replace("ß", "ss"), text)


def _werte(t: str) -> tuple[set[tuple[int, int]], set[str]]:
    t = _MONAT.sub(lambda m: f"{_MONATE[m[1].lower()[:3]]}.", t)
    daten = {(int(m[1]), int(m[2])) for m in _DATUM.finditer(t)}
    zahlen = {z.replace(".", "").removesuffix(",00") for z in re.findall(r"\d+(?:\.\d{3})*(?:,\d+)?", _DATUM.sub(" ", t))}
    return daten, zahlen


def _minuten(t: str) -> list[int]:
    return [int(m[1]) * 60 + int(m[2]) for m in _UHR.finditer(t)]


def _wichtig(t: str) -> set[str]:
    """Was im Schreiben stehen muss: Beträge, Prozentsätze, Uhrzeiten und lange Nummern. Eine Stückzahl wie „drei Positionen“ kann auch nur Rechengröße sein."""
    geld = [next(g for g in m.groups() if g) for m in A._GELD.finditer(t)]
    uhr = [g for m in _UHR.finditer(t) for g in m.groups()] + re.findall(r"(?i)\b(\d{1,2})\s*uhr\b", t)
    rest = re.findall(r"\b\d{4,}\b", t) + re.findall(r"(\d+(?:,\d+)?)\s*(?:%|prozent)", t, re.I) + re.findall(r"\b\d{3,}(?:\.\d{3})*(?:,\d+)?\b", t)
    return {z.replace(".", "").removesuffix(",00") for z in geld + uhr + rest}


def fehlende_angaben(worte: str, text: str) -> list[str]:
    """Termine und Zahlen der Vorgabe, die im Schreiben nicht vorkommen; eine Zahl in Worten oder eine Dauer als Endzeit zählt."""
    vorgabe = _STIL.sub(" ", _VERSCHWIEGEN.sub(" ", worte))
    vorgabe = _STUECKPREIS.sub(" ", vorgabe)  # „drei Tische zu je 100 Euro“: Im Schreiben darf die Summe stehen
    if re.search(r"(?i)steuer|mwst|\bust\b", text):
        vorgabe = _STEUERSATZ.sub(" ", vorgabe)
    ziffernform = E._in_ziffern(vorgabe, ab=2)
    daten, zahlen = _werte(ziffernform)
    zahlen &= _wichtig(ziffernform)
    ganz_text = E._in_ziffern(re.sub(r"(?i)\bhalb acht\b", "19.30", re.sub(r"(?i)\bbeiden?\b", "2", text)), ab=2)
    d_text, z_text = _werte(ganz_text)
    ziffern = set(re.findall(r"\d+", ganz_text))
    ziffern |= {str(t // 60) for t in _minuten(ganz_text)}  # „um 9“ steht als „09:00 Uhr“ im Schreiben (26.12.2026: als fehlend gemeldet)
    for m in _DAUER.finditer(vorgabe):
        dauer = int(float(m[1].replace(",", ".")) * (60 if m[2].lower().startswith(("h", "st")) else 1))
        zeiten = _minuten(text)
        if any(b - a == dauer for a in zeiten for b in zeiten):
            zahlen -= {m[1].replace(",", "."), m[1]}
    if (mal := re.search(r"(?i)\b(\d+)\s*mal\b", vorgabe)) and len(d_text) >= int(mal[1]):  # „alle 2 Wochen, insgesamt 6 Mal“ ist mit sechs aufgezählten Terminen erfüllt
        zahlen -= {mal[1], *re.findall(r"(?i)\balle\s+(\d+)\s+(?:wochen|tage|monate)", vorgabe)}
    fehlt = [f"{t}.{mo}." for t, mo in sorted(daten) if (t, mo) not in d_text and not (str(t) in ziffern and str(mo) in ziffern)]
    return fehlt + [z for z in sorted(zahlen) if z not in z_text and z not in ziffern and z.split(",")[0] not in ziffern]


def _rolle(worte: str, auswahl: str, text: str) -> str:
    """Grundlage: die mitgeschickte Nachricht hat genau eine Unterschrift und die Person will ihr antworten."""
    unten = list(A._GEZEICHNET.finditer(auswahl))
    if len(unten) != 1 or not (A._ANTWORT_VERLANGT.search(worte) or re.search(r"(?i)\bantwort\w*", worte)) or A._EIGENE_NACHRICHT.search(worte) or A._WEITERGELEITET.search(auswahl):
        return ""
    absender = " ".join(unten[0][1].split())
    if A._KEINE_PERSON.search(absender):
        return ""
    kopf = " ".join(text.split("\n\n")[:3]).lower()
    name, vorname = A._nachname(absender), absender.split()[0].lower()
    if "damen und herren" in kopf and name not in kopf and vorname not in kopf:
        return f"Ein Brief an {absender}: Die Antwort geht an {absender}, von dort kam die Nachricht. Rede {absender} an"
    ihre = [_inhalt(s) for s in re.split(r"(?<=[.!?\n])\s+", auswahl) if re.search(r"(?i)\b(?:ich|mein\w*)\b", s)]
    for satz in re.split(r"(?<=[.!?\n])\s+", text):
        if re.search(r"(?i)\b(?:ich|wir|mein\w*|unser\w*)\b", satz) and not re.search(r"\b(?:Sie|Ihnen|Ihr\w*|du|dir|dich|dein\w*)\b|(?i:\b(?:nicht|kein\w*|leider)\b)", satz) and any(len(_inhalt(satz) & i) >= 2 for i in ihre):
            return f"Ein Brief an {absender}: „{satz.strip()[:80]}“ sagt für die Person, was {absender} über sich geschrieben hat. Schreibe aus Sicht der Person, die antwortet"
    return ""


def _inhalt(t: str) -> set[str]:
    return {w.lower()[:6] for w in re.findall(r"[A-Za-zÄÖÜäöüß]{5,}|\d+", t)} - {"könnte", "würde", "freund", "grüßen", "bitte", "unsere", "haben", "werden", "hiermi"}


def beanstande(text: str, lauf) -> list[str]:
    worte, auswahl = _teile(lauf.anfrage)
    if not ist_auftrag(worte) or not text.strip():
        return []
    aus = []
    rueckfrage = len(text.strip()) < 40 or "?" in text and len(text) < 300  # „Gern.“ oder „Was soll drinstehen?“ ist noch kein Schreiben und kein Fehler
    if (_BRAUCHT_ANREDE.search(worte) or A._ANTWORT_VERLANGT.search(worte)) and not _OHNE_ANREDE.search(worte) and not _ANREDE.search(text) and not rueckfrage:
        aus.append("Ein Brief braucht eine Anrede: Schreibe das Schreiben selbst, mit Anrede an die Empfängerin oder den Empfänger, statt die Vorgabe wiederzugeben oder über sie zu berichten")
    if rolle := _rolle(worte, auswahl, text):
        aus.append(rolle)
    if fehlt := fehlende_angaben(worte, text):
        aus.append("Der Text lässt Angaben aus der Vorgabe weg: " + ", ".join(f"„{f}“" for f in fehlt[:4]) + ". Nimm sie auf")
    return aus


# Sagt der Entwurf etwas zur Rechtslage? Absichtlich weit: Ein Hinweis zu viel schadet nicht, eine ungeprüfte Behauptung ohne Hinweis schon.
_RECHTSLAGE = re.compile(r"(?i)§|\bArt\.\s*\d|\b(?:gesetz\w*|rechtlich\w*|rechtens|rechtsanspruch|verjähr\w*|verzug\w*|verzugs\w*|gewährleistung\w*|widerruf\w*|verpflichtet|anspruch\w*|haft(?:en|et|ung)\w*|kündigungsfrist\w*|mahnverfahren|inkasso\w*|gericht\w*|klage|klagen|rechtsmittel\w*|kündig\w*|rücknahme\w*|(?:rück)?erstatt\w*|mindern|minderung)\b")
RECHT_UNGEPRUEFT = "Der Entwurf sagt etwas zur Rechtslage. Vyvy hat das nicht geprüft."


def rechtshinweis(text: str) -> list[str]:
    return [RECHT_UNGEPRUEFT] if _RECHTSLAGE.search(text) else []


def hinweise(text: str, frage: str, auswahl: str) -> list[str]:
    """Was der Person unter einem Schreiben gesagt wird, wenn auch nach den Korrekturen etwas fehlt."""
    if not ist_auftrag(frage) or not text.strip():
        return []
    aus = []
    if fehlt := fehlende_angaben(frage, text):
        aus.append("Bitte prüfen: Aus Ihrer Vorgabe fehlt " + ", ".join(f"„{f}“" for f in fehlt[:4]) + ".")
    if _rolle(frage, auswahl, text):
        aus.append("Bitte prüfen: Wer an wen schreibt, stimmt in diesem Entwurf möglicherweise nicht.")
    return aus
