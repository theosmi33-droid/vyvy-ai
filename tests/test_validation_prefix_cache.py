"""The prefix-cache scoring of the intent candidates equals the reference scoring (a tiny random Qwen2 on the CPU; skipped where torch is missing)."""

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))
import train_lora as tl  # noqa: E402


class PairTokenizer:
    """Two characters per token: the last character of an odd-length prompt merges with the first of a candidate, as a real BPE does at the boundary."""
    pad_token_id = 0
    eos_token_id = 0

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": [(ord(text[i]) * 31 + ord(text[i + 1] if i + 1 < len(text) else " ")) % 299 + 1 for i in range(0, len(text), 2)]}

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True):
        return "".join(m["content"] for m in messages) + "|"


def tiny_model():
    torch.manual_seed(0)
    cfg = transformers.Qwen2Config(hidden_size=32, intermediate_size=64, num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=2, vocab_size=300, max_position_embeddings=512)
    return transformers.Qwen2ForCausalLM(cfg).eval()


INTENTS = ("open_invoice", "send_mail", "search", "none", "calendar_entry")
CANDS = [f'"{i}"}}' for i in INTENTS]


@pytest.mark.parametrize("prompt", ['{"intent": ', 'Question: "wo ist die Rechnung"| {"intent": ', 'x' * 37 + '{"intent": '])
def test_the_cached_scores_equal_the_reference_scores(prompt):
    model, tok = tiny_model(), PairTokenizer()
    ref = tl.candidate_scores_reference(model, tok, prompt, CANDS)
    fast = tl.candidate_scores_cached(model, tok, prompt, CANDS)
    assert fast is not None and len(fast) == len(ref)
    assert max(abs(a - b) for a, b in zip(ref, fast)) < 1e-3
    assert max(range(len(ref)), key=ref.__getitem__) == max(range(len(fast)), key=fast.__getitem__)


def test_validation_accuracy_is_the_same_with_and_without_the_cache():
    model, tok = tiny_model(), PairTokenizer()
    rows = [{"text": f"Frage {i} zur Rechnung", "answer": '{"intent": "%s"}' % INTENTS[i % len(INTENTS)]} for i in range(12)]
    assert tl.validation_accuracy(model, tok, rows, "system ", INTENTS) == tl.validation_accuracy(model, tok, rows, "system ", INTENTS, prefix_cache=False)


def test_a_prompt_without_a_common_start_falls_back_to_the_reference_path():
    model, tok = tiny_model(), PairTokenizer()
    assert tl.candidate_scores_cached(model, tok, "", CANDS) is None
