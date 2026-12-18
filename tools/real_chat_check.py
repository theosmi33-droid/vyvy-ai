#!/usr/bin/env python3
"""The REAL frozen model through the product start path and the consumer entry on ANY operating system (the Linux-only `tools/product_check.py` needs root and cgroup v2).

    python tools/real_chat_check.py --profile <id> --server <llama-server[.exe]> --model <file.gguf> --out real-chat.json

What it does, in this order, and what it reports: the profile's start checks (hash of the file, resources, the protection this system can give) -> start of the real model server -> health -> the first chat of a person through
`vyvy_core/product.py` (German text work, two data questions with sources) -> the answer of the entry when the server cannot be reached -> controlled end -> RESTART of the server -> a question again -> controlled end.
Time from the start of the server to the first usable answer, memory of the server process at the end of each phase, the platform, the versions. Nothing is changed in the profile files.

Honesty: a start check that fails for this system (memory below the class target, operating system not yet verified in the profile) is REPORTED as a finding. With `--ignore-start-check` the start is made anyway AND the report says so
(`start_check_overridden: true`, label `CLOUD_VERIFIED_WITH_OVERRIDE`): that is a measurement of what the model does on this system, not a release of the profile on it.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vyvy_core import hardware, os_guard, product  # noqa: E402
from vyvy_core.runtime_launcher import Runtime, StartRefused, load_profile  # noqa: E402
from vyvy_core.supervisor import NORMAL  # noqa: E402


def memory_mb(pid: int | None) -> float | None:
    """Resident memory of one process in MB, as the system gives it; psutil where installed (Windows, macOS, Linux), else /proc."""
    if not pid:
        return None
    try:
        import psutil

        p = psutil.Process(pid)
        total = p.memory_info().rss + sum(c.memory_info().rss for c in p.children(recursive=True))
        return round(total / 1e6, 1)
    except Exception:  # noqa: BLE001 - psutil missing or the process gone: try the Linux way
        try:
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
        except OSError:
            return None
    return None


def memory_breakdown_mb(pid: int | None) -> dict | None:
    """Where the proportional memory (PSS) of the server process goes, on Linux (/proc/<pid>/smaps): the mapped model file, the heap and anonymous memory (key-value cache, compute buffers), libraries. It tells which
    switch could lower the peak without touching the model; None on systems without smaps."""
    if not pid:
        return None
    try:
        return parse_smaps(Path(f"/proc/{pid}/smaps").read_text(errors="replace"))
    except OSError:
        return None


def parse_smaps(text: str) -> dict:
    total: dict[str, float] = {"model_file": 0.0, "heap": 0.0, "anonymous": 0.0, "libraries_and_other_files": 0.0}
    cur = "anonymous"
    for line in text.splitlines():
        head = line.split()
        if head and re.fullmatch(r"[0-9a-f]+-[0-9a-f]+", head[0]):  # the header line of a mapping: address range, permissions, offset, device, inode, path
            path = " ".join(head[5:]) if len(head) > 5 else ""
            cur = "model_file" if path.endswith(".gguf") else "heap" if path == "[heap]" else "libraries_and_other_files" if path.startswith("/") else "anonymous"
        elif line.startswith("Pss:"):
            total[cur] += int(head[1]) / 1024
    return {k: round(v, 1) for k, v in total.items()} | {"total": round(sum(total.values()), 1)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--server", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--mode", choices=["performance", "low_ram"], default="performance", help="operating mode of the same model file (core/runtime_modes.json): low_ram adds the load mode -lm none")
    ap.add_argument("--ignore-start-check", action="store_true", help="start although the start check of the profile refuses this system; the report says so")
    a = ap.parse_args(argv)
    rep: dict = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(), "profile": a.profile, "cloud": bool(os.environ.get("GITHUB_ACTIONS")), "steps": [], "verified": False}
    rep["host"] = {k: getattr(hardware.detect_host(), k) for k in ("os", "cpu_model", "physical_cores", "logical_cores", "ram_bytes")}

    def step(name: str, ok: bool, detail=None) -> bool:
        rep["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
        print(("OK   " if ok else "FAIL ") + name, flush=True)
        return bool(ok)

    def finish() -> int:
        rep["verified"] = bool(rep["steps"]) and all(s["ok"] for s in rep["steps"])
        rep["label"] = ("CLOUD_VERIFIED_WITH_OVERRIDE" if rep.get("start_check_overridden") else "CLOUD_VERIFIED") if rep["cloud"] else "REAL_HARDWARE_VERIFIED"
        a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
        return 0 if rep["verified"] else 1

    work = Path(tempfile.mkdtemp(prefix="vyvy-real-"))
    prof = load_profile(a.profile)
    pr = os_guard.probe()
    rep["protection_probe"] = {k: getattr(pr, k) for k in getattr(pr, "__dataclass_fields__", {})}

    def make_runtime() -> Runtime:
        return Runtime(prof, a.server, a.model, a.port, allow_development=True, consent_cgroup=False, probe_fn=lambda: pr, server_log=str(a.out.with_name("server.log")), workdir=work / "run", mode=a.mode)

    if a.ignore_start_check:  # only for a measurement: the start check still RUNS, its result is kept in the report, and the start is made anyway
        import vyvy_core.runtime_launcher as RL

        orig_check = RL.install_check.check

        def overriding(*args, **kw):
            r = orig_check(*args, **kw)
            rep["start_check"] = {"ok": r["ok"], "problems": r["problems"]}
            rep["start_check_overridden"] = not r["ok"]  # only a refusal that was overridden is reported as an override
            return {**r, "ok": True}

        RL.install_check.check = overriding
        rep["start_check_overridden"] = False
    rt = make_runtime()
    try:
        prepared = rt.prepare()
        rep["mode"] = prepared.get("mode")  # which operating mode and which extra flags the start really used
    except StartRefused as e:
        step("Vorbereitung (Profil, Prüfsumme, Ressourcen)", False, str(e))
        return finish()
    if not a.ignore_start_check:
        rep["start_check"] = {"ok": prepared["check"]["ok"], "problems": prepared["check"]["problems"]}
        if not prepared["check"]["ok"]:
            step("Startprüfung des Profils für dieses System", False, prepared["check"]["problems"])
            return finish()
    step("Vorbereitung: Profil, Prüfsumme der Datei, Befehl aus dem Profil" + (" (Startprüfung dieses Systems: " + ("bestanden" if rep["start_check"]["ok"] else "NICHT bestanden, nur zur Messung übergangen") + ")" if a.ignore_start_check else ", Startprüfung bestanden"), True, rep["start_check"])

    def wait_normal(seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rt.tick()
            if rt.sup.state == NORMAL and rt.sup._handle is not None:
                return True
            time.sleep(0.5)
        return False

    t0 = time.monotonic()
    prot = rt.start()
    rep["protection_applied"] = {k: prot.get(k) for k in ("applied", "kind", "reason", "limits")}
    ok = wait_normal(400)
    rep["load_to_normal_s"] = round(time.monotonic() - t0, 1)
    step("Start des echten Modellservers und Gesundheitsprüfung (NORMAL)", ok, rt.sup.reason)
    if not ok:
        rt.stop("Abbruch")
        return finish()
    pid = rt.sup._handle.pid

    data = work / "data"
    product.save_state(data, {"schema_version": product.STATE_VERSION, "mode": "model", "profile": a.profile, "backend": "llama_url", "server_url": rt.url, "qualified": False, "packages": [], "datenquelle": "test"})
    asks = [("Formuliere diesen Satz höflicher: Schick mir die Zahlen heute noch.", "Textarbeit"), ("Was liegt heute an?", "Datenfrage"), ("Welche Aufgaben sind überfällig?", "zweite Datenfrage")]
    rows = []
    for q, kind in asks:
        r = product.chat(data, q, "llama_url")
        rows.append({"kind": kind, "ok": r.get("ok"), "status": r.get("status"), "seconds": r.get("seconds"), "sources": len(r.get("sources") or []), "text": (r.get("text") or r.get("message") or "")[:160]})
    rep["first_chat"] = rows
    rep["start_to_first_answer_s"] = round(rep["load_to_normal_s"] + (rows[0].get("seconds") or 0), 1)
    rep["server_memory_after_first_chat_mb"] = memory_mb(pid)
    rep["server_memory_breakdown_pss_mb"] = memory_breakdown_mb(pid)
    step("Erster Chat über den Verbrauchereinstieg: deutsche Textarbeit beantwortet", bool(rows[0]["ok"]) and rows[0]["status"] in ("written", "answered", "fallback") and len(rows[0]["text"]) > 10, rows[0])
    step("Erster Chat: Datenfragen mit Quellen beantwortet", all(r["ok"] and r["status"] == "answered" and r["sources"] > 0 for r in rows[1:]), rows[1:])
    state = product.load_state(data)
    product.save_state(data, {**state, "server_url": "http://127.0.0.1:9"})
    bad = product.chat(data, "Formuliere diesen Satz höflicher: Schick mir die Zahlen heute noch.", "llama_url")
    step("Nicht erreichbares Sprachmodell ergibt einen verständlichen Satz, keinen Absturz", bad.get("ok") is False and "antwortet gerade nicht" in (bad.get("message") or ""), bad.get("message"))
    product.save_state(data, state)
    rt.stop("kontrolliertes Ende")
    time.sleep(2)
    step("Kontrolliertes Beenden: der Serverprozess ist weg", memory_mb(pid) is None, None)

    rt2 = make_runtime()
    rt2.prepare()
    rt = rt2
    t1 = time.monotonic()
    rt.start()
    ok = wait_normal(400)
    rep["restart_to_normal_s"] = round(time.monotonic() - t1, 1)
    r = product.chat(data, "Formuliere diesen Satz höflicher: Schick mir die Zahlen heute noch.", "llama_url") if ok else {"ok": False}
    step("Neustart: der Server startet wieder, die Frage wird beantwortet", ok and r.get("ok") and r.get("status") in ("written", "answered", "fallback"), {"restart_s": rep["restart_to_normal_s"], "status": r.get("status")})
    rep["server_memory_after_restart_mb"] = memory_mb(rt.sup._handle.pid if rt.sup._handle else None)
    rt.stop("Ende des Tests")
    return finish()


if __name__ == "__main__":
    sys.exit(main())
