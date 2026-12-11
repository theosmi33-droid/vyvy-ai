#!/usr/bin/env python3
"""Pick ONE clause-role candidate by VALIDATION only and report the independent holdout and the hand-written dev set for that one candidate (the others are not looked at, so the holdout cannot steer the choice).

Order of the choice: no dropped request on validation (hard condition), then the largest share of chatter dropped on validation, then the smaller threshold. The report names the wordlist rule of today beside
the candidate on the same sentences.

    python tools/router_train/select_clauses.py report1.json report2.json ... [--out selection.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def pick(reports: list[dict]) -> dict | None:
    ok = [r for r in reports if r["validation"]["dropped_requests"] == 0]
    if not ok:
        return None
    return max(ok, key=lambda r: (r["validation"]["chatter_drop_coverage"], -r["config"]["tau_chosen_on_validation"]))


def render(r: dict) -> str:
    lines = [f"Gewählt nach Validierung: Konfiguration {r['config_hash']} ({json.dumps({k: r['config'][k] for k in ('epochs', 'lr', 'l2', 'chatter_weight', 'temperature', 'tau_chosen_on_validation')})})"]
    for k in ("validation", "holdout", "dev"):
        c, w = r[k], r[k + "_wordlist_today"]
        lines.append(f"{k:10s} n={c['n']:5d} Klassifikator: Anfragen verworfen {c['dropped_requests']}, Plauderei verworfen {c['chatter_dropped']}/{c['chatter']} ({round(100 * c['chatter_drop_coverage'])} %), Fragmente verworfen {c['fragments_dropped']}"
                     f" | Wortliste heute: Anfragen verworfen {w['dropped_requests']}, Plauderei verworfen {w['chatter_dropped']}/{w['chatter']} ({round(100 * w['chatter_drop_coverage'])} %)")
        if c["dropped_request_examples"]:
            lines.append("   verworfene Anfragen (Klassifikator): " + "; ".join(c["dropped_request_examples"][:4]))
        if w["dropped_request_examples"]:
            lines.append("   verworfene Anfragen (Wortliste): " + "; ".join(w["dropped_request_examples"][:4]))
    lines.append("Holdout nach Familie (Klassifikator): " + ", ".join(f"{f} {v['dropped']}/{v['n']} verworfen" for f, v in r["holdout"]["by_family"].items() if f in ("conditional_politeness", "emotion", "meta_remark")))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("reports", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    reports = [json.load(open(p, encoding="utf-8")) for p in a.reports]
    best = pick(reports)
    if best is None:
        print("kein Kandidat ohne verworfene Anfrage auf der Validierung")
        return 1
    print(f"{len(reports)} Kandidaten, davon {sum(1 for r in reports if r['validation']['dropped_requests'] == 0)} ohne verworfene Anfrage auf der Validierung")
    print(render(best))
    if a.out:
        Path(a.out).write_text(json.dumps({"selected": best["config_hash"], "report": best}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
