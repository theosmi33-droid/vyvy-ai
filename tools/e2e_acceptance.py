#!/usr/bin/env python3
"""End-to-end walk through the product's own mechanics, stage by stage, with stand-ins where a real model or real hardware is needed.

    python tools/e2e_acceptance.py [--json out.json]

Stages: hardware detection -> class choice -> model provisioning (signed package, hash while copying) -> first chat -> a work task through the agent cycle path -> result check -> update with switch -> recovery (rollback,
failed update). Every stage says WHAT it used: `real` (the product function on this machine's real data) or `stand_in` (the product function on a stand-in: a tiny signed package, a scripted model). The verdict is
never "ready": stages that need the real model, the installer, real hardware or the other operating systems are listed as NOT_EXERCISED. A green run proves that the pieces fit together, not that the product is finished.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NOT_EXERCISED = [
    ("installer", "Installer-Paket bauen, installieren und entfernen auf Windows und macOS"),
    ("real_model_download", "Modellbereitstellung mit der echten Modelldatei (Größe, Prüfsumme, Offline-Quelle)"),
    ("real_first_chat", "erster Chat mit dem echten Modell auf der Zielhardware (Ladezeit, Latenz, Speicher)"),
    ("os_lifecycle", "Start, Ende, Autostart, Rechtewechsel auf Windows und macOS"),
    ("signed_update_real_signature", "signiertes Update mit der Signatur des Eigentümers (nur eine Testsignatur wurde benutzt)"),
    ("consumer_surface", "gemeinsame Verbraucheroberfläche und Selbstdiagnose in der Anwendung"),
]


def stage(name: str, level: str, fn) -> dict:
    try:
        return {"stage": name, "status": "PASS", "level": level, "note": fn()}
    except Exception as e:  # a failed stage is a finding, not a crash
        return {"stage": name, "status": "FAIL", "level": level, "note": f"{type(e).__name__}: {e}"}


def run() -> dict:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    from vyvy_core import acceptance as acc
    from vyvy_core import hardware
    from vyvy_core import model_update as mu
    from vyvy_core.auth import Identity, Ledger, Policy
    from vyvy_core.llm import Scripted
    from vyvy_core.router import Assistant

    signer = ed25519.Ed25519PrivateKey.generate()  # a throw-away test signature, created now, never stored
    sign_bytes = signer.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    verify_bytes = signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    out: list[dict] = []
    ctx: dict = {}
    tmp = Path(tempfile.mkdtemp(prefix="vyvy-e2e-"))
    store = tmp / "store"
    store.mkdir()
    who = Identity("anna", "t1", frozenset({"buero"}))

    def detect():
        ctx["host"] = hardware.detect_host()
        h = ctx["host"]
        return {"ram_gb": round((h.ram_bytes or 0) / 1e9, 1), "cores": h.physical_cores, "isa": list(h.flags)[:6], "os": h.os}

    def choose():
        profiles = hardware.load_profiles()
        ram = ctx["host"].ram_bytes
        fitting = [p for p in profiles.values() if ram and p.target_system_ram_bytes <= ram and not p.planned]
        ctx["profile"] = max(fitting, key=lambda p: p.target_system_ram_bytes) if fitting else None
        if ctx["profile"] is None:
            return {"profile": None, "note": "keine Klasse passt: die Funktionsgrenzen werden genannt, nichts wird still herabgestuft"}
        return {"profile": ctx["profile"].key, "released": ctx["profile"].released, "note": "die größte Klasse, die der Speicher trägt; Freigabestatus steht in core/operating_profiles.json"}

    def package(rev: str, payload: bytes):
        src = tmp / f"src-{rev[:4]}"
        src.mkdir()
        (src / "model.gguf").write_bytes(payload)
        lic = mu.add_license_files(src, "Apache License, Version 2.0 (Teststand)", "Basismodell, Änderung: Quantisierung (Teststand)")
        m = {"package": "stand-in/professional-8gb", "revision": rev, "files": [{"file": "model.gguf", "bytes": len(payload), "sha256": mu.sha256_file(src / "model.gguf")}, *lic], "core_api": [1, 3],
             "class": "professional-8gb", "memory_limit_mb": 8000, "runtime": "r@" + "c" * 40, "license": "apache-2.0"}
        return mu.sign(m, sign_bytes), src

    def provision():
        m, src = package("a" * 40, b"weights-v1")
        ctx["v1"] = mu.install(m, src, store, verify_bytes, 2, "professional-8gb", 8000)
        mu.write_active(store, str(ctx["v1"].relative_to(store)), None)
        problems = mu.verify_store(store, deep=True)
        assert problems == [], problems
        return {"installed": str(ctx["v1"].relative_to(store))[-12:], "store_problems": problems}

    def make_assistant(chat):
        d = acc.fixture()
        return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, agent_cycle=True)

    def first_chat():
        ans = make_assistant(lambda m, s: json.dumps({"tool": "calendar_day", "date": "heute"})).ask(who, "Was liegt heute an?", acc.CATALOG)
        assert ans.status == "answered" and ans.trace["path"]["taken"] == "established", ans.status
        return {"status": ans.status, "path": ans.trace["path"]["taken"]}

    def work_task():
        plan = {"action": "run", "steps": [{"kind": "read", "name": "tasks_overdue", "args": {}}], "branch": {"on": "$s1.tasks", "op": "gt", "value": "0", "yes": [{"kind": "read", "name": "time_sum", "args": {"period": "woche"}}],
                "no": [{"kind": "read", "name": "calendar_day", "args": {"date": "heute"}}]}, "then": "finish"}
        a = make_assistant(lambda m, s: json.dumps(plan) if s and '"run"' in json.dumps(s) else json.dumps({"tool": "none"}))
        ans = a.ask(who, "Gibt es überfällige Aufgaben? Wenn ja, zeig meine Stunden dieser Woche, sonst meine Termine heute.", acc.CATALOG)
        ctx["answer"] = ans
        assert ans.trace["path"]["taken"] == "cycle", ans.trace["path"]
        return {"path": ans.trace["path"]["taken"], "outcome": ans.trace["path"]["outcome"]}

    def result_check():
        p = ctx["answer"].trace["path"]
        assert p["conditions"] and p["permissions"] and p["evidence"]["level"] == "code_verified" and p["evidence"]["executed_actions"] == 0
        return {"evidence": p["evidence"]["level"], "skipped_branches": p["skipped"], "sources": len(ctx["answer"].sources)}

    def update():
        m, src = package("b" * 40, b"weights-v2")
        ctx["v2"] = mu.install(m, src, store, verify_bytes, 2, "professional-8gb", 8000)
        r = mu.switch(store, ctx["v2"], stop=lambda x: None, start=lambda x: None, healthy=lambda x: True)
        assert r["ok"] and r["previous"] == str(ctx["v1"].relative_to(store)), r
        return {"active": r["active"][-12:], "previous": r["previous"][-12:]}

    def recovery():
        m, src = package("c" * 40, b"weights-v3")
        v3 = mu.install(m, src, store, verify_bytes, 2, "professional-8gb", 8000)
        r = mu.switch(store, v3, stop=lambda x: None, start=lambda x: None, healthy=lambda x: False)  # the new model does not become healthy
        assert not r["ok"] and r["active"] == str(ctx["v2"].relative_to(store)), r
        back = mu.rollback(store, stop=lambda x: None, start=lambda x: None, healthy=lambda x: True)
        assert back["ok"] and back["active"] == str(ctx["v1"].relative_to(store)), back
        assert mu.verify_store(store, deep=True) == []
        return {"failed_update_stayed_on": r["active"][-12:], "rolled_back_to": back["active"][-12:], "store_clean": True}

    for name, level, fn in (("hardware_detection", "real", detect), ("class_choice", "real", choose), ("model_provisioning", "stand_in", provision), ("first_chat", "stand_in", first_chat),
                            ("work_task", "stand_in", work_task), ("result_check", "stand_in", result_check), ("update_and_switch", "stand_in", update), ("failed_update_and_rollback", "stand_in", recovery)):
        out.append(stage(name, level, fn))
    out += [{"stage": n, "status": "NOT_EXERCISED", "level": "-", "note": why} for n, why in NOT_EXERCISED]
    failed = [s["stage"] for s in out if s["status"] == "FAIL"]
    return {"stages": out, "failed": failed, "exercised": sum(s["status"] == "PASS" for s in out), "not_exercised": sum(s["status"] == "NOT_EXERCISED" for s in out),
            "verdict": "mechanics fit together" if not failed else "mechanics broken", "ready": False,
            "why_not_ready": "stages that need the real model, the installer, real hardware or the other operating systems were not exercised"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json")
    a = ap.parse_args()
    rep = run()
    text = json.dumps(rep, ensure_ascii=False, indent=1)
    print(text)
    if a.json:
        Path(a.json).write_text(text, encoding="utf-8")
    return 1 if rep["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
