"""LiteRT-LM as an in-process model backend (the one-engine architecture of the experiment): no HTTP server, the native Python interface (`litert_lm`, a ctypes wrapper around the C API of `litert-lm-api`).

* Constrained decoding with LLGuidance: a JSON schema becomes `ResponseFormat.json(schema)`, the compact route grammar becomes a regular expression (`route_schema.gbnf_to_regex`, the grammar has no recursion)
  and `ResponseFormat.regex(...)`. A call without a constraint is free text.
* Thinking is switched off, sampling is greedy with a fixed seed (the same determinism the llama.cpp path has).
* Every call gets its OWN conversation, which is closed afterwards: nothing of one request is part of the next one inside this module. Whether the runtime itself keeps state across conversations (key-value
  buffers of the executor) is NOT assumed: `reset_cache` says False until an isolation test of the deployed runtime has passed (`isolation_verified`), so every answer carries `cache_isolation: not_assured`
  as long as that is open. No production use with an open isolation question.
* Timing per call: time to the first chunk (prefill plus first token), decode seconds and tokens after it, from a streamed answer; `timings` has the keys the telemetry reads (prompt_ms, predicted_n, predicted_ms).

* Optional prefix reuse (`prefix_clone=True`, default off): the fixed system instruction is held in a TEMPLATE conversation per (instruction, output limit, constraint on/off); every call works on a clone of it, so
  the long instruction is read once instead of once per call. The template receives exactly one message, the constant `WARMUP` (no user data), because a template that never received a message did NOT keep the
  instruction in its state (measured: clones of an untouched template alternated between 5.0 s and 0.39 s to the first chunk with different questions, those of a warmed template were all 0.36 to 0.40 s at 1849 instruction
  tokens against 5.1 s for a fresh conversation; `tools/benchmark/litert_prefix_clone.py`). The warm-up exchange stays in the template's history, so answers can differ from a fresh conversation: it is a switch with its
  own quality run. The user text, the history of the person and the answer exist only in the clone, which is closed after the call. At most `max_templates` templates are kept (least recently used is closed). The clone mode is part of the isolation
  evidence: it stays off until `isolation_verified`, the default of the one-engine run is chosen by the owner.

The model file is the Google `.litertlm` container (a different packing of the same E2B base: not the frozen own file); it is the owner's decision to use it.
"""

from __future__ import annotations

import atexit
import os
import threading
import time
import weakref
from collections import OrderedDict

from .llm import Completion
from .route_schema import gbnf_to_regex


WARMUP = "Bereit?"  # the one message every template receives: a constant, never text of a person
WARMUPS = {"none": None, "ready": WARMUP, "thanks": "Danke, das war alles.", "calendar": "Zeig mir den Kalender von morgen."}  # measurement variants (VYVY_WARMUP): the warm-up exchange stays in the history of every clone and may bias the route; constants, never text of a person


class EngineError(OSError):
    """Every failure of the native runtime (a RuntimeError of the library: constrained decoding refused a token, the engine could not be created) reaches the assistant as this OSError. The assistant's contract
    for "the model did not answer" is TimeoutError / OSError (status `unavailable`, nothing executed); a RuntimeError would have escaped it and been raised into the application."""


class EngineCancelled(EngineError):
    """The running call was cancelled on request (`LiteRtEngine.cancel`). It reaches the assistant like every engine failure: status `unavailable`, nothing executed; the conversation of the call is closed,
    never reused, and the engine answers the next call (measured: next first chunk 0.38 s on x86, 0.50 s on ARM after a cancel)."""


class LiteRtEngine:
    constrained = True  # schema and regex are enforced by the runtime

    def __init__(self, model_path: str, threads: int = 4, speculative: str = "off", cache_dir: str = "/tmp/litert-cache", module=None, isolation_verified: bool = False, prefix_clone: bool = False, max_templates: int = 4, max_num_tokens: int = 0) -> None:
        if module is None:
            import litert_lm as module  # the package is only needed when this backend is used
        self.L = module
        os.makedirs(cache_dir, exist_ok=True)
        mode = {"off": self.L.SpeculativeDecodingMode.OFF, "on": self.L.SpeculativeDecodingMode.ON, "adaptive": self.L.SpeculativeDecodingMode.ADAPTIVE}[speculative]
        kw = {} if speculative == "off" else {"speculative_decoding_config": self.L.SpeculativeDecodingConfig(mode=mode)}
        if max_num_tokens:
            kw["max_num_tokens"] = max_num_tokens  # the allocated context; a smaller one decoded faster in the measurement (litert-maxtokens): 2048 about +10 percent at 2 threads
        self.engine = self.L.Engine(model_path, backend=self.L.Backend.CPU(thread_count=threads), cache_dir=cache_dir, **kw).__enter__()
        self.isolation_verified = isolation_verified
        try:
            st = os.stat(model_path)
            self.cache_identity = f"{os.path.basename(model_path)}|{st.st_size}|{int(st.st_mtime)}|{getattr(module, '__version__', 'runtime-unknown')}|{threads}|{speculative}|{max_num_tokens}"
        except OSError:
            self.cache_identity = f"{model_path}|unknown|{getattr(module, '__version__', 'runtime-unknown')}|{threads}|{speculative}"  # file identity: model, size, time, runtime version, configuration
        self.prefix_clone = prefix_clone
        self.warmup = WARMUPS[os.environ["VYVY_WARMUP"]] if os.environ.get("VYVY_WARMUP") in WARMUPS else WARMUP
        self.max_templates = max(1, max_templates)
        self._templates: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self.template_builds = 0
        self.clones = 0
        self.clone_errors = 0
        self._open: weakref.WeakSet = weakref.WeakSet()  # every conversation handed out; closed before the engine (a conversation deleted after its engine crashed the process with signal 11)
        self._closed = False
        self._cancel = threading.Event()
        atexit.register(self.close)  # the order at interpreter exit is otherwise up to the garbage collector
        self.reset_error = "" if isolation_verified else "Zustandsfreigabe der Laufzeit nicht nachgewiesen"
        self._cd = self.L.ConstrainedDecodingConfig(enable=True, provider=self.L.LiteRtLmConstraintProviderType.LL_GUIDANCE)

    def reset_cache(self) -> bool:
        return bool(self.isolation_verified)

    def close(self) -> None:
        """Conversations first (clones, then templates), the engine last; idempotent."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for conv in list(self._open):
                try:
                    conv.__exit__(None, None, None)
                except Exception:  # noqa: BLE001 a conversation that is already closed is fine
                    pass
            for tpl in self._templates.values():
                tpl.__exit__(None, None, None)
            self._templates.clear()
        self.engine.__exit__(None, None, None)

    def cancel(self) -> float:
        """Ask every running call to stop. Returns the seconds the request itself took (measured about 0.1 ms). The stream ends within about 40 ms during generation; during the prefill of a long prompt the
        runtime finishes the prefill first (measured 6.5 s on x86 and 9.7 s on ARM for about 1900 tokens), so the caller shows the cancellation at once and discards what comes. Idempotent."""
        t = time.time()
        self._cancel.set()
        for conv in list(self._open):
            try:
                conv.cancel_process()
            except Exception:  # noqa: BLE001 a conversation that already ended has nothing to cancel
                pass
        return time.time() - t

    def _track(self, conv):
        try:
            self._open.add(conv)
        except TypeError:  # an object without weak references (test doubles): nothing to track
            pass
        return conv

    def _conversation(self, system: str, kw: dict, fmt=None):
        """A fresh conversation, or a clone of the template that holds only `system` (never a user message)."""
        if not (self.prefix_clone and system):
            return self.engine.create_conversation(**kw)
        key = (self.cache_identity, system, kw.get("max_output_tokens"), "constrained_decoding_config" in kw)
        with self._lock:
            tpl = self._templates.get(key)
            if tpl is None:
                tpl = self.engine.create_conversation(**kw).__enter__()
                stream = getattr(tpl, "send_message_stream", None) or tpl.send_message_async
                for _ in () if self.warmup is None else (stream(self.warmup, response_format=fmt) if fmt is not None else stream(self.warmup)):
                    pass  # the instruction is read into the state of the template, the answer is dropped; warm-up "none" (measurement variant): the template never receives a message, a clone then equals a fresh conversation (clone_isolation, E-080)
                self._templates[key] = tpl
                self.template_builds += 1
                while len(self._templates) > self.max_templates:
                    self._templates.popitem(last=False)[1].__exit__(None, None, None)
            else:
                self._templates.move_to_end(key)
            self.clones += 1
            return tpl.clone()

    @staticmethod
    def _text(chunk) -> str:
        if isinstance(chunk, str):
            return chunk
        try:
            return "".join(p.get("text", "") for p in chunk["content"] if isinstance(p, dict))
        except (KeyError, TypeError):
            return str(chunk)

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None) -> Completion:
        self._cancel.clear()
        try:
            out = self._complete_native(messages, schema=schema, max_tokens=max_tokens, grammar=grammar)
        except RuntimeError as e:
            if self._cancel.is_set():
                raise EngineCancelled("cancelled on request") from e
            raise EngineError(f"{type(e).__name__}: {e}"[:300]) from e
        if self._cancel.is_set():
            raise EngineCancelled("cancelled on request")  # what the stream delivered before the cancellation is discarded, never shown as an answer
        return out

    def _complete_native(self, messages, *, schema=None, max_tokens=300, grammar=None) -> Completion:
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

        def send(conv):
            nonlocal first, out
            first, out = None, ""
            stream = getattr(conv, "send_message_stream", None) or conv.send_message_async
            for chunk in (stream(user, response_format=fmt) if fmt is not None else stream(user)):
                first = first if first is not None else time.time() - t0
                out += self._text(chunk)

        cloned = self.prefix_clone and bool(system) and schema is None  # a schema (extraction) call always gets a fresh conversation: the warm-up exchange of a template acted as an example there (measured: clean 25/30)
        try:
            with self._track(self._conversation(system, kw, fmt) if cloned else self.engine.create_conversation(**kw)) as conv:
                send(conv)
        except RuntimeError:
            if not cloned:
                raise
            self.clone_errors += 1  # measured: a constrained answer on a clone can fail in the runtime ("Failed to commit token"); the call is repeated on a fresh, isolated conversation, never on the same clone
            t0 = time.time()
            with self._track(self.engine.create_conversation(**kw)) as conv:
                send(conv)
        total = time.time() - t0
        n = len(self.engine.tokenize(out)) if out else 0
        timings = {"prompt_ms": (first or total) * 1000.0, "predicted_n": max(n - 1, 0), "predicted_ms": max(total - (first or 0.0), 0.0) * 1000.0}
        finish = "length" if n >= max_tokens else "stop"
        return Completion(out, n, None, total, timings, finish, "")
