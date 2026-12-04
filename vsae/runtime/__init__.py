"""Vyvy Runtime: the interface the rest of Vyvy talks to, so no module depends on one inference library or wrapper version.

Backends (llama-cpp-python today; native llama.cpp build, ONNX Runtime, bitnet.cpp, own CPU kernels as candidates) implement
`Backend`. Nothing outside this package imports llama_cpp.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Backend(Protocol):
    name: str

    def info(self) -> dict:
        """Name and exact version of the backend and the instruction sets it was built with."""

    def load(self, path: str, *, n_ctx: int, threads: int) -> None:
        """Load a model file; raises RuntimeError with the reason if the backend cannot."""

    def generate(self, prompt: str, *, max_tokens: int, grammar: str | None = None, temperature: float = 0.0) -> str:
        """Greedy text, optionally restricted by a GBNF grammar."""

    def score_choices(self, prompt: str, choices: list[str]) -> list[float]:
        """Summed log-probability of every choice as the continuation of the prompt (the benchmark's route decision)."""

    def close(self) -> None:
        """Free the model."""
