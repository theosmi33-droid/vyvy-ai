import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import freeze as fz  # noqa: E402


def test_build_then_verify_is_clean_and_every_kind_of_change_is_found(tmp_path, monkeypatch):
    monkeypatch.setattr(fz, "MANIFEST", tmp_path / "candidate_config.json")
    cfg = fz.build()
    assert fz.verify() == [] and {"vyvy_core.router", "vyvy_core.tools", "vyvy_core.external_cases", "vyvy_core.ai_act"} <= set(cfg["engine_modules"])
    assert cfg["acceptance_data"]["cases"] == 108 and cfg["acceptance_data"]["turns"] == 151 and "nicht vollständig nachgewiesen" in cfg["acceptance_data"]["kind"]
    for section, key in [("engine_modules", "vyvy_core.router"), ("tools", "calendar_day"), ("prompts", "route"), ("schemas", "route"), ("evaluation_code", "tools/freeze.py"), ("security", "grants")]:
        broken = json.loads(json.dumps(cfg))
        if section == "security":
            broken[section][key] = "0" * 64
        else:
            broken[section][key] = "0" * 64
        fz.MANIFEST.write_text(json.dumps(broken), encoding="utf-8")
        assert any(section in p for p in fz.verify()), section
    broken = json.loads(json.dumps(cfg))
    broken["acceptance_data"]["files"]["author_A.json"] = "0" * 64
    fz.MANIFEST.write_text(json.dumps(broken), encoding="utf-8")
    assert any("acceptance_data" in p for p in fz.verify())


def test_a_manifest_of_the_old_schema_is_not_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(fz, "MANIFEST", tmp_path / "m.json")
    (tmp_path / "m.json").write_text(json.dumps({"schema": 1}), encoding="utf-8")
    assert fz.verify() == ["Manifest hat nicht das Schema 2"]
