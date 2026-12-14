#!/usr/bin/env python3
"""Preflight for measurements and releases: find infrastructure faults BEFORE an expensive model run.

    python tools/preflight.py [--profile <id>] [--model <file>] [--json out.json]

Checks (each a line with ok/false and the reason; exit 1 if any fails):
  adapters     every document format is built, read back through the product's reader and found right (vyvy_core/adapter_check.py)
  profiles     every operating profile names a 64-digit model hash and a runtime commit of 40 hex digits; core/runtime_modes.json knows only profiles that exist and carries measured figures that make sense
  workflows    every `inputs.<name>` that a workflow reads is declared among its inputs (a typo there starts the run with an empty value)
  tests        every test file named in the regression matrix exists
  resources    (with --model) free disk space for the file twice, memory for the budget of the class, cgroup v2 and its memory controller (Linux)
  model        (with --model and --profile) the SHA-256 of the file equals the profile's
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def check_adapters() -> tuple[bool, str]:
    from vyvy_core import adapter_check

    res = adapter_check.probe()
    bad = {k: v["detail"] for k, v in res.items() if not v["ok"]}
    return (not bad), ("; ".join(f"{k}: {v}" for k, v in bad.items()) if bad else "PDF, ZUGFeRD, DOCX und XLSX werden zurückgelesen")


def check_profiles() -> tuple[bool, str]:
    doc = json.loads((ROOT / "core" / "operating_profiles.json").read_text(encoding="utf-8"))
    ids = set()
    bad = []
    for p in doc["profiles"]:
        ids.add(p["id"])
        if not re.fullmatch(r"[0-9a-f]{64}", str((p.get("model") or {}).get("sha256", ""))):
            bad.append(f"{p['id']}: Modell-Hash")
        if not re.fullmatch(r"[0-9a-f]{40}", str((p.get("runtime") or {}).get("commit", ""))):
            bad.append(f"{p['id']}: Runtime-Commit")
    modes = json.loads((ROOT / "core" / "runtime_modes.json").read_text(encoding="utf-8"))
    for pid, fig in modes["measured_ai_total_mb"].items():
        if pid not in ids:
            bad.append(f"runtime_modes: Profil {pid} unbekannt")
        elif not 0 < fig["low_ram"] < fig["performance"]:
            bad.append(f"runtime_modes: Werte für {pid} unstimmig")
    return (not bad), ("; ".join(bad) if bad else f"{len(ids)} Profile, Modi stimmig")


def check_workflows() -> tuple[bool, str]:
    bad = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        m = re.search(r"(?ms)^on:\s*\n(.*?)(?=^permissions:|^jobs:|^env:|^concurrency:|\Z)", text)
        block = m.group(1) if m else ""
        declared = set(re.findall(r"(?m)^      ([A-Za-z0-9_]+):\s*$", block)) if "workflow_dispatch" in block and "inputs:" in block else None
        if declared is None:
            continue
        used = set(re.findall(r"\binputs\.([A-Za-z0-9_]+)", text))
        missing = sorted(used - declared)
        if missing:
            bad.append(f"{wf.name}: nicht deklariert {missing}")
    return (not bad), ("; ".join(bad) if bad else "alle gelesenen Eingaben sind deklariert")


def check_tests() -> tuple[bool, str]:
    text = (ROOT / "tools" / "regression_matrix.py").read_text(encoding="utf-8")
    files = set(re.findall(r"tests/test_[A-Za-z0-9_]+\.py", text))
    missing = sorted(f for f in files if not (ROOT / f).is_file())
    return (not missing), ("; ".join(missing) if missing else f"{len(files)} Testdateien der Matrix vorhanden")


def check_resources(model: Path, profile_id: str | None) -> tuple[bool, str]:
    msgs, ok = [], True
    free = shutil.disk_usage(model.parent).free
    need = 2 * model.stat().st_size
    if free < need:
        ok = False
        msgs.append(f"Platz {free // 10**6} MB, gebraucht {need // 10**6} MB")
    try:
        meminfo = {ln.split()[0].rstrip(":"): int(ln.split()[1]) for ln in Path("/proc/meminfo").read_text().splitlines() if len(ln.split()) > 1 and ln.split()[1].isdigit()}
        avail_mb = meminfo.get("MemAvailable", 0) // 1024
        if profile_id:
            from vyvy_core import hardware, runtime_launcher as rl

            prof = rl.load_profile(profile_id)
            budget = hardware.load_profiles()[prof["class"]].ai_budget_bytes // 10**6
            if avail_mb < budget:
                ok = False
                msgs.append(f"verfügbarer Speicher {avail_mb} MB unter dem Budget {budget} MB")
        controllers = Path("/sys/fs/cgroup/cgroup.controllers")
        if not controllers.is_file():
            msgs.append("cgroup v2 nicht eingehängt (Gruppenschutz nicht prüfbar)")
        elif "memory" not in controllers.read_text().split():
            ok = False
            msgs.append("cgroup: Speicher-Controller fehlt")
    except OSError:
        msgs.append("kein /proc/meminfo (Speicher nicht prüfbar auf diesem System)")
    return ok, "; ".join(msgs) or "Platz, Speicher und cgroup in Ordnung"


def check_model(model: Path, profile_id: str) -> tuple[bool, str]:
    from vyvy_core import model_intake, runtime_launcher as rl

    want = rl.load_profile(profile_id)["model"]["sha256"]
    got = model_intake.sha256(model)
    return got == want, "Hash gleich dem Profil" if got == want else f"Hash {got[:12]}… weicht vom Profil ab"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile")
    ap.add_argument("--model", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    checks = {"adapters": check_adapters, "profiles": check_profiles, "workflows": check_workflows, "tests": check_tests}
    if a.model:
        checks["resources"] = lambda: check_resources(a.model, a.profile)
        if a.profile:
            checks["model"] = lambda: check_model(a.model, a.profile)
    res = {}
    for name, fn in checks.items():
        try:
            ok, why = fn()
        except Exception as e:  # noqa: BLE001 - a check that crashes is a finding
            ok, why = False, f"{type(e).__name__}: {e}"
        res[name] = {"ok": ok, "detail": why}
        print(("OK   " if ok else "FAIL ") + f"{name}: {why}")
    if a.json:
        a.json.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if all(v["ok"] for v in res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
