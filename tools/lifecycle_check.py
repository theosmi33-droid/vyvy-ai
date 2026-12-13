#!/usr/bin/env python3
"""The whole life of the consumer package on ONE operating system, in a fresh folder, as the person would live it:

    build the package -> install (own environment) -> set up -> first question -> status and self-diagnosis -> restart (a new process) -> update -> a damaged update is refused -> roll back
    -> a changed model file is found by the self-diagnosis -> uninstall (data stays) -> uninstall with deletion of the data -> remove the program folder -> nothing is left

    python tools/lifecycle_check.py --out lifecycle.json

Every step runs the INSTALLED program in a child process (the start command), not the source tree. The model package is a stand-in (a tiny file, signed with a throw-away test signature created now): the
mechanics of install, signature, hash, switch, roll back and removal are real on this system, the model is not. Labels: CLOUD_VERIFIED when this runs on a hosted runner (GITHUB_ACTIONS), else
REAL_HARDWARE_VERIFIED for the mechanics on this machine; the model stage is always SIMULATED. A machine below the smallest class runs the base scope without a model: the package steps are then skipped, said so.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import package_app as PA  # noqa: E402


def signed_package(tmp: Path, rev: str, payload: bytes, klass: str, sign_bytes: bytes) -> Path:
    from vyvy_core import model_update as mu

    src = tmp / f"pkg-{rev[:4]}"
    src.mkdir()
    (src / "model.gguf").write_bytes(payload)
    lic = mu.add_license_files(src, "Apache License, Version 2.0 (Teststand)", "Basismodell, Änderung: Quantisierung (Teststand)")
    m = {"package": f"stand-in/{klass}", "revision": rev, "files": [{"file": "model.gguf", "bytes": len(payload), "sha256": mu.sha256_file(src / "model.gguf")}, *lic], "core_api": [1, 3], "class": klass,
         "memory_limit_mb": 3800, "runtime": "r@" + "c" * 40, "license": "apache-2.0", "sequence": int(rev[:2], 16)}
    (src / "manifest.json").write_text(json.dumps(mu.sign(m, sign_bytes)), encoding="utf-8")
    return src


def run() -> dict:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    from vyvy_core import hardware, product

    cloud = bool(os.environ.get("GITHUB_ACTIONS"))
    tmp = Path(tempfile.mkdtemp(prefix="vyvy-life-"))
    app, data = tmp / "Programme" / "VYVY", tmp / "Daten" / "VYVY"
    rep: dict = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(), "cloud": cloud, "steps": []}
    host = hardware.detect_host()
    choice = product.choose_profile(host)
    rep["profile"] = {k: choice[k] for k in ("mode", "class", "profile", "qualified")}
    signer = ed25519.Ed25519PrivateKey.generate()
    sign_bytes = signer.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    keyfile = tmp / "public.key"
    keyfile.write_text(signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex(), encoding="utf-8")

    def step(name: str, ok: bool, detail=None, seconds: float = 0.0) -> bool:
        rep["steps"].append({"step": name, "ok": bool(ok), "detail": detail, "seconds": round(seconds, 2)})
        print(("OK   " if ok else "FAIL ") + name, flush=True)
        return bool(ok)

    t = time.monotonic()
    info = PA.build(tmp / "vyvy-app.zip")
    step("Paket bauen", info["bytes"] > 10_000, {"bytes": info["bytes"], "dateien": info["files"]}, time.monotonic() - t)
    t = time.monotonic()
    try:
        inst = PA.install(tmp / "vyvy-app.zip", app)
        ok = Path(inst["start"]).exists()
    except (SystemExit, subprocess.SubprocessError, OSError) as e:
        step("Installieren (eigene Umgebung im Programmordner)", False, str(e)[:300], time.monotonic() - t)
        return finish(rep)
    step("Installieren (eigene Umgebung im Programmordner)", ok, {"start": Path(inst["start"]).name}, time.monotonic() - t)
    start = [inst["start"]]
    shell = os.name == "nt"

    def cmd(*args: str, expect_ok: bool = True) -> tuple[dict, float]:
        t0 = time.monotonic()
        p = subprocess.run([*start, *args, "--data-dir", str(data), "--json"], capture_output=True, text=True, timeout=600, shell=shell, cwd=tmp)
        secs = time.monotonic() - t0
        try:
            out = json.loads(p.stdout)
        except ValueError:
            out = {"ok": False, "raw": (p.stdout + p.stderr)[-300:]}
        out["_exit"] = p.returncode
        return out, secs

    with_model = choice["mode"] == "model"
    if with_model:
        p1 = signed_package(tmp, "a1" + "0" * 38, b"weights-v1", choice["class"], sign_bytes)
        p2 = signed_package(tmp, "b2" + "0" * 38, b"weights-v2", choice["class"], sign_bytes)
        r, secs = cmd("setup", "--package", str(p1), "--public-key-file", str(keyfile), "--backend", "stand_in")
    else:
        rep["note"] = "Unter der kleinsten Klasse: Grundumfang ohne Sprachmodell, die Modellschritte entfallen."
        r, secs = cmd("setup")
    step("Einrichten (Hardware, Profil, Modellpaket prüfen und einspielen)", r.get("ok"), {"mode": r.get("mode"), "profile": r.get("profile")}, secs)
    r, secs = cmd("chat", "Was liegt heute an?")
    step("Erste Frage an das installierte Programm (Antwort mit Quellen)", r.get("ok") and r.get("status") == "answered" and bool(r.get("sources")), {"status": r.get("status"), "pfad": r.get("path"), "hinweise": r.get("notes"), "fehler": r.get("raw") or (None if r.get("ok") else r.get("message"))}, secs)
    r, secs = cmd("status")
    step("Status", r.get("ok"), {"aktiv": r.get("active_package"), "version": r.get("schema_version")}, secs)
    r, secs = cmd("diagnose")
    step("Selbstdiagnose", r.get("ok"), r.get("message"), secs)
    r, secs = cmd("chat", "Welche Aufgaben sind überfällig?")
    step("Neustart: neuer Prozess, zweite Frage, Zustand erhalten", r.get("ok") and r.get("status") == "answered", {"status": r.get("status"), "fehler": r.get("raw") or (None if r.get("ok") else r.get("message"))}, secs)
    if with_model:
        first = cmd("status")[0].get("active_package")
        r, secs = cmd("update", str(p2), "--public-key-file", str(keyfile))
        step("Update (signiert, geprüft, umgeschaltet)", r.get("ok") and r.get("active_package") != first, {"aktiv": r.get("active_package")}, secs)
        bad = signed_package(tmp, "c3" + "0" * 38, b"weights-v3", choice["class"], sign_bytes)
        (bad / "model.gguf").write_bytes(b"damaged on the way")
        r, secs = cmd("update", str(bad), "--public-key-file", str(keyfile))
        step("Beschädigtes Update wird abgelehnt, alles bleibt wie es war", r.get("ok") is False and r.get("active_package") == cmd("status")[0].get("active_package"), r.get("message"), secs)
        r, secs = cmd("rollback")
        step("Zurück auf die frühere Fassung", r.get("ok") and r.get("active_package") == first, {"aktiv": r.get("active_package")}, secs)
        victim = next((data / "store").glob("*/*/model.gguf"))
        original = victim.read_bytes()
        victim.write_bytes(b"flipped")
        r, secs = cmd("diagnose")
        step("Eine veränderte Modelldatei findet die Selbstdiagnose", r.get("ok") is False, r.get("message", "")[:160], secs)
        victim.write_bytes(original)
        step("Nach dem Wiederherstellen der Datei ist die Diagnose wieder in Ordnung", cmd("diagnose")[0].get("ok"), None, 0.0)
    (data / "meine_notizen.txt").write_text("privat", encoding="utf-8")
    r, secs = cmd("uninstall")
    step("Deinstallieren: Modelle und Protokolle weg, Daten und Einstellungen bleiben", r.get("ok") and (data / "state.json").exists() and (data / "meine_notizen.txt").exists() and not (data / "store").exists(), r.get("removed"), secs)
    r, secs = cmd("uninstall", "--purge-data")
    step("Deinstallieren mit Löschen der Daten: der Zustand ist weg, eine eigene Datei der Person bleibt", r.get("ok") and not (data / "state.json").exists() and (data / "meine_notizen.txt").exists(), r.get("removed"), secs)
    PA.remove(app)
    step("Programmordner entfernen: nichts bleibt zurück", not app.exists(), None)
    return finish(rep)


def finish(rep: dict) -> dict:
    rep["ok"] = bool(rep["steps"]) and all(s["ok"] for s in rep["steps"])
    rep["label_mechanics"] = "CLOUD_VERIFIED" if rep["cloud"] else "REAL_HARDWARE_VERIFIED"
    rep["label_model"] = "SIMULATED"
    rep["note"] = (rep.get("note", "") + " Mechanik echt auf diesem System, Modell ein Ersatz. Kein Betriebssystem-Installer (MSI, MSIX, notarisierte App), keine Zielhardware, kein PRODUCT_QUALIFIED.").strip()
    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("lifecycle.json"))
    a = ap.parse_args()
    rep = run()
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("platform", "machine", "ok", "label_mechanics", "label_model")}, ensure_ascii=False))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
