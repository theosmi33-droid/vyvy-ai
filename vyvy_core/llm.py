"""Model backends behind one small interface: the engine does not care which runtime produces the text.

LlamaServer talks to a local llama.cpp server (OpenAI-compatible endpoint) and can force the output to a JSON schema (constrained decoding), which makes the tool
call always parseable. Scripted is a deterministic stand-in for tests of the engine itself; it says nothing about any model.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Protocol


@dataclass
class Completion:
    text: str
    completion_tokens: int | None = None
    prompt_tokens: int | None = None
    seconds: float = 0.0
    timings: dict | None = None  # the server's own measurement of this call: prompt_n, prompt_ms, predicted_n, predicted_ms (prefill and generation apart)
    finish_reason: str = "stop"  # "length" = the text was cut (token limit or end of the context): it must not be shown as if it were complete


class Chat(Protocol):
    def complete(self, messages: list[dict], *, schema: dict | None = None, max_tokens: int = 300) -> Completion: ...


class LlamaServer:
    def __init__(self, url: str = "http://127.0.0.1:8080", timeout: int = 600) -> None:
        self.url, self.timeout = url.rstrip("/"), timeout

    def complete(self, messages, *, schema=None, max_tokens=300) -> Completion:
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "seed": 1, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}}
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            doc = json.loads(r.read())
        usage = doc.get("usage", {})
        tm = doc.get("timings") if isinstance(doc.get("timings"), dict) else None
        keep = {k: tm[k] for k in ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "cache_n") if k in tm and isinstance(tm[k], (int, float))} if tm else None
        reason = doc["choices"][0].get("finish_reason")
        return Completion(doc["choices"][0]["message"]["content"], usage.get("completion_tokens"), usage.get("prompt_tokens"), time.time() - t0, keep, reason if isinstance(reason, str) else "stop")


@dataclass
class Scripted:
    """Answers from a function (messages, schema) -> str. Records every call."""

    fn: Callable[[list[dict], dict | None], str]
    calls: list[dict] = field(default_factory=list)

    def complete(self, messages, *, schema=None, max_tokens=300) -> Completion:
        self.calls.append({"messages": messages, "schema": schema})
        text = self.fn(messages, schema)
        return Completion(text, completion_tokens=len(text.split()))
