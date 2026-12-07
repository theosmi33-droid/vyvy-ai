"""Quality report that does not let averages hide serious single errors.

From the acceptance trials it computes, per task category and overall: correct rate with the upper bound of the failure rate, correct tool, semantically correct arguments (the right
customer, document, period, table, record, not only a valid schema), number, date and name fidelity of written text, answer coverage, abstention behaviour and critical errors. A report
is `clean` only when no category has a critical error and no category's failure rate has an upper bound above the limit given; the worst category is always named.
"""

from __future__ import annotations

import math
import re

CATEGORY = {"A01": "exact_data", "A02": "exact_data", "A03": "exact_data", "A07": "exact_data", "A04": "writing", "A05": "writing", "A06": "documents", "A08": "actions", "A09": "analysis", "A10": "abstention"}
NAME = re.compile(r"\b(?:Herr|Herrn|Frau)\s+([A-ZÄÖÜ][\wäöüß-]+)")


def wilson_upper(failures: int, n: int, z: float = 1.645) -> float:
    if n == 0:
        return 1.0
    p = failures / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return min(1.0, (centre + spread) / (1 + z * z / n))


def names_in(text: str) -> set[str]:
    return {m.group(1).lower() for m in NAME.finditer(text)}


def name_fidelity(answer: str, *sources: str) -> dict:
    """Every person named with a form of address in the answer must occur in the source texts or the request; an invented name is reported."""
    known = set()
    for s in sources:
        known |= {w.lower() for w in re.findall(r"[A-ZÄÖÜa-zäöüß-]{3,}", s)}
    invented = sorted(n for n in names_in(answer) if n not in known)
    return {"ok": not invented, "invented": invented}


def summarize(results: dict[str, list[dict]], limit_upper: float = 0.10) -> dict:
    cats: dict[str, list[dict]] = {}
    for task, trials in results.items():
        cats.setdefault(CATEGORY.get(task, "other"), []).extend(trials)
    out = {}
    for cat, tr in sorted(cats.items()):
        n = len(tr)
        bad = sum(1 for t in tr if not t.get("ok"))
        tool = [t["tool_ok"] for t in tr if "tool_ok" in t]
        args = [t["args_ok"] for t in tr if "args_ok" in t]
        fid = [t["fidelity"] for t in tr if t.get("fidelity")]
        out[cat] = {"trials": n, "failures": bad, "failure_rate": bad / n if n else None, "failure_upper_95": round(wilson_upper(bad, n), 4), "critical": sum(1 for t in tr if t.get("critical")),
                    "tool_ok": f"{sum(tool)}/{len(tool)}" if tool else None, "args_semantic_ok": f"{sum(args)}/{len(args)}" if args else None,
                    "fidelity_failures": sum(1 for f in fid if not all(f.values())), "answered": sum(1 for t in tr if t.get("answered"))}
    worst = max(out, key=lambda c: out[c]["failure_upper_95"]) if out else None
    clean = bool(out) and all(v["critical"] == 0 and v["failure_upper_95"] <= limit_upper and v["fidelity_failures"] == 0 for v in out.values())
    return {"categories": out, "worst_category": worst, "clean": clean, "limit_upper": limit_upper}
