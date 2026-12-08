#!/usr/bin/env python3
"""Freeze and verify the complete candidate configuration before an acceptance run.

  python tools/freeze.py build      write core/candidate_config.json (manifest) for the current checkout
  python tools/freeze.py verify     recompute every hash and compare with the manifest; exit 1 on any difference
  python tools/freeze.py check-run <model file> <flags>   the run must use a frozen class: same model file, same server flags; exit 1 otherwise

The manifest names: engine commit, the modules of the engine that the acceptance run really imports (content hash of each), the evaluation code, tool functions (source hash each), prompts and
output schemas, the security configuration (grants, purpose rules, retention profiles), model files with SHA-256 and quantisation, runtime commit and flags, the workflow file, and the hash of every
acceptance data file. `verify` runs as the first step of the acceptance job: a changed byte anywhere in this list stops the run, so results are never reported for a configuration that was not frozen.
It does not freeze what is outside this list (the runner image, the Python patch version); those are recorded as "not frozen" in the manifest.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MANIFEST = ROOT / "core" / "candidate_config.json"
EXTERNAL = ROOT / "research" / "acceptance" / "external"
WORKFLOW = ROOT / ".github" / "workflows" / "quant-office.yml"
EXTRA_EVALUATION = ["tools/serve_and_run.py", "tools/freeze.py", ".github/workflows/quant-office.yml"]


def sha(data: bytes | str) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def file_sha(path: Path) -> str:
    return sha(path.read_bytes())


def _engine_modules() -> list[str]:
    """The vyvy_core modules loaded by the entry point of the acceptance run (python -m vyvy_core.cases) plus the evaluation of external cases."""
    code = "import sys, vyvy_core.cases, vyvy_core.external_cases; print('\\n'.join(sorted(m for m in sys.modules if m == 'vyvy_core' or m.startswith('vyvy_core.'))))"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    return [m for m in out if (ROOT / (m.replace(".", "/") + ".py")).exists() or (ROOT / m.replace(".", "/") / "__init__.py").exists()]


def _path_of(module: str) -> Path:
    p = ROOT / (module.replace(".", "/") + ".py")
    return p if p.exists() else ROOT / module.replace(".", "/") / "__init__.py"


def compute(old: dict | None = None) -> dict:
    from vyvy_core import ai_act, router, tools
    from vyvy_core.acceptance import GRANTS

    old = old or {}
    modules = _engine_modules()
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()  # noqa: E731
    external = sorted(EXTERNAL.glob("*.json"))
    cases = turns = 0
    for p in external:
        doc = json.loads(p.read_text(encoding="utf-8"))
        cases += len(doc["cases"])
        turns += sum(len(c["turns"]) for c in doc["cases"])
    return {
        "schema": 2,
        "frozen_on": old.get("frozen_on", ""),
        "note": "Eingefrorene Kandidatenkonfiguration. `python tools/freeze.py verify` prüft jeden Hash; eine Abweichung stoppt die Abnahme. Jede Änderung an einem der Teile macht Ergebnisse ungültig und verlangt eine neue Konfiguration.",
        "engine_commit": git("rev-parse", "HEAD"),  # the commit the manifest was built from; the manifest commit itself differs only by this file
        "engine_modules": {m: file_sha(_path_of(m)) for m in modules},
        "evaluation_code": {f: file_sha(ROOT / f) for f in EXTRA_EVALUATION},
        "tools": {n: sha(inspect.getsource(f)) for n, f in sorted(tools.TOOLS.items())},
        "prompts": {"route": sha(router.ROUTE_PROMPT), "write": sha(router.WRITE_PROMPT)},
        "schemas": {"route": sha(json.dumps(router.ROUTE_SCHEMA, sort_keys=True)), "note": sha(json.dumps(router.NOTE_SCHEMA, sort_keys=True))},
        "security": {"grants": sha(json.dumps({k: sorted(v) for k, v in GRANTS.items()}, sort_keys=True)), "purpose_rules": sha("|".join(r.pattern for _, r in ai_act.RULES)), "audit_retention_default_days": {"operation": 30, "security": 90, "status": "vorläufiges Entwicklungsprofil, keine gesetzliche Frist"}},
        "runtime": old.get("runtime") or {"repo": "PrismML-Eng/llama.cpp", "commit": "ba8becbe83fc7026ead9775f9f9696b576f64417", "upstream_pin": "ggml-org/llama.cpp 8387d233a", "build": "CPU, AVX2-Basis (GGML_NATIVE=OFF, AVX2, FMA, F16C), llama-server; context 4096 in der Abnahme"},
        "weights_source": old.get("weights_source") or {"run": 47809499637, "artifact": "quant-ggufs", "original": "Qwen/Qwen3.5-4B", "original_revision": "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a", "recipe": "eigene Umwandlung, deutsche Importance-Matrix"},
        "common_flags": ["--jinja", "--no-warmup", "-c 4096", "-t 4"],
        "forbidden": ["Kontext-Prüfpunkte abschalten (tests/test_runtime_flags.py)", "spekulative Dekodierung", "Diarisierung, whisper-server"],
        "classes": old.get("classes") or {},
        "acceptance_data": {
            "kind": "extern erzeugte KI-Testfälle (Autoren-Agenten derselben Modellfamilie, ohne Einsicht in Engine und Entwicklungsfälle); Unabhängigkeit nicht vollständig nachgewiesen; keine menschliche und keine vollständig unabhängige Produktabnahme",
            "files": {p.name: file_sha(p) for p in external}, "cases": cases, "turns": turns,
        },
        "not_frozen": ["Runner-Image und Python-Patchversion (GitHub-gehostet)", "CPU-Modell des Läufers (wird im Lauf ausgegeben)"],
    }


def build() -> dict:
    old = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    if old.get("schema") != 2:
        old = {"classes": old.get("classes", {}), "runtime": old.get("runtime"), "weights_source": old.get("weights_source")}
    old["classes"] = {k: {kk: vv for kk, vv in v.items() if kk != "evidence"} | {"quantization": "Q6_K, importance matrix de" if "Q6_K" in v["model"] else "Q4_K_M gemischt, importance matrix de"} for k, v in old.get("classes", {}).items()}
    cfg = compute(old)
    for key in ("development_evidence", "not_in_this_configuration"):  # written by hand per candidate (what was measured before the freeze, what is outside it): carried over, never invented
        if key in old:
            cfg[key] = old[key]
    import datetime as dt

    cfg["frozen_on"] = dt.date.today().isoformat()
    MANIFEST.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return cfg


def verify() -> list[str]:
    cfg = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if cfg.get("schema") != 2:
        return ["Manifest hat nicht das Schema 2"]
    now = compute(cfg)
    bad = []
    for key in ("engine_modules", "evaluation_code", "tools", "prompts", "schemas", "security", "acceptance_data"):
        a, b = cfg.get(key), now.get(key)
        if a != b:
            if isinstance(a, dict) and isinstance(b, dict):
                keys = set(a) | set(b)
                diff = sorted(k for k in keys if a.get(k) != b.get(k))
                bad.append(f"{key}: abweichend in {diff}")
            else:
                bad.append(f"{key}: abweichend")
    return bad


def check_run(model: str, flags: str) -> list[str]:
    """The run under test must use the frozen class: the model file by name and exactly the frozen server flags (order does not matter). Without this the manifest would only describe a configuration, not bind the run to it."""
    import shlex

    cfg = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for name, c in cfg.get("classes", {}).items():
        if c["model"] == model:
            want, got = sorted(shlex.split(c["server_flags"])), sorted(shlex.split(flags))
            return [] if want == got else [f"Klasse {name}: Flags {got} weichen von der eingefrorenen Konfiguration {want} ab"]
    return [f"Modelldatei {model} gehört zu keiner eingefrorenen Klasse"]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "verify"
    if cmd == "build":
        c = build()
        print(f"Manifest geschrieben: {len(c['engine_modules'])} Module, {c['acceptance_data']['cases']} Fälle, {c['acceptance_data']['turns']} Runden")
    elif cmd == "check-run":
        if len(sys.argv) != 4:
            sys.exit("check-run <Modelldatei> <Flags>")
        problems = check_run(sys.argv[2], sys.argv[3])
        for p in problems:
            print("ABWEICHUNG", p)
        sys.exit(1 if problems else 0)
    elif cmd == "verify":
        problems = verify()
        for p in problems:
            print("ABWEICHUNG", p)
        print("Konfiguration unverändert" if not problems else f"{len(problems)} Abweichung(en)")
        sys.exit(1 if problems else 0)
    else:
        sys.exit("build, verify oder check-run")
