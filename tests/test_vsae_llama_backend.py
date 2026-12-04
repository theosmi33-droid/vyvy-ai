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


class RemovalCpp(FakeCpp):
    """A runtime whose partial removal answers like llama.cpp's llama_memory_seq_rm: False when the memory cannot drop a tail."""

    def __init__(self, recurrent: bool, removal_works: bool) -> None:
        super().__init__(recurrent)
        self.removal_works, self.removals = removal_works, 0
        self.llama_memory_seq_rm = self._seq_rm

    def _seq_rm(self, mem, seq, p0, p1):
        self.removals += 1
        if not self.removal_works:
            return False
        self.holder.history = self.holder.history[:p0]
        self.holder.n_tokens = p0
        return True

    def Llama(self, **kw):  # noqa: N802
        self.holder = FakeLlama(self.recurrent)
        self.holder.save_state = lambda: list(self.holder.history)
        self.holder.load_state = lambda st: (setattr(self.holder, "history", list(st)), setattr(self.holder, "n_tokens", len(st)))
        return self.holder


PROMPT, CHOICES = "bad ", ["ab", "ba", "cc", "abc"]


def reference_scores():
    b = LlamaCppPythonBackend(FakeCpp(False), cache="reprocess")
    b.load("m", n_ctx=64, threads=1)
    return b.score_choices(PROMPT, CHOICES)


def test_a_runtime_that_refuses_the_removal_is_not_ignored_the_backend_falls_back_and_the_scores_stay_right():
    cpp = RemovalCpp(recurrent=False, removal_works=False)  # an attention model by the metadata, but the runtime says no
    b = LlamaCppPythonBackend(cpp)
    b.load("m", n_ctx=64, threads=1)
    assert b.cache_report()["effective"] == "partial"
    got = b.score_choices(PROMPT, CHOICES)
    assert got == pytest.approx(reference_scores(), abs=1e-9)
    rep = b.cache_report()
    assert rep["effective"] == "reprocess" and rep["fallbacks"] == 1 and "refused" in rep["note"]
    assert b.score_choices(PROMPT, CHOICES) == pytest.approx(reference_scores(), abs=1e-9)  # and it stays on the safe path


def test_partial_removal_that_works_keeps_the_single_prefix_pass_and_matches_the_reference():
    cpp = RemovalCpp(recurrent=False, removal_works=True)
    b = LlamaCppPythonBackend(cpp)
    b.load("m", n_ctx=64, threads=1)
    assert b.score_choices(PROMPT, CHOICES) == pytest.approx(reference_scores(), abs=1e-9)
    assert cpp.removals == len(CHOICES) - 1 and b.cache_report()["fallbacks"] == 0 and cpp.cleared == 1


@pytest.mark.parametrize("strategy", ["auto", "partial", "reprocess", "snapshot"])
def test_every_strategy_gives_the_scores_of_the_full_recomputation_on_a_recurrent_model(strategy):
    cpp = RemovalCpp(recurrent=True, removal_works=False)
    b = LlamaCppPythonBackend(cpp, cache=strategy)
    b.load("m", n_ctx=64, threads=1)
    got = b.score_choices(PROMPT, CHOICES)
    assert got == pytest.approx(reference_scores(), abs=1e-9)
    assert b.cache_report()["effective"] == ("snapshot" if strategy == "snapshot" else "reprocess")
    assert cpp.removals == 0  # a recurrent memory is never asked to drop a tail by guesswork


def test_the_snapshot_strategy_evaluates_the_prefix_once():
    cpp = RemovalCpp(recurrent=True, removal_works=False)
    snap = LlamaCppPythonBackend(cpp, cache="snapshot")
    snap.load("m", n_ctx=64, threads=1)
    snap.score_choices(PROMPT, CHOICES)
    cpp2 = RemovalCpp(recurrent=True, removal_works=False)
    ref = LlamaCppPythonBackend(cpp2, cache="reprocess")
    ref.load("m", n_ctx=64, threads=1)
    ref.score_choices(PROMPT, CHOICES)
    assert cpp.holder.evals < cpp2.holder.evals and cpp.cleared == 1


def test_the_probe_reports_what_the_runtime_answers_and_an_unknown_strategy_is_refused():
    works = LlamaCppPythonBackend(RemovalCpp(False, True))
    works.load("m", n_ctx=64, threads=1)
    assert works.probe_partial_removal() is True
    refuses = LlamaCppPythonBackend(RemovalCpp(True, False))
    refuses.load("m", n_ctx=64, threads=1)
    assert refuses.probe_partial_removal() is False
    with pytest.raises(ValueError):
        LlamaCppPythonBackend(FakeCpp(False), cache="fast")
