"""Startkontext einer neuen Session: Größenbudget, keine veralteten Modell- oder Missionsaussagen, keine doppelt gepflegten Regeln, keine toten Verweise, erzeugter Status stimmt mit den Quellen überein.

Die Quellen, die ein neuer Executor beim Start tatsächlich liest, stehen in `CLAUDE.md` (Abschnitt Start). Aufruf als Nachweis: `python tests/test_context_budget.py` druckt die geladenen Quellen mit Größe
und geschätzter Token-Zahl (3,6 Byte je Token, eine vorsichtige Schätzung für deutschen Text, kein Tokenizer)."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

BYTES_PER_TOKEN = 3.6
START_BUDGET_TOKENS = 4000  # Obergrenze für alles, was ein neuer Executor beim Start liest (Vorgabe 15.12.2026: 2.000 bis 4.000)
AUTO_BUDGET_BYTES = 4000  # CLAUDE.md wird automatisch geladen
STATUS_HEAD_MARK = "## Research details"


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _status_head(text: str) -> str:
    return text.split(STATUS_HEAD_MARK)[0]


def loaded_sources() -> list[tuple[str, int]]:
    """Was ein neuer Executor nach `CLAUDE.md` liest: Dateien und der gelesene Teil in Bytes."""
    return [("CLAUDE.md (automatisch)", len(_read("CLAUDE.md").encode())), ("docs/EXECUTOR_HANDOVER.md", len(_read("docs/EXECUTOR_HANDOVER.md").encode())),
            ("research/reports/STATUS.md (bis Research details)", len(_status_head(_read("research/reports/STATUS.md")).encode()))]


def test_the_start_context_stays_within_the_token_budget_and_the_auto_loaded_file_is_small():
    total = sum(b for _, b in loaded_sources())
    assert total / BYTES_PER_TOKEN <= START_BUDGET_TOKENS, f"{total} Byte ≈ {total / BYTES_PER_TOKEN:.0f} Token, Budget {START_BUDGET_TOKENS}"
    assert len(_read("CLAUDE.md").encode()) <= AUTO_BUDGET_BYTES


def test_the_start_steps_name_exactly_the_files_that_are_read_and_the_big_books_are_excluded():
    text = _read("CLAUDE.md")
    start = text.split("## Start")[1].split("## Maßgebliche")[0]
    for rel in ("docs/EXECUTOR_HANDOVER.md", "research/reports/STATUS.md", "core/release_readiness.json"):
        assert rel in start
    assert "Nicht beim Start lesen" in start and "research/DECISIONS.md" in start.split("Nicht beim Start lesen")[1]
    assert STATUS_HEAD_MARK.lstrip("# ") in start  # the status file is read only up to its details heading


def test_no_stale_model_or_mission_statement_in_the_active_start_context():
    reg = json.loads(_read("core/model_registry.json"))
    docs = {"CLAUDE.md": _read("CLAUDE.md"), "docs/EXECUTOR_HANDOVER.md": _read("docs/EXECUTOR_HANDOVER.md"), "STATUS head": _status_head(_read("research/reports/STATUS.md"))}
    for name, text in docs.items():
        for stale in ("Basismodell ist", "Mission:", "T-301", "T-360", "MicroMoE T-", "Gemeinsame Basis ist Qwen3.5-4B"):
            assert stale not in text, (name, stale)
        for line in text.splitlines():
            if re.search(r"Qwen3\.5-4B|qwen3\.5-4b", line):  # this name may stand only as the fallback of the registry
                assert re.search(r"Rückfall|fallback", line), (name, line[:120])
            if re.search(r"Qwen4|MicroMoE|Qwen2\.5|LiteRT", line):  # ended lines may only be named as ended
                assert re.search(r"archiviert|beendet|nicht|nie ", line), (name, line[:120])
    handover = docs["docs/EXECUTOR_HANDOVER.md"]
    for cls, family in (("edge-4gb", "Gemma 4 E2B"), ("professional-8gb", "Gemma 4 E4B")):
        assert family.split()[-1] in handover and reg["classes"][cls]["candidate"]["pack"].startswith("gemma-4-")
    fallbacks = {v["fallback"]["pack"] for v in reg["classes"].values() if not v.get("planned")}
    assert fallbacks == {"qwen3.5-4b"} and "Rückfall Qwen3.5-4B" in handover  # the one fallback named in the text is the registry's
    assert reg["classes"]["edge-4gb"]["stable"] is None and "STABLE leer" in handover or "STABLE" not in handover


def test_the_generated_status_derives_model_line_and_switch_from_the_sources_and_has_no_typed_mission():
    reg = json.loads(_read("core/model_registry.json"))
    head = _status_head(_read("research/reports/STATUS.md"))
    assert "## Restart point" in head and "Research details" in _read("research/reports/STATUS.md")
    for v in (c for c in reg["classes"].values() if not c.get("planned")):  # a planned cloud class has no roles before the first EU GPU run
        assert v["candidate"]["pack"] in head and v["fallback"]["pack"] in head, "erzeugter Status nennt nicht die Modelllinie der Registry"
    stop = json.loads(_read("research/control.json"))["stop"]
    assert f"stop = {stop}" in head
    rr = json.loads(_read("core/release_readiness_cloud_v1.json"))
    assert f"as of {rr['stand']}" in head, "erzeugter Status kennt den Stand des Freigaberegisters nicht"


def _rule_words(text: str) -> list[str]:
    return re.findall(r"[a-zäöüß0-9]+", re.sub(r"`[^`]*`", " ", text.lower()))


def test_no_rule_is_maintained_in_two_places_of_the_start_context():
    """Kein gemeinsamer Satz von acht Wörtern in CLAUDE.md und Übergabe: eine Regel steht an genau einer Stelle (Tabellenköpfe und Verweise ausgenommen, Code in Backticks wird nicht gezählt)."""
    def shingles(t: str) -> set[tuple[str, ...]]:
        w = _rule_words(t)
        return {tuple(w[i:i + 8]) for i in range(len(w) - 7)}

    common = shingles(_read("CLAUDE.md")) & shingles(_read("docs/EXECUTOR_HANDOVER.md"))
    assert not common, [" ".join(c) for c in sorted(common)[:3]]


PATH = re.compile(r"`((?:docs|research|core|tools|tests|vyvy_core|vsae|training|runner|\.github)/[A-Za-z0-9_./-]*[A-Za-z0-9_/])`")


def test_every_path_named_in_the_start_context_and_the_map_exists():
    for rel in ("CLAUDE.md", "docs/EXECUTOR_HANDOVER.md", "docs/REPO_MAP.md"):
        for m in PATH.finditer(_read(rel)):
            ref = m.group(1)
            assert (ROOT / ref).exists(), f"{rel}: toter Verweis {ref}"


def test_the_archived_books_exist_and_hold_what_was_moved_out_of_the_active_files():
    assert "research/archive/DECISIONS_2026-12-06_bis_2026-12-09.md" in _read("research/DECISIONS.md")
    assert (ROOT / "research" / "archive" / "DECISIONS_2026-12-06_bis_2026-12-09.md").stat().st_size > 100_000
    assert (ROOT / "research" / "archive" / "EXECUTOR_HANDOVER_bis_2026-12-15.md").stat().st_size > 15_000
    first = [m.group(0) for m in re.finditer(r"(?m)^## (\d\d)\.(\d\d)\.(\d{4})", _read("research/DECISIONS.md"))]
    assert first and all((m[9:13], m[6:8], m[3:5]) > ("2026", "12", "09") for m in first), "ein Eintrag bis 09.12.2026 steht noch im aktiven Buch"


if __name__ == "__main__":
    rows = loaded_sources()
    total = sum(b for _, b in rows)
    for name, b in rows:
        print(f"{b:>7} Byte  ≈ {b / BYTES_PER_TOKEN:>5.0f} Token  {name}")
    print(f"{total:>7} Byte  ≈ {total / BYTES_PER_TOKEN:>5.0f} Token  Summe (Budget {START_BUDGET_TOKENS} Token)")
