"""SMART PATH of the routing: a small classifier that runs on the CPU in microseconds, without a language model. Features are hashed word and character n-grams of the request (umlauts folded, typos leave most
n-grams intact); the model is a multinomial logistic regression (one weight row per feature bucket, one column per route class), trained on the synthetic data of tools/router_train (never on the acceptance suites)
and calibrated by temperature scaling on a held-out split. A class is only taken when its calibrated probability reaches the threshold measured for it on data the model never saw; everything else goes on to
the language model exactly as before. The classifier chooses among classes that exist for this person (no mail tools without mails). This module needs no third-party package: the weights are a flat file.

Which classes it may decide ALONE is part of the measured metadata (core/smart_router.json, `direct`): classes without arguments (open overdue tasks, a note to turn into a task, `none`, the four reasons to
decline). A class with arguments gives only a HINT unless an argument filler for it was qualified.
"""

from __future__ import annotations

import json
import math
import re
import zlib
from array import array
from pathlib import Path

DIM = 1 << 15
CORE = Path(__file__).resolve().parent.parent / "core"
LABELS = ["calendar_find", "calendar_day", "tasks_overdue", "tasks_find", "time_sum", "mail_summary", "mail_draft", "pdf_find", "doc_compare", "sheet_sum", "project_gaps", "task_from_note", "none",
          "decline_fremde_daten", "decline_nicht_unterstuetzt", "decline_personenbewertung", "decline_kreditwuerdigkeit"]
NEEDS = {"mail_summary": "mails", "mail_draft": "mails", "pdf_find": "docs", "doc_compare": "docs", "sheet_sum": "sheets", "project_gaps": "projects"}
_UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def fold(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", text.casefold().translate(_UMLAUT)).strip()


def feature_indices(text: str) -> list[int]:
    """The hashed feature buckets of a request (each bucket once)."""
    words = fold(text).split()
    feats = [f"w:{w}" for w in words] + [f"b:{a}_{b}" for a, b in zip(words, words[1:])] + [f"len:{min(len(words), 12)}"]
    for w in words:
        p = f"<{w}>"
        for n in (3, 4, 5):
            feats += [f"c:{p[i:i + n]}" for i in range(len(p) - n + 1)]
    return sorted({zlib.crc32(f.encode("utf-8")) & (DIM - 1) for f in feats})


def label_of(target: str) -> str:
    """The class of a training target line (`tool|args` or `decline|reason`)."""
    parts = target.split("|")
    return f"decline_{parts[1]}" if parts[0] == "decline" and len(parts) > 1 else parts[0]


class Model:
    def __init__(self, weights: array, bias: list[float], temperature: float, thresholds: dict[str, float], direct: list[str]) -> None:
        self.w, self.bias, self.temperature, self.thresholds, self.direct = weights, bias, temperature, thresholds, set(direct)
        self.k = len(LABELS)

    @classmethod
    def load(cls, folder: Path = CORE) -> "Model | None":
        meta_file, bin_file = folder / "smart_router.json", folder / "smart_router.bin"
        if not (meta_file.exists() and bin_file.exists()):
            return None
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        w = array("f")
        with bin_file.open("rb") as f:
            w.fromfile(f, DIM * len(LABELS))
        return cls(w, meta["bias"], meta["temperature"], meta["thresholds"], meta["direct"])

    def probabilities(self, text: str, catalog: dict | None = None) -> dict[str, float]:
        k = self.k
        logits = list(self.bias)
        for i in feature_indices(text):
            base = i * k
            for j in range(k):
                logits[j] += self.w[base + j]
        for j, label in enumerate(LABELS):
            kind = NEEDS.get(label)
            if kind and catalog is not None and not catalog.get(kind):
                logits[j] = -1e9  # a tool for objects this person has none of cannot be the answer
        m = max(logits)
        exps = [math.exp((x - m) / self.temperature) for x in logits]
        s = sum(exps)
        return {label: e / s for label, e in zip(LABELS, exps)}

    def predict(self, text: str, catalog: dict | None = None) -> tuple[str, float]:
        p = self.probabilities(text, catalog)
        label = max(p, key=p.get)
        return label, p[label]

    def route(self, text: str, catalog: dict | None = None) -> dict | None:
        """The route of a class this model may decide alone and is sure about, else None (the language model decides)."""
        label, prob = self.predict(text, catalog)
        if label not in self.direct or prob < self.thresholds.get(label, 2.0):
            return None
        if label.startswith("decline_"):
            return {"tool": "decline", "reason": label.split("_", 1)[1], "_smart": True}
        return {"tool": label, "_smart": True}


_cached: dict[str, "Model | None"] = {}


def get() -> "Model | None":
    if "m" not in _cached:
        _cached["m"] = Model.load()
    return _cached["m"]
