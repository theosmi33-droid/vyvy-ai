"""CR-01: the software bill of materials is deterministic, complete for the operating profiles and not stale."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import sbom  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def test_the_committed_sbom_is_the_current_state():
    assert sbom.OUT.read_text(encoding="utf-8") == sbom.render(sbom.build()), "python3 tools/sbom.py"


def test_every_model_file_and_runtime_of_the_profiles_and_every_pinned_package_is_listed():
    bom = json.loads(sbom.OUT.read_text(encoding="utf-8"))
    refs = {c["bom-ref"] for c in bom["components"]}
    for p in json.loads((ROOT / "core" / "operating_profiles.json").read_text(encoding="utf-8"))["profiles"]:
        assert f"model:{p['model']['sha256']}" in refs, p["id"]
        assert f"pkg:github/{p['runtime']['repo']}@{p['runtime']['commit']}" in refs, p["id"]
    for name, ver in sbom._requirements():
        assert f"pkg:pypi/{name.lower()}@{ver}" in refs
    hashes = [h["content"] for c in bom["components"] for h in c.get("hashes", [])]
    assert all(len(h) == 64 for h in hashes) and len(hashes) == len(set(hashes))


def test_the_sbom_is_deterministic_and_has_no_time_stamp():
    a, b = sbom.render(sbom.build()), sbom.render(sbom.build())
    assert a == b and "timestamp" not in a
