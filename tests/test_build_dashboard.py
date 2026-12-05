"""The dashboard shows only what the files say, escapes everything, names what was not measured and loads nothing from outside."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_dashboard as bd  # noqa: E402

STATE = {"champion": {"label": "ministral-q4", "accuracy": 0.8107, "n": 280, "run": "1", "size_mb": 2047.1, "peak_gb": None}, "last_heartbeat": "2026-12-05T05:47:32Z",
         "active": None, "next_task": None, "gpu": {"total": 1800.0, "used": 340.5, "refresh": "2026-12-12T00:00:00"},
         "tasks": {"T-1": {"status": "completed"}, "T-2": {"status": "locked"}}, "tasks_blocked": {"T-2": "waits until x <script>alert(1)</script>"}}
QUEUE = {"tasks": [{"id": "T-1"}, {"id": "T-2"}, {"id": "T-3"}]}


def result(**kw):
    base = {"experiment": "EXP-101", "label": "m", "measured_at": "2026-12-05T01:00:00Z", "workflow_run": "9", "decision": None, "speed": None}
    base.update(kw)
    return base


def page(results):
    return bd.build(STATE, QUEUE, results, "2026-12-05T08:00:00Z")[0]


def test_the_champion_and_a_missing_value_are_shown_as_measured_and_as_not_measured():
    p = page([])
    assert "ministral-q4" in p and "81,1 %" in p and "2047,1" in p
    assert re.search(r'<td class="n"><span class="na">nicht gemessen</span></td>', p)  # peak RAM of the champion was never measured


def test_everything_that_comes_from_a_file_is_escaped():
    p = page([result(label="<b>x</b>", decision={"measured": True, "accuracy": 0.5, "n": 10}, data_sha256="a" * 64)])
    assert "<script>alert(1)</script>" not in p and "&lt;script&gt;" in p and "<b>x</b>" not in p


def test_results_of_different_development_sets_are_not_in_one_ranking_but_grouped_by_the_set():
    rows = [result(label="a", decision={"measured": True, "accuracy": 0.9, "n": 245}, data_sha256="1" * 64),
            result(label="b", decision={"measured": True, "accuracy": 0.7, "n": 280}, data_sha256="2" * 64)]
    ordered = [r["sha"] for r in sorted(bd.measured(rows), key=lambda r: (str(r["sha"]), -(r["accuracy"] or 0)))]
    assert ordered == ["1" * 64, "2" * 64]


def test_trained_models_exports_and_answers_come_only_from_their_result_files():
    gpu = result(label="micromoe", task="T-301", gpu_run={"base": "Qwen/Qwen2.5-0.5B-Instruct", "variant": "micromoe-delta", "dev_accuracy": 0.61, "base_dev_accuracy": 0.4, "dev_n": 245,
                                                           "routing": {"2": {"share": [0.4, 0.3, 0.2, 0.1], "dead_experts": 0, "entropy_ratio": 0.92}}})
    exp = result(label="export", model_export={"stage": "done", "quantised": [{"type": "q8_0", "ok": True, "bytes": 2 * 2**20}, {"type": "iq3_m", "ok": False, "reason": "refused"}]})
    imp = result(label="imp", model_import={"answers": [{"text": "Frage?", "decision": "tasks_open", "free_answer": {"text": "Ich habe keinen Zugriff."}}], "inference_error": None})
    p = page([gpu, exp, imp])
    for want in ("61,0 %", "40,0 %", "40%, 30%, 20%, 10%", "q8_0", "refused", "Ich habe keinen Zugriff.", "tasks_open"):
        assert want in p, want


def test_the_page_loads_nothing_from_the_network_and_marks_itself_as_no_release():
    p = page([])
    assert not re.search(r'(src|href)="https?://', p) and "@import" not in p and "<script" not in p.replace("&lt;script", "")
    assert "Kein Produkt-Release" in p and "Büro-Mini-PC" in p


def test_write_builds_both_files_from_the_repository_files(tmp_path):
    (tmp_path / "results").mkdir()
    (tmp_path / "state.json").write_text(json.dumps(STATE), encoding="utf-8")
    (tmp_path / "queue.json").write_text(json.dumps(QUEUE), encoding="utf-8")
    bd.write("2026-12-05T08:00:00Z", tmp_path)
    assert (tmp_path / "reports" / "DASHBOARD.html").read_text(encoding="utf-8").startswith("<!doctype html>")
    assert "## Research-Champion" in (tmp_path / "reports" / "DASHBOARD.md").read_text(encoding="utf-8")


def test_the_real_files_build_a_page():
    state = json.loads((ROOT / "research" / "state.json").read_text(encoding="utf-8"))
    queue = json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))
    page_, md = bd.build(state, queue, bd.load_results(ROOT / "research" / "results"))
    assert "Research-Champion" in page_ and md


def test_document_question_results_are_listed_with_strict_and_lenient_shares():
    qa = result(label="qa-x", office_qa={"strict_share": 0.5, "lenient_share": 0.75, "questions": 40, "generation_tokens_per_s": 12.5})
    p = page([qa])
    assert "Deutsche Dokumentfragen" in p and "50,0 %" in p and "75,0 %" in p and "12,5" in p


def test_ablation_rows_show_every_variant_with_its_interval():
    ab = result(label="ab-x", ablation={"stage": "done", "variants": {"learned_top2": {"accuracy": 0.6, "n": 80, "interval_95": [0.49, 0.70]},
                                                                      "random_top2": {"accuracy": 0.3, "n": 80, "interval_95": [0.21, 0.41]}}})
    p = page([ab])
    assert "Routing-Ablation" in p and "random_top2" in p and "30,0 %" in p and "49,0 % bis 70,0 %" in p


def test_gpu_telemetry_is_shown_per_gpu_and_a_run_without_it_says_not_measured():
    t = {"devices_listed": 2, "per_gpu": {"0": {"util_gpu": {"mean": 91.0, "max": 100.0}, "idle_share": 0.05, "memory_used_mb": {"mean": 5000.0, "max": 9000.0}},
                                         "1": {"util_gpu": {"mean": 2.0, "max": 10.0}, "idle_share": 0.9, "memory_used_mb": {"mean": 10.0, "max": 300.0}}}}
    with_t = result(label="a", gpu_run={"telemetry": t, "wall_minutes": 60.0, "train_sentences": 1000, "epochs": 3})
    without = result(label="b", gpu_run={"wall_minutes": 30.0})
    p = page([with_t, without])
    assert "GPU 0: 91,0 %" in p and "GPU 1: 2,0 %" in p and "90%" in p and "9000 MB" in p and "50,0" in p
    assert "GPU-Auslastung der Trainingsläufe" in p


def test_the_two_product_classes_are_listed_with_their_own_runs_separately():
    queue = {"tasks": [{"id": "T-360", "params": {"label": "p4", "product_class": "vyvy-4gb", "lane2": {"label": "p8", "product_class": "vyvy-8gb"}}}]}
    r4 = result(label="p4", gpu_run={"dev_accuracy": 0.7, "base_dev_accuracy": 0.5, "dev_n": 245})
    p = bd.build(STATE, queue, [r4], "2026-12-05T08:00:00Z")[0]
    assert "Vyvy AI 4GB (Edge)" in p and "Vyvy AI 8GB (Professional)" in p and "p4: 70,0 %" in p and "noch kein eigenes Modell trainiert" in p
    assert "Ziel, nicht gemessen" in p


def test_smoke_and_calibration_are_listed_with_the_ratio_and_the_gpu_preview_speed():
    smoke = {"passed": True, "visible_gpus": 1, "peak_reserved_gb": 7.5, "calibration": {"estimate_gb": 6.0, "ratio_estimate_over_measured": 0.8, "estimate_too_low": True}}
    p = page([result(label="a", gpu_run={"smoke": smoke, "preview": {"median_free_tokens_per_second": 21.5}}), result(label="b", gpu_run={"smoke": {"passed": False, "error": "OutOfMemoryError: x"}})])
    assert "GPU-Smoke-Test" in p and "0,80" in p and "7,50" in p and "21,5" in p and "nicht bestanden" in p and "OutOfMemoryError" in p


def test_accounting_rows_show_stored_trainable_and_active_parameters_in_billions():
    a = {"architecture_class": "A: dense base with routed low-rank experts", "dense_base_parameters": 7.6e9, "stored_parameters": 7.7e9, "trainable_parameters": 1.2e8,
         "active_parameters_per_token": 7.65e9, "active_over_dense_base": 1.007}
    p = page([result(label="a", gpu_run={"accounting": a})])
    assert "Parameter: gespeichert" in p and "7,60" in p and "0,12" in p and "1,007" in p and "A: dense base" in p


def test_vocabulary_pruning_and_speculative_decoding_are_listed():
    vp = result(label="vocab-x", vocab_prune={"vocab_size_config": 151936, "full": {"tokens_per_100_chars": 24.0}, "cutoffs": [{"target": 32000, "kept": 32100, "tokens_per_100_chars": 24.6, "tokens_per_100_chars_change_percent": 2.5,
                                                                                                                         "corpus_tokens_split_share": 0.0123, "saved_mb_at_4bit": 29.3}]})
    sp = result(label="spec-x", spec_decode={"configs": {"plain": {"overall_tokens_per_s": 10.0, "decode_tokens_per_s": 11.0, "ttft_ms_median": 900.0, "speedup_over_plain": 1.0},
                                                         "lookup_n3_k10": {"overall_tokens_per_s": 14.0, "decode_tokens_per_s": 16.0, "ttft_ms_median": 905.0, "speedup_over_plain": 1.4, "identical_share": 0.97}}})
    p = page([vp, sp])
    assert "Vokabular-Beschneidung" in p and "32K" in p and "+2,5 %" in p and "1,23 %" in p and "29,3 MB" in p
    assert "Spekulatives Dekodieren" in p and "lookup_n3_k10" in p and "1,40" in p and "97,0 %" in p
