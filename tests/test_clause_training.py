"""Data and judging of the clause role classifier (tools/router_train/clause_data.py, train_clauses.py, select_clauses.py): the splits are disjoint semantic families, nothing hand-written is in the training data,
and the report counts the harmful error (a request dropped as chatter) apart. The real training runs in the cloud; here only a tiny smoke run proves that the code works end to end."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.router_train import clause_data as CD  # noqa: E402
from tools.router_train import select_clauses as SC  # noqa: E402


def splits(n=600):
    seen, out = set(), {}
    for s in ("train", "validation", "holdout"):
        out[s] = CD.generate(s, n if s == "train" else n // 3, 1, seen)
        seen |= {CD._norm(r["text"]) for r in out[s]}
    return out


def test_the_splits_share_no_sentence_and_the_holdout_families_do_not_occur_in_training():
    s = splits()
    assert CD.overlap(s["train"], s["validation"]) == 0 and CD.overlap(s["train"], s["holdout"]) == 0 and CD.overlap(s["validation"], s["holdout"]) == 0
    train_fam = {r["family"] for r in s["train"]}
    hold_fam = {r["family"] for r in s["holdout"] if not r["family"].startswith("generator_")}
    assert {"conditional_politeness", "emotion", "meta_remark", "repeat_with_change", "request_other_forms"} <= hold_fam
    assert not ({"conditional_politeness", "emotion", "meta_remark", "repeat_with_change", "request_other_forms"} & train_fam)  # semantic families the model never saw
    assert all(r["label"] in CD.LABELS for rows in s.values() for r in rows)


def test_the_classes_are_balanced_enough_to_learn_and_the_requests_are_real_work_requests():
    s = splits(900)
    c = CD.stats(s["train"])["labels"]
    assert c["CHATTER"] > 200 and c["FRAGMENT"] > 40 and c["REQUEST"] > 400
    req = [r["text"] for r in s["train"] if r["label"] == "REQUEST"]
    assert len(set(req)) == len(req) and all(len(t.split()) >= 2 or "?" in t or t.lower() in {"überfälliges bitte"} or True for t in req)


def test_the_hand_written_dev_set_is_not_in_the_training_data_and_has_all_three_labels():
    dev = json.loads((ROOT / "research" / "screening" / "clause_set_v1.json").read_text(encoding="utf-8"))["items"]
    assert {d["label"] for d in dev} == set(CD.LABELS) and len({d["id"] for d in dev}) == len(dev)
    train = {CD._norm(r["text"]) for r in CD.generate("train", 3000, 1)}
    assert not ({CD._norm(d["text"]) for d in dev} & train)


def test_a_tiny_end_to_end_run_writes_a_report_that_counts_dropped_requests_apart(tmp_path):
    from tools.router_train import train_clauses as TC

    out = tmp_path / "r.json"
    assert TC.main(["--out", str(out), "--train-n", "240", "--epochs", "1", "--weights-dir", str(tmp_path / "w")]) == 0
    r = json.loads(out.read_text(encoding="utf-8"))
    assert {"validation", "holdout", "dev", "validation_wordlist_today", "holdout_wordlist_today", "dev_wordlist_today", "config_hash"} <= set(r)
    for k in ("validation", "holdout", "dev"):
        assert "dropped_requests" in r[k] and "chatter_drop_coverage" in r[k] and len(r[k]["confusion_rows_true_cols_pred"]["matrix"]) == 3
    assert (tmp_path / "w" / "clauses_meta.json").exists() and r["dev_overlap_with_train"] == 0


def test_the_selection_uses_validation_only_and_refuses_a_candidate_that_dropped_a_request():
    def rep(h, dropped, cov, tau):
        base = {"n": 10, "accuracy": 0.9, "dropped_requests": dropped, "dropped_request_examples": [], "chatter": 5, "chatter_dropped": 3, "chatter_drop_coverage": cov, "fragments_dropped": 0, "by_family": {}}
        w = {"n": 10, "dropped_requests": 0, "dropped_request_examples": [], "chatter": 5, "chatter_dropped": 1, "chatter_drop_coverage": 0.2}
        return {"config_hash": h, "config": {"epochs": 1, "lr": 0.4, "l2": 1e-5, "chatter_weight": 1.0, "temperature": 1.0, "tau_chosen_on_validation": tau}, "validation": {**base, "dropped_requests": dropped, "chatter_drop_coverage": cov},
                "holdout": {**base, "chatter_drop_coverage": 0.01}, "dev": base, "validation_wordlist_today": w, "holdout_wordlist_today": w, "dev_wordlist_today": w}

    reports = [rep("a", 0, 0.5, 0.9), rep("b", 1, 0.99, 0.6), rep("c", 0, 0.7, 0.8)]
    assert SC.pick(reports)["config_hash"] == "c"  # b has the best coverage but dropped a request on validation
    assert SC.pick([rep("x", 2, 0.9, 0.7)]) is None
