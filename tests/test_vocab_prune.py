"""Vocabulary pruning: the kept set is closed under merge parents, always holds the single bytes and added tokens, the pruned tokenizer file only has merges that can be applied, and the saving follows the formula."""

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT))

import vocab_prune as vp  # noqa: E402

VOCAB = {"a": 0, "b": 1, "c": 2, "ab": 3, "abc": 4, "bc": 5, "<|end|>": 6, "abcab": 7, "zz": 8}
MERGES = ["a b", "ab c", "b c", "abc ab", "x y"]
DOC = {"model": {"vocab": VOCAB, "merges": MERGES}, "added_tokens": [{"content": "<|end|>"}]}


def test_parents_come_from_the_first_merge_that_builds_a_token():
    par = vp.parents_of(VOCAB, vp.parse_merges(MERGES))
    assert par["ab"] == ("a", "b") and par["abc"] == ("ab", "c") and par["abcab"] == ("abc", "ab")
    assert vp.parse_merges([["a", "b"], "c d"]) == [("a", "b"), ("c", "d")]


def test_the_required_set_holds_single_characters_and_added_tokens():
    assert vp.must_keep(VOCAB, ["<|end|>"]) == {"a", "b", "c", "<|end|>"}


def test_a_selected_set_is_closed_under_parents_and_prefers_used_tokens_then_low_ids():
    par = vp.parents_of(VOCAB, vp.parse_merges(MERGES))
    keep0 = vp.must_keep(VOCAB, ["<|end|>"])
    keep = vp.select(VOCAB, par, Counter({"abcab": 5, "zz": 1}), keep0, 5)
    assert {"abcab", "abc", "ab"} <= keep  # the used token needs its parents to be buildable
    assert keep0 <= keep
    small = vp.select(VOCAB, par, Counter(), keep0, 5)
    assert "ab" in small and "zz" not in small  # no use: the lowest ids fill the rest


def test_the_pruned_file_keeps_only_merges_whose_parts_and_result_survive():
    out = vp.pruned_json(DOC, {"a", "b", "c", "ab", "abc", "<|end|>"})
    assert set(out["model"]["vocab"]) == {"a", "b", "c", "ab", "abc", "<|end|>"}
    assert out["model"]["merges"] == ["a b", "ab c"]  # "b c" result missing, "abc ab" part missing, "x y" unknown
    assert DOC["model"]["merges"] == MERGES  # the original is not touched
    pair_doc = {"model": {"vocab": VOCAB, "merges": [["a", "b"]]}}
    assert vp.pruned_json(pair_doc, {"a", "b", "ab"})["model"]["merges"] == [["a", "b"]]


def test_the_saving_is_vocab_difference_times_hidden_once_when_tied_and_twice_when_not():
    t = vp.savings(151_936, 32_000, 1536, True)
    u = vp.savings(152_064, 32_000, 3584, False)
    assert t["removed_parameters"] == 119_936 * 1536 and abs(t["saved_mb_at_16bit"] - 351.4) < 0.5
    assert u["removed_parameters"] == 120_064 * 3584 * 2 and u["saved_mb_at_4bit"] > 400
    assert vp.savings(1000, 2000, 8, True)["removed_parameters"] == 0


def test_the_corpus_is_synthetic_german_from_the_training_files_only():
    texts = vp.corpus_texts(limit_cases=3)
    assert len(texts) > 1000 and all(isinstance(t, str) for t in texts)
    src = (ROOT / "research" / "vocab_prune.py").read_text(encoding="utf-8")
    assert "holdout" not in src.lower().replace("no evaluation data", "") and "devset" not in src
