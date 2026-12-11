#!/usr/bin/env python3
"""Turns the captured upstream findings (research/upstream/history/*.jsonl, titles, labels, dates, short excerpts) into ACTIONS: every finding gets one status, a VYVY component, a failure class and a
concrete next step, by fixed deterministic rules (no model, no network). It decides nothing about the product; it orders work. Foreign text is untrusted data: it is only matched against patterns, never executed.

Status: ACTION_REQUIRED, REPRODUCE, REGRESSION_TEST, UPGRADE_CANDIDATE, BACKPORT_CANDIDATE, TRAINING_INPUT, MONITOR, ALREADY_FIXED, NOT_APPLICABLE, BLOCKED.

The version context is the one in use: LiteRT-LM 0.20.1 (released 2026-12-03, CPU, Python interface, Linux x86-64 and ARM64, Windows and macOS later), the product path never uses GPU, NPU, Android, iOS, Web or Swift. A pull
request merged after the release date is an UPGRADE_CANDIDATE; one merged before is part of the version in use (ALREADY_FIXED). Open pull requests that touch clone, cache, session or constraint code are
BACKPORT_CANDIDATE only for a person to weigh: no foreign native code is taken over unchecked.

    python tools/upstream_actions.py run [--repo owner/repo] [--out research/upstream/actions.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "research" / "upstream" / "history"
USED_RELEASE = {"google-ai-edge/LiteRT-LM": "2026-12-03"}  # date of the release in use; later merges are not part of it

OFF_PATH = re.compile(r"\b(gpu|npu|webgpu|metal|android|ios|swift|kotlin|jni|\[js\]|javascript|wasm|web\b|qualcomm|mediatek|vulkan|opencl|cuda|tpu|pixel)\b", re.I)
SECURITY = re.compile(r"cve-\d|security advisory|vulnerab|heap (?:overflow|corruption)|buffer overflow|use.after.free|path traversal|\brce\b|code execution|prompt injection|sql injection", re.I)
CLASSES = [
    ("clone_isolation", re.compile(r"clone|sibling|fork", re.I), "Isolation zwischen Geschwistersitzungen"),
    ("kv_cache", re.compile(r"kv.?cache|prefix|session|checkpoint|rollback|restore", re.I), "Zustand und Cache"),
    ("constrained_decoding", re.compile(r"constrain|grammar|regex|llguidance|json.?schema|commit token|tool.?call", re.I), "Eingeschränkte Dekodierung und Werkzeugaufrufe"),
    ("speculative", re.compile(r"specul|drafter|\bmtp\b|draft", re.I), "Spekulative Dekodierung"),
    ("memory", re.compile(r"memory|leak|oom|rss|alloc", re.I), "Speicher"),
    ("performance", re.compile(r"slow|latency|tok/?s|throughput|perf|xnnpack|thread|cpu", re.I), "Geschwindigkeit auf der CPU"),
    ("lifecycle", re.compile(r"crash|segfault|deadlock|hang|freeze|cancel|close|destroy|shutdown|exit", re.I), "Lebenszyklus und Abstürze"),
    ("platform", re.compile(r"windows|msvc|macos|arm64|aarch64|linux|musl|glibc|install|wheel|pip\b", re.I), "Plattform und Installation"),
    ("model_format", re.compile(r"litertlm|gguf|quantiz|int[248]|\bpte\b|convert|tokenizer|chat.?template|gemma", re.I), "Modellformat und Quantisierung"),
]
COMPONENT = {
    "clone_isolation": "vyvy_core/litert_engine.py (Klonpfad)", "kv_cache": "vyvy_core/litert_engine.py (Vorlagen)", "constrained_decoding": "vyvy_core/route_schema.py, router.py",
    "speculative": "litert_engine (speculative)", "memory": "Speicherprofil, operating_profiles.json", "performance": "Leistungsmessung (perf, decode-gap)", "lifecycle": "supervisor.py, litert_engine (close)",
    "platform": "Installer, plattformübergreifender Start", "model_format": "Modellpaket, Quantisierung",
}


def classify_text(text: str) -> str | None:
    for name, rx, _ in CLASSES:
        if rx.search(text):
            return name
    return None


def status_of(row: dict, fail_class: str | None) -> tuple[str, str]:
    """(status, next action) of one finding by the fixed rules; the order of the rules is the order of the priority."""
    text = f"{row.get('title', '')} {row.get('excerpt', '')[:600]}"
    kind, state, repo = row.get("kind"), row.get("state"), row.get("repo", "")
    labels = {str(x).lower() for x in row.get("labels") or []}
    if kind == "release":
        return ("UPGRADE_CANDIDATE", "Neues Paket gegen die Qualitätstore messen (Standardpfad und Klonpfad)") if row.get("state") in ("released", "prerelease") and str(row.get("created_at", ""))[:10] > USED_RELEASE.get(repo, "9999") else ("NOT_APPLICABLE", "Release liegt vor oder auf der verwendeten Version")
    if OFF_PATH.search(row.get("title", "")) and not re.search(r"\bcpu\b", text, re.I):
        return "NOT_APPLICABLE", "Betrifft GPU, NPU, Mobil oder Web, nicht den CPU-Pfad des Produkts"
    if SECURITY.search(text):
        return "ACTION_REQUIRED", "Betroffene Version gegen die SBOM prüfen (osv-scanner), Update-Kandidat vorbereiten"
    if fail_class is None:
        return "NOT_APPLICABLE", "Keine Fehlerklasse des Produkts berührt"
    merged_at = str(row.get("closed_at") or row.get("updated_at") or "")[:10]
    used = USED_RELEASE.get(repo)
    if kind == "pr":
        if row.get("merged"):
            return ("UPGRADE_CANDIDATE", "Gemergt nach dem verwendeten Release: mit dem nächsten Paket messen") if used and merged_at > used else ("ALREADY_FIXED", "In der verwendeten Version enthalten")
        if state == "open" and fail_class in ("clone_isolation", "kv_cache", "constrained_decoding", "lifecycle", "memory"):
            return "BACKPORT_CANDIDATE", "Offener Pull Request zu einer Klasse unseres Befunds: Wirkung gegen E-078 abwägen, keinen fremden nativen Code ungeprüft übernehmen"
        return "MONITOR", "Offener oder geschlossener Pull Request ohne Merge beobachten"
    if "type: feature request" in labels or "feature request" in text.lower()[:60]:
        return "MONITOR", "Wunschmerkmal beobachten"
    if state == "open" and fail_class in ("clone_isolation", "kv_cache", "constrained_decoding", "lifecycle", "memory", "platform"):
        return "REPRODUCE", "Auf der verwendeten Version in der Cloud minimal nachstellen; bei Erfolg Regressionstest"
    if state == "closed" and fail_class in ("clone_isolation", "kv_cache", "constrained_decoding", "lifecycle"):
        return "REGRESSION_TEST", "Geschlossene Meldung dieser Klasse als Prüffall der Klasse übernehmen (Herkunft und Lizenz vermerken)"
    if fail_class in ("performance", "speculative", "model_format"):
        return "MONITOR", "Messwerte in die Leistungsmessung aufnehmen, nicht blind übernehmen"
    return "MONITOR", "Beobachten"


def run(repo: str | None = None, history: Path = HISTORY) -> dict:
    items: list[dict] = []
    for f in sorted(history.glob("*.jsonl")):
        if repo and f.stem != repo.replace("/", "__"):
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            fc = classify_text(f"{r.get('title', '')} {r.get('excerpt', '')[:400]}")
            status, nxt = status_of(r, fc)
            items.append({"id": r.get("id"), "repo": r.get("repo"), "kind": r.get("kind"), "state": r.get("state"), "title": str(r.get("title", ""))[:120], "class": fc,
                          "component": COMPONENT.get(fc or "", None), "status": status, "next": nxt, "url": r.get("url")})
    by = Counter((i["repo"], i["status"]) for i in items)
    top = [i for i in items if i["status"] in ("ACTION_REQUIRED", "REPRODUCE", "BACKPORT_CANDIDATE", "UPGRADE_CANDIDATE") and i["repo"] == "google-ai-edge/LiteRT-LM"]
    top.sort(key=lambda i: ({"ACTION_REQUIRED": 0, "BACKPORT_CANDIDATE": 1, "REPRODUCE": 2, "UPGRADE_CANDIDATE": 3}[i["status"]], -int(str(i["id"]).rsplit("#", 1)[-1]) if "#" in str(i["id"]) else 0))
    return {"schema": 1, "rule_set": "deterministic v1", "used_release": USED_RELEASE, "total": len(items), "per_repo_status": {f"{k[0]}|{k[1]}": v for k, v in sorted(by.items())},
            "top_litert_lm": top[:25], "items": items}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("--repo")
    ap.add_argument("--out", type=Path, default=ROOT / "research" / "upstream" / "actions.json")
    a = ap.parse_args(argv)
    res = run(a.repo)
    a.out.write_text(json.dumps({k: v for k, v in res.items() if k != "items"} | {"items_file": a.out.with_name("actions_items.jsonl").name}, ensure_ascii=False, indent=1), encoding="utf-8")
    with a.out.with_name("actions_items.jsonl").open("w", encoding="utf-8") as f:  # per-item rows only for the runtime of the product; the other repositories are counted in the summary
        for i in res["items"]:
            if i["repo"] == "google-ai-edge/LiteRT-LM":
                f.write(json.dumps(i, ensure_ascii=False) + "\n")
    print(json.dumps({"total": res["total"], "litert_lm": dict(Counter(i["status"] for i in res["items"] if i["repo"] == "google-ai-edge/LiteRT-LM"))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
