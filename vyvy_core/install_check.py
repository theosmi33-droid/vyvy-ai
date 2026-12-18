"""Local resource check at installation or after a relevant update: NOT a model suite. The quality of an operating profile is qualified ONCE (the suites, the independent acceptance); on the customer's machine
only the resources are checked against what that profile needs: system memory, instruction set, cores, free disk space for the model file, the protection the operating system can give (os_guard.probe),
and a short speed measurement with llama-bench (prefill and decode tokens per second, https://github.com/ggml-org/llama.cpp/blob/master/tools/llama-bench/README.md).

The verdict names every problem with its numbers; nothing is changed on the machine and nothing is started by the check. A speed below the class floor (profiles.json `min_tokens_per_s`) is a finding,
not a silent downgrade: the person is told, and the supervisor keeps the model out of normal operation until a profile that fits the machine is chosen.
"""

from __future__ import annotations

import json
import shutil

from . import os_guard
from .hardware import GB, RAM_TOLERANZ, RESERVE_FOR_PARTNER_APP_BYTES, Host, Profile


def bench_argv(profile: dict, bench: str, model_path: str, threads: int, prompt_tokens: int = 512, gen_tokens: int = 128, repetitions: int = 2) -> list[str]:
    """The llama-bench command: prefill of `prompt_tokens`, decode of `gen_tokens`, the profile's own threads and micro-batch, JSON output."""
    return [bench, "-m", model_path, "-p", str(prompt_tokens), "-n", str(gen_tokens), "-t", str(threads), "-ub", str(profile["tuning"]["ubatch"]["default"]), "-r", str(repetitions), "-o", "json"]


def parse_bench(text: str) -> dict[str, float]:
    """Prefill and decode tokens per second from the JSON of llama-bench (a list of runs with n_prompt, n_gen and avg_ts); {} when the output is not that."""
    try:
        rows = json.loads(text)
    except ValueError:
        return {}
    out: dict[str, float] = {}
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get("avg_ts"), (int, float)):
            if r.get("n_prompt") and not r.get("n_gen"):
                out["prefill_tps"] = float(r["avg_ts"])
            elif r.get("n_gen") and not r.get("n_prompt"):
                out["decode_tps"] = float(r["avg_ts"])
    return out


def check(profile: dict, host: Host, cls: Profile, probe: os_guard.Probe, free_disk_bytes: int | None = None, bench: dict[str, float] | None = None, model_bytes: int | None = None) -> dict:
    """Problems (each with numbers) and notes for this machine and this operating profile. `bench` = parse_bench of a short run, or None when it was not run."""
    problems: list[str] = []
    notes: list[str] = []
    need = int(profile["resources"]["server_peak_rss_mb"] * 1_000_000)
    if host.ram_bytes is None:
        problems.append("Arbeitsspeicher unbekannt")
    else:
        if host.ram_bytes < cls.target_system_ram_bytes * RAM_TOLERANZ:
            problems.append(f"Arbeitsspeicher {host.ram_bytes / GB:.1f} GB unter dem Klassenziel {cls.target_system_ram_bytes / GB:.0f} GB")
        if host.ram_bytes - RESERVE_FOR_PARTNER_APP_BYTES < need:
            problems.append(f"nach {RESERVE_FOR_PARTNER_APP_BYTES / GB:.0f} GB für System, Datenbank und Partneranwendung bleiben {(host.ram_bytes - RESERVE_FOR_PARTNER_APP_BYTES) / GB:.1f} GB, das Profil braucht {need / GB:.1f} GB (gemessene Server-Spitze)")
    if need > cls.ai_budget_bytes:
        problems.append(f"gemessene Server-Spitze {need / GB:.1f} GB über dem Budget der Klasse {cls.ai_budget_bytes / GB:.1f} GB")
    if "avx2" not in host.flags and "neon" not in host.flags and "asimd" not in host.flags:
        problems.append("Befehlssatz: weder AVX2 noch NEON erkannt (Zielplattform AVX2); ungeprüfte Plattformen sind nicht freigegeben")
    if host.physical_cores is not None and host.physical_cores < 2:
        problems.append(f"nur {host.physical_cores} physischer Kern")
    if free_disk_bytes is not None and model_bytes is not None and free_disk_bytes < model_bytes * 1.1:
        problems.append(f"freier Plattenplatz {free_disk_bytes / GB:.1f} GB reicht nicht für die Modelldatei ({model_bytes / GB:.1f} GB)")
    if bench is None:
        notes.append("Geschwindigkeit nicht gemessen (kurzer llama-bench-Lauf fehlt)")
    else:
        if bench.get("decode_tps", 0) < cls.min_tokens_per_s:
            problems.append(f"Erzeugung {bench.get('decode_tps', 0):.1f} t/s unter der Untergrenze der Klasse ({cls.min_tokens_per_s:g} t/s)")
        if "prefill_tps" not in bench:
            notes.append("Vorbefüllung nicht gemessen")
    if not probe.can_confine:
        notes.append("Schutz des Betriebssystems nicht aktiv möglich: " + "; ".join(probe.problems or ["unbekannt"]) + " (der Wächter überwacht trotzdem von außen; ein Speicherlimit des Kernels fehlt)")
    if profile.get("os_compatibility", {}).get(host.os.split()[0].lower() if host.os else "", {}).get("verified") is not True:
        notes.append(f"Betriebssystem {host.os or '?'} für dieses Profil nicht als gemessen belegt")
    return {"profile": profile["id"], "ok": not problems, "problems": problems, "notes": notes, "bench": bench or {}, "model_suite_run": False}
