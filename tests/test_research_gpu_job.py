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
    assert '"--variant", "rslora"' in code and "--dev-eval" in code and "--no-gguf" in code and "--stop-after" in code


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


MOE = {"kind": "delta", "experts": 4, "topk": 2, "rank": 16, "layers": "even", "lr": 0.0, "teacher": "", "teacher_per_intent": 40}
MOE_ARGS = ("a/b", SHA, "T-301-micromoe-upcycling", "Qwen/Qwen2.5-0.5B-Instruct", "lora", 3, "", 60, 8, 2, "micromoe")


def test_micromoe_runs_the_moe_trainer_and_kaggle_equals_colab(tmp_path):
    j.write_kaggle(tmp_path, "user", *MOE_ARGS, MOE)
    code = (tmp_path / "train.py").read_text()
    compile(code, "train.py", "exec")
    assert "upcycle_moe.py" in code and "train_lora.py" not in code and "distill_teacher" not in code
    nb = json.loads(j.write_colab_notebook(tmp_path / "n.ipynb", *MOE_ARGS, MOE).read_text())
    run = "".join(nb["cells"][2]["source"])
    for flag in ("--kind delta", "--experts 4", "--topk 2", "--layers even", "--dev-eval /content/vyvy/data/holdout_dev_c2.json"):
        assert flag in run


def test_distillation_runs_the_teacher_first_and_hands_its_scores_to_the_student():
    cmds = j.commands(src="/s", out="/o", task="T-302-x", base="Qwen/Qwen2.5-0.5B-Instruct", variant="lora", epochs=3, sweep="", budget=90,
                      batch=8, accum=2, trainer="micromoe", moe={**MOE, "teacher": "Qwen/Qwen2.5-7B-Instruct", "teacher_per_intent": 30})
    assert cmds[0][0].endswith("vram_check.py") and cmds[1][0].endswith("distill_teacher.py") and cmds[2][0].endswith("upcycle_moe.py")
    assert cmds[2][cmds[2].index("--soft-labels") + 1] == "/o/teacher_scores.json"
    budgets = [float(c[c.index("--stop-after") + 1]) for c in cmds[1:3]]
    assert sum(budgets) <= 90


def test_bad_moe_settings_are_refused():
    import pytest

    for bad in ({**MOE, "kind": "huge"}, {**MOE, "topk": 9}, {**MOE, "layers": "rm -rf"}, {**MOE, "teacher": "x y", "teacher_per_intent": 5}):
        with pytest.raises(SystemExit):
            j.check(*MOE_ARGS, bad)


def test_every_ready_gpu_task_of_the_queue_passes_the_job_checks():
    q = json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))["tasks"]
    ready = [t for t in q if t["kind"] == "gpu_train" and t.get("worker_ready")]
    assert ready
    for t in ready:
        p = t["params"]
        j.check("a/b", SHA, t["id"], p["base"], p.get("variant", "lora"), p.get("epochs", 3), p.get("sweep", ""), p.get("budget", 60),
                p.get("batch", 8), p.get("accum", 2), p.get("trainer", "lora"), p.get("moe"))


def test_a_second_lane_runs_on_the_second_gpu_only_when_two_exist_and_writes_to_its_own_folder(tmp_path):
    import json

    import research_gpu_job as g

    lane2 = {"label": "x", "trainer": "micromoe", "moe": {"kind": "full", "experts": 4, "topk": 2, "rank": 16, "layers": "last:8", "lr": 5e-05}}
    g.write_kaggle(tmp_path, "me", "a/b", "a" * 40, "T-301-x", "Qwen/Qwen2.5-0.5B-Instruct", "lora", 3, "rank=16;lr=2e-4", 90, 8, 2, "micromoe",
                   {"kind": "delta", "experts": 4, "topk": 2, "rank": 16, "layers": "even", "lr": 0.001}, lane2)
    src = (tmp_path / "train.py").read_text(encoding="utf-8")
    compile(src, "train.py", "exec")
    assert "CUDA_VISIBLE_DEVICES=device" in src and 'gpu_count() >= 2' in src and "the second lane is not started" in src
    line = next(x for x in src.splitlines() if x.startswith("COMMANDS2 = "))
    cmds2 = json.loads(line.split("=", 1)[1].split("#")[0])
    student2 = next(c for c in cmds2 if c[0].endswith("upcycle_moe.py"))
    assert cmds2 and "$OUT/lane2" in student2 and student2[student2.index("--kind") + 1] == "full"
    assert "T-301-x-lane2".lower() in " ".join(student2).lower()


def test_without_a_second_lane_the_kernel_is_as_before_and_a_broken_lane_is_refused(tmp_path):
    import pytest

    import research_gpu_job as g

    g.write_kaggle(tmp_path, "me", "a/b", "a" * 40, "T-201-x", "Qwen/Qwen2.5-0.5B-Instruct", "lora", 3, "rank=16;lr=2e-4", 60, 8, 2)
    assert "COMMANDS2 = []" in (tmp_path / "train.py").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        g.write_kaggle(tmp_path, "me", "a/b", "a" * 40, "T-201-x", "Qwen/Qwen2.5-0.5B-Instruct", "lora", 3, "rank=16;lr=2e-4", 60, 8, 2,
                       lane2={"trainer": "micromoe", "moe": {"kind": "nonsense", "experts": 4, "topk": 2, "rank": 16, "layers": "even"}})


def test_the_gpu_worker_hands_the_lane_the_telemetry_and_the_controller_sends_it():
    wf = (ROOT / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    assert "LANE2" in wf and "kout/lane2/manifest.json" in wf and "--telemetry kout/telemetry.json" in wf and '"${TASK}-lane2"' in wf
    import research_controller as rc

    t = {"id": "T-301-x", "exp": "EXP-007", "kind": "gpu_train", "params": {"label": "l", "base": "a/b", "lane2": {"label": "m", "trainer": "micromoe"}}}
    assert json.loads(rc.worker_inputs(t, "0" * 12)["lane2"]) == {"label": "m", "trainer": "micromoe"}
    assert rc.worker_inputs({**t, "params": {"label": "l", "base": "a/b"}}, "0" * 12)["lane2"] == ""


def test_a_big_lane_asks_for_4_bit_and_checkpointing_and_every_micromoe_lane_starts_with_the_vram_estimate():
    moe = {**MOE, "load_4bit": True, "grad_checkpointing": True}
    cmds = j.commands(src="/s", out="/o", task="T-360-x", base="Qwen/Qwen2.5-7B-Instruct", variant="lora", epochs=3, sweep="", budget=120, batch=2, accum=8, trainer="micromoe", moe=moe)
    assert cmds[0][0].endswith("vram_check.py") and "--load-4bit" in cmds[0] and "--grad-checkpointing" in cmds[0] and cmds[0][cmds[0].index("--batch") + 1] == "2"
    student = next(c for c in cmds if c[0].endswith("upcycle_moe.py"))
    assert "--load-4bit" in student and "--grad-checkpointing" in student and "--smoke" in student
    preview = cmds[-1]  # the German answers of the trained lane, on its GPU, tolerant: a failing preview costs no result
    assert preview[0].endswith("reference_infer.py") and "--tolerant" in preview and "--load-4bit" in preview and preview[preview.index("--micromoe") + 1] == "/o/micromoe"
    plain = j.commands(src="/s", out="/o", task="T-301-x", base="Qwen/Qwen2.5-0.5B-Instruct", variant="lora", epochs=3, sweep="", budget=90, batch=8, accum=2, trainer="micromoe", moe=MOE)
    assert plain[0][0].endswith("vram_check.py") and "--load-4bit" not in next(c for c in plain if c[0].endswith("upcycle_moe.py")) and "--load-4bit" not in plain[-1]


def test_the_research_kernel_does_not_name_a_machine_shape_and_the_push_has_no_accelerator_flag(tmp_path):
    """05.12.2026: the explicit shape queued for 45+ minutes while the same kernel without it is reported to start in seconds on the same T4 pair."""
    kid = j.write_kaggle(tmp_path, "theosmi", "o/r", "a" * 40, "T-205-lora-reference-0.5b", "Qwen/Qwen2.5-0.5B-Instruct", "lora", 3.0, "rank=16;lr=2e-4", 60.0, 8, 2)
    meta = json.loads((tmp_path / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert kid.startswith("theosmi/vyvy-research-") and meta["enable_gpu"] is True and "machine_shape" not in meta
    wf = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    assert "kaggle kernels push -p job --timeout" in wf and "--accelerator" not in wf.split("Push the training kernel")[1].split("Wait for the kernel")[0].replace("# No --accelerator", "")


def test_the_result_names_every_artifact_by_checksum_and_keeps_the_log_tail(tmp_path):
    import hashlib

    (tmp_path / "adapter").mkdir()
    (tmp_path / "adapter" / "w.safetensors").write_bytes(b"weights")
    (tmp_path / "lane2").mkdir()
    (tmp_path / "lane2" / "x.bin").write_bytes(b"lane2")
    (tmp_path / "run.log").write_text("\n".join(f"line {i}" for i in range(100)), encoding="utf-8")
    rec = j.artifact_record(tmp_path)
    by_path = {f["path"]: f for f in rec["files"]}
    assert by_path["adapter/w.safetensors"]["sha256"] == hashlib.sha256(b"weights").hexdigest() and by_path["adapter/w.safetensors"]["bytes"] == 7
    assert "lane2/x.bin" in by_path and "run.log" not in by_path
    assert rec["log_tail"][-1] == "line 99" and len(rec["log_tail"]) == 40


def test_a_micromoe_lane_saves_and_resumes_checkpoints_on_kaggle_and_colab(tmp_path):
    j.write_kaggle(tmp_path, "user", *MOE_ARGS, MOE, {"trainer": "micromoe", "moe": MOE})
    code = (tmp_path / "train.py").read_text()
    assert '"--checkpoint-dir", "$OUT/ckpt"' in code and '"--checkpoint-dir", "$OUT/lane2/ckpt"' in code
    nb = json.loads(j.write_colab_notebook(tmp_path / "n.ipynb", *MOE_ARGS, MOE).read_text())
    run = "".join(nb["cells"][2]["source"])
    assert '--checkpoint-dir "$VYVY_CKPT_DIR"' in run and "${VYVY_CKPT_DIR:-/content/ckpt}" in run and "drive.mount" not in run
    plain = j.commands(src="/s", out="/o", task="T-206-x", base="Qwen/Qwen2.5-0.5B-Instruct", variant="lora", epochs=3, sweep="", budget=60, batch=8, accum=2, trainer="lora", moe=None, checkpoint_dir="/c")
    assert "--checkpoint-dir" not in plain[0]  # the LoRA trainer has no checkpoint option
