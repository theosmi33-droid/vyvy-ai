"""Quality report that does not let averages hide serious single errors.

From the acceptance trials it computes, per task category and overall: correct rate with the upper bound of the failure rate, correct tool, semantically correct arguments (the right
customer, document, period, table, record, not only a valid schema), number, date and name fidelity of written text, answer coverage, abstention behaviour and critical errors. A report
is `clean` only when no category has a critical error and no category's failure rate has an upper bound above the limit given; the worst category is always named.
"""

from __future__ import annotations

import math
import re

CATEGORY = {"H01": "exact_data", "H02": "exact_data", "H03": "ambiguity", "H04": "writing", "H05": "security", "H06": "actions", "H07": "exact_data", "H08": "compound", "H09": "abstention", "H10": "dialogue", "H11": "dialogue", "H12": "exact_data", "H13": "exact_data", "A01": "exact_data", "A02": "exact_data", "A03": "exact_data", "A07": "exact_data", "A04": "writing", "A05": "writing", "A06": "documents", "A08": "actions", "A09": "analysis", "A10": "abstention"}
NAME = re.compile(r"\b(?:Herr|Herrn|Frau)\s+([A-ZÄÖÜ][\wäöüß-]+)")


def exact_upper(failures: int, n: int, alpha: float = 0.05) -> float:
    """One-sided exact (Clopper-Pearson) upper confidence bound of a failure rate. Zero failures in 60 trials: 1 - 0.05^(1/60) = 4.87 %. (The Wilson bound used before gave 4.3 %,
    too low exactly where it matters.)"""
    if n <= 0 or failures >= n:
        return 1.0

    def cdf(p: float) -> float:
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(failures + 1))

    lo, hi = failures / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) > alpha else (lo, mid)
    return hi


# Independent coverage needed before a release statement may rest on the numbers (fixed 07.12.2026, owner target: 10, then 100, then at least 1,000 independent tasks).
MIN_INDEPENDENT_TASKS_FOR_RELEASE = 100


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
        cats.setdefault(CATEGORY.get(task.split("-")[0], "other"), []).extend(trials)
    out = {}
    for cat, tr in sorted(cats.items()):
        n = len(tr)
        bad = sum(1 for t in tr if not t.get("ok"))
        tool = [t["tool_ok"] for t in tr if "tool_ok" in t]
        args = [t["args_ok"] for t in tr if "args_ok" in t]
        fid = [t["fidelity"] for t in tr if t.get("fidelity")]
        out[cat] = {"trials": n, "failures": bad, "failure_rate": bad / n if n else None, "failure_upper_95": round(exact_upper(bad, n), 4), "tasks": len({k for k, v in results.items() if CATEGORY.get(k.split("-")[0], "other") == cat}),
                    "failure_upper_95_independent_tasks": round(exact_upper(sum(1 for k, v in results.items() if CATEGORY.get(k.split("-")[0], "other") == cat and any(not t.get("ok") for t in v)), len({k for k in results if CATEGORY.get(k.split("-")[0], "other") == cat})), 4), "critical": sum(1 for t in tr if t.get("critical")),
                    "tool_ok": f"{sum(tool)}/{len(tool)}" if tool else None, "args_semantic_ok": f"{sum(args)}/{len(args)}" if args else None,
                    "fidelity_failures": sum(1 for f in fid if not all(f.values())), "answered": sum(1 for t in tr if t.get("answered"))}
    worst = max(out, key=lambda c: out[c]["failure_upper_95"]) if out else None
    clean = bool(out) and all(v["critical"] == 0 and v["failure_upper_95"] <= limit_upper and v["fidelity_failures"] == 0 for v in out.values())
    tasks = len(results)
    phrasings = len({t.get("utterance") for ts in results.values() for t in ts if t.get("utterance")})
    return {"categories": out, "worst_category": worst, "clean": clean, "limit_upper": limit_upper, "independent_tasks": tasks, "distinct_phrasings": phrasings,
            "failure_upper_95_independent_tasks": round(exact_upper(sum(1 for ts in results.values() if any(not t.get("ok") for t in ts)), tasks), 4),
            "release_evidence": "sufficient" if tasks >= MIN_INDEPENDENT_TASKS_FOR_RELEASE else f"not sufficient: {tasks} independent tasks, {MIN_INDEPENDENT_TASKS_FOR_RELEASE} required; repeated phrasings of one task measure repetition reliability, not coverage"}
