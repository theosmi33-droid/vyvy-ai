"""Der 100 % lokale Stand liefert nur, was in core/lieferumfang.json steht, und nur unter erlaubten Lizenzen (Kriterium 4.1)."""

import importlib.util
import json
import re
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UMFANG = json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))


def _name(n: str) -> str:
    return n.lower().replace("_", "-")


def _erreichbar() -> set[str]:
    """Alles, was die ausgelieferten Pins nach sich ziehen, nach den Angaben der installierten Pakete."""
    Requirement = pytest.importorskip("packaging.requirements").Requirement
    offen = [n for n in re.findall(r"^([A-Za-z0-9_.-]+)==", (ROOT / "requirements.txt").read_text(encoding="utf-8"), re.M) if _name(n) not in UMFANG["nicht_ausgeliefert"]]
    gesehen: set[str] = set()
    while offen:
        n = offen.pop()
        if _name(n) in gesehen:
            continue
        gesehen.add(_name(n))
        try:
            fordert = metadata.distribution(n).requires or []
        except metadata.PackageNotFoundError:
            pytest.skip(f"{n} ist hier nicht installiert")
        offen += [r.name for r in map(Requirement, fordert) if not r.marker or r.marker.evaluate({"extra": ""})]
    return gesehen


def test_kein_paket_kommt_mit_das_nicht_in_der_liste_steht():
    erreichbar = _erreichbar()
    assert erreichbar - set(UMFANG["pakete"]) == set(), "neues indirektes Paket: Lizenz prüfen und in core/lieferumfang.json eintragen"
    assert not erreichbar & set(UMFANG["nicht_ausgeliefert"])


def test_jede_lizenz_ist_erlaubt():
    erlaubt = set(UMFANG["erlaubt"])
    assert not [x for x in erlaubt if re.search(r"GPL|MPL|NC|EPL|CDDL", x)]
    for name, p in UMFANG["pakete"].items():
        assert set(p["lizenz"].split(" OR ")) & erlaubt, f"{name}: {p['lizenz']}"
    for teil in [UMFANG["laufzeit"], *UMFANG["modelle"], *UMFANG["systemprogramme"]]:
        assert teil["lizenz"] in erlaubt, teil


def test_das_produkt_importiert_nichts_nicht_ausgeliefertes():
    code = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "vyvy_core").rglob("*.py"))
    assert not re.search(r"^\s*(?:from|import)\s+(?:llama_cpp|huggingface_hub)\b", code, re.M) and "DarkGarden" not in code


def test_modelle_und_laufzeit_sind_die_festgelegten():
    live = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
    ein = json.loads((ROOT / "core" / "ordner_einbetter.json").read_text(encoding="utf-8"))
    wahl, suche = UMFANG["modelle"]
    assert [wahl[k] for k in ("datei", "bytes", "sha256", "revision")] == [live["modell"][k] for k in ("datei", "bytes", "sha256", "revision")]
    assert [suche[k] for k in ("datei", "bytes", "sha256", "revision")] == [ein[k] for k in ("datei", "bytes", "sha256", "revision")]
    assert UMFANG["laufzeit"]["commit"] == live["server"]["commit"]


def test_die_gpl_schrift_kommt_nicht_ins_abbild(tmp_path):
    bau = (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8")
    assert bau.index("pip install --no-cache-dir -r /tmp/pins.txt") < bau.index("python /tmp/schriften_beschneiden.py") < bau.index("AS pruefung")
    spec = importlib.util.spec_from_file_location("schriften_beschneiden", ROOT / "tools" / "schriften_beschneiden.py")
    werkzeug = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(werkzeug)
    namen = ["Vera.ttf", "VeraBd.ttf", "bitstream-vera-license.txt", "DarkGarden-copying-gpl.txt", "DarkGardenMK.pfb", "_a______.pfb", "00readme.txt"]
    for n in namen:
        (tmp_path / n).write_bytes(b"x")
    werkzeug.beschneide(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(namen[:3])


def test_die_lesbare_stueckliste_nennt_alles():
    text = (ROOT / "research" / "results" / "eu-unterlagen" / "STUECKLISTE.md").read_text(encoding="utf-8")
    for name, p in UMFANG["pakete"].items():
        assert f"| {name} | {p['lizenz']} |" in text, name
    for m in UMFANG["modelle"]:
        assert m["sha256"] in text
