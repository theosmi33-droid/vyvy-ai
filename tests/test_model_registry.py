"""Vyvy Model Registry: roles, promotion only with an independent acceptance, rollback, no model name in the core."""

import copy
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vyvy_core import model_pack, model_registry as mr  # noqa: E402

REG = mr.load()
PACKS = model_pack.load()


# The promotion tests need a class with a candidate and a challenger; the live roles move with every decision, so they run on this fixed copy.
TWO = copy.deepcopy(REG)
TWO["classes"]["professional-8gb"]["candidate"] = {"pack": "gemma-4-e2b-qat", "profile": "professional-8gb"}
TWO["classes"]["professional-8gb"]["challenger"] = [{"pack": "gemma-4-e4b-qat", "profile": "professional-8gb"}]

def test_the_registry_of_the_repository_is_valid_and_has_no_stable_entry_before_the_acceptance():
    assert mr.validate(REG, PACKS) == []
    for cls in (c for c, r in REG["classes"].items() if not r.get("planned")):
        a = mr.active(REG, cls)
        assert a["role"] == "fallback" and a["accepted"] is False and a["pack"] == "qwen3.5-4b"  # the reference runs, said unaccepted


def test_a_stable_entry_needs_an_independent_acceptance_and_the_old_stable_becomes_the_fallback():
    with pytest.raises(ValueError, match="unabhängigen Abnahme"):
        mr.promote(TWO, "professional-8gb", "candidate", "stable")
    r1 = mr.promote(TWO, "professional-8gb", "candidate", "stable", acceptance="ABN-001", evidence="Bericht des Auditors")
    roles = r1["classes"]["professional-8gb"]
    assert roles["stable"]["pack"] == "gemma-4-e2b-qat" and roles["stable"]["acceptance"] == "ABN-001" and roles["candidate"] is None
    assert any(a["pack"] == "qwen3.5-4b" and "Rückfall ersetzt" in a["reason"] for a in roles["archived"]) and r1["version"] == TWO["version"] + 1 and r1["history"][-1]["acceptance"] == "ABN-001"
    assert TWO["classes"]["professional-8gb"]["stable"] is None  # the original is untouched
    r2 = mr.promote(r1, "professional-8gb", "challenger", "stable", acceptance="ABN-002")
    r2roles = r2["classes"]["professional-8gb"]
    assert r2roles["stable"]["pack"] == "gemma-4-e4b-qat" and r2roles["fallback"]["pack"] == "gemma-4-e2b-qat" and r2roles["fallback"]["acceptance"] == "ABN-001" and r2roles["challenger"] == []


def test_rollback_restores_the_accepted_fallback_and_refuses_an_unaccepted_one():
    r2 = mr.promote(mr.promote(TWO, "professional-8gb", "candidate", "stable", acceptance="ABN-001"), "professional-8gb", "challenger", "stable", acceptance="ABN-002")
    back = mr.rollback(r2, "professional-8gb", reason="Qualitätswächter im Betrieb")
    roles = back["classes"]["professional-8gb"]
    assert roles["stable"]["pack"] == "gemma-4-e2b-qat" and roles["stable"]["acceptance"] == "ABN-001" and roles["fallback"] is None and any("zurückgenommen" in a["reason"] for a in roles["archived"])
    with pytest.raises(ValueError, match="kein STABLE"):
        mr.rollback(TWO, "edge-4gb", reason="x")
    first = mr.promote(TWO, "professional-8gb", "candidate", "stable", acceptance="ABN-001")
    with pytest.raises(ValueError, match="keine eigene Abnahme"):
        mr.rollback(first, "professional-8gb", reason="x")  # the reference was never accepted on its own


def test_validation_names_a_missing_package_a_double_role_and_an_unpinned_fallback():
    bad = copy.deepcopy(REG)
    bad["classes"]["edge-4gb"]["challenger"] = [{"pack": "gibt-es-nicht", "profile": "edge-4gb"}, {"pack": "qwen3.5-4b", "profile": "edge-4gb"}]
    msgs = " ".join(mr.validate(bad, PACKS))
    assert "gibt-es-nicht" in msgs and "in zwei Rollen" in msgs
    unpinned = copy.deepcopy(REG)
    unpinned["classes"]["edge-4gb"]["fallback"] = {"pack": "granite-3.1-3b-a800m", "profile": "edge-4gb"}
    assert "nicht vollständig festgelegt" in " ".join(mr.validate(unpinned, PACKS))
    nostable = copy.deepcopy(REG)
    nostable["classes"]["edge-4gb"]["stable"] = {"pack": "qwen3.5-4b", "profile": "edge-4gb"}
    assert "ohne Kennung der unabhängigen Abnahme" in " ".join(mr.validate(nostable, PACKS))


def test_the_core_names_no_model_family_only_packs_adapters_and_notes_do():
    allowed = {"model_pack.py", "llm.py", "model_registry.py", "backends.py", "runtime_manager.py"}  # backends and runtime manager mention families only in notes of parked engines
    for f in (ROOT / "vyvy_core").glob("*.py"):
        if f.name in allowed:
            continue
        code = [line for line in f.read_text(encoding="utf-8").splitlines() if not line.strip().startswith(("#", '"""')) and re.search(r"(?i)\b(gemma|nemotron|qwen|granite|bonsai|minicpm)\b", line)]
        code = [c for c in code if not re.search(r"(?i)(note|status|Candidate\()", c) and "\"\"\"" not in c]
        assert code == [] or f.name in {"cases.py", "cases_human.py", "cases_dach.py", "cases_isolation.py", "external_cases.py"}, (f.name, code[:2])


def test_every_package_has_a_capability_profile_without_a_model_name_in_the_contract():
    for pid, pk in PACKS.items():
        for prof in pk.files:
            c = model_pack.capabilities(pk, prof)
            assert c["structured_output"] == "json_schema" and c["memory_limit_mb"] in (4000, 8000) and "--slot-save-path slots" in c["server_flags"], (pid, prof)
    assert model_pack.capabilities(PACKS["nemotron-3.5-bolt-e2b"], "professional-8gb")["thinking_control"] == "reasoning-budget 0"
    assert model_pack.class_of("edge-4gb-q8_0") == "edge-4gb"
    with pytest.raises(ValueError):
        model_pack.class_of("tiny-1gb")


def test_the_development_freeze_holds_the_frozen_base_and_a_change_of_it_is_found():
    import datetime as dt
    import sys
    from pathlib import Path

    fz = REG["freeze"]
    assert fz["superseded"]["date"] == "2026-12-19" and mr.freeze_problems(REG, dt.date(2026, 12, 10)) == []  # owner decision 19.12.2026: the freeze is void
    live = copy.deepcopy(REG)
    del live["freeze"]["superseded"]  # the rule itself is still tested on the history of the entry
    assert fz["until"] == "2026-12-31" and fz["base"]["edge-4gb"] == {"main": "gemma-4-e2b-qat", "fallback": "qwen3.5-4b"} and fz["base"]["professional-8gb"]["main"] == "gemma-4-e4b-qat"
    assert mr.freeze_problems(live, dt.date(2026, 12, 10)) == [] and mr.validate(REG, PACKS) == []
    changed = copy.deepcopy(live)
    changed["classes"]["edge-4gb"]["candidate"] = {"pack": "qwen3.5-4b", "profile": "edge-4gb"}
    changed["classes"]["professional-8gb"]["challenger"] = [{"pack": "granite-4.2-8b", "profile": "professional-8gb"}]
    changed["classes"]["professional-8gb"]["fallback"] = {"pack": "gemma-4-e2b-qat", "profile": "professional-8gb"}
    msgs = " ".join(mr.freeze_problems(changed, dt.date(2026, 12, 10)))
    assert "MAIN 'qwen3.5-4b' weicht" in msgs and "Herausforderer im Entwicklungsfreeze" in msgs and "FALLBACK 'gemma-4-e2b-qat' weicht" in msgs
    assert mr.freeze_problems(changed, dt.date(2027, 1, 2)) == []  # after the release candidate the freeze is over
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import champion_challenger as cc

    assert fz["switch_criteria"]["time_gain"] == cc.TIME_GAIN and fz["switch_criteria"]["memory_gain"] == cc.MEMORY_GAIN  # the table of the owner and the code agree


def test_the_readme_names_the_registry_as_the_source_and_agrees_with_it_on_main_and_fallback():
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert "core/model_registry.json" in text and "Gemeinsame Basis ist Qwen3.5-4B" not in text
    for cls, family in (("edge-4gb", "Gemma 4 E2B"), ("professional-8gb", "Gemma 4 E4B")):
        main = (REG["classes"][cls]["stable"] or REG["classes"][cls]["candidate"])["pack"]
        assert PACKS[main].file_for(REG["classes"][cls]["candidate"]["profile"])  # the MAIN of the class exists as a file of its pack
        assert family in text
    for cls, fname in (("edge-4gb", "Q4_K_M"), ("professional-8gb", "Q6_K")):
        fb = REG["classes"][cls]["fallback"]
        assert PACKS[fb["pack"]].file_for(fb["profile"]).endswith(f"{fname}.gguf") and f"Qwen3.5-4B {fname}" in text  # the fallback files named in the README are the ones of the pack



def test_the_planned_cloud_classes_have_no_roles_and_cannot_be_activated_before_the_first_gpu_run():
    for cls in ("cloud-pilot", "cloud-kmu"):
        assert REG["classes"][cls]["planned"] is True and not REG["classes"][cls].get("stable") and not REG["classes"][cls].get("candidate")
        with pytest.raises(ValueError):
            mr.active(REG, cls)
    filled = copy.deepcopy(REG)
    filled["classes"]["cloud-pilot"]["candidate"] = {"pack": "gemma-4-e4b-qat", "profile": "cloud-pilot"}
    assert any("geplante Klasse" in m for m in mr.validate(filled, PACKS))
    assert REG["classes"]["cloud-pilot"]["vram_gb"] == "16-24"


def test_modell_und_laufzeit_sind_getrennt():
    laufzeiten = REG["laufzeiten"]["backends"]
    assert all(x["laufzeit"] in laufzeiten for x in REG["betriebsarten"]["lokal"])
    assert all(x["stand"] for x in laufzeiten.values())
    assert not re.search(r"(?i)\b(gemma|qwen|granite|nemotron)\b", str(REG["laufzeiten"])), "eine Laufzeit nennt kein Modell"
