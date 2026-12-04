"""runner/bench.py for the research worker, with one change: models with a recurrent or hybrid memory get an empty memory per question.

runner/bench.py (the product benchmark, which the loop and the comparison workflows run) is left as it is; a push to runner/** would
start those workflows. The decision logic is the same: only the way the shared prompt prefix is reused differs.

bench._eval_cached cuts the cached sequence back to the common prefix by setting n_tokens. That is sound when every layer keeps one
key and one value per position (attention). A state-space layer keeps one summary of everything read so far and cannot be cut back; in the
cloud run 47308499702 Qwen3.5-0.8B (hybrid) failed there with "llama_decode returned -1". For such models the memory is emptied and the
whole prompt is evaluated again. Attention-only models behave exactly as before (a cleared memory with prefix 0 is what a first
question already was).

    python research/bench_research.py <same arguments as runner/bench.py>
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))

import bench  # noqa: E402

RECURRENT_ARCHITECTURES = ("mamba", "rwkv", "qwen3next", "qwen35", "jamba", "falcon-h1", "granitehybrid", "lfm2")


def has_recurrent_state(llama_cpp, llm) -> bool:
    """True for a recurrent or hybrid memory: the binding's own probe when it has one, else the architecture name in the file."""
    for name in ("llama_model_is_recurrent", "llama_model_is_hybrid"):
        probe = getattr(llama_cpp, name, None)
        if probe is not None and probe(llm._model.model):
            return True
    return str(llm.metadata.get("general.architecture", "")).startswith(RECURRENT_ARCHITECTURES)


def clear_memory(llama_cpp, llm) -> None:
    """Empty the context memory (key-value cache and recurrent state)."""
    get_memory, clear = getattr(llama_cpp, "llama_get_memory", None), getattr(llama_cpp, "llama_memory_clear", None)
    if get_memory is not None and clear is not None:
        clear(get_memory(llm.ctx), True)
    elif hasattr(llama_cpp, "llama_kv_cache_clear"):
        llama_cpp.llama_kv_cache_clear(llm.ctx)
    llm.n_tokens = 0


def eval_cached(llama_cpp, llm, tokens: list[int]) -> Callable[[int], float]:
    """bench._eval_cached, but the prefix is reused only where the memory can be cut back."""
    prefix = 0
    if not has_recurrent_state(llama_cpp, llm):
        for a, b in zip(llm.input_ids[: llm.n_tokens], tokens[:-1], strict=False):
            if a != b:
                break
            prefix += 1
    if prefix == 0:
        clear_memory(llama_cpp, llm)
    llm.n_tokens = prefix
    llm.eval(tokens[prefix:])
    logits = llama_cpp.llama_get_logits_ith(llm.ctx, -1)
    return lambda t: float(logits[t])


bench._eval_cached = eval_cached

if __name__ == "__main__":
    raise SystemExit(bench.main())
