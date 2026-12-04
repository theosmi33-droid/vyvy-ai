"""Research GPU jobs: the kernel never collides with the loop's, Kaggle and Colab run the same arguments."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import kaggle_job  # noqa: E402
import research_gpu_job as j  # noqa: E402

SHA = "a" * 40
ARGS = ("a/b", SHA, "T-201-lora-reference-1.5b", "Qwen/Qwen2.5-1.5B-Instruct", "rslora", 3, "rank=16;lr=2e-4", 60, 8, 2)


def test_the_kernel_is_private_gpu_and_not_a_loop_kernel(tmp_path):
    kid = j.write_kaggle(tmp_path, "user", *ARGS)
    meta = json.loads((tmp_path / "kernel-metadata.json").read_text())
    assert kid == meta["id"] and meta["enable_gpu"] and meta["is_private"]
    slug = kid.split("/")[1]
    assert slug.startswith("vyvy-research-") and slug != kaggle_job.kernel_slug("Qwen/Qwen2.5-1.5B-Instruct")
    assert not slug.startswith("vyvy-train-")  # Collect reads vyvy-train-* kernels as loop rounds
    code = (tmp_path / "train.py").read_text()
    compile(code, "train.py", "exec")
    assert '"--variant", VARIANT' in code and "--dev-eval" in code and "--no-gguf" in code and "--stop-after" in code


def test_colab_notebook_runs_the_same_arguments_and_asks_for_no_credential(tmp_path):
    nb = json.loads(j.write_colab_notebook(tmp_path / "n.ipynb", *ARGS).read_text())
    text = "".join("".join(c["source"]) for c in nb["cells"])
    for must in ("--variant rslora", "--dev-eval", "--no-gguf", "--stop-after 60", SHA, "Runtime > Run all"):
        assert must in text
    assert "token" not in text.lower() and "drive.mount" not in text and "keepalive" not in text.lower()
    assert all(c["cell_type"] in ("markdown", "code") for c in nb["cells"])


def test_bad_inputs_are_refused(tmp_path):
    import pytest

    for bad in ({"variant": "full"}, {"task": "x"}):
        args = list(ARGS)
        if "variant" in bad:
            args[4] = bad["variant"]
        else:
            args[2] = bad["task"]
        with pytest.raises(SystemExit):
            j.write_kaggle(tmp_path, "user", *args)
    with pytest.raises(SystemExit):
        j.write_kaggle(tmp_path, "us er", *ARGS)


def test_the_result_is_read_from_the_manifest_and_says_what_it_measured():
    m = {"base": "Qwen/Qwen2.5-1.5B-Instruct", "variant": "dora", "rank": 16, "lr": 2e-4, "epochs": 3, "train_sentences": 100,
         "val_accuracy": 0.9, "dev_eval": {"n": 245, "sha256": "x", "base_accuracy": 0.5, "trained_accuracy": 0.7}}
    r = j.result_from_manifest(m, exp="EXP-003", label="dora", task="T-203-x", run="9", now="2026-12-04T00:00:00Z", kernel="u/s", minutes=71.5, commit=SHA)
    assert r["gpu_run"]["gain_points"] == 20.0 and r["decision"] is None and "not comparable to the CPU GGUF table" in r["kind"]
    m["dev_eval"] = None
    assert j.result_from_manifest(m, exp="EXP-003", label="d", task="T-203-x", run="9", now="n", kernel="u/s", minutes=1, commit=SHA)["gpu_run"]["gain_points"] is None


def test_the_gpu_worker_gates_come_before_the_kernel_push():
    wf = (ROOT / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    body = wf[wf.index("    steps:"):]
    order = [body.index(x) for x in ("research_controller.py verify", "train_coverage.py", "check_holdout_leak.py", "quota_guard.py", "kaggle_busy.py",
                                   "kaggle kernels push")]
    assert order == sorted(order)
    assert "environment: kaggle" in wf and "gh workflow run research-controller.yml" in wf
