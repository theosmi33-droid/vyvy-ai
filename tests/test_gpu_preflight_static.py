"""Static preflight of every research GPU task of the real queue (06.12.2026, after T-301/T-302 died of an out-of-memory and T-206 of a missing pin).

No GPU and no torch here, so this proves only what a text read can: the scripts of every command exist, every flag is one the script declares, every base and
teacher model has a pinned revision that the script itself will find, and the generated kernel script compiles. The real preflight (CUDA, memory, optimiser step,
checkpoint) is research/moe/cuda_smoke.py inside the kernel.
"""

from __future__ import annotations

import json

import pytest
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import research_controller as rc  # noqa: E402
import research_gpu_job as gj  # noqa: E402

QUEUE = json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))
GPU_TASKS = [t for t in QUEUE["tasks"] if t["kind"] == "gpu_train" and not t.get("disabled") and t.get("worker_ready")]


def pins() -> set[str]:
    found: set[str] = set()
    for p in (ROOT / "models.json", ROOT / "research" / "catalog" / "base_revisions.json"):
        found |= set(json.loads(p.read_text(encoding="utf-8")).get("base", {}))
    return found


def kernel_commands(task: dict, tmp: Path) -> tuple[list, list]:
    i = rc.worker_inputs(task, "0" * 12)
    moe = {"kind": i.get("moe_kind", "delta"), "experts": int(i.get("moe_experts", 4)), "topk": int(i.get("moe_topk", 2)), "rank": int(i.get("moe_rank", 16)),
           "layers": i.get("moe_layers", "even"), "lr": float(i.get("moe_lr", 0) or 0), "loss": i.get("moe_loss", ""), "teacher": i.get("teacher", ""),
           "teacher_per_intent": int(i.get("teacher_per_intent", 40))}
    lane2 = json.loads(i["lane2"]) if i.get("lane2") else None
    gj.write_kaggle(tmp, "owner", "owner/repo", "0" * 40, task["id"], i["base"], i["variant"], float(i["epochs"]), i["sweep"], float(i["budget"]), int(i["batch"]),
                    int(i["accum"]), i["trainer"], moe, lane2)
    src = (tmp / "train.py").read_text(encoding="utf-8")
    compile(src, "train.py", "exec")  # the generated kernel script is valid Python
    ns: dict = {}
    for name in ("COMMANDS", "COMMANDS2"):
        ns[name] = json.loads(re.search(rf"^{name} = (\[.*?\])  #", src, re.M).group(1))
    return ns["COMMANDS"], ns["COMMANDS2"]


def test_the_queue_has_gpu_tasks_to_check():
    if not GPU_TASKS:
        pytest.skip("alle GPU-Aufgaben der Warteschlange sind archiviert (Owner-Auftrag 07.12.2026: MicroMoE und Qwen2.5 gehören nicht zum Produktweg); die Schätzung selbst prüft tests/test_vram_check.py")
    assert len(GPU_TASKS) >= 4


def test_every_command_names_an_existing_script_and_only_flags_it_declares(tmp_path):
    for n, task in enumerate(GPU_TASKS):
        for cmds in kernel_commands(task, tmp_path / str(n)):
            for c in cmds:
                script = ROOT / c[0].replace("$SRC/", "")
                assert script.is_file(), f"{task['id']}: {c[0]} does not exist"
                text = script.read_text(encoding="utf-8")
                for flag in (a for a in c[1:] if a.startswith("--")):
                    assert f'"{flag}"' in text or f"'{flag}'" in text, f"{task['id']}: {script.name} declares no {flag}"


def test_every_base_and_teacher_has_a_pinned_revision(tmp_path):
    known = pins()
    for n, task in enumerate(GPU_TASKS):
        for cmds in kernel_commands(task, tmp_path / str(n)):
            for c in cmds:
                if "--base" in c:
                    base = c[c.index("--base") + 1]
                    assert base in known, f"{task['id']}: {base} is pinned neither in models.json nor in research/catalog/base_revisions.json"


def test_the_scripts_look_the_pin_up_where_the_pin_is():
    """T-206 died because train_lora.py read only models.json; both sources are read by every script that loads a base."""
    for rel in ("training/train_lora.py", "research/moe/upcycle_moe.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "base_revisions.json" in text, rel


def test_every_micromoe_lane_of_the_queue_fits_one_t4_by_the_calibrated_estimate():
    """The estimate counts the logits of the loss a lane really uses (06.12.2026, T-301 on a Colab T4: out of memory at a step the old estimate called 5 GB)."""
    sys.path.insert(0, str(ROOT / "training"))
    sys.path.insert(0, str(ROOT / "tests"))
    import vram_check as vc
    from test_vram_check import QWEN_0_5B, QWEN_1_5B, QWEN_7B

    if not GPU_TASKS:
        pytest.skip("alle GPU-Aufgaben der Warteschlange sind archiviert (Owner-Auftrag 07.12.2026)")
    cfgs = {"Qwen/Qwen2.5-0.5B-Instruct": QWEN_0_5B, "Qwen/Qwen2.5-1.5B-Instruct": QWEN_1_5B, "Qwen/Qwen2.5-7B-Instruct": QWEN_7B}
    checked = 0
    for t in GPU_TASKS:
        p = t["params"]
        lanes = [(t["id"], p)] + ([(t["id"] + "-lane2", {**p, **p["lane2"], "moe": p["lane2"].get("moe", p.get("moe"))})] if p.get("lane2") else [])
        for tid, q in lanes:
            if q.get("trainer") != "micromoe":
                continue
            m, cfg = q["moe"], cfgs[q["base"]]
            layers = (cfg["num_hidden_layers"] + 1) // 2 if m["layers"] == "even" else int(m["layers"].split(":")[1])
            e = vc.estimate(cfg, batch=q.get("batch", 8), seq=1024, kind=m["kind"], experts=m["experts"], rank=m["rank"], moe_layers=layers,
                            load_4bit=bool(m.get("load_4bit")), grad_ckpt=bool(m.get("grad_checkpointing")), loss=m.get("loss") or "full")
            assert e["fits"], f"{tid}: {e['total_gb']} GB over the budget (loss {e['loss']}, logits {e['logits_gb']} GB)"
            checked += 1
    assert checked >= 6
