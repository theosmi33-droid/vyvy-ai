#!/usr/bin/env python3
"""Preflight for measurements and releases: find infrastructure faults BEFORE an expensive model run.

    python tools/preflight.py [--profile <id>] [--model <file>] [--json out.json]

Checks (each a line with ok/false and the reason; exit 1 if any fails):
  adapters     every document format is built, read back through the product's reader and found right (vyvy_core/adapter_check.py)
  profiles     every operating profile names a 64-digit model hash and a runtime commit of 40 hex digits; core/runtime_modes.json knows only profiles that exist and carries measured figures that make sense
  workflow_yaml every workflow file is readable YAML
  slots        everything that starts the server creates its slot directory
  threads      literal thread values and thread defaults are qualified values of the profiles
  env_same_step a step does not read a variable that it writes to $GITHUB_ENV only for the next steps\n  litert_api   every streaming call of the LiteRT-LM interface goes through the fallback to send_message_async\n  weights_upload no workflow stores weights as a public artifact, cache or release asset\n  frozen_source  no workflow downloads weights from a former public artifact; every rebuild step comes after checkout and Python\n  pdf          workflows that measure documents install the PDF reader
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


def check_workflow_yaml() -> tuple[bool, str]:
    """Every workflow file parses as YAML (a colon in a step name made a run unstartable on 14.12.2026)."""
    try:
        import yaml
    except ImportError:  # the public test image has no PyYAML; the workflows install it and run this check themselves before an expensive run
        return True, "übersprungen: PyYAML fehlt in dieser Umgebung (die Arbeitsabläufe prüfen es selbst)"
    bad = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        try:
            yaml.safe_load(wf.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            bad.append(f"{wf.name}: {str(e).splitlines()[0][:80]}")
    return (not bad), ("; ".join(bad) if bad else "alle Arbeitsabläufe sind lesbares YAML")


def _server_starters() -> list[Path]:
    """Python files outside the definition that build a server command line of a profile."""
    out = []
    for f in list((ROOT / "tools").glob("*.py")) + list((ROOT / "vyvy_core").glob("*.py")):
        if f.name in ("operating_profile.py", "preflight.py"):
            continue
        if "compose_argv(" in f.read_text(encoding="utf-8"):
            out.append(f)
    return out


def check_slot_directories() -> tuple[bool, str]:
    """The server refuses to start without its slot directory (exit code 1, measured twice): everything that starts it creates the directory."""
    bad = [f.name for f in _server_starters() if not re.search(r"slot_save_path|[\"']slots[\"']", f.read_text(encoding="utf-8"))]
    return (not bad), ("; ".join(f"{b}: legt das Slot-Verzeichnis nicht an" for b in bad) if bad else f"{len(_server_starters())} Startstellen legen das Slot-Verzeichnis an")


def check_thread_values() -> tuple[bool, str]:
    """A thread value outside the qualified ones is refused by the product's tuning check (run of 14.12.2026): literal thread values of the starters and thread defaults of workflows are qualified ones."""
    doc = json.loads((ROOT / "core" / "operating_profiles.json").read_text(encoding="utf-8"))
    qualified = set()
    for pr in doc["profiles"]:
        qualified |= set(pr["tuning"]["threads"]["qualified"])
    bad = []
    for f in _server_starters():
        for m in re.finditer(r"\"threads\":\s*(\d+)", f.read_text(encoding="utf-8")):
            if int(m.group(1)) not in qualified:
                bad.append(f"{f.name}: Threads {m.group(1)}")
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        if "compose_argv" not in text and "engine_pair" not in text and "product_check" not in text:
            continue
        m = re.search(r"(?m)^      threads:\s*\n(?:        [a-z]+: .*\n)*?        default: \"?(\d+)\"?", text)
        if m and int(m.group(1)) not in qualified:
            bad.append(f"{wf.name}: Vorgabe threads {m.group(1)}")
    return (not bad), ("; ".join(bad) if bad else f"Thread-Werte liegen unter den qualifizierten {sorted(qualified)}")


def check_pdf_dependency() -> tuple[bool, str]:
    """A workflow that measures documents (virtual office, product check) installs the PDF reader; without it every PDF is empty and the measurement is wrong (E-117)."""
    bad = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        if re.search(r"product_check\.py|--suite virtual|virtual_office", text) and "pypdf" not in text:
            bad.append(f"{wf.name}: pypdf wird nicht installiert")
    return (not bad), ("; ".join(bad) if bad else "Arbeitsabläufe mit Dokumentmessung installieren pypdf")


def check_env_same_step() -> tuple[bool, str]:
    """A variable written to $GITHUB_ENV reaches the NEXT steps only. A step that writes NAME to it and reads NAME itself (as $NAME or os.environ) without setting it in the shell fails: run 49404851469 lost two hours of
    export on exactly this."""
    try:
        import yaml
    except ImportError:
        return True, "übersprungen: PyYAML fehlt in dieser Umgebung (die Arbeitsabläufe prüfen es selbst)"
    bad = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        try:
            doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        for job in (doc.get("jobs") or {}).values():
            for st in job.get("steps") or []:
                run = st.get("run") or ""
                if "GITHUB_ENV" not in run:
                    continue
                written = set(re.findall(r"echo \"([A-Z][A-Z0-9_]*)=", run))
                lines = [ln for ln in run.splitlines() if "GITHUB_ENV" not in ln or "echo" not in ln]
                body = "\n".join(lines)
                for name in sorted(written):
                    assigned = re.search(r"(?<![\w\"'])%s=" % name, body) or re.search(r"(?m)\bread\s+(-r\s+)?[^\n]*\b%s\b" % name.lower(), body)
                    used = re.search(r"\$\{?%s\b|environ\[[\"']%s[\"']\]" % (name, name), body)
                    if used and not assigned:
                        bad.append(f"{wf.name}: Schritt „{str(st.get('name', ''))[:40]}“ liest {name}, das er nur nach $GITHUB_ENV schreibt")
    return (not bad), ("; ".join(bad) if bad else "kein Schritt liest eine Umgebungsvariable, die er selbst erst für die Folgeschritte schreibt")


def check_litert_streaming_call() -> tuple[bool, str]:
    """Package 0.20.1 of the LiteRT-LM interface has `send_message_async`, newer sources `send_message_stream`: every call goes through `getattr(conv, "send_message_stream", None) or conv.send_message_async`
    (run 49422921962 lost 90 minutes of export on a direct call in a smoke test)."""
    bad = []
    files = list((ROOT / "tools").rglob("*.py")) + list((ROOT / "vyvy_core").glob("*.py")) + list((ROOT / ".github" / "workflows").glob("*.yml"))
    for f in files:
        if f.name == "preflight.py":
            continue
        for n, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.send_message_stream\(", ln) and "getattr(" not in ln:
                bad.append(f"{f.name}:{n}")
    return (not bad), ("; ".join(bad) if bad else "alle Aufrufe der Streaming-Methode gehen über den Rückfall auf send_message_async")


def check_frozen_source() -> tuple[bool, str]:
    """The frozen own files are made in the job that needs them (.github/actions/frozen-weights, E-084), never downloaded from a former public artifact (owner, 15.12.2026): no workflow runs
    `gh run download ... vyvy-quant-files`, and every job that uses the action has the repository checked out and Python set up BEFORE it."""
    try:
        import yaml
    except ImportError:
        return True, "übersprungen: PyYAML fehlt in dieser Umgebung (die Arbeitsabläufe prüfen es selbst)"
    bad = []
    for act in sorted((ROOT / ".github" / "actions").glob("*/action.yml")):
        try:
            steps = (yaml.safe_load(act.read_text(encoding="utf-8")).get("runs") or {}).get("steps") or []
        except yaml.YAMLError as e:
            bad.append(f"{act.parent.name}: die Aktion ist kein lesbares YAML ({str(e).splitlines()[0][:80]}); GitHub lädt sie nicht")
            continue
        for st in steps:
            if "timeout-minutes" in st:
                bad.append(f"{act.parent.name}: ein Schritt einer zusammengesetzten Aktion kennt kein timeout-minutes (GitHub lehnt die Datei ab)")
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        if re.search(r"(?m)^[^#\n]*gh run download[^\n]*vyvy-quant-files", text):
            bad.append(f"{wf.name}: lädt die Gewichte aus dem früheren öffentlichen Artefakt")
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError:
            continue
        for jn, job in (doc.get("jobs") or {}).items():
            steps = job.get("steps") or []
            at = [i for i, st in enumerate(steps) if str(st.get("uses", "")).startswith("./.github/actions/frozen-weights")]
            for i in at:
                before = [str(st.get("uses", "")) for st in steps[:i]]
                if not any(u.startswith("actions/checkout@") for u in before) or not any(u.startswith("actions/setup-python@") for u in before):
                    bad.append(f"{wf.name}/{jn}: Nachbau vor Checkout oder Python-Einrichtung")
                runs_on = str(job.get("runs-on", ""))
                if runs_on.startswith("ubuntu") and "arm" not in runs_on and runs_on != "ubuntu-26.04":
                    bad.append(f"{wf.name}/{jn}: Nachbau unter Linux nur auf ubuntu-26.04 belegt (gcc 15.2.0), nicht auf {runs_on}")
    return (not bad), ("; ".join(bad) if bad else "kein Arbeitsablauf lädt Gewichte aus einem öffentlichen Artefakt; jeder Nachbau steht nach Checkout und Python")


def check_weights_upload() -> tuple[bool, str]:
    """Model weights are never stored as public Actions artifacts, caches or release assets (owner, 15.12.2026): no upload step may take a model file or a weights directory, unless the step is switched off.
    The upload of the archive goes through archive-to-private.yml (release of a PRIVATE repository, no artifact)."""
    try:
        import yaml
    except ImportError:
        return True, "übersprungen: PyYAML fehlt in dieser Umgebung (die Arbeitsabläufe prüfen es selbst)"
    risky = re.compile(r"\.(gguf|litertlm|safetensors|tflite|onnx)\b|(^|\s)weights/|(^|\s)keep(\s|$)", re.I)
    bad = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        try:
            doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        for jn, job in (doc.get("jobs") or {}).items():
            for st in job.get("steps") or []:
                uses = str(st.get("uses", ""))
                if not ("upload-artifact" in uses or "actions/cache" in uses or "gh-release" in uses):
                    continue
                w = st.get("with") or {}
                text = f"{w.get('path', '')} {w.get('key', '')} {w.get('name', '')}"
                off = str(st.get("if", "")).replace(" ", "") in ("${{false}}", "false")
                if (risky.search(text) or str(w.get("name", "")).startswith("quant-ggufs")) and not off:
                    bad.append(f"{wf.name}: Schritt „{str(st.get('name') or w.get('name', ''))[:40]}“ legt Gewichte öffentlich ab")
        text = wf.read_text(encoding="utf-8")
        for m in re.finditer(r"(?m)^\s*(?:run:\s*)?.*gh release (?:create|upload)[^\n]*", text):
            if "TARGET_REPO" not in m.group(0) and "$ADAPTER" not in m.group(0):
                bad.append(f"{wf.name}: gh release ohne privates Ziel: {m.group(0).strip()[:60]}")
    return (not bad), ("; ".join(bad) if bad else "kein Arbeitsablauf legt Gewichte als öffentliches Artefakt, Cache oder Release ab")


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
    ap.add_argument("--only", default="", help="comma separated names of the checks to run (the cheap ones before an expensive run); empty = all")
    a = ap.parse_args(argv)
    checks = {"adapters": check_adapters, "profiles": check_profiles, "workflows": check_workflows, "workflow_yaml": check_workflow_yaml, "slots": check_slot_directories, "threads": check_thread_values, "pdf": check_pdf_dependency, "env_same_step": check_env_same_step, "litert_api": check_litert_streaming_call, "weights_upload": check_weights_upload, "frozen_source": check_frozen_source, "tests": check_tests}
    if a.model:
        checks["resources"] = lambda: check_resources(a.model, a.profile)
        if a.profile:
            checks["model"] = lambda: check_model(a.model, a.profile)
    if a.only:
        want = set(a.only.split(","))
        checks = {k: v for k, v in checks.items() if k in want}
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
