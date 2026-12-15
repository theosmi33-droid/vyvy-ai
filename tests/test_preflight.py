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
    for name in (P.check_adapters, P.check_profiles, P.check_workflows, P.check_workflow_yaml, P.check_slot_directories, P.check_thread_values, P.check_pdf_dependency, P.check_env_same_step, P.check_litert_streaming_call, P.check_weights_upload, P.check_frozen_source, P.check_tests):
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


def _repo(tmp_path, monkeypatch):
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / "tools").mkdir()
    (tmp_path / "vyvy_core").mkdir()
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "operating_profiles.json").write_text('{"profiles": [{"id": "a", "tuning": {"threads": {"qualified": [4]}}}]}')
    monkeypatch.setattr(P, "ROOT", tmp_path)
    return tmp_path


def test_a_workflow_that_is_no_yaml_is_found(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("yaml")  # the public test image has none; the workflows install it before their own preflight
    r = _repo(tmp_path, monkeypatch)
    (r / ".github" / "workflows" / "x.yml").write_text("steps:\n  - name: a: b\n")
    ok, why = P.check_workflow_yaml()
    assert not ok and "x.yml" in why


def test_a_starter_without_the_slot_directory_is_found(tmp_path, monkeypatch):
    r = _repo(tmp_path, monkeypatch)
    (r / "tools" / "starter.py").write_text("argv = compose_argv(p, t, s, m, 1)\n")
    ok, why = P.check_slot_directories()
    assert not ok and "starter.py" in why
    (r / "tools" / "starter.py").write_text("argv = compose_argv(p, t, s, m, 1)\nd = p['prompt_cache']['slot_save_path']\n")
    assert P.check_slot_directories()[0]


def test_an_unqualified_thread_value_is_found(tmp_path, monkeypatch):
    r = _repo(tmp_path, monkeypatch)
    (r / "tools" / "starter.py").write_text('argv = compose_argv(p, {"threads": 2, "ubatch": 1}, s, m, 1)\n')
    ok, why = P.check_thread_values()
    assert not ok and "Threads 2" in why


def test_a_document_measurement_without_the_pdf_reader_is_found(tmp_path, monkeypatch):
    r = _repo(tmp_path, monkeypatch)
    (r / ".github" / "workflows" / "m.yml").write_text("name: m\njobs:\n  j:\n    steps:\n      - run: python tools/product_check.py\n")
    ok, why = P.check_pdf_dependency()
    assert not ok and "m.yml" in why


def test_a_step_that_reads_what_it_only_wrote_for_the_next_steps_is_found(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("yaml")
    r = _repo(tmp_path, monkeypatch)
    bad = "name: m\njobs:\n  j:\n    steps:\n      - name: smoke\n        run: |\n          echo \"OWN_FILE=$F\" >> \"$GITHUB_ENV\"\n          python -c \"import os; print(os.environ['OWN_FILE'])\"\n"
    (r / ".github" / "workflows" / "m.yml").write_text(bad)
    ok, why = P.check_env_same_step()
    assert not ok and "OWN_FILE" in why
    (r / ".github" / "workflows" / "m.yml").write_text(bad.replace("          python", "          export OWN_FILE=\"$F\"\n          python"))
    assert P.check_env_same_step()[0]


def test_a_direct_call_of_the_streaming_method_is_found(tmp_path, monkeypatch):
    r = _repo(tmp_path, monkeypatch)
    (r / "tools" / "t.py").write_text("for ch in conv.send_message_stream('x'):\n    pass\n")
    ok, why = P.check_litert_streaming_call()
    assert not ok and "t.py:1" in why
    (r / "tools" / "t.py").write_text("s = getattr(conv, 'send_message_stream', None) or conv.send_message_async\n")
    assert P.check_litert_streaming_call()[0]


def test_an_upload_of_model_weights_as_a_public_artifact_is_found_unless_switched_off(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("yaml")
    r = _repo(tmp_path, monkeypatch)
    wf = "name: m\njobs:\n  j:\n    steps:\n      - uses: actions/upload-artifact@x\n        %s\n        with:\n          name: files\n          path: model.gguf\n"
    (r / ".github" / "workflows" / "m.yml").write_text(wf % "if: always()")
    ok, why = P.check_weights_upload()
    assert not ok and "m.yml" in why
    (r / ".github" / "workflows" / "m.yml").write_text(wf % "if: ${{ false }}")
    assert P.check_weights_upload()[0]


def test_a_download_from_the_former_public_artifact_and_a_rebuild_before_checkout_are_found(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("yaml")
    r = _repo(tmp_path, monkeypatch)
    wf = r / ".github" / "workflows" / "m.yml"
    wf.write_text("name: m\njobs:\n  j:\n    steps:\n      - run: gh run download 1234567890 -n vyvy-quant-files -D x\n")
    ok, why = P.check_frozen_source()
    assert not ok and "früheren öffentlichen Artefakt" in why
    wf.write_text("name: m\njobs:\n  j:\n    steps:\n      - uses: ./.github/actions/frozen-weights\n        with:\n          key: edge\n")
    ok, why = P.check_frozen_source()
    assert not ok and "vor Checkout" in why
    wf.write_text("name: m\njobs:\n  j:\n    steps:\n      - uses: actions/checkout@x\n      - uses: actions/setup-python@x\n      - uses: ./.github/actions/frozen-weights\n        with:\n          key: edge\n")
    assert P.check_frozen_source()[0]


def test_a_step_of_a_composite_action_with_its_own_timeout_is_found(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("yaml")
    r = _repo(tmp_path, monkeypatch)
    act = r / ".github" / "actions" / "x"
    act.mkdir(parents=True)
    (act / "action.yml").write_text("name: x\nruns:\n  using: composite\n  steps:\n    - run: echo\n      shell: bash\n      timeout-minutes: 5\n")
    ok, why = P.check_frozen_source()
    assert not ok and "timeout-minutes" in why
    (act / "action.yml").write_text("name: x\nruns:\n  using: composite\n  steps:\n    - run: echo\n      shell: bash\n")
    assert P.check_frozen_source()[0]


def test_an_action_that_is_not_readable_yaml_is_found(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("yaml")
    r = _repo(tmp_path, monkeypatch)
    act = r / ".github" / "actions" / "x"
    act.mkdir(parents=True)
    (act / "action.yml").write_text("name: x\nruns:\n  using: composite\n  steps:\n    - name: Schritt (gemessen: 583 MB)\n      run: echo\n      shell: bash\n")
    ok, why = P.check_frozen_source()
    assert not ok and "kein lesbares YAML" in why
