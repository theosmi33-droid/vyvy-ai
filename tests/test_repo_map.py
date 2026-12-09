"""docs/REPO_MAP.md trennt aktuell, Messlauf, Forschung und Altbestand und bleibt vollständig: jeder Eintrag der obersten Ebene und jeder Arbeitsablauf steht genau einmal darin."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT = (ROOT / "docs" / "REPO_MAP.md").read_text(encoding="utf-8")
STATES = {"aktuell", "Messlauf", "Forschung", "Altbestand"}


def _tracked() -> list[str]:
    return subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")


def test_every_top_level_entry_is_in_the_map_exactly_once_with_a_known_state():
    top = sorted({f.split("/")[0] + ("/" if "/" in f else "") for f in _tracked() if f})
    rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| `([^`]+)` \| ([^|]+) \|", TEXT.split("## Oberste Ebene")[1].split("## Arbeitsabläufe")[0], re.M)}
    assert not [t for t in top if t.rstrip("/") not in {r.rstrip("/") for r in rows} and t.rstrip("/") + "/" not in rows and t not in rows], "nicht im Wegweiser"
    for name, state in rows.items():
        assert state.split(",")[0].strip().replace("**", "") in STATES, (name, state)
    names = [r.rstrip("/") for r in rows]
    assert len(names) == len(set(names)), "ein Pfad doppelt"


def test_every_workflow_is_listed_exactly_once_under_one_state():
    section = TEXT.split("## Arbeitsabläufe")[1].split("## Außerhalb")[0]
    listed = re.findall(r"`([a-z0-9-]+\.yml)`", section)
    on_disk = sorted(p.name for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    assert sorted(listed) == on_disk, (sorted(set(on_disk) - set(listed)), sorted(set(listed) - set(on_disk)))
    assert len(listed) == len(set(listed))
    heads = re.findall(r"^### (\S+)", section, re.M)
    assert heads == ["aktuell", "Messlauf", "Forschung", "Altbestand"]


def test_the_map_names_the_current_sources_of_truth():
    for ref in ("core/model_registry.json", "core/release_readiness.json", "research/DECISIONS.md"):
        assert ref in TEXT and (ROOT / ref).is_file(), ref
