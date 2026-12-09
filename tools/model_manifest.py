#!/usr/bin/env python3
"""Model package manifest (owner decision 09.12.2026): for every model package what it is made of, where it comes from, what was changed and what was measured, so that a package can be rebuilt and nothing is claimed that is not
documented. A field without evidence says `UNBELEGT`; the manifest never states ownership of third-party starting weights: Vyvy owns its modifications, not the weights it started from.

    python tools/model_manifest.py build <pack> <profile> [--out research/manifests/<pack>-<profile>.json] [--run-record results/run-record.json --recipe <name> --tensors tensors.json]
    python tools/model_manifest.py validate [<manifest.json> ...]      (default: research/manifests/*.json); exit 1 on a missing field or a false ownership statement
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UNBELEGT = "UNBELEGT"
OWNERSHIP = "Die Ausgangsgewichte stammen von {maker} unter {lic}; Vyvy besitzt sie nicht. Eigentum und Verantwortung von Vyvy betreffen nur die eigenen Änderungen: {changes}."
REQUIRED = ["manifest_version", "package", "status", "original", "license", "source_revision", "weight_files", "training_data_version", "training_configuration", "modified_tensors", "quantisation", "runtime", "compiler", "hardware_profile", "test_results",
            "known_limitations", "ownership_statement", "reversibility"]
CHANGE_WORDS = ("keine", "Quantisierung", "Wichtungsmatrix", "Trainingsdaten", "Feinabstimmung", "Konfiguration")


def _load(rel: str | None):
    return json.loads((ROOT / rel).read_text(encoding="utf-8")) if rel and (ROOT / rel).exists() else None


def build(pack_id: str, profile: str, packs: dict, results: dict | None = None, run_record: dict | None = None, recipe: str | None = None, tensors: dict | None = None, env: dict | None = None, today: dt.date | None = None, own_file: dict | None = None, uses_imatrix: bool = True) -> dict:
    p = packs[pack_id]
    rec_f = _load(p.provenance.get("files"))
    rec_o = _load(p.provenance.get("original"))
    fname = p.file_for(profile)
    wf = next((f for f in (rec_f or {}).get("files", []) if f["path"] == fname), None)
    maker = (rec_o or rec_f or {}).get("repo", p.repo).split("/")[0]
    modified = bool(recipe)
    rkey = f"{pack_id}/{profile}" + (f"+{recipe}" if modified else "")  # the maker's file and an own quantisation of the same package never share their test results
    changes = ("eigene Quantisierung (" + recipe + ")" + (" und eigene deutsche Wichtungsmatrix" if uses_imatrix else " ohne Wichtungsmatrix") if modified else "keine: die Datei ist die unveränderte offizielle Fassung des Herstellers beziehungsweise Dritter (Kontrollgruppe)")
    return {"manifest_version": 1, "package": f"{pack_id}/{profile}", "status": "vyvy-modified" if modified else ("unmodified-official" if wf else "no-file"), "recorded_on": (today or dt.date.today()).isoformat(),
            "original": {"repo": (rec_o or {}).get("repo", UNBELEGT), "revision": (rec_o or {}).get("revision", UNBELEGT), "record": p.provenance.get("original", UNBELEGT), "base_model": (rec_o or {}).get("base_model") or UNBELEGT},
            "license": {"card": (rec_o or rec_f or {}).get("license_name") or (rec_o or rec_f or {}).get("license") or p.license, "terms_reading": "research/license_terms.json (eigene Lesart, keine Rechtsberatung)"},
            "source_revision": (rec_f or {}).get("revision", p.revision or UNBELEGT),
            "weight_files": ([{"file": own_file["file"], "bytes": own_file["bytes"], "sha256": own_file["sha256"], "origin": own_file.get("origin", UNBELEGT)}] if own_file else [{"file": fname, "bytes": wf.get("bytes"), "sha256": wf.get("sha256"), "record": p.provenance.get("files", UNBELEGT)}] if wf else [{"file": fname, "sha256": UNBELEGT}]),
            "training_data_version": "keine eigenen Trainingsdaten" if not modified else UNBELEGT, "training_configuration": "kein eigenes Training" if not modified else UNBELEGT,
            "modified_tensors": ({"recipe": recipe, "table": tensors} if modified else "keine"),
            "quantisation": ({"recipe": recipe, "run_record": run_record} if modified else {"by": maker if wf and wf.get("path", "").endswith(".gguf") else UNBELEGT, "note": "Quantisierung des Herstellers beziehungsweise Dritter; Verfahren und Wichtungsmatrix unbelegt"}),
            "runtime": {"repo": p.runtime.get("repo"), "commit": p.runtime.get("commit"), "flags": p.flags_for(profile)}, "compiler": (run_record or {}).get("build_info") or "Release, GGML_NATIVE=OFF, AVX2, FMA, F16C, statisch (Arbeitsabläufe model-qualify.yml und vyvy-quantize.yml)",
            "hardware_profile": env or UNBELEGT, "test_results": (results or {}).get(rkey, []), "known_limitations": (results or {}).get(f"{rkey}#limits", [UNBELEGT]),
            "ownership_statement": OWNERSHIP.format(maker=maker, lic=(rec_o or rec_f or {}).get("license_name") or p.license, changes=changes),
            "reversibility": "Jede Fassung ist durch Rückkehr auf die Referenzfassung (Qwen3.5-4B, Paket qwen3.5-4b) ersetzbar; die Modellauswahl steht in core/model_packs.json, kein Hersteller-Dienst und kein automatisches Update"}


def validate(m: dict) -> list[str]:
    bad = [f"{k}: fehlt" for k in REQUIRED if k not in m or m[k] in (None, "", [], {})]
    s = m.get("ownership_statement", "")
    if "besitzt sie nicht" not in s or "Eigentum" not in s:
        bad.append("ownership_statement: muss festhalten, dass die Ausgangsgewichte fremd sind")
    if m.get("status") == "unmodified-official" and not any(w.get("sha256") and w["sha256"] != UNBELEGT for w in m.get("weight_files", [])):
        bad.append("weight_files: kein SHA-256 für eine offizielle Datei")
    if m.get("status") == "vyvy-modified" and (m.get("modified_tensors") in ("keine", None) or not m.get("quantisation")):
        bad.append("vyvy-modified: ohne Rezept und Tensortabelle")
    if m.get("status") == "vyvy-modified" and not any(w.get("sha256") and w["sha256"] != UNBELEGT and w.get("origin") for w in m.get("weight_files", [])):
        bad.append("vyvy-modified: weight_files nennt nicht die eigene Datei (SHA-256 und Herkunft)")
    rt = m.get("runtime", {})
    if len(rt.get("commit", "")) != 40:
        bad.append("runtime: kein unveränderlicher Commit")
    return bad


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(ROOT))
    from vyvy_core import model_pack

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("pack")
    b.add_argument("profile")
    b.add_argument("--out")
    b.add_argument("--run-record")
    b.add_argument("--recipe")
    b.add_argument("--tensors")
    b.add_argument("--own-file", help="file name, size in bytes and SHA-256 of the own quantisation, name:bytes:sha256 (from results/size-<recipe>.json and sha-<recipe>.txt of the run)")
    b.add_argument("--own-origin", default=UNBELEGT, help="where the file can be fetched (an artifact of a run, a record), as text")
    v = sub.add_parser("validate")
    v.add_argument("files", nargs="*", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "build":
        results = _load("research/manifests/test_results.json")
        own = None
        if a.own_file:
            n, by, sha = a.own_file.split(":")
            own = {"file": n, "bytes": int(by), "sha256": sha, "origin": a.own_origin}
        recipes = (json.loads((ROOT / "core" / "quant_recipes.json").read_text(encoding="utf-8")).get("recipes", {}) if a.recipe else {})
        m = build(a.pack, a.profile, model_pack.load(), results, json.loads(Path(a.run_record).read_text()) if a.run_record else None, a.recipe, json.loads(Path(a.tensors).read_text()) if a.tensors else None,
                  own_file=own, uses_imatrix=bool(recipes.get(a.recipe or "", {}).get("imatrix", True)))
        out = Path(a.out or ROOT / "research" / "manifests" / f"{a.pack}-{a.profile}.json")
        out.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(out, validate(m) or "vollständig")
        return 0
    files = a.files or sorted((ROOT / "research" / "manifests").glob("*-*.json"))
    rc = 0
    for f in files:
        if f.name == "test_results.json":
            continue
        bad = validate(json.loads(f.read_text(encoding="utf-8")))
        print(f.name, "ok" if not bad else bad)
        rc = rc or bool(bad)
    return rc


if __name__ == "__main__":
    sys.exit(main())
