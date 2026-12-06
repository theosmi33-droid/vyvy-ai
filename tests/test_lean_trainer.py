"""The selective loss of the LoRA trainer equals the Hugging Face loss on a PEFT model (value and gradients; tiny Qwen2 on the CPU; skipped without torch and peft)."""

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")
peft = pytest.importorskip("peft")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))
import train_lora as tl  # noqa: E402


def peft_model():
    from transformers import Qwen2Config, Qwen2ForCausalLM

    torch.manual_seed(0)
    cfg = Qwen2Config(vocab_size=128, hidden_size=64, intermediate_size=128, num_hidden_layers=3, num_attention_heads=4, num_key_value_heads=2, max_position_embeddings=64, tie_word_embeddings=False)
    base = Qwen2ForCausalLM(cfg).float()
    return peft.get_peft_model(base, peft.LoraConfig(r=4, lora_alpha=8, target_modules=["q_proj", "v_proj", "gate_proj"], task_type="CAUSAL_LM"))


def batch():
    g = torch.Generator().manual_seed(1)
    ids = torch.randint(0, 128, (4, 12), generator=g)
    labels = ids.clone()
    labels[:, :8] = -100  # only the last four positions are labelled, as the answer is
    labels[1, 10:] = -100  # a row with fewer labelled tokens
    mask = torch.ones_like(ids)
    mask[2, 11:] = 0  # padding at the end of a row
    labels[2, 11:] = -100
    return {"input_ids": ids, "labels": labels, "attention_mask": mask}


def test_the_lean_loss_has_the_value_and_the_lora_gradients_of_the_huggingface_loss():
    model, b = peft_model(), batch()
    full = model(**b).loss
    full.backward()
    g_full = {n: p.grad.clone() for n, p in model.named_parameters() if p.requires_grad}
    for p in model.parameters():
        p.grad = None
    lean = tl.lean_compute_loss(model, b)
    lean.backward()
    assert float(lean) == pytest.approx(float(full), rel=1e-5, abs=1e-6)
    assert g_full and all(torch.allclose(g_full[n], p.grad, atol=1e-6, rtol=1e-4) for n, p in model.named_parameters() if p.requires_grad)


def test_the_loss_option_is_declared_and_the_default_stays_the_full_loss():
    src = (ROOT / "training" / "train_lora.py").read_text(encoding="utf-8")
    assert '"--loss", choices=("full", "selective"), default="full"' in src and "LeanTrainer" in src and "prediction_loss_only=lean" in src
