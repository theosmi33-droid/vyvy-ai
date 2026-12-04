"""Prefix reuse in research/bench_research.py (eval_cached): sound for attention-only models, never used for recurrent or hybrid memory.

    python -m pytest tests/test_bench_cache.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "research"))

import bench_research as bench  # noqa: E402


class FakeLlama:
    def __init__(self, arch="llama"):
        self.input_ids = [0] * 64
        self.n_tokens = 0
        self.metadata = {"general.architecture": arch}
        self.ctx = object()
        self._model = type("M", (), {"model": object()})()
        self.evaluated: list[list[int]] = []

    def eval(self, toks):
        start = self.n_tokens
        self.evaluated.append(list(toks))
        for i, t in enumerate(toks):
            self.input_ids[start + i] = t
        self.n_tokens = start + len(toks)


class FakeCpp:
    def __init__(self, recurrent=False):
        self.cleared = 0
        self._recurrent = recurrent
        self.llama_get_logits_ith = lambda ctx, i: [0.0] * 8
        self.llama_get_memory = lambda ctx: "mem"
        self.llama_memory_clear = lambda mem, data: setattr(self, "cleared", self.cleared + 1)
        if recurrent:
            self.llama_model_is_hybrid = lambda model: True


def test_attention_model_reuses_the_shared_prefix():
    cpp, llm = FakeCpp(), FakeLlama()
    bench.eval_cached(cpp, llm, [1, 2, 3, 4, 5])
    bench.eval_cached(cpp, llm, [1, 2, 3, 9, 8])
    assert llm.evaluated == [[1, 2, 3, 4, 5], [9, 8]]


def test_hybrid_model_always_starts_from_empty_memory():
    cpp, llm = FakeCpp(recurrent=True), FakeLlama("qwen35")
    bench.eval_cached(cpp, llm, [1, 2, 3, 4, 5])
    bench.eval_cached(cpp, llm, [1, 2, 3, 9, 8])
    assert llm.evaluated == [[1, 2, 3, 4, 5], [1, 2, 3, 9, 8]]
    assert cpp.cleared == 2


def test_architecture_name_alone_is_enough_when_the_binding_has_no_probe():
    cpp, llm = FakeCpp(), FakeLlama("mamba2")
    bench.eval_cached(cpp, llm, [1, 2, 3])
    bench.eval_cached(cpp, llm, [1, 2, 4])
    assert llm.evaluated[1] == [1, 2, 4]
