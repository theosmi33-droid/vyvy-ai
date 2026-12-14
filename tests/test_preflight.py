"""Preflight: an infrastructure fault is found before a model run starts."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("preflight", ROOT / "tools" / "preflight.py")
P = importlib.util.module_from_spec(spec)
sys.modules["preflight"] = P
spec.loader.exec_module(P)


def test_the_repository_passes_its_own_preflight():
    for name in (P.check_adapters, P.check_profiles, P.check_workflows, P.check_tests):
        ok, why = name()
        assert ok, why


def test_an_input_that_a_workflow_reads_but_does_not_declare_is_found(tmp_path, monkeypatch):
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "x.yml").write_text("name: x\non:\n  workflow_dispatch:\n    inputs:\n      profile:\n        type: string\n\npermissions:\n  contents: read\njobs:\n  a:\n    env:\n      P: ${{ inputs.profile }}\n      Q: ${{ inputs.proflie }}\n", encoding="utf-8")
    monkeypatch.setattr(P, "ROOT", tmp_path)
    ok, why = P.check_workflows()
    assert not ok and "proflie" in why


def test_a_missing_adapter_is_reported_by_name(monkeypatch):
    from vyvy_core import adapter_check

    monkeypatch.setattr(adapter_check, "probe", lambda: {"pdf": {"ok": False, "detail": "pypdf fehlt"}, "docx": {"ok": True, "detail": "ok"}})
    ok, why = P.check_adapters()
    assert not ok and "pdf: pypdf fehlt" in why
