"""Lossless-by-construction shortening of a mail text for the writing model (P1 speed: the prefill of long mails is the largest time consumer, 363-737 tokens at about 26 tokens per second).

The original is never changed or dropped: the shortened text is only what the MODEL reads; the verification of the answer still checks against the full original, and the person can always open the original.
A segment (quoted lines, an earlier message under a reply header, a disclaimer, a signature) is removed ONLY if every FACT in it also stands in the text that is kept. A fact is a number, date, amount or time
(any token with a digit), a negation, or a word of commitment, deadline, cancellation or liability. If a segment carries a fact that the rest does not, it STAYS: so an amount, a deadline, a negation, a promise
or a contradiction in an earlier message or in a signature cannot disappear. Names are not facts here (a name that only stands in the removed part is in the header of the mail anyway, and the original stays
available). Anything uncertain stays.
"""

from __future__ import annotations

import re

_DIGITS = re.compile(r"\d[\d.,:/-]*\d|\d")
_WORDS = re.compile(r"(?i)\b(?:nicht|kein\w*|ohne|nie|niemals|keinesfalls|außer|zusage\w*|verbindlich\w*|garanti\w*|bestätig\w*|spätestens|fristgerecht|kündig\w*|storno\w*|widerruf\w*|haftung\w*|haften|rabatt\w*)\b")
_REPLY = re.compile(r"(?im)^(?:am .{5,90} schrieb .{0,80}:|on .{5,90} wrote:|-{2,}\s*(?:ursprüngliche nachricht|original message|weitergeleitete nachricht|forwarded message)\b.*|_{5,}\s*|von:\s.+\n(?:gesendet|sent):\s.+)$")
_BOILER = re.compile(r"(?i)vertraulich|confidential|irrtümlich|haftungsausschluss|disclaimer|sitz der gesellschaft|registergericht|handelsregister|geschäftsführer|ust-?id|intended recipient|nicht der richtige adressat|bitte denken sie an die umwelt")
_SIG = re.compile(r"(?m)^-- ?$")


_BUSINESS = re.compile(r"\d{1,2}\.\d{1,2}\.(?:\d{2,4})?|\d{1,2}:\d{2}|\d[\d.]*,\d{1,2}|\d+\s?(?:€|eur\b|euro\b|%|prozent\b|stück\b|tage?\b|wochen?\b|monate?\b)", re.I)
_CONTACT = re.compile(r"(?i)^\s*(?:tel|telefon|fax|mobil|handy|e-?mail|mail|web|www|http|internet|str\.|straße|plz)\b|\S+@\S+\.\S+|^\s*\d{5}\s+[A-ZÄÖÜ]")
_FOOTER_WORDS = re.compile(r"(?i)\b(?:zusage\w*|verbindlich\w*|garanti\w*|bestätig\w*|spätestens|fristgerecht|kündig\w*|storno\w*|widerruf\w*|rabatt\w*)\b")


_HEADER_LINE = re.compile(r"(?i)^\s*(?:von|from|gesendet|sent|an|to|cc|betreff|subject|datum|date|am .{5,90} schrieb.*|on .{5,90} wrote:|-{2,}.*|_{5,})\s*:?.*$")


def _without_header(text: str) -> str:
    """The reply header (who wrote when) is metadata of the thread, not a fact of its content."""
    lines = text.split("\n")
    while lines and _HEADER_LINE.match(lines[0]):
        lines.pop(0)
    return "\n".join(lines)


def facts(text: str, footer: bool = False) -> set[str]:
    """What must not get lost. Content segments (quotes, earlier messages): every number, date, amount, negation and word of commitment or liability. Footers and signatures: only dates, times, amounts, quantities and the
    words of commitment (a telephone or register number or the word liability in a disclaimer is no fact of this mail)."""
    if footer:  # line by line: a line of boilerplate or contact data only counts for dates, times, amounts, quantities and words of commitment; every other line of a footer is content and counts fully
        out: set[str] = set()
        for line in text.split("\n"):
            if _BOILER.search(line) or _CONTACT.search(line):
                out |= {m.group(0).lower().strip() for m in _BUSINESS.finditer(line)} | {m.group(0).lower() for m in _FOOTER_WORDS.finditer(line)}
            else:
                out |= facts(line)
        return out
    out = {re.sub(r"[.,:/-]+$", "", m) for m in _DIGITS.findall(text)}
    out |= {m.group(0).lower() for m in _WORDS.finditer(text)}
    return out


def _segments(body: str) -> list[tuple[str, str]]:
    """(kind, text) in order; kind is keep, quote, earlier, disclaimer or signature."""
    lines = body.split("\n")
    segs: list[tuple[str, list[str]]] = []

    def add(kind: str, line: str) -> None:
        if segs and segs[-1][0] == kind:
            segs[-1][1].append(line)
        else:
            segs.append((kind, [line]))

    i = 0
    while i < len(lines):
        line = lines[i]
        if _REPLY.match(line) or (_REPLY.match(line + "\n" + lines[i + 1] if i + 1 < len(lines) else line)):
            nxt = next((x for x in lines[i + 1:] if x.strip()), "")
            if not nxt.lstrip().startswith(">"):
                segs.append(("earlier", lines[i:]))  # a reply header without quote marks (forwarded or Outlook style): everything below is the earlier thread
                break
            add("earlier", line)  # a quoted thread: its lines carry the marks; what follows the quote (a legal footer, a signature) is judged on its own
            i += 1
            while i < len(lines) and (lines[i].lstrip().startswith(">") or not lines[i].strip()):
                add("earlier", lines[i])
                i += 1
            continue
        if _SIG.match(line):
            segs.append(("signature", lines[i:]))
            break
        if line.lstrip().startswith(">"):
            add("quote", line)
        elif _BOILER.search(line) and len(line) > 40:
            add("disclaimer", line)
        else:
            add("keep", line)
        i += 1
    return [(k, "\n".join(v)) for k, v in segs]


def trim(body: str) -> tuple[str, dict]:
    """(text for the model, report). The report names what was removed and what stayed because it carries a fact that the rest lacks."""
    segs = _segments(body or "")
    kept = [t for k, t in segs if k == "keep"]
    drop = [(k, t) for k, t in segs if k != "keep"]
    kept_facts = facts("\n".join(kept))
    removed, stayed = [], []
    out: list[str] = []
    for k, t in segs:
        if k == "keep":
            out.append(t)
            continue
        if facts(_without_header(t) if k == "earlier" else t, footer=k in ("disclaimer", "signature")) <= kept_facts:
            removed.append({"kind": k, "chars": len(t)})
        else:
            stayed.append(k)
            out.append(t)
            kept_facts |= facts(_without_header(t) if k == "earlier" else t, footer=k in ("disclaimer", "signature"))
    text = "\n".join(x for x in out if x.strip()).strip()
    shown = (text + "\n[Zitate und Fußzeilen gekürzt, das Original liegt vor.]") if removed else (body or "")
    return shown, {"chars_before": len(body or ""), "chars_after": len(shown), "removed": removed, "kept_because_of_facts": stayed, "segments": len(segs), "dropped_candidates": len(drop)}
