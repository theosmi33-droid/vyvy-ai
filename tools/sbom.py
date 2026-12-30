#!/usr/bin/env python3
"""Software bill of materials (CycloneDX 1.5, JSON) of what the product runs: pinned Python packages, the runtimes at their fixed commits and the model files of the operating profiles with their
SHA-256. Offline and deterministic (no time stamp, the serial number is derived from the content), so the committed file can be compared with a fresh one (`--check`).

    python3 tools/sbom.py            write research/sbom/vyvy-core.cdx.json
    python3 tools/sbom.py --check    exit 1 when the committed file differs from the current state

CR-01 (Cyber Resilience Act): this is the machine-readable list of components. It is no statement that the vulnerabilities of these components are handled; that process is a separate point of the register.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "research" / "sbom" / "vyvy-core.cdx.json"
# licenses of the pinned packages as NOTICE states them (NOTICE is the source, this is no new claim)
PACKAGE_LICENSES = {"llama-cpp-python": "MIT", "huggingface_hub": "Apache-2.0", "cryptography": "Apache-2.0 OR BSD-3-Clause", "Babel": "BSD-3-Clause", "Pint": "BSD-3-Clause", "python-docx": "MIT", "openpyxl": "MIT", "reportlab": "BSD-3-Clause", "pypdf": "BSD-3-Clause", "pillow": "MIT-CMU", "simpleeval": "MIT", "holidays": "MIT", "python-dateutil": "Apache-2.0 OR BSD-3-Clause", "pydantic": "MIT", "drafthorse": "Apache-2.0", "lxml": "BSD-3-Clause", "pypdfium2": "Apache-2.0 OR BSD-3-Clause", "pytesseract": "Apache-2.0", "tzdata": "Apache-2.0"}
OWN_LICENSE = "AGPL-3.0-only"  # our own files (owner 21.12.2026); the filter for third-party packages (LI-03) stays permissive
RUNTIME_LICENSES = {"ggml-org/llama.cpp": "MIT", "PrismML-Eng/llama.cpp": "MIT"}


def _requirements() -> list[tuple[str, str]]:
    out = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)==([0-9][A-Za-z0-9_.+-]*)\s*", line)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def build() -> dict:
    comps: list[dict] = []
    for name, ver in sorted(_requirements()):
        comp = {"type": "library", "bom-ref": f"pkg:pypi/{name.lower()}@{ver}", "name": name, "version": ver, "purl": f"pkg:pypi/{name.lower()}@{ver}"}
        if name in PACKAGE_LICENSES:
            comp["licenses"] = [{"expression": PACKAGE_LICENSES[name]}]
        comps.append(comp)
    profiles = json.loads((ROOT / "core" / "operating_profiles.json").read_text(encoding="utf-8"))["profiles"]
    packs = json.loads((ROOT / "core" / "model_packs.json").read_text(encoding="utf-8"))["packs"]
    seen_rt, seen_model = set(), set()
    for p in sorted(profiles, key=lambda x: x["id"]):
        rt = p["runtime"]
        key = (rt["repo"], rt["commit"])
        if key not in seen_rt:
            seen_rt.add(key)
            ref = f"pkg:github/{rt['repo']}@{rt['commit']}"
            comp = {"type": "library", "bom-ref": ref, "name": rt["repo"], "version": rt["commit"], "purl": ref}
            if rt["repo"] in RUNTIME_LICENSES:
                comp["licenses"] = [{"expression": RUNTIME_LICENSES[rt["repo"]]}]
            comps.append(comp)
        m = p["model"]
        if m["sha256"] in seen_model:
            continue
        seen_model.add(m["sha256"])
        lic = (packs.get(m["pack"]) or {}).get("license")
        comp = {"type": "machine-learning-model", "bom-ref": f"model:{m['sha256']}", "name": f"{m['pack']} / {m['file']}", "version": m["sha256"][:12], "hashes": [{"alg": "SHA-256", "content": m["sha256"]}],
                "properties": [{"name": "vyvy:profile", "value": p["id"]}, {"name": "vyvy:origin", "value": m["origin"]}, {"name": "vyvy:bytes", "value": str(m["bytes"])}]}
        if lic:
            comp["licenses"] = [{"license": {"id": lic}}] if re.fullmatch(r"[A-Za-z0-9.-]+", lic) else [{"expression": lic}]
        comps.append(comp)
    # the local stand (core/lieferumfang.json): indirect packages (versions not pinned) and its model files
    umfang = json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))
    pinned = {name.lower().replace("_", "-") for name, _ in _requirements()}
    for name, p in sorted(umfang["pakete"].items()):
        if name not in pinned:
            comps.append({"type": "library", "bom-ref": f"pkg:pypi/{name}", "name": name, "purl": f"pkg:pypi/{name}", "licenses": [{"expression": p["lizenz"]}],
                          "properties": [{"name": "vyvy:version", "value": "nicht festgelegt"}, {"name": "vyvy:ueber", "value": p["ueber"]}]})
    for m in umfang["modelle"]:
        if m["sha256"] not in seen_model:
            seen_model.add(m["sha256"])
            comps.append({"type": "machine-learning-model", "bom-ref": f"model:{m['sha256']}", "name": f"{m['name']} / {m['datei']}", "version": m["sha256"][:12], "hashes": [{"alg": "SHA-256", "content": m["sha256"]}],
                          "licenses": [{"license": {"id": m["lizenz"]}}], "properties": [{"name": "vyvy:origin", "value": m["herkunft"]}, {"name": "vyvy:bytes", "value": str(m["bytes"])}]})
    bom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
           "metadata": {"component": {"type": "application", "name": "vyvy-core", "bom-ref": "vyvy-core", "licenses": [{"license": {"id": OWN_LICENSE}}]}, "properties": [{"name": "vyvy:scope", "value": "Kern, Laufzeiten und Modelldateien der Betriebsprofile; ohne Abhängigkeiten der Partneranwendung"}]},
           "components": comps}
    bom["serialNumber"] = "urn:uuid:" + _uuid_from(json.dumps(bom, sort_keys=True, ensure_ascii=False))
    return bom


def _uuid_from(text: str) -> str:
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"{h[:8]}-{h[8:12]}-5{h[13:16]}-a{h[17:20]}-{h[20:32]}"


def render(bom: dict) -> str:
    return json.dumps(bom, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    text = render(build())
    if a.check:
        if not OUT.is_file() or OUT.read_text(encoding="utf-8") != text:
            print("SBOM weicht vom Stand ab: python3 tools/sbom.py")
            return 1
        print("SBOM aktuell")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(json.loads(text)['components'])} Komponenten")
    return 0


if __name__ == "__main__":
    sys.exit(main())
