"""Herkunftsnachweise: „official-quantised“ steht nur, wo der Hersteller des Modells die Datei selbst herausgibt. Eine Umwandlung durch Dritte heißt auch so (geprüft am 22.12.2026)."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import provenance  # noqa: E402

NACHWEISE = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "research" / "provenance").glob("*.json"))}
EIGENE_ABLEITUNG = {"prism-ml"}  # gibt ein selbst abgeleitetes Modell in eigenen Dateien heraus, ist dafür also der Hersteller


def _basis(d: dict) -> list[str]:
    b = d.get("base_model") or []
    return [b] if isinstance(b, str) else list(b)


def test_offiziell_heisst_vom_hersteller_selbst():
    for name, d in NACHWEISE.items():
        if d.get("role") == "official-quantised":
            halter = d["repo"].split("/")[0]
            assert halter in EIGENE_ABLEITUNG or all(b.split("/")[0] == halter for b in _basis(d)), f"{name}: {d['repo']} gehört nicht dem Hersteller von {_basis(d)}"


def test_die_ausgelieferten_dateien_nennen_umwandler_basis_lizenz_und_pruefsumme():
    start = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
    for m in (start["modell"], *start["profile"].values()):
        d = NACHWEISE[Path(m["quelle_der_pruefsumme"]).name]
        datei = next(f for f in d["files"] if f["path"] == m["datei"])
        assert d["role"] == "third-party-quantised" and (d["repo"], d["revision"], datei["sha256"], datei["bytes"]) == (m["repo"], m["revision"], m["sha256"], m["bytes"])
        assert d["license"] == "apache-2.0" and _basis(d)[0].startswith("Qwen/") and "Community" in d["note"] and _basis(d)[0] in d["note"] and "nicht vom Hersteller" in d["note"]


def test_das_werkzeug_kennt_die_rolle_und_readme_und_notice_nennen_den_umwandler(monkeypatch, tmp_path):
    gesehen = {}
    monkeypatch.setattr(provenance, "snapshot", lambda repo, revision=None, role="original", note="", **k: gesehen.update(role=role) or {"repo": repo, "revision": "x", "files": [], "license": None})
    provenance.main(["snapshot", "a/b", "--out", str(tmp_path / "x.json"), "--role", "third-party-quantised"])
    assert gesehen["role"] == "third-party-quantised"
    readme, notice = ((ROOT / n).read_text(encoding="utf-8") for n in ("README.md", "NOTICE"))
    assert "Community-Quantisierungen" in readme and "unsloth" in readme and "vom Hersteller weder signiert noch geprüft" in readme
    assert re.search(r"(?s)Qwen3\.5.{0,400}unsloth", notice)


def test_die_nutzungsregel_passt_auf_eine_seite_verspricht_nichts_und_ist_verlinkt():
    text = (ROOT / "docs" / "nutzungsregel-ki.md").read_text(encoding="utf-8")
    assert len(text.split()) <= 420, "eine Seite"
    assert "keine Rechtsberatung" in text and "docs/nutzungsregel-ki.md" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert not re.search(r"(?i)beendet|garantiert|vollständig sicher|dsgvo-konform|rechtssicher|100\s?%", text)
    assert "Shadow" not in text and "Token" not in text
