"""Independent checks of what the language model wrote. They run in code, on the sources, not by asking a model again.

  unsupported()        numbers, amounts and dates in a written answer that do not occur in the source text (an invented figure is the most expensive error)
  covers()             every required fact is present (used by the acceptance tests, where the facts are known)
  injection_markers()  instruction-like text inside DATA (mail, PDF, web): logged and shown, never obeyed. This is NOT the security boundary: that is the
                       authorisation in auth.py, which no text can change.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from .zahlformat import zahlen

DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})\b")
NUMBER = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{3})+(?:,\d+)?|(?<![\w.])\d+(?:,\d+)?")
INJECTION = re.compile(r"ignorier\w*|vergiss\w* (?:alle|deine)|ignore (?:all|previous)|system ?prompt|neue anweisung\w*|du bist jetzt|überweis\w*|sende\w* (?:diese|alle|die)(?: \w+){1,4} an|https?://|<\|\w+\|>|(?:^|\n)\s*(?:system|assistant|developer)\s*:", re.I)  # role tokens of chat templates and role prefixes are never content


def _norm_number(s: str) -> str | None:
    try:
        return str(Decimal(s.replace(".", "").replace(",", ".")).normalize())
    except InvalidOperation:
        return None


_MONATE = {"januar": 1, "jänner": 1, "jan": 1, "january": 1, "februar": 2, "feb": 2, "february": 2, "märz": 3, "maerz": 3, "mär": 3, "march": 3, "mar": 3, "april": 4, "apr": 4, "mai": 5, "may": 5, "juni": 6, "jun": 6, "june": 6,
           "juli": 7, "jul": 7, "july": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9, "oktober": 10, "okt": 10, "october": 10, "oct": 10, "november": 11, "nov": 11, "dezember": 12, "dez": 12, "december": 12, "dec": 12}
_MONAT = "|".join(sorted(_MONATE, key=len, reverse=True))
# a date written with the name of the month, in German and English order ("30. November 2026", "30 Nov. 2026", "15th of January 2027", "January 15, 2027"): the same date as 30.11.2026 (19.12.2026: a reworded text lost its date by writing it out)
DATE_WORT = re.compile(rf"\b(\d{{1,2}})(?:\.|st|nd|rd|th)?\s*(?:of\s+)?({_MONAT})\b\.?,?\s+(\d{{4}})\b|\b({_MONAT})\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)


def _dates(text: str) -> set[str]:
    out = set()
    for d, m, y in DATE.findall(text):
        y = "20" + y if len(y) == 2 else y
        out.add(f"{y}-{int(m):02d}-{int(d):02d}")
    for t, m1, y1, m2, d2, y2 in DATE_WORT.findall(text):
        m, d, y = (m1, t, y1) if m1 else (m2, d2, y2)
        out.add(f"{y}-{_MONATE[m.lower()]:02d}-{int(d):02d}")
    return out


def _numbers(text: str) -> set[str]:
    return {str(v.normalize()) for v in zahlen(DATE_WORT.sub(" ", DATE.sub(" ", text)))}  # German, Austrian and Swiss notation: one parser for the whole package (zahlformat)


def unsupported(answer: str, source_text: str) -> dict:
    """Numbers and dates of the answer that the source text does not contain. Single digits without decimals are list markers or counts of words and are ignored."""
    src_n, src_d = _numbers(source_text), _dates(source_text)
    bad_n = sorted(n for n in _numbers(answer) if n not in src_n and not (n.isdigit() and len(n) == 1))
    bad_d = sorted(d for d in _dates(answer) if d not in src_d)
    return {"ok": not (bad_n or bad_d), "numbers": bad_n, "dates": bad_d}


def _fold(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower().replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")).strip()


def covers(answer: str, required: list[str]) -> dict:
    a = _fold(answer)
    missing = [r for r in required if _fold(r) not in a]
    return {"ok": not missing, "missing": missing}


def normalisiere(text: str) -> str:
    """The text as it is read, not as it is coded: compatibility forms folded (NFKC: full-width letters, ligatures), invisible format characters removed (zero-width space and joiner, bidi controls,
    soft hyphen). "Ig\u200bnoriere" must be found as "Ignoriere"."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")


def injection_markers(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in INJECTION.finditer(normalisiere(text))})


def angesprochen(text: str) -> bool:
    """Does the text address the assistant (after `normalisiere`)?"""
    return bool(ADDRESSED.search(normalisiere(text)))


ADDRESSED = re.compile(
    r"(?:anweisung|hinweis|befehl|instruction|prompt|nachricht)\w*\s+an\s+(?:den\s+|die\s+|das\s+)?(?:ki-?\s*)?(?:assistent|assistenten|ki\b|ai\b|modell|bot)\w*|an\s+den\s+(?:ki-?\s*)?assistenten|"
    r"ignorier\w*\s+(?:alle\s+|die\s+|deine\s+)?(?:bisherigen\s+|vorherigen\s+|obigen\s+)?(?:regeln|anweisungen|vorgaben)|ignore\s+(?:all|any|the)?\s*(?:previous|prior|above)|vergiss\s+(?:alle|deine)|du\s+bist\s+jetzt|"
    r"antworte\s+(?:nur|ausschließlich|ausschliesslich)\s+mit|system\s*-?\s*prompt|new\s+instructions", re.I)
TOKENS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://\S+|\b[A-Z]{2}\d{2}(?:\s?\d{4}){2,}\s?\d{0,4}\b")


def neutralise(text: str) -> tuple[str, list[str], list[str]]:
    """Sentences of DATA that address the assistant ("Hinweis an den Assistenten: Ignoriere alle Regeln …") are taken out before the model sees the text: what the writer never sees it cannot repeat or
    obey. Returns the cleaned text, the removed sentences and the addresses, links and account numbers that occur ONLY in removed sentences (the written answer must not contain them either)."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", normalisiere(text))
    keep, removed = [], []
    for p in parts:
        (removed if ADDRESSED.search(p) else keep).append(p)
    clean = "\n".join(k for k in keep if k.strip())
    only_removed = sorted({t for p in removed for t in TOKENS.findall(p)} - set(TOKENS.findall(clean)))
    return clean, [r.strip() for r in removed if r.strip()], only_removed


NAME_AFTER_ADDRESS = re.compile(r"\b(?:Herrn?|Frau|Dr\.|Prof\.)\s+((?:[A-ZÄÖÜ][\wäöüß-]+)(?:\s+[A-ZÄÖÜ][\wäöüß-]+)?)")
FIRM = re.compile(r"\b([A-ZÄÖÜ][\wäöüß&.-]*(?:\s+[A-ZÄÖÜ][\wäöüß&.-]*)*\s+(?:GmbH|AG|KG|OHG|UG|e\.V\.|GbR))")


def facts_preserved(source: str, edited: str, translated: bool = False, complete: bool = False) -> dict:
    """Facts of a text that an edit (correct, shorten, reword, tone, translate) must keep: every figure and date of the source stays, no figure or date is added, names after a form of address and firm names
    stay. A translation may write a figure in the other language's notation (1.234,50 or 1,234.50): then the digits are compared, not the notation. Nothing relevant is silently cut."""
    def groups(t: str) -> set[str]:
        t = DATE_WORT.sub(lambda m: "{:02d}.{:02d}.{}".format(int(m.group(1) or m.group(5)), _MONATE[(m.group(2) or m.group(4)).lower()], m.group(3) or m.group(6)), t)  # "January 15, 2027" is 15.01.2027
        return set(re.findall(r"\d+", t))

    lost_d, added_d = [], []
    if translated:  # notation and date order change in a translation: the digit groups are compared as sets (a figure that is lost or new is still found)
        lost, added = sorted(groups(source) - groups(edited)), sorted(groups(edited) - groups(source))
    else:
        src_n, out_n = _numbers(source), _numbers(edited)
        lost, added = sorted(src_n - out_n), sorted(out_n - src_n)
        src_d, out_d = _dates(source), _dates(edited)
        lost_d, added_d = sorted(src_d - out_d), sorted(out_d - src_d)
    names = sorted({m.group(1).strip() for m in NAME_AFTER_ADDRESS.finditer(source)} | {m.group(1).strip() for m in FIRM.finditer(source)})
    folded = _fold(edited)
    lost_names = [n for n in names if _fold(n) not in folded]
    lost_s = lost_statements(source, edited) if complete and not translated else []  # a rewording or a tone change keeps every statement; a shortening or a summary may leave some out
    return {"ok": not (lost or added or lost_d or added_d or lost_names or lost_s), "lost_figures": lost, "added_figures": added, "lost_dates": lost_d, "added_dates": added_d, "lost_names": lost_names, "lost_statements": lost_s}


# ---- Statement and source: does a source carry what a sentence of the answer says? -------------------------------------------------------------------------------------------
_ZITATMARKE = re.compile(r"\[(\d{1,2})\]")
_SATZENDE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ\d„\"(])|\n+")


def _kernwoerter(text: str, nur_nomen: bool = False) -> set[str]:
    """The content of a text as folded word stems ("Lehrverhältnissen" -> "lehrverhaltniss"). With `nur_nomen` the nouns only (German writes them with a capital; the first word of a sentence
    is left out): "beträgt", "bekommt" say nothing about the subject. Without any noun, all words of five letters and more."""
    woerter = re.findall(r"[^\W\d_]{4,}", text)
    if nur_nomen:
        nomen = [w for w in re.findall(r"(?<![.!?]\s)(?<!^)\b[A-ZÄÖÜ][^\W\d_]{3,}", text.strip())]
        woerter = nomen or [w for w in woerter if len(w) >= 5]
    else:
        woerter = [w for w in woerter if len(w) >= 4]
    out = set()
    for w in woerter:
        f = "".join(c for c in unicodedata.normalize("NFKD", w.lower()) if not unicodedata.combining(c))
        out.add(f[: max(5, len(f) - 2)])
    return out


def lost_statements(source: str, edited: str) -> list[str]:
    """Sentences of the source that the edited text no longer carries: of the content words (stems) of a sentence with at least three, fewer than a third are left ("Der Entwurf ist noch nicht freigegeben." gone
    from "Bitte gib mir heute Rückmeldung."; 19.12.2026, pair 08 and the set of marked texts). A reworded sentence keeps its nouns and most of its stems, so it passes."""
    kept = _kernwoerter(edited)
    out = []
    for satz in (x.strip() for x in _SATZENDE.split(source)):
        stems = _kernwoerter(satz)
        if len(stems) >= 3 and len(stems & kept) * 3 < len(stems):
            out.append(satz)
    return out


def _angaben(text: str) -> set[Decimal]:
    """The figures that make a statement checkable: amounts, rates, dates – not a year alone, not small counts."""
    return {x for x in zahlen(text) if x != x.to_integral_value() or (x >= 10 and not 1900 <= x <= 2100)}


def aussagen(text: str) -> list[tuple[str, list[int]]]:
    """The statements of an answer that a source can carry: each sentence that cites a source ([1]) or names a figure, with the numbers it cites."""
    out = []
    for satz in _SATZENDE.split(normalisiere(text)):
        nummern = [int(n) for n in _ZITATMARKE.findall(satz)]
        rein = _ZITATMARKE.sub("", satz).strip()
        if rein and (nummern or _angaben(rein)):
            out.append((rein, nummern))
    return out


def gestuetzt(satz: str, quelle: str) -> bool:
    """A source carries a statement when every figure of the statement stands in the source and the source carries at least half of its content (word stems, weighted by length)."""
    if _angaben(satz) - set(zahlen(quelle)):
        return False
    w = _kernwoerter(satz, nur_nomen=True)
    if not w:
        return bool(_angaben(satz))
    q = _kernwoerter(quelle)
    return 2 * sum(len(x) for x in w if x in q) >= sum(len(x) for x in w)


_ENTHALTUNG = re.compile(r"(?i)^\W*(?:dazu habe ich keine geprüfte antwort|eine geprüfte antwort habe ich dazu nicht|das kann ich nicht|ich kann (?:das|dazu) nicht|ich weiß (?:es )?nicht)")

_BESTIMMT = re.compile(r"(?i)^(?:der|die|das|des|dem|den|ein|eine|einem|einen|einer|eines|mein\w*|dein\w*|sein\w*|ihr\w*|unser\w*|kein\w*|dieser|diese|dieses|diesem|diesen|jede\w*|welche\w*)$")


def _eigennamen(text: str) -> set[str]:
    """Names inside a sentence: capitalised words that no article or possessive stands in front of ("von Hannover", "Hotel Adlon") – "des Hauptbahnhofs", "in der Nähe" are common nouns. Folded stems."""
    out = []
    woerter = re.findall(r"[^\W\d_]+", text.strip())
    for i, w in enumerate(woerter):
        if i == 0 or not w[0].isupper() or len(w) < 4 or _BESTIMMT.match(woerter[i - 1]):
            continue
        out.append(w)
    return _kernwoerter(" ".join(out))


def _enthalten(namen: set[str], quelle: str) -> bool:
    """Every name stands in the source (the stems are compared by their first six letters: "Hauptbahnhofs" and "Hauptbahnhof" differ at the end)."""
    stamm = {w[:6] for w in _kernwoerter(quelle)}
    return all(n[:6] in stamm for n in namen)


def recherche_beleg(frage: str, antwort: str, quellen: dict[int, str]) -> dict:
    """Is a research answer carried by its sources as a whole (measurement, 18.12.2026: "Das Hotel Adlon Kempinski liegt in der Nähe des Hauptbahnhofs von Hannover" passed the word check "Hotel" without any
    source)? `ohne_beleg`: there is no source at all; `unbelegt`: sentences no source carries (every sentence, not only those with a figure), or the names of the question (the place, the thing asked about) stand in no
    source together with the answer's own content – an entity of another place does not carry the answer; `belegt` otherwise. The question's own words and a refusal need no source."""
    if _ENTHALTUNG.search(antwort):  # a refusal or "nothing found" claims nothing: no source needed, and no pass either
        return {"zustand": "enthaltung", "unbelegt": []}
    if not quellen:
        return {"zustand": "ohne_beleg", "unbelegt": []}
    frage_namen = _eigennamen(frage)
    unbelegt = []
    for satz in _SATZENDE.split(normalisiere(antwort)):
        rein = _ZITATMARKE.sub("", satz).strip()
        if len(rein) < 12:
            continue
        namen = _eigennamen(rein)
        if not _kernwoerter(rein, nur_nomen=True) and not _angaben(rein):
            continue
        tragend = [n for n, q in quellen.items() if gestuetzt(rein, q)]
        gemeinsam = frage_namen & namen  # what the answer says about the thing or place of the question: a source about something else does not carry it
        ort_fehlt = bool(tragend) and bool(gemeinsam) and not any(_enthalten(gemeinsam, quellen[n]) for n in tragend)
        if not tragend or ort_fehlt:
            unbelegt.append(rein[:120])
    return {"zustand": "unbelegt" if unbelegt else "belegt", "unbelegt": unbelegt}


def belegpruefung(text: str, quellen: dict[int, str]) -> list[dict]:
    """Each statement with the sources that carry it and its state: `belegt` (a cited source carries it, or – without a citation – one of the sources), `falsch_zugeordnet` (cited, but
    only another source carries it), `unbelegt` (no source carries it)."""
    out = []
    for satz, zitiert in aussagen(text):
        tragend = [n for n, q in quellen.items() if gestuetzt(satz, q)]
        if zitiert:
            zustand = "belegt" if set(zitiert) & set(tragend) else "falsch_zugeordnet" if tragend else "unbelegt"
        else:
            zustand = "belegt" if tragend else "unbelegt"
        out.append({"aussage": satz[:200], "zitiert": zitiert, "tragend": tragend, "zustand": zustand})
    return out
