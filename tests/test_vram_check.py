"""VRAM estimate: the product bases land where they should (1.5B fits in fp16, 7B needs 4 bit and checkpointing), and an impossible lane is refused before it starts."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))

import vram_check as vc  # noqa: E402

QWEN_1_5B = {"hidden_size": 1536, "intermediate_size": 8960, "num_hidden_layers": 28, "num_attention_heads": 12, "num_key_value_heads": 2, "vocab_size": 151936, "tie_word_embeddings": True}
QWEN_7B = {"hidden_size": 3584, "intermediate_size": 18944, "num_hidden_layers": 28, "num_attention_heads": 28, "num_key_value_heads": 4, "vocab_size": 152064, "tie_word_embeddings": False}
QWEN_0_5B = {"hidden_size": 896, "intermediate_size": 4864, "num_hidden_layers": 24, "num_attention_heads": 14, "num_key_value_heads": 2, "vocab_size": 151936, "tie_word_embeddings": True}


def est(cfg, **kw):
    base = dict(batch=8, seq=512, kind="delta", experts=4, rank=16, moe_layers=14, load_4bit=False, grad_ckpt=False, loss="selective")
    base.update(kw)
    return vc.estimate(cfg, **base)


def test_the_parameter_counts_are_the_published_sizes():
    for cfg, want in ((QWEN_0_5B, 0.49), (QWEN_1_5B, 1.54), (QWEN_7B, 7.6)):
        n = vc.model_params(cfg)
        assert abs((n["embedding"] + n["linear"] + n["norm"]) / 1e9 - want) < 0.08, cfg["hidden_size"]


def test_the_pilot_classes_fit_one_t4_with_the_settings_the_queue_uses():
    assert est(QWEN_0_5B, batch=4, seq=1024)["fits"]
    assert est(QWEN_1_5B, batch=2, seq=1024)["fits"]
    assert est(QWEN_7B, batch=2, load_4bit=True, grad_ckpt=True)["fits"]


def test_a_7b_in_16_bit_does_not_fit_and_full_experts_of_7b_are_refused():
    assert not est(QWEN_7B, batch=2)["fits"]
    assert not est(QWEN_7B, batch=2, load_4bit=True, grad_ckpt=True, kind="full")["fits"]


def test_checkpointing_and_4_bit_lower_the_estimate_and_batch_raises_it():
    a, b = est(QWEN_7B, batch=2, load_4bit=True), est(QWEN_7B, batch=2, load_4bit=True, grad_ckpt=True)
    assert b["activations_gb"] < a["activations_gb"] / 3
    assert est(QWEN_7B, load_4bit=True, grad_ckpt=True)["weights_gb"] < est(QWEN_7B, grad_ckpt=True)["weights_gb"] / 2.5
    assert est(QWEN_1_5B, batch=16)["total_gb"] > est(QWEN_1_5B, batch=8)["total_gb"]


def test_the_estimate_says_it_is_an_estimate():
    assert est(QWEN_1_5B)["estimate_only"] is True


def test_accounting_separates_trainable_from_active_and_says_which_architecture_it_is():
    d = vc.accounting(QWEN_7B, kind="delta", experts=4, topk=2, rank=16, moe_layers=14)
    assert d["architecture_class"].startswith("A") and d["active_parameters_per_token"] > d["dense_base_parameters"]
    assert d["trainable_parameters"] < 0.02 * d["dense_base_parameters"] and 1.0 < d["active_over_dense_base"] < 1.01
    f = vc.accounting(QWEN_0_5B, kind="full", experts=4, topk=2, rank=16, moe_layers=8)
    assert f["architecture_class"].startswith("B") and f["stored_parameters"] > f["active_parameters_per_token"] > f["dense_base_parameters"]
    one = vc.accounting(QWEN_0_5B, kind="full", experts=4, topk=1, rank=16, moe_layers=8)
    assert one["active_parameters_per_token"] < f["active_parameters_per_token"] and abs(one["active_parameters_per_token"] - one["dense_base_parameters"] - 8 * 4 * 896) < 1


def test_the_logits_of_the_full_loss_are_counted_the_way_t301_met_them_on_the_t4():
    # 06.12.2026, Colab T4: batch 8 x 997 positions, 0.5B, loss "full": out of memory with 13.7 GiB in use; the estimate without logits said 4.98 GB and "fits"
    full = est(QWEN_0_5B, batch=8, seq=1024, moe_layers=12, loss="full")
    assert full["logits_gb"] > 11 and not full["fits"]
    lean = est(QWEN_0_5B, batch=8, seq=1024, moe_layers=12, loss="selective")
    assert lean["logits_gb"] < 1.0 and lean["loss"] == "selective"
    # the selective loss at batch 8 ran out of memory too (the second Colab run, 19:09 UTC: 13.93 GiB in use at the second step): the activations were the rest
    assert not lean["fits"]
    assert est(QWEN_0_5B, batch=4, seq=1024, moe_layers=12, loss="selective")["fits"]
