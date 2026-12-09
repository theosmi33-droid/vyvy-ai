"""Measured, logged, reproducible performance decisions (owner order 09.12.2026): rules over numbers, no model that steers the engine. A decision names its inputs and the reason of every rejected
alternative, so that it can be logged and repeated with the same numbers.

  decide_speculation   which speculative-decoding variant (if any) runs on THIS hardware, from an A/B of the machine itself (`tools/spec_ab.py`, order A B B A): a variant is chosen only when it is faster than the
                       plain generation by a margin, gives the SAME answers as the plain generation and fits in the memory that is left. Otherwise speculation is off (the default).
  request_path         what happened to one request (fast path, compact route, model calls, resolved by code), read from the answer's trace, for the decision log.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Decision:
    name: str
    choice: str
    reasons: list[str] = field(default_factory=list)
    inputs: dict = field(default_factory=dict)

    def to_log(self) -> dict:
        return {"decision": self.name, "choice": self.choice, "reasons": self.reasons, "inputs": self.inputs}


def decide_speculation(comparison: dict, ram_headroom_mb: float | None, min_gain_percent: float = 5.0, min_identical: float = 1.0) -> Decision:
    """`comparison` is the `comparison` block of a spec-ab run: per variant `change_percent`, `answers_identical_to_baseline`, `ram_difference_mb`. The default is OFF: a variant must win on speed, on identical answers
    and on memory at the same time."""
    d = Decision("speculation", "off", inputs={"min_gain_percent": min_gain_percent, "min_identical": min_identical, "ram_headroom_mb": ram_headroom_mb, "variants": sorted(comparison)})
    best = None
    for name, c in sorted(comparison.items()):
        if "error" in c:
            d.reasons.append(f"{name}: keine Messung ({c['error']})")
            continue
        why = []
        if c["change_percent"] < min_gain_percent:
            why.append(f"nicht schneller genug ({c['change_percent']:+.1f} % statt mindestens {min_gain_percent:+.1f} %)")
        if c["answers_identical_to_baseline"] < min_identical:
            why.append(f"andere Antworten als die normale Erzeugung (gleich in {c['answers_identical_to_baseline'] * 100:.0f} %)")
        if ram_headroom_mb is not None and (c.get("ram_difference_mb") or 0) > ram_headroom_mb:
            why.append(f"braucht {c['ram_difference_mb']:.0f} MB mehr Speicher bei {ram_headroom_mb:.0f} MB Reserve")
        if why:
            d.reasons.append(f"{name}: abgelehnt, " + "; ".join(why))
        elif best is None or c["change_percent"] > comparison[best]["change_percent"]:
            best = name
    if best:
        d.choice = best
        d.reasons.append(f"{best}: {comparison[best]['change_percent']:+.1f} % bei gleichen Antworten und im Speicher")
    elif not d.reasons:
        d.reasons.append("keine Variante gemessen: Spekulation bleibt aus")
    return d


def request_path(trace: dict, model_calls: int) -> dict:
    """The path of one request as data: no model call (fast path or code), the route the engine used, whether the code resolved an object or a date. Counts only model calls, never program-written text."""
    route = trace.get("route") or {}
    return {"model_calls": model_calls, "fast_path": bool(route.get("_fast")) or model_calls == 0, "tool": route.get("tool"), "resolved_by_code": sorted(k for k in trace if k.endswith("_resolved_by_code") or k.endswith("_by_code") or k == "date_read_by_code"),
            "followup_of": trace.get("followup_of")}
