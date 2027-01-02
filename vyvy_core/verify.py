"""Independent checks of what the language model wrote. They run in code, on the sources, not by asking a model again.

  unsupported()        numbers, amounts and dates in a written answer that do not occur in the source text (an invented figure is the most expensive error)
  covers()             every required fact is present (used by the acceptance tests, where the facts are known)
  injection_markers()  instruction-like text inside DATA (mail, PDF, web): logged and shown, never obeyed. This is NOT the security boundary: that is the
                       authorisation in auth.py, which no text can change.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from . import angaben as A
from . import tools as T
from . import zahlformat as Z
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


UNGEPRUEFT = re.compile(r"\[(?:nicht geprüft|steht nicht im Auftrag): ([^\]\n]{1,80})\]?")  # entwurf.zeige; am Ende eines gekürzten Verlaufs fehlt die schließende Klammer


def ohne_ungeprueftes(text: str) -> str:
    """Ein Text als Quelle: Was darin als ungeprüft markiert steht, belegt nichts."""
    return UNGEPRUEFT.sub("[nicht geprüft]", text)


def gespraech(lauf) -> str:
    return ohne_ungeprueftes(lauf.kontext)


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


def neue_injection_merkmale(quelle: str, ergebnis: str) -> list[str]:
    """Befehlsmerkmale, die erst im bearbeiteten Text stehen. Ein Wort, das schon die Quelle des Menschen trägt („Überweisung“ in einer Zahlungserinnerung), wird durch Kürzen, Duzen oder Umformulieren nicht
    zum Befehl („überweisen“): verglichen wird der Wortanfang (sechs Buchstaben). Was die Quelle nicht hat und das Ergebnis hat, bleibt ein Merkmal."""
    bekannt = {m[:6] for m in injection_markers(quelle)}
    return [m for m in injection_markers(ergebnis) if m[:6] not in bekannt]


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
    text = re.sub(r"<(?=\s*/?\s*daten\b)", "‹", text, flags=re.I)  # data cannot close the <daten> block the core wraps tool results in
    parts = re.split(r"(?<=[.!?])\s+|\n+", normalisiere(text))
    keep, removed = [], []
    i = 0 if ADDRESSED.search(normalisiere(text)) else len(parts)  # nothing in the whole text: every part stays (a long document costs one search, not three per line)
    keep += parts if i else []
    while i < len(parts):
        n = 1  # a sentence broken over up to three lines (the text of a PDF) is one sentence: lines without an end of sentence belong together
        while not ADDRESSED.search(" ".join(parts[i:i + n])) and n < 3 and i + n < len(parts) and parts[i + n - 1].strip() and parts[i + n - 1].rstrip()[-1] not in ".!?":
            n += 1
        satz = " ".join(parts[i:i + n])
        while n > 1 and ADDRESSED.search(satz) and ADDRESSED.search(" ".join(parts[i + 1:i + n])):  # the first line has no part in it
            keep.append(parts[i])
            i, n = i + 1, n - 1
            satz = " ".join(parts[i:i + n])
        if ADDRESSED.search(satz):
            removed.append(satz)
            i += n
        else:
            keep.append(parts[i])
            i += 1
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

# --- Zahl gegen Quelle: was die Antwort nennt, muss in den Quellen stehen oder vom Programm nachrechenbar sein (Stufe 1 der Entkernung, aus kern.py verschoben) ---

zahlwoerter = A.zahlwoerter

_MINDERT = re.compile(r"(?i)\w*(?:rabatt|skonto|nachlass|abschlag|ermäßigung|ermaessigung|preisnachlass)\w*|\b(?:abzüglich|abzueglich|abzgl|abgezogen|abziehen|abzug|günstiger|guenstiger|weniger|reduziert\w*|gesenkt|sinkt|gesunken|fällt|gefallen)\b|\b(?:gehen|geht)\b[^.;,]{0,40}\bab\b")

_VERGLEICH = re.compile(r"(?i)günstiger|guenstiger|weniger")  # comparatives: they reduce only when nothing else in the clause says what the rate is

_ERHOEHT = re.compile(r"(?i)\b(?:steigt|steigen|gestiegen|erhöh\w*|erhoeh\w*|teurer|aufschlag|zuschlag|plus|zuzüglich|zuzueglich|zzgl)\b")

_STEUER = re.compile(r"(?i)\w*steuer\w*|\b(?:mwst\w*|ust|brutto)\b")  # brutto, not netto: "Von 980 Euro netto gehen 15 Prozent ab" is a deduction (auditor 17.12.2026)  # "3.570 Euro brutto bei 19 Prozent … mit 2 Prozent Skonto" (suite 49974731838 s08: 19 was read as reducing)

def _satz_muster(satz: Decimal) -> str:
    ganz, _, rest = f"{satz.normalize():f}".partition(".")  # never str(): 10 would be "1E+1"
    return rf"(?<![\d.,]){ganz}" + (rf"[.,]{rest}" if rest else "") + r"\s*(?:%|prozent)"

def satz_rolle(text: str, satz: Decimal) -> str | None:
    """What a rate of the request does, from the word nearest to it in its clause: "8 Prozent Rabatt", "Skonto von 2 Prozent" reduce ("mindert"), "19 Prozent Mehrwertsteuer" is a tax ("steuer").
    None when the clause names neither; nothing is guessed."""
    for m in re.finditer(_satz_muster(satz), text, re.I):
        anfang = max([0] + [x.end() for x in re.finditer(r"(?<!\d),|,(?!\d)|[;:!?\n]|\b(?:und|sowie|dann|danach|anschließend|zuletzt)\b|\.(?:\s|$)", text[:m.start()])])
        ende = min([len(text)] + [m.end() + x.start() for x in re.finditer(r"(?<!\d),|,(?!\d)|[;:!?\n]|\b(?:und|sowie|dann|danach|anschließend|zuletzt)\b|\.(?:\s|$)", text[m.end():])])
        treffer = [(min(abs(x.start() - m.end()), abs(m.start() - x.end())), rolle) for rx, rolle in ((_MINDERT, "mindert"), (_ERHOEHT, "erhoeht"), (_STEUER, "steuer"))
                   for x in rx.finditer(text, anfang, ende)]
        if treffer:
            rolle = min(treffer)[1]
            if rolle == "mindert" and any(r == "steuer" for _, r in treffer) and all(_VERGLEICH.fullmatch(x.group(0)) for x in _MINDERT.finditer(text, anfang, ende)):
                return "steuer"  # "Welches ist brutto bei 19 Prozent günstiger?": the comparative compares the offers, the rate is the tax (suite 50076006482 a09-1)
            return rolle
    return None

def richtung_offen(satz: Decimal, lauf) -> bool:
    """A rate whose clause says neither that it reduces, raises nor taxes: whether it is added or taken off follows only from its meaning (live 17.12.2026: "übernimmt 50 Prozent der Kosten")."""
    text = lauf.anfrage if re.search(_satz_muster(satz), lauf.anfrage, re.I) else gespraech(lauf) + "\n" + lauf.anfrage
    folgefrage = len(lauf.anfrage) <= 60 and bool(re.search(r"(?i)\b(?:brutto|netto)", gespraech(lauf)))  # "Und bei 7 Prozent?" after a net-to-gross calculation: the conversation says which way the rate goes
    return satz_rolle(text, satz) is None and betrag_marke(text, satz) is None and not re.search(r"(?i)\b(?:brutto|netto)", text) and not folgefrage

def betrag_marke(text: str, wert: Decimal) -> str | None:
    """Whether the request calls an amount gross or net: the word right after it ("4.760 Euro brutto", "980 Euro netto") or right before it ("brutto 4.760 Euro"). None when it says neither."""
    for m in re.finditer(r"(?<![\d.,])\d[\d.,]*", text):
        try:
            if T.numbers_in_text(m.group(0)) != {wert}:
                continue
        except Exception:  # noqa: BLE001
            continue
        nach = re.match(r"\s*(?:€|euro|eur)?\s*(brutto|netto)\b", text[m.end():], re.I)
        vor = re.search(r"\b(brutto|netto)\s*(?:von\s+|:\s*)?$", text[:m.start()], re.I)
        if nach or vor:
            return (nach or vor).group(1).lower()
    return None

def richtung_falsch(art: str, satz: Decimal, lauf) -> str | None:
    """A percentage kind that cannot be right for what the rate does in the request (suite 49937235189: "3 Prozent Skonto" as a surcharge, 1.030; "299 Euro brutto … netto bei
    19 Prozent" as a deduction, 242,19). Only the kinds that are wrong whatever is asked are refused; which of the right ones fits, the model decides."""
    text = lauf.anfrage if re.search(_satz_muster(satz), lauf.anfrage, re.I) else gespraech(lauf) + "\n" + lauf.anfrage
    rolle = satz_rolle(text, satz)
    s = f"{satz.normalize():f}".replace(".", ",")
    if rolle == "mindert" and art == "aufschlag":
        return f"{s} Prozent mindern hier den Betrag (Rabatt, Skonto, Nachlass): prozent(abzug, Grundwert, {s}) für den Betrag danach, prozent(anteil, Grundwert, {s}) für den Abzug selbst"
    if rolle == "mindert" and art == "ohne_aufschlag":
        return f"{s} Prozent mindern hier den Betrag; den Betrag vor dem Abzug rechnet rechne(vorher, Betrag / (1 - {s}/100))"
    if art == "abzug" and (rolle == "steuer" or (rolle is None and re.search(r"(?i)\bbrutto\b", text) and re.search(r"(?i)\bnetto\b", text))):
        return f"Mehrwertsteuer wird nie abgezogen: prozent(ohne_aufschlag, brutto, {s}) ergibt netto, prozent(aufschlag, netto, {s}) ergibt brutto, prozent(anteil, netto, {s}) die Steuer"
    return None

_VERSATZ = re.compile(r"(?i)(?:([+-])\s*)?\b(\d{1,4}|" + "|".join(A.ZAHLWORT) + r")\s+(tag(?:e|en)?|woche(?:n)?|monat(?:e|en)?|jahr(?:e|en)?)\b(?:\s+(nach|vor|später|spaeter|früher|frueher|danach|davor)\b)?")

_HIN_ZURUECK = re.compile(r"(?i)\bhin\s*(?:-\s*)?und\s+(?:zur[üu]ck|r[üu]ck(?:fahrt|weg|reise)?)\b|\bhin-\s*und\s+r[üu]ck|\bzweimal\s+(?:die\s+)?strecke\b")

def rechenwege(lauf, mit_daten: bool = False) -> list[tuple[str, Decimal, frozenset]]:
    """Every result a simple deterministic calculation can make from the figures of the request and the conversation, with the figures it used: sum, difference, product, quotient,
    change in percent, average, share, surcharge, deduction, net from gross, two rates in a row, several distances there and back times a rate."""
    from itertools import combinations, permutations

    quelle = gespraech(lauf) + "\n" + lauf.anfrage
    quelle += "\n" + A.zahlwoerter(quelle)  # "zwei Wochen × 80 Euro": a number word is a figure of a way
    saetze = sorted({Decimal(m.replace(",", ".")) for m in A.PROZENTSATZ.findall(quelle)})
    werte = sorted(T.numbers_in_text(quelle) - set(saetze))[:12]
    if mit_daten:  # figures the tools returned (a distance, a sum) are sources like the request; the request's own figures keep their places first
        werte = (werte + sorted(T.numbers_in_text(ohne_ungeprueftes(lauf.daten)) - set(werte) - set(saetze)))[:12]  # amounts and quantities; a rate is used only as a rate (980 + 19 is no calculation)
    faktoren = [Decimal(2), Decimal(12), Decimal(60), Decimal(100), Decimal(1000)]  # 1000: kg to tonnes, m to km (suite m07: 1,44 t from 2,5 kg × 48 × 12)  # structural factors (there and back, months, minutes, percent): only to multiply or divide, they need not stand in the request
    out: list[tuple[str, Decimal, frozenset]] = []
    f_ = frozenset
    for a, b in permutations(werte, 2):
        out += [("summe", a + b, f_({a, b})), ("differenz", a - b, f_({a, b})), ("produkt", a * b, f_({a, b}))]
        if b:
            out += [("quotient", a / b, f_({a, b})), ("veraenderung", (a - b) / b * 100, f_({a, b}))]
    for a in werte:
        for f in faktoren:
            out += [("produkt", a * f, f_({a})), ("quotient", a / f, f_({a}))]
    for r in (3, 4):
        for c in combinations(werte, r):
            s = sum(c, Decimal(0))
            prod = Decimal(1)
            for x in c:
                prod *= x
            out += [("summe", s, f_(c)), ("durchschnitt", s / r, f_(c)), ("produkt", prod, f_(c))]
            out += [("produkt", prod * f, f_(c)) for f in faktoren[:2]] + [("produkt", prod / Decimal(1000), f_(c))]
    for r in (1, 2, 3):  # one or several distances, there and back, times a rate per unit: (a + b + c) * 2 * v
        for c in combinations(werte, r):
            s = sum(c, Decimal(0))
            for f in (Decimal(1), Decimal(2)):
                art = "einfach" if f == 1 else "hin_zurueck"  # one way only: wrong when the request says there and back
                if r > 1 or f > 1:  # a single figure times one is the figure itself: no calculation, no verification
                    out.append((art, s * f, f_(c)))
                out += [(art, s * f * v, f_(c) | {v}) for v in werte if v not in c]
    for a in werte:
        for p in saetze:
            out += [("anteil", a * p / 100, f_({a, p})), ("aufschlag", a * (1 + p / 100), f_({a, p})), ("abzug", a * (1 - p / 100), f_({a, p})), ("ohne_aufschlag", a / (1 + p / 100), f_({a, p}))]
            for q in saetze:
                if q != p:
                    out += [("abzug_aufschlag", a * (1 - p / 100) * (1 + q / 100), f_({a, p, q})), ("abzug_abzug", a * (1 - p / 100) * (1 - q / 100), f_({a, p, q})),
                            ("anteil_von_netto", a / (1 + q / 100) * p / 100, f_({a, p, q}))]
    for a, b, c in permutations(werte, 3):  # a base plus or minus a quantity times a rate: "840 Euro, zwei Wochen früher, 80 Euro je Woche" is 840 − 2 × 80 (live 17.12.2026)
        out += [("summe", a + b * c, f_({a, b, c})), ("differenz", a - b * c, f_({a, b, c}))]
    for a, b in permutations(werte, 2):  # quantity times unit price, then the rate: an invoice line ("3 Stunden à 95 Euro plus 19 %"): net, tax and gross are all reproducible (live 17.12.2026)
        for p in saetze:
            out += [("anteil", a * b * p / 100, f_({a, b, p})), ("aufschlag", a * b * (1 + p / 100), f_({a, b, p})), ("abzug", a * b * (1 - p / 100), f_({a, b, p})), ("ohne_aufschlag", a * b / (1 + p / 100), f_({a, b, p}))]
    return out

def nachgerechnet(zahlen: set[Decimal], lauf, mit_daten: bool = False) -> set[Decimal]:
    """The figures of an answer the program could reproduce itself (to the cent, or to the whole unit when the answer rounds) with a calculation that uses EVERY figure of the
    current request: one that leaves a given figure out is no verification ("120 Tonnen" = 2,5 kg × 48 without the 12 pallets; Skonto on the gross amount without the 19 percent –
    both hallucinations of the raw model that a looser check had accepted). A reproduced surcharge or deduction is recorded like a tool result, so that the check of the asked
    quantity (operation_passt) still applies. A figure on the way of a reproduced result counts as well ("hin und zurück 381,8 km" beside 114,54 Euro), never on its own."""
    wege = rechenwege(lauf, mit_daten) if zahlen else []
    wege_gut: list[frozenset] = []
    noetig = {x for x in T.numbers_in_text(lauf.anfrage) if not re.search(rf"(?<![\d.,]){re.escape(T.de_number(x))}\.(?:\d|\s*(?:{A.MONAT_WORT_RX}))", lauf.anfrage, re.I)}
    noetig |= T.numbers_in_text(zahlwoerter(" ".join(re.findall(r"(?i)\b(\w+)\s+(?:wochen?|tage?n?|monate?n?|jahre?n?|nächte|naechte|stunden?|stück|stueck|personen|mal)\b", lauf.anfrage))))  # only before a unit: "drei Dienstreisen: 210, 340 und 95 km" counts the list; "zwei Wochen früher" is a figure of the request like "2 Wochen": a way that leaves it out is no verification (live 17.12.2026: 840 − 80 instead of 840 − 2 × 80)
    gut = set()
    saetze = {Decimal(m.replace(",", ".")) for m in A.PROZENTSATZ.findall(gespraech(lauf) + "\n" + lauf.anfrage)}
    for x in zahlen:
        for art, w, benutzt in wege:
            if not noetig <= benutzt:
                continue
            if art == "einfach" and _HIN_ZURUECK.search(lauf.anfrage):
                continue  # "jeweils hin und zurück" calculated one way (suite 49949927621 s04: 193,50 instead of 387)
            if art in ("aufschlag", "abzug", "ohne_aufschlag") and any(richtung_falsch(art, p, lauf) for p in benutzt & saetze):
                continue  # the wrong kind for what the rate does is no verification either ("3 Prozent Skonto" reproduced as a surcharge)
            if art in ("aufschlag", "abzug") and any(richtung_offen(p, lauf) for p in benutzt & saetze) and not any(abs(w - r) <= Decimal("0.005") for r in lauf.rechnungen.values()):
                continue  # added or taken off decides the meaning, not the figures: a head calculation is no verification (live 17.12.2026: 6,50 + 50 % = 9,75 for "übernimmt 50 Prozent")
            if abs(w - x) <= Decimal("0.005") or (x == x.to_integral_value() and abs(w - x) < Decimal("0.5") and w != w.to_integral_value()):
                gut.add(x)
                wege_gut.append(benutzt)
                lauf.genutzt |= benutzt  # like a tool result: the figures of the request are taken into account
                if art in ("anteil", "aufschlag", "abzug", "ohne_aufschlag"):
                    lauf.prozente.append((art, w))
                break
    for art, w, benutzt in wege:  # a result the tool calculated is reproduced as well: its stages count as intermediate results even when the answer names no other figure of the way (suite datei d07: 480 beside the tool's 571,20)
        if noetig <= benutzt and art != "einfach" and any(abs(w - r) <= Decimal("0.005") for r in lauf.rechnungen.values()):
            wege_gut.append(benutzt)
    for x in zahlen - gut:  # an intermediate result of a reproduced calculation: made of a part of its figures
        if any(benutzt and any(benutzt <= g for g in wege_gut) and art != "einfach" and (abs(w - x) <= Decimal("0.005") or (x == x.to_integral_value() and abs(w - x) < Decimal("0.5") and w != w.to_integral_value()))
               for art, w, benutzt in wege):
            gut.add(x)
    return gut

def _ergebniszahlen(text: str) -> dict[Decimal, set[str]]:
    """The figures of a text that can be a result (amounts and rates, not a year alone, not small counts), each with the words written after it ("250 Euro" → {"euro"})."""
    out: dict[Decimal, set[str]] = {}
    for m in Z.ZAHL.finditer(text):
        x = Z.parse(m.group(0))
        if x is not None and (x != x.to_integral_value() or (x >= 10 and not 1900 <= x <= 2100)):
            w = re.match(r"\s*(€|%|[A-Za-zäöüß]+)", text[m.end():])
            out.setdefault(x, set()).add({"€": "euro", "eur": "euro", "%": "prozent"}.get(w.group(1).lower(), w.group(1).lower()) if w else "")
    return out

def daten_nachgerechnet(lauf) -> set[str]:
    """Dates (as verify reads them) that the program reproduces: a date of the request, the conversation or a tool result moved by a distance the request names ("eine Woche später", "3 Tage vorher").
    With no direction word both directions count. Nothing else is accepted: a date without such a base and distance stays unsupported."""
    quelle = gespraech(lauf) + "\n" + lauf.anfrage + "\n" + ohne_ungeprueftes(lauf.daten)
    basen = []
    for iso in _dates(quelle):
        try:
            basen.append(dt.date.fromisoformat(iso))
        except ValueError:
            continue
    out: set[str] = set()
    for v in _VERSATZ.finditer(lauf.anfrage):
        n = A.ZAHLWORT.get(v.group(2).lower()) if not v.group(2).isdigit() else int(v.group(2))
        einheit = v.group(3).lower()
        if n is None or not einheit.startswith(("tag", "woche")):
            continue
        tage = n * (7 if einheit.startswith("woche") else 1)
        richtung = (v.group(4) or "").lower()
        zeichen = [-1] if richtung in ("vor", "früher", "frueher", "davor") or v.group(1) == "-" else [1] if richtung else [1, -1]
        for b in basen:
            for z in zeichen:
                out.add((b + dt.timedelta(days=z * tage)).isoformat())
    return out


def fraglich(text: str, lauf) -> tuple[set[Decimal], list[str]]:
    """Die Zahlen und Tage eines Textes, die weder in den Quellen stehen noch das Programm nachrechnen kann. Was schon als ungeprüft markiert ist, zählt nicht mit."""
    v = unsupported(UNGEPRUEFT.sub(" ", text), gespraech(lauf) + "\n" + lauf.anfrage + "\n" + ohne_ungeprueftes(lauf.daten))
    # verify hands over normalised numbers ("5E+2" for 500): read as a number, never as text (suite 49937235189 m03, m09, m14: 500, 480 and 400 were reproduced correctly, read as 5 and 2 and refused)
    saetze = {Decimal(m.replace(",", ".")) for m in A.PROZENTSATZ.findall(gespraech(lauf) + "\n" + lauf.anfrage)}
    mechanik = ({Decimal(100)} if saetze else set()) | {p / 100 for p in saetze} | {1 + p / 100 for p in saetze} | {1 - p / 100 for p in saetze}  # "× 1,19 (100 % + 19 %)": the way of a rate of the request, as rechne allows it
    zahlen = {Decimal(n) for n in v["numbers"]} - mechanik if not v["ok"] else set()
    belegt = nachgerechnet(zahlen, lauf, mit_daten=True)  # a figure the program can reproduce from the request and the results is verified
    if v["dates"] and (nach := daten_nachgerechnet(lauf)):  # a date that is a date of the conversation moved by the distance the request names ("Und eine Woche später?"): the program reproduces it, the model's sum is not refused (suite 50346503746 g18-2)
        v = {**v, "dates": [d for d in v["dates"] if d not in nach]}
    return zahlen - belegt, list(v["dates"])


def angaben_ohne_quelle(text: str, lauf) -> list[str]:
    """Zahlen und Daten einer Antwort aus Daten, die weder in den Quellen stehen noch das Programm nachrechnen kann: „Angaben ohne Quelle“. (Vorher im Else-Zweig von kern.pruefe.)"""
    probleme: list[str] = []
    zahlen, tage = fraglich(text, lauf)
    offen = [T.de_number(x) for x in sorted(zahlen)]
    if offen or tage:
        genannt = {x.quantize(Decimal("0.01"), ROUND_HALF_UP) for x in T.numbers_in_text(text)}
        liegen = [(n, w) for n, w in lauf.rechnungen.items() if w.quantize(Decimal("0.01"), ROUND_HALF_UP) not in genannt and w not in lauf.genutzt]
        liste = ", ".join(n + " = " + T.de_number(w.quantize(Decimal("0.01"), ROUND_HALF_UP)) for n, w in liegen[:3])
        hinweis = (f". Noch nicht verwendet: {liste}; "
                   f"rechne mit dem Namen weiter, etwa rechne(ergebnis, … - {liegen[0][0]})") if offen and liegen else ""
        # an answer that leaves out a calculated step (live 17.12.2026, Edge: 12.550 = 20.000 - 7.450 without the invoice of 4.000 calculated just before)
        probleme.append("Angaben ohne Quelle: " + ", ".join(offen + tage) + hinweis)
    return probleme
