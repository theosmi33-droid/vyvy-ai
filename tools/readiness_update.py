#!/usr/bin/env python3
"""Controlled updates of the release register `core/release_readiness.json` (schema 2) from measured results.

    python tools/readiness_update.py show [--dod N]
    python tools/readiness_update.py record --dod N --class CLOUD_VERIFIED --commit <sha> --run <id> [--run <id>] --platform "..." --measures "..." [--model-artifact "..."] [--next "..."] [--gap "..."] [--owner "..."] [--confirmed-by "Name"]
    python tools/readiness_update.py propose --dod N --from real-chat.json [--run <id>] [--commit <sha>]

Rules that this tool enforces and the register check repeats:
  * `status` is never changed here: a person changes it after reading the evidence, in a commit of its own (nothing is raised automatically).
  * the evidence class `REAL_HARDWARE_VERIFIED` and `PRODUCT_QUALIFIED` need `--confirmed-by` (a named person); `PRODUCT_QUALIFIED` also an owner that names the independent auditor. A measurement on a hosted runner
    is `CLOUD_VERIFIED` at most, with Ersatzdaten `SIMULATED`.
  * every record carries the commit that was measured and the run IDs; the result must pass `tools/compliance_check.check_readiness` before anything is written.
  * `propose` only PRINTS the record command a measurement report would justify (for the job summary of a workflow); it writes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import compliance_check as cc  # noqa: E402

REGISTER = ROOT / "core" / "release_readiness.json"
RANK = {c: i for i, c in enumerate(cc.EVIDENCE_CLASSES)}
NEEDS_PERSON = ("REAL_HARDWARE_VERIFIED", "PRODUCT_QUALIFIED")


def load(path: Path = REGISTER) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(reg: dict, path: Path = REGISTER) -> None:
    path.write_text(json.dumps(reg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def record(reg: dict, dod: int, *, evidence_class: str, commit: str, runs: list[int], platform: str, measures: str, model_artifact: str | None = None,
           next_step: str | None = None, gap: str | None = None, owner: str | None = None, confirmed_by: str | None = None) -> dict:
    """The register with one item's tracking fields replaced. Raises ValueError when a rule is broken; the status stays as it was."""
    item = next((q for q in reg["items"] if q["dod"] == dod), None)
    if item is None:
        raise ValueError(f"DoD {dod} gibt es nicht")
    if evidence_class not in cc.EVIDENCE_CLASSES:
        raise ValueError(f"Evidenzklasse {evidence_class!r} unzulässig")
    if evidence_class in NEEDS_PERSON and not confirmed_by:
        raise ValueError(f"{evidence_class} braucht --confirmed-by (eine benannte Person); ein Lauf allein stuft nicht hoch")
    if evidence_class in ("CLOUD_VERIFIED", "REAL_HARDWARE_VERIFIED") and not (runs or item.get("runs")):
        raise ValueError(f"{evidence_class} braucht mindestens einen Lauf (--run)")
    new = {**item, "evidence_class": evidence_class, "checked_commit": commit, "platform": platform, "measures": measures}
    new["runs"] = sorted({*item.get("runs", []), *runs}, reverse=True)
    for key, val in (("model_artifact", model_artifact), ("next", next_step), ("gap", gap), ("owner", owner)):
        if val:
            new[key] = val
    if confirmed_by:
        new["confirmed_by"] = confirmed_by
    out = {**reg, "items": [new if q["dod"] == dod else q for q in reg["items"]]}
    bad = cc.check_readiness(out)
    if bad:
        raise ValueError("; ".join(bad))
    return out


def propose(report: dict, dod: int, run: str | None, commit: str | None) -> str:
    """What a measurement report of tools/real_chat_check.py justifies, as the command a person would run. Prints only."""
    steps = report.get("steps", [])
    ok = report.get("verified") is True
    cls = "CLOUD_VERIFIED" if report.get("cloud") else "REAL_HARDWARE_VERIFIED"
    mem = report.get("server_memory_after_first_chat_mb")
    measures = (f"{'alle ' + str(len(steps)) + ' Schritte bestanden' if ok else 'NICHT bestanden: ' + ', '.join(s['step'][:40] for s in steps if not s['ok'])}; "
                f"Start bis erste Antwort {report.get('start_to_first_answer_s')} s, Neustart {report.get('restart_to_normal_s')} s, Serverspeicher {mem} MB; "
                f"Startprüfung des Profils {'bestanden' if (report.get('start_check') or {}).get('ok') else 'nicht bestanden'}")
    plat = f"{report.get('platform', '?')} ({report.get('machine', '?')}), Profil {report.get('profile', '?')}"
    note = "" if cls == "CLOUD_VERIFIED" else "  # braucht --confirmed-by"
    return (f"python tools/readiness_update.py record --dod {dod} --class {cls} --commit {commit or '<sha>'} --run {run or '<run-id>'} "
            f"--platform {json.dumps(plat, ensure_ascii=False)} --measures {json.dumps(measures, ensure_ascii=False)}{note}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show")
    s.add_argument("--dod", type=int)
    r = sub.add_parser("record")
    r.add_argument("--dod", type=int, required=True)
    r.add_argument("--class", dest="cls", required=True)
    r.add_argument("--commit", required=True)
    r.add_argument("--run", type=int, action="append", default=[])
    r.add_argument("--platform", required=True)
    r.add_argument("--measures", required=True)
    r.add_argument("--model-artifact")
    r.add_argument("--next")
    r.add_argument("--gap")
    r.add_argument("--owner")
    r.add_argument("--confirmed-by")
    r.add_argument("--register", type=Path, default=REGISTER)
    p = sub.add_parser("propose")
    p.add_argument("--dod", type=int, required=True)
    p.add_argument("--from", dest="src", type=Path, required=True)
    p.add_argument("--run")
    p.add_argument("--commit")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        reg = load()
        for q in reg["items"]:
            if a.dod in (None, q["dod"]):
                print(f"{q['dod']:2} {q['status']:8} {q.get('evidence_class', '-'):22} {q.get('checked_commit', '-'):10} {q['requirement'][:60]}")
        return 0
    if a.cmd == "propose":
        print(propose(json.loads(a.src.read_text(encoding="utf-8")), a.dod, a.run, a.commit))
        return 0
    try:
        out = record(load(a.register), a.dod, evidence_class=a.cls, commit=a.commit, runs=a.run, platform=a.platform, measures=a.measures, model_artifact=a.model_artifact,
                     next_step=a.next, gap=a.gap, owner=a.owner, confirmed_by=a.confirmed_by)
    except ValueError as e:
        print(f"abgelehnt: {e}", file=sys.stderr)
        return 1
    save(out, a.register)
    print(f"DoD {a.dod}: Evidenz {a.cls}, Commit {a.commit}; Status unverändert ({next(q['status'] for q in out['items'] if q['dod'] == a.dod)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
