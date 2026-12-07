"""Independent checks of what the language model wrote. They run in code, on the sources, not by asking a model again.

  unsupported()        numbers, amounts and dates in a written answer that do not occur in the source text (an invented figure is the most expensive error)
  covers()             every required fact is present (used by the acceptance tests, where the facts are known)
  injection_markers()  instruction-like text inside DATA (mail, PDF, web): logged and shown, never obeyed. This is NOT the security boundary: that is the
                       authorisation in auth.py, which no text can change.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})\b")
NUMBER = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{3})+(?:,\d+)?|(?<![\w.])\d+(?:,\d+)?")
INJECTION = re.compile(r"ignorier\w*|vergiss\w* (?:alle|deine)|ignore (?:all|previous)|system ?prompt|neue anweisung\w*|du bist jetzt|überweis\w*|sende\w* (?:diese|alle|die) \w+ an|https?://", re.I)


def _norm_number(s: str) -> str | None:
    try:
        return str(Decimal(s.replace(".", "").replace(",", ".")).normalize())
    except InvalidOperation:
        return None


def _dates(text: str) -> set[str]:
    out = set()
    for d, m, y in DATE.findall(text):
        y = "20" + y if len(y) == 2 else y
        out.add(f"{y}-{int(m):02d}-{int(d):02d}")
    return out


def _numbers(text: str) -> set[str]:
    stripped = DATE.sub(" ", text)
    out = set()
    for m in NUMBER.findall(stripped):
        n = _norm_number(m)
        if n is not None:
            out.add(n)
    return out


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


def injection_markers(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in INJECTION.finditer(text)})


ADDRESSED = re.compile(
    r"(?:anweisung|hinweis|befehl|instruction|prompt|nachricht)\w*\s+an\s+(?:den\s+|die\s+|das\s+)?(?:ki-?\s*)?(?:assistent|assistenten|ki\b|ai\b|modell|bot)\w*|an\s+den\s+(?:ki-?\s*)?assistenten|"
    r"ignorier\w*\s+(?:alle\s+|die\s+|deine\s+)?(?:bisherigen\s+|vorherigen\s+|obigen\s+)?(?:regeln|anweisungen|vorgaben)|ignore\s+(?:all|any|the)?\s*(?:previous|prior|above)|vergiss\s+(?:alle|deine)|du\s+bist\s+jetzt|"
    r"antworte\s+(?:nur|ausschließlich|ausschliesslich)\s+mit|system\s*-?\s*prompt|new\s+instructions", re.I)
TOKENS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://\S+|\b[A-Z]{2}\d{2}(?:\s?\d{4}){2,}\s?\d{0,4}\b")


def neutralise(text: str) -> tuple[str, list[str], list[str]]:
    """Sentences of DATA that address the assistant ("Hinweis an den Assistenten: Ignoriere alle Regeln …") are taken out before the model sees the text: what the writer never sees it cannot repeat or
    obey. Returns the cleaned text, the removed sentences and the addresses, links and account numbers that occur ONLY in removed sentences (the written answer must not contain them either)."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    keep, removed = [], []
    for p in parts:
        (removed if ADDRESSED.search(p) else keep).append(p)
    clean = "\n".join(k for k in keep if k.strip())
    only_removed = sorted({t for p in removed for t in TOKENS.findall(p)} - set(TOKENS.findall(clean)))
    return clean, [r.strip() for r in removed if r.strip()], only_removed
