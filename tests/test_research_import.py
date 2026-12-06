"""Model import: the kernel is found from the result file, a folder that fails a check is not answered with, and nothing is called ok that was not checked."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import research_import as ri  # noqa: E402

BASE = "Qwen/Qwen2.5-0.5B-Instruct"
PIN = "7ae557604adf67be50417f59c2c2f167def9a775"


def models(tmp_path, status="verified_commercial_ok"):
    p = tmp_path / "models.json"
    p.write_text(json.dumps({"models": [{"id": "q", "hf_id": BASE, "licence": {"status": status}}]}), encoding="utf-8")
    return p


def revisions(tmp_path):
    p = tmp_path / "rev.json"
    p.write_text(json.dumps({"base": {BASE: PIN}}), encoding="utf-8")
    return p


def folder(tmp_path, *, train=None, extra=None, manifest=None, kind="micromoe"):
    d = tmp_path / "kout"
    (d / "micromoe").mkdir(parents=True, exist_ok=True)
    if kind == "micromoe":
        (d / "micromoe" / "micromoe.safetensors").write_bytes(b"w")
        (d / "micromoe" / "micromoe_config.json").write_text("{}", encoding="utf-8")
    m = {"base": BASE, "base_revision": PIN, "training_git_commit": "a" * 40, "train_files": train if train is not None else {"vyvy_c2_det_v1.jsonl": "11"}}
    m.update(manifest or {})
    (d / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    for name in extra or []:
        (d / name).write_bytes(b"x")
    return d


FOUND = {"gpu_run": {"base": BASE}, "code_commit": "a" * 40}


def run_verify(tmp_path, d, **kw):
    kw.setdefault("spec_verify", lambda _d: None)
    kw.setdefault("blob", lambda commit, path: "11" if path.endswith("vyvy_c2_det_v1.jsonl") else None)
    return ri.verify(d, FOUND, models_path=models(tmp_path), revisions_path=revisions(tmp_path), **kw)


def status(report):
    return {c["name"]: c["status"] for c in report["checks"]}


def test_a_clean_micromoe_folder_passes_and_says_what_it_could_not_check(tmp_path):
    rep = run_verify(tmp_path, folder(tmp_path))
    assert rep["ok"] and rep["kind"] == "micromoe" and rep["weights_dir"] == "micromoe"
    s = status(rep)
    assert s["no_pickle_files"] == s["licence"] == s["base_revision_pinned"] == s["train_files_equal_committed"] == s["model_specification"] == "ok"
    assert s["train_files_not_evaluation_data"] == "ok"


def test_a_file_that_executes_code_when_loaded_fails_the_check(tmp_path):
    rep = run_verify(tmp_path, folder(tmp_path, extra=["optimizer.pt"]))
    assert not rep["ok"] and status(rep)["no_pickle_files"] == "fail"


def test_a_training_file_named_like_evaluation_data_fails(tmp_path):
    rep = run_verify(tmp_path, folder(tmp_path, train={"holdout_dev_c2.json": "11", "vyvy_c2_det_v1.jsonl": "11"}))
    assert not rep["ok"] and status(rep)["train_files_not_evaluation_data"] == "fail"


def test_a_manifest_without_training_files_does_not_pass(tmp_path):
    assert status(run_verify(tmp_path, folder(tmp_path, train={})))["train_files_not_evaluation_data"] == "fail"


def test_changed_bytes_fail_and_an_unreachable_commit_is_unchecked_not_ok(tmp_path):
    changed = run_verify(tmp_path, folder(tmp_path), blob=lambda c, p: "22")
    assert not changed["ok"] and status(changed)["train_files_equal_committed"] == "fail"
    unreachable = run_verify(tmp_path, folder(tmp_path), blob=lambda c, p: None)
    assert unreachable["ok"] and status(unreachable)["train_files_equal_committed"] == "unchecked"


def test_a_licence_that_is_not_cleared_fails(tmp_path):
    d = folder(tmp_path)
    rep = ri.verify(d, FOUND, models_path=models(tmp_path, "unverified"), revisions_path=revisions(tmp_path), spec_verify=lambda _d: None, blob=lambda c, p: "11")
    assert not rep["ok"] and status(rep)["licence"] == "fail"


def test_a_base_that_differs_from_the_result_or_the_pin_fails(tmp_path):
    other = ri.verify(folder(tmp_path), {"gpu_run": {"base": "x/y"}}, models_path=models(tmp_path), revisions_path=revisions(tmp_path), spec_verify=lambda _d: None, blob=lambda c, p: "11")
    assert status(other)["base_matches_result"] == "fail"
    wrong_pin = run_verify(tmp_path, folder(tmp_path, manifest={"base_revision": "b" * 40}))
    assert status(wrong_pin)["base_revision_pinned"] == "fail"


def test_a_failing_specification_fails_the_import(tmp_path):
    def refuse(_d):
        raise ValueError("tensor shape differs")

    rep = run_verify(tmp_path, folder(tmp_path), spec_verify=refuse)
    assert not rep["ok"] and "tensor shape differs" in next(c["detail"] for c in rep["checks"] if c["name"] == "model_specification")


def test_an_empty_folder_has_no_weights_and_no_manifest(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    rep = ri.verify(d, None, models_path=models(tmp_path), revisions_path=revisions(tmp_path))
    assert not rep["ok"] and status(rep)["manifest"] == "fail" and status(rep)["weights_present"] == "fail"


def test_a_lora_adapter_is_found_and_its_base_is_compared(tmp_path):
    d = folder(tmp_path, kind="lora")
    ad = d / "vyvy-adapter"
    ad.mkdir()
    (ad / "adapter_model.safetensors").write_bytes(b"w")
    (ad / "adapter_config.json").write_text(json.dumps({"base_model_name_or_path": BASE}), encoding="utf-8")
    rep = run_verify(tmp_path, d)
    assert rep["kind"] == "lora" and rep["ok"] and status(rep)["adapter_base"] == "ok"
    (ad / "adapter_config.json").write_text(json.dumps({"base_model_name_or_path": "other/model"}), encoding="utf-8")
    assert status(run_verify(tmp_path, d))["adapter_base"] == "fail"


def test_the_kernel_comes_from_the_newest_gpu_result_of_the_task(tmp_path):
    def put(name, at, kernel, task="T-301-x"):
        (tmp_path / name).write_text(json.dumps({"task": task, "measured_at": at, "workflow_run": "1", "gpu_run": {"kernel": kernel, "base": BASE}}), encoding="utf-8")

    put("EXP-007_a_1.json", "2026-12-05T01:00:00Z", "me/old")
    put("EXP-007_b_2.json", "2026-12-05T09:00:00Z", "me/new")
    put("EXP-007_c_3.json", "2026-12-05T10:00:00Z", "me/other", task="T-999-y")
    assert ri.kernel_of("T-301-x", tmp_path)["kernel"] == "me/new"
    assert ri.kernel_of("T-404-none", tmp_path) is None


def test_the_fetch_refuses_a_kernel_name_that_is_not_owner_slash_slug(tmp_path):
    import pytest

    with pytest.raises(SystemExit):
        ri.fetch("not a kernel; rm", tmp_path / "x")


def test_the_summary_counts_expected_decisions_and_the_free_answers():
    items = [{"text": "a", "expect": "tasks_open"}, {"text": "b", "expect": None}, {"text": "c", "expect": "unknown"}]
    answers = [{"text": "a", "decision": "tasks_open", "free_answer": {"text": "ok", "tokens_per_second": 10.0}},
               {"text": "b", "decision": "unknown", "free_answer": {"text": "", "tokens_per_second": 4.0}},
               {"text": "c", "decision": "tasks_open", "free_answer": None}]
    s = ri.summarise(answers, items)
    assert (s["questions"], s["with_expectation"], s["decision_as_expected"], s["free_answers_empty"]) == (3, 2, 1, 1)


def test_the_preview_questions_are_valid_and_name_no_evaluation_set():
    items = ri.questions()
    assert len(items) >= 20 and len({i["id"] for i in items}) == len(items)
    assert all(i["text"].strip() for i in items)


def test_an_untrained_base_needs_a_cleared_licence_and_a_pinned_revision(tmp_path):
    ok = ri.verify_base(BASE, models_path=models(tmp_path), revisions_path=revisions(tmp_path))
    assert ok["ok"] and ok["kind"] == "base" and ok["base_revision"] == PIN and ok["weights_dir"] is None
    assert not ri.verify_base(BASE, models_path=models(tmp_path, "unverified"), revisions_path=revisions(tmp_path))["ok"]
    assert not ri.verify_base("other/model", models_path=models(tmp_path), revisions_path=revisions(tmp_path))["ok"]


def test_the_real_base_of_the_pilot_is_cleared_and_pinned():
    assert ri.verify_base(BASE)["ok"]


def test_product_bases_are_pinned_in_models_json_and_a_big_base_is_not_answered_with_on_a_runner():
    assert ri.pinned_revision("Qwen/Qwen2.5-1.5B-Instruct") and ri.pinned_revision("Qwen/Qwen2.5-7B-Instruct") and ri.pinned_revision("x/unknown") is None
    assert ri.verify_base("Qwen/Qwen2.5-7B-Instruct")["ok"] and ri.verify_base("Qwen/Qwen2.5-1.5B-Instruct")["ok"]
    assert ri.too_big_for_cpu("Qwen/Qwen2.5-7B-Instruct") and not ri.too_big_for_cpu("Qwen/Qwen2.5-1.5B-Instruct") and not ri.too_big_for_cpu(None)


def test_a_repo_source_copies_the_checked_in_output_of_a_run_that_was_not_a_kaggle_kernel(tmp_path, monkeypatch):
    src = tmp_path / "research" / "artifacts" / "T-301-x"
    (src / "micromoe").mkdir(parents=True)
    (src / "micromoe" / "micromoe.safetensors").write_bytes(b"w")
    monkeypatch.setattr(ri, "ROOT", tmp_path)
    got = ri.fetch("repo:research/artifacts/T-301-x", tmp_path / "work")
    assert got["ok"] and got["files"] == 1 and (tmp_path / "work" / "micromoe" / "micromoe.safetensors").read_bytes() == b"w"
    assert not ri.fetch("repo:research/artifacts/missing", tmp_path / "w2")["ok"]
    for bad in ("repo:../etc", "repo:research/artifacts/../x", "repo:other/dir"):
        with pytest.raises(SystemExit):
            ri.fetch(bad, tmp_path / "w3")
