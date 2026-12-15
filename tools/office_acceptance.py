#!/usr/bin/env python3
"""Acceptance run on a real office machine: ONE command, one report, no technical knowledge needed beyond starting it.

    python tools/office_acceptance.py --gguf q40-ple-q3.gguf --bench llama-bench --server llama-server --out vyvy-abnahme.json [--class edge|professional]

What it does, in this order, and what it never does: (1) reads the machine (system, processor, memory, cores); (2) decides the class from the memory unless --class says otherwise; (3) checks that the model file is
the frozen file of that class (SHA-256 against core/operating_profiles.json); (4) measures decode and prefill speed with llama-bench exactly as the installation check does and judges them against the class floor
(30 tokens per second); (5) starts the real model server through the product start path, answers a first chat, stops and restarts it (tools/real_chat_check.py, WITHOUT overriding the start check of the profile),
and keeps the memory it measured. The report names every problem with its numbers. Label: REAL_HARDWARE_VERIFIED when this ran on a physical machine, CLOUD_VERIFIED on a hosted runner; PRODUCT_QUALIFIED is never
given here (only the independent acceptance can say it). It does not change anything on the machine, does not install anything and sends nothing anywhere: it writes the report file you name and nothing else.
The runtime binaries (llama-server, llama-bench) are the ones built at the commit of the profile (build flags: `runtime.build` in core/operating_profiles.json); the model file comes from the owner's archive.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from vyvy_core import hardware, install_check, os_guard  # noqa: E402
from vyvy_core import operating_profile as op  # noqa: E402

CLASS_BY_RAM_GB = (("professional", 10.8), ("edge", 0.0))  # Professional targets 12 GB of system memory with a tolerance of 10 %, Edge 8 GB


def decide_class(ram_bytes: int | None, forced: str | None) -> str:
    if forced:
        return forced
    gb = (ram_bytes or 0) / 1e9
    return next(name for name, floor in CLASS_BY_RAM_GB if gb >= floor)


def main_profile(doc: dict, cls: str) -> dict:
    hits = [p for p in doc["profiles"] if p["class"].startswith(f"{cls}-") and p["role"] == "main"]
    if len(hits) != 1:
        raise SystemExit(f"kein eindeutiges Hauptprofil für die Klasse {cls!r}")
    return hits[0]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def measure_speed(profile: dict, bench: str, gguf: str, threads: int, runner=subprocess.run) -> dict:
    argv = install_check.bench_argv(profile, bench, gguf, threads)
    r = runner(argv, capture_output=True, text=True, timeout=1800)
    return {"argv_threads": threads, "exit_code": r.returncode, "tokens_per_s": install_check.parse_bench(r.stdout) if r.returncode == 0 else {}, "stderr_tail": (r.stderr or "")[-300:] if r.returncode else ""}


def verdict_line(step: dict) -> str:
    return f"{'OK  ' if step['ok'] else 'FEHL'} {step['step']}: {step['detail']}"


def run(a: argparse.Namespace, runner=subprocess.run) -> dict:
    host = hardware.detect_host()
    cloud = bool(os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI"))
    doc = op.load()
    cls = decide_class(host.ram_bytes, a.cls)
    prof = main_profile(doc, cls)
    steps: list[dict] = []
    rep: dict = {"label": "CLOUD_VERIFIED" if cloud else "REAL_HARDWARE_VERIFIED", "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "class": cls, "profile": prof["id"], "steps": steps,
                 "host": {"os": host.os, "cpu": host.cpu_model, "physical_cores": host.physical_cores, "logical_cores": host.logical_cores, "ram_gb": round((host.ram_bytes or 0) / 1e9, 1), "flags": list(host.flags)}}

    def step(name: str, ok: bool, detail) -> bool:
        steps.append({"step": name, "ok": bool(ok), "detail": detail})
        return bool(ok)

    gguf = Path(a.gguf)
    got = sha256(gguf) if gguf.is_file() else None
    step("Modelldatei ist die eingefrorene Datei der Klasse", got == prof["model"]["sha256"], {"erwartet": prof["model"]["sha256"][:16] + "…", "gefunden": (got or "fehlt")[:16] + "…"})
    if got != prof["model"]["sha256"]:
        return rep
    cls_profile = hardware.load_profiles()[prof["class"]]
    threads = int(prof["tuning"]["threads"]["default"])
    speed = measure_speed(prof, a.bench, str(gguf), threads, runner)
    rep["speed"] = speed
    verdict = install_check.check(prof, host, cls_profile, os_guard.probe(), shutil_free(gguf.parent), speed["tokens_per_s"] or None, gguf.stat().st_size)
    rep["installation_check"] = verdict
    decode = speed["tokens_per_s"].get("decode_tps")
    step(f"Erzeugungsgeschwindigkeit mindestens {cls_profile.min_tokens_per_s:g} Token je Sekunde", decode is not None and decode >= cls_profile.min_tokens_per_s,
         {"gemessen_tokens_je_s": decode, "vorbefuellung_tokens_je_s": speed["tokens_per_s"].get("prefill_tps"), "threads": threads})
    step("Installationsprüfung des Profils für diese Maschine", verdict["ok"], verdict["problems"] or "keine Beanstandung")
    out = Path(a.out)
    chat_out = out.with_name(out.stem + "-chat.json")
    r = runner([sys.executable, str(ROOT / "tools" / "real_chat_check.py"), "--profile", prof["id"], "--server", a.server, "--model", str(gguf), "--out", str(chat_out)], capture_output=True, text=True, timeout=3600)
    chat = json.loads(chat_out.read_text(encoding="utf-8")) if chat_out.is_file() else {}
    rep["start_path"] = {"exit_code": r.returncode, "verified": chat.get("verified"), "label": chat.get("label"), "steps": chat.get("steps"), "start_check": chat.get("start_check"),
                         "server_memory_after_first_chat_mb": chat.get("server_memory_after_first_chat_mb"), "server_memory_after_restart_mb": chat.get("server_memory_after_restart_mb"),
                         "server_memory_breakdown_pss_mb": chat.get("server_memory_breakdown_pss_mb"), "load_to_normal_s": chat.get("load_to_normal_s"), "start_to_first_answer_s": chat.get("start_to_first_answer_s")}
    step("Produktstartweg: Start, erster Chat, Beenden, Neustart", r.returncode == 0 and bool(chat.get("verified")), [s["step"] for s in (chat.get("steps") or []) if not s["ok"]] or "alle Schritte bestanden")
    return rep


def shutil_free(path: Path) -> int | None:
    import shutil

    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gguf", required=True, help="the model file of the class")
    ap.add_argument("--bench", required=True, help="llama-bench built at the commit of the profile")
    ap.add_argument("--server", required=True, help="llama-server built at the commit of the profile")
    ap.add_argument("--class", dest="cls", choices=["edge", "professional"], default=None, help="default: from the memory of the machine")
    ap.add_argument("--out", default="vyvy-abnahme.json")
    a = ap.parse_args(argv)
    rep = run(a)
    rep["verified"] = bool(rep["steps"]) and all(s["ok"] for s in rep["steps"])
    rep["note"] = "Dieser Bericht belegt, was auf DIESER Maschine lief. Er ist keine Produktfreigabe: PRODUCT_QUALIFIED vergibt nur die unabhängige Abnahme."
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    h = rep["host"]
    print(f"Maschine: {h['os']}, {h['cpu']}, {h['ram_gb']} GB, {h['physical_cores']} Kerne; Klasse {rep['class']}; Kennzeichnung {rep['label']}")
    for s in rep["steps"]:
        print(verdict_line(s))
    print("Ergebnis:", "alle Schritte bestanden" if rep["verified"] else "mindestens ein Schritt nicht bestanden", "| Bericht:", a.out)
    return 0 if rep["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
