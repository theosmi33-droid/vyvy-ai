"""Output checks and formats for de-DE, de-AT and de-CH.

Vyvy answers in German by default, in the writing of the asked country. These functions are deterministic checks on a finished text (and the formats to write it with);
they find what is wrong, they do not rewrite it:

  * the language of the text (German against English, French, Italian) by stop words, for texts long enough to say,
  * 'ß' in a Swiss text (Swiss German writes 'ss'),
  * numbers written in the wrong country's style (1,190.00 in a German text; 1.190,00 in a Swiss one),
  * dates and times in a style that is not usual here (12/04/2026, 2 PM),
  * quotes from the source that must stay verbatim (a German explanation of a French letter keeps the French sentence as it was).

Law, tax and regulation change; a rate or a rule printed here would be stale. Nothing in this module states one: current figures come from a source, with its date.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

LOCALES = ("de-DE", "de-AT", "de-CH")
ZONES = {"de-DE": "Europe/Berlin", "de-AT": "Europe/Vienna", "de-CH": "Europe/Zurich"}
_STOP = {
    "de": {"der", "die", "das", "und", "ist", "nicht", "mit", "für", "von", "den", "dem", "ein", "eine", "zu", "auf", "im", "es", "sie", "ich", "wir", "bitte", "wird", "sind", "auch"},
    "en": {"the", "and", "is", "not", "with", "for", "of", "to", "in", "it", "you", "we", "please", "are", "this", "that", "will", "have"},
    "fr": {"le", "la", "les", "et", "est", "pas", "avec", "pour", "de", "des", "un", "une", "vous", "nous", "je", "sont", "dans", "que"},
    "it": {"il", "lo", "la", "gli", "e", "è", "non", "con", "per", "di", "un", "una", "voi", "noi", "sono", "nel", "che", "del"},
}
MIN_WORDS = 12
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def detect_language(text: str) -> tuple[str | None, float]:
    """(language, share of words that are stop words of it), or (None, 0) when the text is too short to say."""
    words = [w.lower() for w in _WORD.findall(text)]
    if len(words) < MIN_WORDS:
        return None, 0.0
    shares = {lang: sum(w in stop for w in words) / len(words) for lang, stop in _STOP.items()}
    best = max(shares, key=shares.get)
    return (best, round(shares[best], 3)) if shares[best] >= 0.08 else ("other", round(shares[best], 3))


def validate_output(text: str, locale: str, quotes: list[str] | None = None) -> list[dict]:
    """Problems of a German-language output for the country: [{kind, detail, text}]. Empty means none found, not that the text is right."""
    if locale not in LOCALES:
        raise ValueError(f"locale must be one of {LOCALES}")
    issues: list[dict] = []
    lang, share = detect_language(text)
    if lang not in (None, "de"):
        issues.append({"kind": "language", "detail": f"the text reads as {lang}, not German (stop-word share {share})", "text": text[:60]})
    if locale == "de-CH" and "ß" in text:
        issues.append({"kind": "spelling", "detail": "Swiss German writes 'ss' instead of 'ß'", "text": re.search(r"\w*ß\w*", text).group(0)})
    wrong = (r"\b\d{1,3}(?:,\d{3})+\.\d{1,2}\b", "English number style (1,190.00)") if locale != "de-CH" else (r"\b\d{1,3}(?:\.\d{3})+,\d{1,2}\b", "German number style (1.190,00); Swiss usage is 1'190.00")
    for m in re.finditer(*wrong[:1], text):
        issues.append({"kind": "number", "detail": wrong[1], "text": m.group(0)})
    for m in re.finditer(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", text):
        issues.append({"kind": "date", "detail": "month/day/year is not used here; write TT.MM.JJJJ", "text": m.group(0)})
    for m in re.finditer(r"\b\d{1,2}(?::\d{2})?\s?(?:AM|PM|am|pm|a\.m\.|p\.m\.)", text):
        issues.append({"kind": "time", "detail": "use the 24-hour clock (14:30 Uhr)", "text": m.group(0)})
    for q in quotes or []:
        if q not in text:
            issues.append({"kind": "quote", "detail": "a quote from the source is missing or was changed", "text": q[:60]})
    return issues


def format_number(value, locale: str, decimals: int = 2) -> str:
    from decimal import ROUND_HALF_UP, Decimal

    q = Decimal(str(value)).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    whole, _, frac = f"{abs(q):f}".partition(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    sep, point = ("'", ".") if locale == "de-CH" else (".", ",")
    return ("-" if q < 0 else "") + sep.join(groups or ["0"]) + (point + frac if decimals else "")


def format_money(value, locale: str, currency: str | None = None) -> str:
    code = currency or ("CHF" if locale == "de-CH" else "EUR")
    return f"{format_number(value, locale)} {code}" if locale != "de-CH" else f"{code} {format_number(value, locale)}"


def format_date(d) -> str:
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def local_time(moment: datetime, locale: str) -> str:
    """'04.12.2026, 14:05 Uhr (MEZ)' for an aware datetime, in the country's zone with its current zone name."""
    from zoneinfo import ZoneInfo

    if moment.tzinfo is None:
        raise ValueError("the time needs a time zone; a naive time is not converted")
    local = moment.astimezone(ZoneInfo(ZONES[locale]))
    name = "MESZ" if local.dst() else "MEZ"
    return f"{format_date(local)}, {local.hour:02d}:{local.minute:02d} Uhr ({name})"


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
