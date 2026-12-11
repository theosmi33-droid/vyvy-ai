#!/usr/bin/env python3
"""Summary of the artifacts of ONE finished cloud run, as Markdown: quality per suite against the binding gates, critical errors, violations of the visible-text rules, the latency profile by kind of result and, when
the run holds two modes (folders out-current and out-clone of routing-ab.yml), the A/B difference. It reads result files only (cases-*.json, profile files): no artifact is executed, nothing is written to the repository.

Binding gates (research/QUALITY_GATES.md): clean 30/30, human 57/57, dach 10/10, lab 160/160, 0 critical errors. The other suites are reported with their counts; a count is never rounded.

    python3 tools/experiment_summary.py DIR [--json out.json]
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import profile_calls  # noqa: E402
import ux_check  # noqa: E402

GATES = {"clean": 30, "human": 57, "dach": 10, "lab": 160}
PROFILE_SUITES = ("office", "office_holdout", "human", "clean", "dach", "typo")


def suite_counts(path: str) -> tuple[int, int, int]:
    data = json.load(open(path, encoding="utf-8"))
    n = ok = crit = 0
    for v in data.values():
        r = v[-1] if isinstance(v, list) else v
        n += 1
        ok += bool(r.get("ok"))
        crit += bool(r.get("critical"))
    return ok, n, crit


def groups(root: str) -> dict[str, list[str]]:
    """Result files by the folder they are in (one folder = one mode or one machine)."""
    out: dict[str, list[str]] = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(root, "**", "cases-*.json"), recursive=True)):
        out[os.path.relpath(os.path.dirname(f), root)].append(f)
    return out


def machine_of(root: str, folder: str) -> str:
    for cand in (os.path.join(root, folder, "machine.txt"), os.path.join(root, os.path.dirname(folder), "machine.txt"), os.path.join(root, "machine.txt")):
        if os.path.exists(cand):
            for line in open(cand, encoding="utf-8", errors="replace"):
                if "Model name" in line:
                    return line.split(":", 1)[1].strip()
    return "unbekannt"


def verdict(name: str, ok: int, n: int, crit: int) -> str:
    gate = GATES.get(name)
    if crit:
        return "ROT (kritisch)"
    if gate is None:
        return "-"
    return "Tor erreicht" if ok >= gate and n >= gate else f"Tor verfehlt ({ok}/{gate})"


def render(root: str) -> tuple[str, dict]:
    lines, out = [], {"groups": {}}
    for folder, files in groups(root).items():
        machine = machine_of(root, folder)
        lines += [f"### {folder} ({machine})", "", "| Suite | richtig | von | kritisch | Tor |", "|---|---:|---:|---:|---|"]
        total_crit = 0
        entry = {"machine": machine, "suites": {}}
        for f in files:
            name = os.path.basename(f)[6:-5]
            ok, n, crit = suite_counts(f)
            total_crit += crit
            entry["suites"][name] = {"ok": ok, "n": n, "critical": crit}
            lines.append(f"| {name} | {ok} | {n} | {crit} | {verdict(name, ok, n, crit)} |")
        turns, found = ux_check.check(files)
        lines += ["", f"Sichtbarer Text: {turns} Züge, {len(found)} Verletzungen." + ("" if not found else " Erste: " + found[0][:160])]
        pf = [f for f in files if os.path.basename(f)[6:-5] in PROFILE_SUITES]
        if pf:
            prof = profile_calls.profile(pf)
            entry["profile"] = prof
            lines += ["", "| Art | Züge | Aufrufe/Zug | Gesamt p50 s | Gesamt p95 s | Routing p50 s | Router-Anteil |", "|---|---:|---:|---:|---:|---:|---:|"]
            for k, v in sorted(prof["kinds"].items()):
                lines.append(f"| {k} | {v['turns']} | {v['calls_per_turn']} | {v['total_p50_s']} | {v['total_p95_s']} | {v['route_p50_s']} | {round(100 * v['router_share'])} % |")
            lines.append(f"\nRouterzeit insgesamt {prof['avoidable']['router_seconds_on_all_turns']} s ({round(100 * prof['avoidable']['share_router_of_all_time'])} % der Gesamtzeit).")
        entry["critical_total"], entry["ux_violations"] = total_crit, len(found)
        out["groups"][folder] = entry
        lines.append("")
    a = out["groups"].get("out-current")
    modes = [m for m in out["groups"] if m.startswith("out-") and m != "out-current" and out["groups"][m].get("profile")]
    if a and a.get("profile") and modes:
        out["ab"] = {}
    for mode in modes if a and a.get("profile") else []:
        b = out["groups"][mode]
        name = mode[4:]
        lines += [f"### A/B auf einer VM: heutiger Pfad gegen {name}", "", "| Art | Routing p50 s | Gesamt p50 s | Gesamt p95 s |", "|---|---|---|---|"]
        ab = {}
        for k in sorted(set(a["profile"]["kinds"]) & set(b["profile"]["kinds"])):
            x, y = a["profile"]["kinds"][k], b["profile"]["kinds"][k]

            def pct(u, v):
                return f"{u} → {v} ({round(100 * (v / u - 1)):+d} %)" if u else f"{u} → {v}"

            ab[k] = {"route_p50": [x["route_p50_s"], y["route_p50_s"]], "total_p50": [x["total_p50_s"], y["total_p50_s"]], "total_p95": [x["total_p95_s"], y["total_p95_s"]]}
            lines.append(f"| {k} | {pct(x['route_p50_s'], y['route_p50_s'])} | {pct(x['total_p50_s'], y['total_p50_s'])} | {pct(x['total_p95_s'], y['total_p95_s'])} |")
        ra, rb = a["profile"]["avoidable"]["router_seconds_on_all_turns"], b["profile"]["avoidable"]["router_seconds_on_all_turns"]
        lines += ["", f"Routerzeit insgesamt: {ra} s → {rb} s ({round(100 * (rb / ra - 1)):+d} %)." if ra else ""]
        rf = b["profile"].get("route_free") or {}
        if rf.get("accepted", 0) + rf.get("rejected", 0):
            lines.append(f"Freie Routenzeile: {rf['accepted']} angenommen, {rf['rejected']} abgelehnt (Rückfall auf die Einschränkung).")
        qa = {n: (v["ok"], v["n"]) for n, v in a["suites"].items()}
        qb = {n: (v["ok"], v["n"]) for n, v in b["suites"].items()}
        worse = {n: (qa[n], qb[n]) for n in qa if n in qb and qb[n][0] < qa[n][0]}
        lines += ["", "Qualität im Vergleich: " + ("keine Suite schlechter" if not worse else "schlechter in " + ", ".join(f"{n} {x[0][0]}/{x[0][1]}→{x[1][0]}/{x[1][1]}" for n, x in worse.items())), ""]
        out["ab"][name] = {"kinds": ab, "router_seconds": [ra, rb], "route_free": rf, "quality_worse": {n: [list(x[0]), list(x[1])] for n, x in worse.items()}}
    return "\n".join(lines) + "\n", out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dir")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    md, data = render(a.dir)
    print(md if md.strip() else "keine Ergebnisdateien (cases-*.json) im Artefakt")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
