"""Word error rate for German speech recognition, with the particulars that matter in an office: numbers, dates and named terms.

`normalize` makes reference and hypothesis comparable without hiding errors: lower case, punctuation removed, German number words turned into digits
("neunzehn Uhr dreißig" = "19 Uhr 30"), so an engine that writes digits and an annotator who wrote words are not counted as wrong. `wer` is the word-level
edit distance divided by the number of reference words, split into substitutions, deletions and insertions. `number_accuracy` and `term_accuracy` say whether the
figures and the named terms of the reference survive in the hypothesis, which a low WER can hide.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

_UNITS = {"null": 0, "ein": 1, "eins": 1, "eine": 1, "einen": 1, "einem": 1, "einer": 1, "zwei": 2, "zwo": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8,
          "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15, "sechzehn": 16, "siebzehn": 17, "achtzehn": 18, "neunzehn": 19}
_TENS = {"zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}


ARTICLES = ("ein", "eine", "einen", "einem", "einer")


def number_word(word: str, standalone: bool = True) -> int | None:
    """One German number word (also compounds such as 'einundzwanzig', 'dreihundertfünf', 'zweitausendsechsundzwanzig') as an integer, or None.
    A bare 'ein', 'eine', ... is an article, not a number (only inside a compound such as 'einhundert')."""
    w = word.lower()
    if standalone and w in ARTICLES:
        return None
    if w in _UNITS:
        return _UNITS[w]
    if w in _TENS:
        return _TENS[w]
    if w == "hundert":
        return 100
    if w == "tausend":
        return 1000
    for big, factor in (("tausend", 1000), ("hundert", 100)):
        if big in w:
            head, _, tail = w.partition(big)
            h = number_word(head, False) if head else 1
            t = number_word(tail, False) if tail else 0
            if h is not None and t is not None and (head or big == "hundert" or big == "tausend"):
                return h * factor + t
            return None
    if "und" in w:
        unit, _, ten = w.partition("und")
        if unit in _UNITS and ten in _TENS and _UNITS[unit] < 10:
            return _TENS[ten] + _UNITS[unit]
    return None


def normalize(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text).lower()
    text = re.sub(r"(?<=\d)[.,'](?=\d{3}\b)", "", text)  # 1.190 / 1'190 -> 1190
    text = re.sub(r"[^\w\s,]|_", " ", text.replace("€", " euro "))
    text = re.sub(r",(?!\d)", " ", text)
    tokens = text.split()
    out: list[str] = []
    for tok in tokens:
        n = number_word(tok)
        out.append(str(n) if n is not None else tok)
    return out


def _distance(ref: list[str], hyp: list[str]) -> tuple[int, int, int, int]:
    """(substitutions, deletions, insertions, correct) of a minimal alignment."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        d[i][0] = i
    for j in range(1, m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    i, j, s, dele, ins, ok = n, m, 0, 0, 0, 0
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            ok += ref[i - 1] == hyp[j - 1]
            s += ref[i - 1] != hyp[j - 1]
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            dele += 1
            i -= 1
        else:
            ins += 1
            j -= 1
    return s, dele, ins, ok


def wer(reference: str, hypothesis: str) -> dict:
    ref, hyp = normalize(reference), normalize(hypothesis)
    if not ref:
        raise ValueError("the reference has no words")
    s, dele, ins, ok = _distance(ref, hyp)
    return {"wer": round((s + dele + ins) / len(ref), 4), "substitutions": s, "deletions": dele, "insertions": ins, "correct": ok, "reference_words": len(ref)}


def number_accuracy(reference: str, hypothesis: str) -> dict | None:
    """Share of the reference's numbers (digit tokens after normalisation) that appear in the hypothesis, counted with multiplicity. None if there are none."""
    want = Counter(t for t in normalize(reference) if re.fullmatch(r"\d+(?:,\d+)?", t))
    if not want:
        return None
    have = Counter(normalize(hypothesis))
    hit = sum(min(c, have[t]) for t, c in want.items())
    return {"numbers": sum(want.values()), "found": hit, "accuracy": round(hit / sum(want.values()), 4)}


def term_accuracy(terms: list[str], hypothesis: str) -> dict:
    """Which of the named terms (names, product names, technical words) appear in the hypothesis as written (case and punctuation ignored)."""
    hyp = " ".join(normalize(hypothesis))
    found = [t for t in terms if " ".join(normalize(t)) in hyp]
    return {"terms": len(terms), "found": len(found), "missing": [t for t in terms if t not in found], "accuracy": round(len(found) / len(terms), 4) if terms else None}


def real_time_factor(processing_seconds: float, audio_seconds: float) -> float:
    """Processing time divided by audio duration: below 1 is faster than real time."""
    if audio_seconds <= 0:
        raise ValueError("the audio has no duration")
    return round(processing_seconds / audio_seconds, 4)
