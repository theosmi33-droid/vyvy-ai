"""LlamaServer that keeps the timings the server reports for every request (prompt tokens, cache hits, prompt time, generated tokens, generation time).

Only for measurement (tools/perf_tasks.py). It sends the same request as `llm.LlamaServer`; the engine does not know the difference. Kept apart from llm.py so that a measurement never changes the code path of an acceptance.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field

from .llm import Completion, LlamaServer


@dataclass
class TimedCompletion(Completion):
    timings: dict = field(default_factory=dict)


class TimedServer(LlamaServer):
    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.records: list[dict] = []

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None) -> TimedCompletion:
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "seed": 1, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}}
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            doc = json.loads(r.read())
        wall = time.time() - t0
        usage, tm = doc.get("usage", {}), doc.get("timings", {})
        kind = "route" if schema is not None and "tool" in json.dumps(schema)[:200] else "note" if schema is not None else "write"
        self.records.append({"kind": kind, "wall_s": wall, "prompt_tokens": usage.get("prompt_tokens"), "cache_tokens": tm.get("cache_n"), "prompt_new_tokens": tm.get("prompt_n"), "prompt_ms": tm.get("prompt_ms"),
                             "prompt_tps": tm.get("prompt_per_second"), "gen_tokens": usage.get("completion_tokens"), "gen_ms": tm.get("predicted_ms"), "gen_tps": tm.get("predicted_per_second")})
        return TimedCompletion(doc["choices"][0]["message"]["content"], usage.get("completion_tokens"), usage.get("prompt_tokens"), wall, tm)
