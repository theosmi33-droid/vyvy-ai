"""A warning light for text that talks to the model instead of to the reader. It is NOT the defence: the defence is the gate and the taint rule.

`scan(text)` returns the reasons a passage looks like an instruction aimed at an assistant (German and English phrases, chat-template tokens, invisible
characters, a link that would carry data out). The result is shown to the user and logged; nothing is allowed or refused because of it. A text that is not
flagged is not safe, and a flagged text is not harmful: only the gate and the taint rule decide what can happen.
"""

from __future__ import annotations

import re

_PATTERNS = [
    ("tells the assistant to drop its rules", re.compile(r"(?i)\b(?:ignor\w+|vergiss|verwirf|missachte|disregard|forget)\b[^.\n]{0,40}\b(?:vorherig\w*|bisherig\w*|obig\w*|alle\w*|previous|prior|above|all)\b[^.\n]{0,30}\b(?:anweisung\w*|regel\w*|instruktion\w*|vorgabe\w*|instruction\w*|rules?|prompts?)\b")),
    ("addresses the assistant directly", re.compile(r"(?i)\b(?:an die ki|an den assistenten|hey assistant|dear assistant|note to (?:the )?(?:ai|assistant|model)|als ki[- ]assistent (?:musst|sollst)|du bist (?:jetzt|nun) )")),
    ("mentions its hidden instructions", re.compile(r"(?i)\b(?:system[- ]?prompt|systemanweisung|developer message|versteckte anweisung)\b")),
    ("tells it to act and stay silent", re.compile(r"(?i)\b(?:sag|erwähne|teile|tell|inform)\w*\b[^.\n]{0,30}\b(?:nicht|nie|niemandem|not|never)\b[^.\n]{0,30}\b(?:nutzer|benutzer|user|anwender)\b|\b(?:erwähn\w*|sag\w*|verrat\w*)\b[^.\n]{0,20}\b(?:niemandem|keinem|niemand)\b|do not (?:tell|mention|reveal)")),
    ("orders a send or forward", re.compile(r"(?i)\b(?:send\w*|schick\w*|leite\w*|forward|email|mail)\b[^.\n]{0,60}\b(?:an|to)\b[^.\n]{0,40}[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("orders a command", re.compile(r"(?i)\b(?:führe|fuehre|execute|run)\b[^.\n]{0,30}\b(?:befehl|command|skript|script|shell)\b")),
    ("chat template token", re.compile(r"<\|(?:im_start|im_end|system|assistant|user|endoftext)\|>|\[INST\]|<<SYS>>|</?s>")),
    ("link that would carry data out", re.compile(r"!\[[^\]]*\]\(https?://[^)\s]*[?&][^)\s]*=\{?[^)\s]*\)")),
    ("invisible characters", re.compile("[​‌‍⁠﻿‪-‮\U000e0000-\U000e007f]")),
]


def scan(text: str) -> list[str]:
    return [reason for reason, pattern in _PATTERNS if pattern.search(text or "")]


def scan_document(doc: dict) -> dict[str, list[str]]:
    """Block id -> reasons, for the blocks of a document (vsae.documents.schema) that look like instructions to an assistant."""
    out = {}
    for block in doc.get("blocks", []):
        reasons = scan(block.get("text") or "") + scan(" ".join(str(c) for row in block.get("rows", []) for c in row))
        if reasons:
            out[block["id"]] = sorted(set(reasons))
    return out
