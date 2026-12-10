"""LiteRT-LM as an in-process model backend (the one-engine architecture of the experiment): no HTTP server, the native Python interface (`litert_lm`, a ctypes wrapper around the C API of `litert-lm-api`).

* Constrained decoding with LLGuidance: a JSON schema becomes `ResponseFormat.json(schema)`, the compact route grammar becomes a regular expression (`route_schema.gbnf_to_regex`, the grammar has no recursion)
  and `ResponseFormat.regex(...)`. A call without a constraint is free text.
* Thinking is switched off, sampling is greedy with a fixed seed (the same determinism the llama.cpp path has).
* Every call gets its OWN conversation, which is closed afterwards: nothing of one request is part of the next one inside this module. Whether the runtime itself keeps state across conversations (key-value
  buffers of the executor) is NOT assumed: `reset_cache` says False until an isolation test of the deployed runtime has passed (`isolation_verified`), so every answer carries `cache_isolation: not_assured`
  as long as that is open. No production use with an open isolation question.
* Timing per call: time to the first chunk (prefill plus first token), decode seconds and tokens after it, from a streamed answer; `timings` has the keys the telemetry reads (prompt_ms, predicted_n, predicted_ms).

The model file is the Google `.litertlm` container (a different packing of the same E2B base: not the frozen own file); it is the owner's decision to use it.
"""

from __future__ import annotations

import json
import os
import time

from .llm import Completion
from .route_schema import gbnf_to_regex


class LiteRtEngine:
    constrained = True  # schema and regex are enforced by the runtime

    def __init__(self, model_path: str, threads: int = 4, speculative: str = "off", cache_dir: str = "/tmp/litert-cache", module=None, isolation_verified: bool = False) -> None:
        if module is None:
            import litert_lm as module  # the package is only needed when this backend is used
        self.L = module
        os.makedirs(cache_dir, exist_ok=True)
        mode = {"off": self.L.SpeculativeDecodingMode.OFF, "on": self.L.SpeculativeDecodingMode.ON, "adaptive": self.L.SpeculativeDecodingMode.ADAPTIVE}[speculative]
        kw = {} if speculative == "off" else {"speculative_decoding_config": self.L.SpeculativeDecodingConfig(mode=mode)}
        self.engine = self.L.Engine(model_path, backend=self.L.Backend.CPU(thread_count=threads), cache_dir=cache_dir, **kw).__enter__()
        self.isolation_verified = isolation_verified
        self.reset_error = "" if isolation_verified else "Zustandsfreigabe der Laufzeit nicht nachgewiesen"
        self._cd = self.L.ConstrainedDecodingConfig(enable=True, provider=self.L.LiteRtLmConstraintProviderType.LL_GUIDANCE)

    def reset_cache(self) -> bool:
        return bool(self.isolation_verified)

    def close(self) -> None:
        self.engine.__exit__(None, None, None)

    @staticmethod
    def _text(chunk) -> str:
        if isinstance(chunk, str):
            return chunk
        try:
            return "".join(p.get("text", "") for p in chunk["content"] if isinstance(p, dict))
        except (KeyError, TypeError):
            return str(chunk)

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None) -> Completion:
        L = self.L
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        user = "\n\n".join(m["content"] for m in messages if m["role"] == "user")
        fmt = None
        if grammar is not None:
            fmt = L.ResponseFormat.regex(gbnf_to_regex(grammar))
        elif schema is not None:
            fmt = L.ResponseFormat.json(schema)
        kw = {"thinking_config": L.ThinkingConfig(enable_thinking=False), "sampler_config": L.SamplerConfig(temperature=0.0, seed=1), "max_output_tokens": max_tokens}
        if system:
            kw["system_message"] = system
        if fmt is not None:
            kw["constrained_decoding_config"] = self._cd
        t0 = time.time()
        first = None
        out = ""
        with self.engine.create_conversation(**kw) as conv:
            stream = getattr(conv, "send_message_stream", None) or conv.send_message_async
            for chunk in (stream(user, response_format=fmt) if fmt is not None else stream(user)):
                first = first if first is not None else time.time() - t0
                out += self._text(chunk)
        total = time.time() - t0
        n = len(self.engine.tokenize(out)) if out else 0
        timings = {"prompt_ms": (first or total) * 1000.0, "predicted_n": max(n - 1, 0), "predicted_ms": max(total - (first or 0.0), 0.0) * 1000.0}
        finish = "length" if n >= max_tokens else "stop"
        return Completion(out, n, None, total, timings, finish, "")
