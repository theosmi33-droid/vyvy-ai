"""The first Backend: llama-cpp-python behind the Vyvy Runtime interface.

This is the only module besides compat.py that imports llama_cpp. The rest of Vyvy asks the `Backend` protocol and does not know the
wrapper, its version or its memory handling.

score_choices is the label log-likelihood: the summed log-probability of each choice as the continuation of the prompt. All choices are
tokenised together with the prompt; the tokens every choice shares are evaluated once, then each choice's own tokens one at a time.
That is a reference path (correct, not the fastest): the benchmark's trie walk reads fewer passes, and it is a different decision rule
(greedy walk, not the sum), so the two are compared in the cloud, never assumed equal.

Memory strategies (`cache=`), chosen per loaded model and never assumed:
  partial    an attention model drops the tail of its cached sequence and goes on. The runtime's answer is READ: if it reports that the
             tail cannot be removed, the backend switches to reprocess for good and counts the fallback; a failed removal is never ignored.
  reprocess  the memory is emptied and the shared prefix is evaluated again for every choice. The reference: always correct, more passes.
  snapshot   the state after the shared prefix is saved once and restored for every choice (works for recurrent and hybrid memory, which
             cannot drop a tail). Only on request: it is compared against reprocess in the cloud before it may become the default.
auto = partial for an attention model, reprocess for a recurrent or hybrid one. Same scores in every strategy; only the passes differ.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

RECURRENT_ARCHITECTURES = ("mamba", "rwkv", "qwen3next", "qwen35", "jamba", "falcon-h1", "granitehybrid", "lfm2")


def log_softmax_at(logits: Sequence[float], index: int) -> float:
    """log p(index) for one row of logits, numerically stable."""
    top = max(logits)
    return float(logits[index]) - top - math.log(sum(math.exp(float(x) - top) for x in logits))


def common_prefix(seqs: list[list[int]]) -> int:
    """Length of the token prefix all sequences share, leaving at least one own token for each."""
    n = 0
    while all(len(s) > n + 1 for s in seqs) and len({s[n] for s in seqs}) == 1:
        n += 1
    return n


CACHE_STRATEGIES = ("auto", "partial", "snapshot", "reprocess")


class LlamaCppPythonBackend:
    name = "llama-cpp-python"

    def __init__(self, module=None, *, cache: str = "auto") -> None:
        if cache not in CACHE_STRATEGIES:
            raise ValueError(f"cache must be one of {CACHE_STRATEGIES}")
        self._cpp = module
        self._llm = None
        self._recurrent = False
        self._requested = cache
        self._effective = "reprocess"
        self._fallbacks = 0
        self._note = ""

    def cache_report(self) -> dict:
        return {"requested": self._requested, "effective": self._effective, "recurrent_or_hybrid": self._recurrent, "fallbacks": self._fallbacks, "note": self._note}

    def _choose_strategy(self) -> None:
        llm, want = self._llm, self._requested
        self._note = ""
        if want == "reprocess":
            self._effective = "reprocess"
        elif want == "snapshot":
            self._effective = "snapshot" if hasattr(llm, "save_state") and hasattr(llm, "load_state") else "reprocess"
            self._note = "" if self._effective == "snapshot" else "the wrapper has no save_state/load_state; reprocess"
        elif self._recurrent:
            self._effective = "reprocess"
            self._note = "recurrent or hybrid memory cannot drop a tail; reprocess" if want in ("auto", "partial") else ""
        else:
            self._effective = "partial"

    def _module(self):
        if self._cpp is None:
            try:
                import llama_cpp
            except ImportError as exc:
                raise RuntimeError("llama-cpp-python is not installed") from exc
            self._cpp = llama_cpp
        return self._cpp

    def info(self) -> dict:
        cpp = self._module()
        try:
            from importlib.metadata import version

            ver = version("llama-cpp-python")
        except Exception:  # noqa: BLE001  (a stand-in module in tests has no distribution)
            ver = getattr(cpp, "__version__", None)
        system = getattr(cpp, "llama_print_system_info", None)
        text = system() if system else b""
        return {"backend": self.name, "version": ver, "system_info": text.decode("utf-8", "replace") if isinstance(text, bytes) else str(text)}

    def load(self, path: str, *, n_ctx: int, threads: int) -> None:
        cpp = self._module()
        try:
            self._llm = cpp.Llama(model_path=str(path), n_ctx=n_ctx, n_threads=threads, seed=0, verbose=False)
        except Exception as exc:  # noqa: BLE001  (the reason is the result)
            raise RuntimeError(f"{self.name} {self.info()['version']} cannot load {path}: {type(exc).__name__}: {str(exc)[:200]}") from exc
        self._recurrent = self._has_recurrent_state()
        self._fallbacks = 0
        self._choose_strategy()

    def _has_recurrent_state(self) -> bool:
        cpp, llm = self._module(), self._llm
        for probe_name in ("llama_model_is_recurrent", "llama_model_is_hybrid"):
            probe = getattr(cpp, probe_name, None)
            if probe is not None and probe(llm._model.model):
                return True
        return str(llm.metadata.get("general.architecture", "")).startswith(RECURRENT_ARCHITECTURES)

    def generate(self, prompt: str, *, max_tokens: int, grammar: str | None = None, temperature: float = 0.0) -> str:
        llm = self._require()
        kwargs: dict = {}
        if grammar:
            kwargs["grammar"] = self._module().LlamaGrammar.from_string(grammar)
        out = llm.create_completion(prompt, max_tokens=max_tokens, temperature=temperature, **kwargs)
        return out["choices"][0]["text"]

    def score_choices(self, prompt: str, choices: list[str]) -> list[float]:
        llm = self._require()
        if not prompt or not choices:
            raise ValueError("score_choices needs a prompt and at least one choice")
        seqs = [llm.tokenize((prompt + c).encode("utf-8"), special=True) for c in choices]
        n0 = common_prefix(seqs)
        if n0 == 0:
            raise ValueError("the choices share no prompt tokens")
        scores = []
        head: list[float] | None = None
        snapshot = None
        for seq in seqs:
            if head is None or self._effective == "reprocess":
                row = self._eval(seq[:n0], restart=True)
                head = row
                if self._effective == "snapshot":
                    snapshot = llm.save_state()
            elif self._effective == "snapshot":
                llm.load_state(snapshot)
                row = head
            elif self._drop_tail(n0):
                row = head
            else:  # the runtime said no: from here on the prefix is evaluated again for every choice
                self._effective = "reprocess"
                self._fallbacks += 1
                self._note = "the runtime refused to drop the tail of the cache; reprocess"
                row = self._eval(seq[:n0], restart=True)
                head = row
            total = 0.0
            for position in range(n0, len(seq)):
                total += log_softmax_at(row, seq[position])
                if position + 1 < len(seq):
                    row = self._eval([seq[position]], restart=False)
            scores.append(total)
        return scores

    def _drop_tail(self, keep: int) -> bool:
        """Remove the cached positions from `keep` on. The runtime's own answer decides; no answer to read means the old wrapper path (attention only)."""
        cpp, llm = self._module(), self._require()
        get_memory, seq_rm = getattr(cpp, "llama_get_memory", None), getattr(cpp, "llama_memory_seq_rm", None)
        if get_memory is not None and seq_rm is not None:
            if not bool(seq_rm(get_memory(llm.ctx), -1, keep, -1)):
                return False
        elif hasattr(cpp, "llama_kv_cache_seq_rm"):
            if not bool(cpp.llama_kv_cache_seq_rm(llm.ctx, -1, keep, -1)):
                return False
        llm.n_tokens = keep
        return True

    def probe_partial_removal(self) -> bool | None:
        """Ask the loaded model whether it can drop the tail of its cache (None when the runtime offers no way to ask). Leaves the memory empty."""
        llm = self._require()
        toks = llm.tokenize(b"Hallo Welt, wie geht es dir", special=True)
        if len(toks) < 3:
            return None
        self._eval(toks, restart=True)
        cpp = self._module()
        if getattr(cpp, "llama_memory_seq_rm", None) is None and not hasattr(cpp, "llama_kv_cache_seq_rm"):
            self._clear_memory()
            return None
        ok = self._drop_tail(len(toks) - 2)
        self._clear_memory()
        return ok

    def close(self) -> None:
        self._llm = None

    def _require(self):
        if self._llm is None:
            raise RuntimeError("no model loaded")
        return self._llm

    def _eval(self, tokens: list[int], *, restart: bool) -> list[float]:
        """Evaluate tokens (after an emptied memory if restart, else after what is cached) and return the logits of the last one."""
        llm, cpp = self._require(), self._module()
        if restart:
            self._clear_memory()
        llm.eval(tokens)
        ptr = cpp.llama_get_logits_ith(llm.ctx, -1)
        return _from_pointer(ptr, llm.n_vocab()) if hasattr(ptr, "_type_") else [float(x) for x in ptr[: llm.n_vocab()]]

    def _clear_memory(self) -> None:
        cpp, llm = self._module(), self._require()
        get_memory, clear = getattr(cpp, "llama_get_memory", None), getattr(cpp, "llama_memory_clear", None)
        if get_memory is not None and clear is not None:
            clear(get_memory(llm.ctx), True)
        elif hasattr(cpp, "llama_kv_cache_clear"):
            cpp.llama_kv_cache_clear(llm.ctx)
        llm.n_tokens = 0


def _from_pointer(ptr, n: int) -> list[float]:
    try:
        import numpy as np

        return np.ctypeslib.as_array(ptr, shape=(n,)).astype("float64").tolist()
    except ImportError:
        return [ptr[i] for i in range(n)]
