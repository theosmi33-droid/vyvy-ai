#!/usr/bin/env python3
"""Model import: what a Kaggle training run left behind, fetched, checked and answered with, before anything is exported or compressed.

A research GPU run keeps only numbers on main (tools/research_gpu_job.py). The weights stay in the output of the Kaggle kernel; this tool is the step
that brings them to a CPU runner and proves they are what the result file says they are:

    python tools/research_import.py run --task T-301-micromoe-upcycling --out out --exp EXP-007 --label import-t301 --run 123 [--keep DIR]

  1 find    the kernel of the task in research/results/*.json (the GPU result names it), never typed by hand
  2 fetch   `kaggle kernels output` into a folder (official CLI; the credentials stay in the environment and in no file or log)
  3 verify  manifest.json present; no pickle-based file; weights present; base, licence and pinned revision known; training files carry no
            evaluation-set name and, where the commit is reachable, equal the committed bytes; the specification of a MicroMoE is checked
            by vsae/model/spec.py (hashes and tensor shapes); sha-256 of every file
  4 answer  real PyTorch inference with research/moe/reference_infer.py on the synthetic German questions of research/preview/questions_de.json:
            decision, free German answer, routing share per expert (MicroMoE only), tokens per second
  5 write   one result file (numbers and the answers, no weights) for the controller

A check that cannot be made says `unchecked`, never `ok`. The weights are not stored in the repository; --keep copies them to a folder that the
workflow uploads as an artifact. Whether Kaggle keeps a kernel output for good is not documented in a way this repository relies on: every import
fetches again and records the result (`fetched.ok`), so the first import that fails for that reason shows it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

RESULTS = ROOT / "research" / "results"
QUESTIONS = ROOT / "research" / "preview" / "questions_de.json"
MODELS = ROOT / "research" / "catalog" / "models.json"
REVISIONS = ROOT / "research" / "catalog" / "base_revisions.json"
PRODUCT_MODELS = ROOT / "models.json"   # the product bases (Qwen2.5 1.5B and 7B) are pinned here
#: A base with more parameters than this (billions) is verified but not answered with on a hosted runner (7B in float32 is 28 GB of RAM; the runner has 16).
CPU_INFERENCE_MAX_B = 3.0
#: Formats that execute code when loaded. A kernel output with one of these is refused, whatever the manifest says.
PICKLE_SUFFIXES = (".pkl", ".pickle", ".pt", ".pth", ".bin", ".ckpt", ".joblib", ".npy", ".npz")
#: Names that mean "evaluation data": a training file with one of them in its name is a data-integrity failure.
EVALUATION_NAMES = re.compile(r"holdout|devset|dev_c2|sealed|shadow|reserve|decision|blind|benchmark", re.I)
LICENCE_OK = ("verified_commercial_ok",)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def kernel_of(task: str, results: Path = RESULTS) -> dict | None:
    """The GPU result of a task: its kernel id and the facts the run recorded. The newest one wins."""
    found = []
    for p in sorted(results.glob("EXP-*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("task") == task and (d.get("gpu_run") or {}).get("kernel"):
            found.append((d.get("measured_at") or "", p.name, d))
    if not found:
        return None
    _, name, d = max(found, key=lambda x: (x[0], x[1]))
    return {"file": name, "kernel": d["gpu_run"]["kernel"], "gpu_run": d["gpu_run"], "workflow_run": d.get("workflow_run"), "code_commit": d.get("code_commit")}


def weights_folder(task: str, work: Path) -> Path:
    """The folder of a kernel output that holds this task's manifest and weights: a task named "<task>-lane2" is the second training of a two-lane kernel (lane2/)."""
    return work / "lane2" if task.endswith("-lane2") else work


REPO_SOURCE = re.compile(r"^repo:(research/artifacts/[A-Za-z0-9._-]+)$")


def fetch(kernel: str, folder: Path) -> dict:
    """`kaggle kernels output`; the answer of the CLI is recorded, the credentials are not (they live in KAGGLE_* of the environment).
    A source "repo:research/artifacts/<name>" is a folder of the checkout instead: the output of a run that was not a Kaggle kernel (an interactive Colab run), kept small in the repository."""
    folder.mkdir(parents=True, exist_ok=True)
    held = REPO_SOURCE.match(kernel)
    if held:
        import shutil

        source = ROOT / held.group(1)
        if not source.is_dir():
            return {"ok": False, "exit": 1, "files": 0, "stderr_tail": f"{held.group(1)} is not in the checkout"}
        shutil.copytree(source, folder, dirs_exist_ok=True)
        return {"ok": True, "exit": 0, "files": sum(1 for p in folder.rglob("*") if p.is_file()), "stderr_tail": "", "source": kernel}
    if not re.match(r"^[A-Za-z0-9_-]+/[A-Za-z0-9._-]+$", kernel):
        raise SystemExit("kernel must be owner/slug")
    proc = subprocess.run(["kaggle", "kernels", "output", kernel, "-p", str(folder)], capture_output=True, text=True, timeout=1800)
    files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    return {"ok": proc.returncode == 0 and bool(files), "exit": proc.returncode, "files": len(files), "stderr_tail": proc.stderr.strip()[-300:] if proc.returncode else ""}


def inventory(folder: Path) -> list[dict]:
    return [{"path": p.relative_to(folder).as_posix(), "bytes": p.stat().st_size, "sha256": sha256_file(p)} for p in sorted(folder.rglob("*")) if p.is_file()]


def find_model(base: str, models_path: Path = MODELS) -> dict | None:
    doc = json.loads(models_path.read_text(encoding="utf-8"))
    return next((m for m in doc.get("models", doc) if m.get("hf_id") == base), None)


def pinned_revision(base: str, revisions_path: Path = REVISIONS, product_path: Path | None = None) -> str | None:
    """The pinned Hugging Face commit of a base: the research pins first, then the product bases of models.json."""
    for path in (revisions_path, product_path or PRODUCT_MODELS):
        if path.is_file():
            found = (json.loads(path.read_text(encoding="utf-8")).get("base") or {}).get(base)
            if found:
                return found
    return None


def too_big_for_cpu(base: str | None, models_path: Path = MODELS) -> bool:
    return bool(base) and ((find_model(base, models_path) or {}).get("params_total_b") or 0) > CPU_INFERENCE_MAX_B


def weights_of(folder: Path) -> tuple[str | None, Path | None]:
    """('micromoe', dir) or ('lora', dir) or (None, None)."""
    moe = folder / "micromoe"
    if (moe / "micromoe.safetensors").is_file() and (moe / "micromoe_config.json").is_file():
        return "micromoe", moe
    for cfg in sorted(folder.rglob("adapter_config.json")):
        if "lane2" in cfg.relative_to(folder).parts and folder.name != "lane2":
            continue  # the second lane of a two-lane kernel belongs to its own task
        if (cfg.parent / "adapter_model.safetensors").is_file():
            return "lora", cfg.parent
    return None, None


def blob_sha(commit: str, path: str) -> str | None:
    """SHA-256 of a file as committed at `commit`, or None when that commit or file is not reachable here."""
    if not re.match(r"^[0-9a-f]{40}$", commit or ""):
        return None
    proc = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"], capture_output=True)
    return hashlib.sha256(proc.stdout).hexdigest() if proc.returncode == 0 else None


def check(name: str, status: str, detail: str = "") -> dict:
    assert status in ("ok", "fail", "unchecked")
    return {"name": name, "status": status, "detail": detail}


def verify(folder: Path, found: dict | None, *, models_path: Path = MODELS, revisions_path: Path = REVISIONS, spec_verify=None, blob=blob_sha) -> dict:
    """Every check with its status. `ok` is True only when none failed; `unchecked` entries are listed, not hidden."""
    checks: list[dict] = []
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None
    checks.append(check("manifest", "ok" if manifest else "fail", "manifest.json" if manifest else "manifest.json is missing"))
    bad = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in PICKLE_SUFFIXES)
    checks.append(check("no_pickle_files", "fail" if bad else "ok", ", ".join(bad[:5])))
    kind, wdir = weights_of(folder)
    checks.append(check("weights_present", "ok" if kind else "fail", f"{kind}: {wdir.relative_to(folder).as_posix()}" if kind else "no micromoe.safetensors and no adapter_model.safetensors"))
    if manifest is None:
        return {"ok": False, "kind": kind, "checks": checks, "base": None}
    base = manifest.get("base")
    recorded = (found or {}).get("gpu_run", {}).get("base")
    checks.append(check("base_matches_result", "ok" if base and base == recorded else ("unchecked" if not found else "fail"), f"manifest {base}, result {recorded}"))
    model = find_model(base, models_path) if base else None
    lic = (model or {}).get("licence", {}).get("status")
    checks.append(check("licence", "ok" if lic in LICENCE_OK else "fail", f"{base}: {lic or 'not in research/catalog/models.json'}"))
    pinned = pinned_revision(base, revisions_path)
    used = manifest.get("base_revision")
    checks.append(check("base_revision_pinned", "ok" if pinned and used and pinned == used else ("unchecked" if not pinned else "fail"),
                        f"manifest {used}, catalogue {pinned or 'none (product base)'}"))
    files = manifest.get("train_files") or {}
    evaluation = sorted(n for n in files if EVALUATION_NAMES.search(n))
    checks.append(check("train_files_not_evaluation_data", "fail" if evaluation or not files else "ok", ", ".join(evaluation) or ("manifest names no training file" if not files else f"{len(files)} files")))
    commit = manifest.get("training_git_commit") or (found or {}).get("code_commit") or ""
    state = {"same": 0, "different": [], "unreachable": 0}
    for n, digest in files.items():
        now = blob(commit, f"data/train/{n}") or blob(commit, f"research/{n}") or blob(commit, f"training/{n}")
        if now is None:
            state["unreachable"] += 1
        elif now == digest:
            state["same"] += 1
        else:
            state["different"].append(n)
    checks.append(check("train_files_equal_committed", "fail" if state["different"] else ("ok" if state["same"] and not state["unreachable"] else "unchecked"),
                        f"same {state['same']}, different {state['different'][:3]}, not reachable at the commit {state['unreachable']}"))
    if kind == "micromoe":
        try:
            (spec_verify or _spec_verify)(wdir)
            checks.append(check("model_specification", "ok", "vsae/model/spec.py: hashes, tensor shapes, no pickle"))
        except Exception as exc:  # noqa: BLE001  (the reason is the result)
            checks.append(check("model_specification", "fail", f"{type(exc).__name__}: {str(exc)[:200]}"))
    elif kind == "lora":
        cfg = json.loads((wdir / "adapter_config.json").read_text(encoding="utf-8"))
        adapter_base = cfg.get("base_model_name_or_path")
        checks.append(check("adapter_base", "ok" if adapter_base == base else "fail", f"adapter {adapter_base}, manifest {base}"))
    dev = manifest.get("dev_eval") or {}
    if dev.get("sha256"):
        dev_file = ROOT / "data" / "holdout_dev_c2.json"
        checks.append(check("development_set_version", "ok" if dev_file.is_file() and sha256_file(dev_file) == dev["sha256"] else "unchecked",
                            f"run used {dev['sha256'][:12]}; the repository's data/holdout_dev_c2.json is {sha256_file(dev_file)[:12] if dev_file.is_file() else 'missing'}"))
    ok = not any(c["status"] == "fail" for c in checks)
    return {"ok": ok, "kind": kind, "base": base, "base_revision": used, "weights_dir": wdir.relative_to(folder).as_posix() if wdir else None,
            "training_commit": commit or None, "checks": checks}


def _spec_verify(directory: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from vsae.model import spec

    spec.verify(directory)


def verify_base(base: str, *, models_path: Path = MODELS, revisions_path: Path = REVISIONS) -> dict:
    """The checks that apply to an untrained base: its licence is cleared and its revision is pinned in the repository."""
    model = find_model(base, models_path)
    lic = (model or {}).get("licence", {}).get("status")
    pinned = pinned_revision(base, revisions_path)
    checks = [check("licence", "ok" if lic in LICENCE_OK else "fail", f"{base}: {lic or 'not in research/catalog/models.json'}"),
              check("base_revision_pinned", "ok" if pinned else "fail", pinned or "no revision pinned in research/catalog/base_revisions.json")]
    return {"ok": not any(c["status"] == "fail" for c in checks), "kind": "base", "base": base, "base_revision": pinned, "weights_dir": None, "checks": checks}


def questions(path: Path = QUESTIONS) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["items"]


def summarise(answers: list[dict], items: list[dict]) -> dict:
    """Plausibility of the decisions on the preview questions (a sanity figure, not a benchmark: 22 questions, expectations written by a person)."""
    expect = {i["text"]: i["expect"] for i in items}
    rated = [a for a in answers if expect.get(a["text"])]
    hit = sum(1 for a in rated if a["decision"] == expect[a["text"]])
    speeds = [a["free_answer"]["tokens_per_second"] for a in answers if a.get("free_answer") and a["free_answer"].get("tokens_per_second")]
    return {"questions": len(answers), "with_expectation": len(rated), "decision_as_expected": hit,
            "median_free_tokens_per_second": sorted(speeds)[len(speeds) // 2] if speeds else None,
            "free_answers_empty": sum(1 for a in answers if a.get("free_answer") is not None and not a["free_answer"]["text"])}


def answer_all(folder: Path, report: dict, device: str, max_free: int) -> list[dict]:
    import torch

    sys.path[:0] = [str(ROOT / "runner"), str(ROOT / "research" / "moe"), str(ROOT)]
    import bench
    import reference_infer as ri

    wdir = folder / report["weights_dir"] if report.get("weights_dir") else None
    model, tok, state, _ = ri.load_model(report["base"], micromoe_dir=wdir if report["kind"] == "micromoe" else None,
                                         adapter_dir=wdir if report["kind"] == "lora" else None, device=device, verify=False)  # verified above
    intents = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
    system = bench.PROMPTS[bench.prompt_for(report["base"])]
    out = []
    for item in questions():
        a = ri.answer(model, tok, state, system, intents, item["text"], torch.device(device), 48, max_free)
        out.append({**a, "id": item["id"], "group": item["group"], "expect": item["expect"]})
    return out


def result_file(*, exp: str, label: str, run: str, task: str, commit: str | None, source: dict | None, fetched: dict, report: dict,
                answers: list[dict] | None, inference_error: str | None, now: str) -> dict:
    return {"experiment": exp, "label": label,
            "kind": "model import: weights of a Kaggle training run fetched, checked and answered with on a CPU runner (PyTorch, no GGUF); not a benchmark, not an acceptance result",
            "measured_at": now, "workflow_run": run, "code_commit": commit, "task": task, "decision": None, "speed": None,
            "model_import": {"source_task": source and source["file"], "kernel": source and source["kernel"], "fetched": fetched, "verify": report,
                             "inference_error": inference_error, "summary": summarise(answers, questions()) if answers else None, "answers": answers}}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch, verify, answer, write the result file")
    r.add_argument("--task", required=True, help="the GPU task whose kernel output is imported (e.g. T-301-micromoe-upcycling)")
    r.add_argument("--own-task", default="", help="the task id of this import (written into the result)")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--exp", required=True)
    r.add_argument("--label", required=True)
    r.add_argument("--run", required=True)
    r.add_argument("--work", type=Path, default=Path("kout"))
    r.add_argument("--keep", type=Path, help="copy the weights folder here (the workflow uploads it as an artifact)")
    r.add_argument("--device", default="cpu")
    r.add_argument("--free-new", type=int, default=64)
    r.add_argument("--no-inference", action="store_true")
    b = sub.add_parser("base", help="the untrained base model on the preview questions (the reference every trained model is compared with)")
    b.add_argument("--base", required=True)
    b.add_argument("--own-task", default="")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--exp", required=True)
    b.add_argument("--label", required=True)
    b.add_argument("--run", required=True)
    b.add_argument("--device", default="cpu")
    b.add_argument("--free-new", type=int, default=64)
    a = p.parse_args(argv)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if a.cmd == "base":
        report = verify_base(a.base)
        answers, error = None, None
        if report["ok"]:
            try:
                answers = answer_all(Path("."), report, a.device, a.free_new)
            except Exception as exc:  # noqa: BLE001  (the reason is the result)
                error = f"{type(exc).__name__}: {str(exc)[:300]}"
        else:
            error = "the base is not cleared (licence or pinned revision)"
        a.out.mkdir(parents=True, exist_ok=True)
        doc = result_file(exp=a.exp, label=a.label, run=a.run, task=a.own_task or "base", commit=os.environ.get("GITHUB_SHA"), source=None,
                          fetched={"ok": True, "files": 0, "note": "untrained base: nothing fetched from Kaggle"}, report=report, answers=answers, inference_error=error, now=now)
        (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"verified": report["ok"], "summary": doc["model_import"]["summary"], "error": error}, ensure_ascii=False))
        return 0 if report["ok"] and not error else 1
    source = kernel_of(a.task)
    if source is None:
        print(f"no GPU result with a kernel for {a.task} in research/results/", file=sys.stderr)
        return 2
    fetched = fetch(source["kernel"], a.work)
    print(json.dumps({"fetched": fetched, "kernel": source["kernel"]}))
    if not fetched["ok"]:
        report, answers, error = {"ok": False, "kind": None, "checks": [check("fetch", "fail", fetched["stderr_tail"] or "nothing came back")]}, None, "nothing fetched"
    else:
        folder = weights_folder(a.task, a.work)
        report = verify(folder, source)
        answers, error = None, None
        if not report["ok"]:
            error = "verification failed; no inference on files that did not pass"
        elif too_big_for_cpu(report.get("base")):
            error = None
            report["inference_skipped"] = f"{report['base']} is over {CPU_INFERENCE_MAX_B:g} B parameters: verified, not answered with on a hosted runner (RAM)"
        elif not a.no_inference:
            try:
                answers = answer_all(folder, report, a.device, a.free_new)
            except Exception as exc:  # noqa: BLE001  (the reason is the result)
                error = f"{type(exc).__name__}: {str(exc)[:300]}"
        report["files"] = inventory(folder)
        if a.keep and report["ok"]:
            shutil.copytree(folder / report["weights_dir"], a.keep / report["weights_dir"], dirs_exist_ok=True)
            shutil.copy2(folder / "manifest.json", a.keep / "manifest.json")
    a.out.mkdir(parents=True, exist_ok=True)
    doc = result_file(exp=a.exp, label=a.label, run=a.run, task=a.own_task or a.task, commit=os.environ.get("GITHUB_SHA"), source=source, fetched=fetched,
                      report=report, answers=answers, inference_error=error, now=now)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"verified": report["ok"], "checks": {c["name"]: c["status"] for c in report["checks"]}, "summary": (doc["model_import"]["summary"]), "error": error}, ensure_ascii=False))
    return 0 if report["ok"] and not error else 1


if __name__ == "__main__":
    sys.exit(main())
