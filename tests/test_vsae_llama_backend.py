"""LlamaCppPythonBackend against a stand-in for the wrapper whose next-token logits depend on the WHOLE cached history, so a stale or
wrongly reused cache changes the result. Expected values are computed by brute force from the same function."""

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vsae.runtime import Backend  # noqa: E402
from vsae.runtime.llama_cpp_backend import LlamaCppPythonBackend, common_prefix, log_softmax_at  # noqa: E402

V = 11


def logits_for(history: list[int]) -> list[float]:
    s = sum((i + 1) * t for i, t in enumerate(history))
    return [math.sin(s * 0.7 + j * 1.3) * 2.0 for j in range(V)]


class FakeLlama:
    """tokenize: one token per character (a=1 ... j=10, space=0). eval: appends at n_tokens like the wrapper; a recurrent model cannot cut back."""

    def __init__(self, recurrent: bool, arch: str = "llama", **_kw) -> None:
        self.recurrent, self.metadata = recurrent, {"general.architecture": arch}
        self.history: list[int] = []
        self.n_tokens = 0
        self.ctx = object()
        self._model = type("M", (), {"model": object()})()
        self.evals = 0

    def tokenize(self, data: bytes, special: bool = False) -> list[int]:
        return [1] + [0 if ch == " " else ord(ch) - 96 for ch in data.decode()]

    def eval(self, toks: list[int]) -> None:
        self.evals += len(toks)
        base = self.history if self.recurrent else self.history[: self.n_tokens]
        self.history = base + list(toks)
        self.n_tokens = len(self.history)

    def n_vocab(self) -> int:
        return V

    def create_completion(self, prompt, max_tokens, temperature, **kw):
        return {"choices": [{"text": "x"}]}


class FakeCpp:
    def __init__(self, recurrent: bool) -> None:
        self.recurrent = recurrent
        self.cleared = 0
        self.holder: FakeLlama | None = None
        self.llama_get_memory = lambda ctx: "mem"
        self.llama_memory_clear = self._clear
        self.llama_model_is_recurrent = lambda model: recurrent
        self.__version__ = "fake"

    def Llama(self, **kw):  # noqa: N802  (mirrors the wrapper's class name)
        self.holder = FakeLlama(self.recurrent)
        return self.holder

    def _clear(self, mem, data) -> None:
        self.cleared += 1
        self.holder.history = []
        self.holder.n_tokens = 0

    def llama_get_logits_ith(self, ctx, i):
        return logits_for(self.holder.history)


def brute_force(prompt: str, choices: list[str]) -> list[float]:
    llm = FakeLlama(False)
    out = []
    for c in choices:
        toks = llm.tokenize((prompt + c).encode(), True)
        n_prompt = len(llm.tokenize(prompt.encode(), True))
        total = 0.0
        for pos in range(n_prompt, len(toks)):
            total += log_softmax_at(logits_for(toks[:pos]), toks[pos])
        out.append(total)
    return out


@pytest.mark.parametrize("recurrent", [False, True])
def test_choice_scores_equal_the_brute_force_sum(recurrent):
    backend = LlamaCppPythonBackend(FakeCpp(recurrent))
    backend.load("m.gguf", n_ctx=64, threads=1)
    prompt, choices = "bad ", ["cab", "cafe", "cabbage", "d"]
    assert common_prefix([[1, 2, 3], [1, 2, 4]]) == 2
    got = backend.score_choices(prompt, choices)
    # the shared prefix may be longer than the prompt (here "c" follows for three choices only), so compare against the full-sequence sum
    full = []
    for c in choices:
        toks = FakeLlama(False).tokenize((prompt + c).encode(), True)
        full.append(sum(log_softmax_at(logits_for(toks[:p]), toks[p]) for p in range(len(FakeLlama(False).tokenize(prompt.encode(), True)), len(toks))))
    shared = common_prefix([FakeLlama(False).tokenize((prompt + c).encode(), True) for c in choices])
    n_prompt = len(FakeLlama(False).tokenize(prompt.encode(), True))
    assert shared == n_prompt  # "d" differs at the first token after the prompt
    assert got == pytest.approx(full, abs=1e-9)
    assert got == pytest.approx(brute_force(prompt, choices), abs=1e-9)


def test_attention_model_evaluates_the_prefix_once_and_recurrent_model_every_time():
    prompt, choices = "bad ", ["ab", "ba", "cc"]
    attn_cpp, rec_cpp = FakeCpp(False), FakeCpp(True)
    a, r = LlamaCppPythonBackend(attn_cpp), LlamaCppPythonBackend(rec_cpp)
    a.load("m", n_ctx=64, threads=1)
    r.load("m", n_ctx=64, threads=1)
    assert a.score_choices(prompt, choices) == pytest.approx(r.score_choices(prompt, choices), abs=1e-9)
    assert attn_cpp.cleared == 1 and rec_cpp.cleared == len(choices)
    assert rec_cpp.holder.evals > attn_cpp.holder.evals


def test_it_is_a_backend_and_refuses_use_before_load():
    backend = LlamaCppPythonBackend(FakeCpp(False))
    assert isinstance(backend, Backend)
    with pytest.raises(RuntimeError, match="no model loaded"):
        backend.score_choices("x", ["y"])
    backend.load("m", n_ctx=8, threads=1)
    assert backend.generate("x", max_tokens=3) == "x"
    assert backend.info()["backend"] == "llama-cpp-python"
    with pytest.raises(ValueError):
        backend.score_choices("", ["y"])


def test_a_failed_load_names_the_reason():
    class Broken(FakeCpp):
        def Llama(self, **kw):  # noqa: N802
            raise ValueError("Failed to load model from file")

    with pytest.raises(RuntimeError, match="Failed to load model"):
        LlamaCppPythonBackend(Broken(False)).load("m", n_ctx=8, threads=1)
