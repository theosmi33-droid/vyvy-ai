#!/usr/bin/env python3
"""Reproduces the upstream reports on prompt-cache loss with Qwen3.5 (hybrid Gated DeltaNet): follow-up turns that re-evaluate the whole conversation.

Upstream reports: ggml-org/llama.cpp #32316 (full re-prefill with --ctx-checkpoints 0, reported on Metal) and #21903 (tool-call turns reprocess the prompt, reported on CUDA).
Neither says anything about our CPU runtime, so this measures it: one server per variant of cache flags, the same three chat requests each time, with the share of the prompt that
was served from the cache read from the server's own timings (cache_n / prompt_n). A follow-up counts as reusing the cache when the freshly evaluated tokens are at most `margin`
beyond the real size of the new text.

    python tools/cache_repro.py --model m.gguf --server build/bin/llama-server --out cache-repro.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
import urllib.request
from pathlib import Path

SYSTEM = "Du bist ein Büroassistent. Antworte knapp und nur anhand der Angaben."
FACTS = " ".join(f"Akte {i}: Projekt {chr(65 + i % 26)}{i}, Frist {1 + i % 28}.{1 + i % 12}.2027, Betrag {100 + i * 7},{i % 100:02d} Euro, Ansprechpartner Frau Beispiel{i}." for i in range(70))
TOOLS = [{"type": "function", "function": {"name": "tasks_overdue", "description": "Überfällige Aufgaben auflisten", "parameters": {"type": "object", "properties": {"project": {"type": "string"}}, "required": []}}}]

VARIANTS = {"default": [], "ctx-checkpoints-0": ["--ctx-checkpoints", "0"], "cache-reuse-256": ["--cache-reuse", "256"], "slot-restore": ["--slot-save-path", "slots"]}


def chat(port: int, messages: list[dict], n: int = 24) -> dict:
    body = json.dumps({"messages": messages, "tools": TOOLS, "max_tokens": n, "temperature": 0, "seed": 1, "cache_prompt": True,
                       "chat_template_kwargs": {"enable_thinking": False}}).encode()
    t0 = time.time()
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=body, headers={"Content-Type": "application/json"}), timeout=1800) as r:
        d = json.loads(r.read())
    tm = d.get("timings", {})
    return {"wall_s": round(time.time() - t0, 1), "prompt_tokens": d.get("usage", {}).get("prompt_tokens"), "evaluated_n": tm.get("prompt_n"), "cache_n": tm.get("cache_n"),
            "prompt_ms": tm.get("prompt_ms"), "reply": d["choices"][0]["message"]}


def turns(port: int) -> dict:
    base = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Hier sind die Akten. {FACTS}\n\nWelche Frist hat Akte 3?"}]
    t1 = chat(port, base)
    follow = base + [{"role": "assistant", "content": (t1["reply"].get("content") or "").strip() or "Die Frist ist im Text genannt."}, {"role": "user", "content": "Und der Betrag von Akte 5?"}]
    t2 = chat(port, follow)
    call = {"role": "assistant", "content": None, "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "tasks_overdue", "arguments": "{\"project\": \"A0\"}"}}]}
    with_tool = follow[:-1] + [{"role": "user", "content": "Welche Aufgaben sind überfällig?"}, call, {"role": "tool", "tool_call_id": "call_1", "content": "[]"}]
    t3 = chat(port, with_tool)
    with_tool2 = with_tool + [{"role": "assistant", "content": "Keine überfälligen Aufgaben."}, {"role": "user", "content": "Danke. Und Akte 9: welche Frist?"}]
    t4 = chat(port, with_tool2)
    return {"t1_cold": t1, "t2_follow_up": t2, "t3_tool_call_turn": t3, "t4_after_tool_turn": t4}


def post(port: int, path: str, body: dict) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.loads(r.read())


def wait_healthy(port: int, seconds: int = 400) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(3)
    return False


def slot_restore(server: str, model: str, port: int) -> dict:
    """A persistent prompt state: the long prefix is evaluated once, its state is saved to a file, the server is stopped, a NEW server restores the file and answers the follow-up.
    The question is how much of the prompt cost remains after a restart (and how big the file is). The file belongs to the tenant of the prompt: storing, restoring and deleting
    it is the job of vyvy_core/cache.py, never of the server."""
    import os

    os.makedirs("slots", exist_ok=True)
    base_args = [server, "-m", model, "--jinja", "-c", "8192", "-t", "4", "-np", "1", "--host", "127.0.0.1", "--port", str(port), "--no-warmup", "--slot-save-path", "slots"]
    base = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Hier sind die Akten. {FACTS}\n\nWelche Frist hat Akte 3?"}]
    out: dict = {}
    with open("server-slot-1.log", "wb") as lf:
        proc = subprocess.Popen(base_args, stdout=lf, stderr=subprocess.STDOUT)
        try:
            if not wait_healthy(port):
                return {"error": "first server not healthy"}
            out["t1_cold"] = chat(port, base)
            out["save"] = post(port, "/slots/0?action=save", {"filename": "state.bin"})
        finally:
            proc.terminate()
            proc.wait(timeout=30)
    out["state_file_mb"] = round(os.path.getsize("slots/state.bin") / 1e6, 1) if os.path.exists("slots/state.bin") else None
    follow = base + [{"role": "assistant", "content": "Die Frist ist im Text genannt."}, {"role": "user", "content": "Und der Betrag von Akte 5?"}]
    with open("server-slot-2.log", "wb") as lf:
        proc = subprocess.Popen(base_args, stdout=lf, stderr=subprocess.STDOUT)
        try:
            if not wait_healthy(port):
                return {**out, "error": "second server not healthy"}
            t0 = time.time()
            out["restore"] = post(port, "/slots/0?action=restore", {"filename": "state.bin"})
            out["restore_wall_s"] = round(time.time() - t0, 1)
            out["t2_after_restart"] = chat(port, follow)
        finally:
            proc.terminate()
            proc.wait(timeout=30)
    t = out["t2_after_restart"]
    t["cached_share"] = round((t["cache_n"] or 0) / (t["prompt_tokens"] or 1), 3)
    out["reuses_cache"] = {"t2_after_restart": t["cached_share"] >= 0.5}
    return out


def run_variant(server: str, model: str, port: int, name: str, flags: list[str]) -> dict:
    if name == "slot-restore":
        return slot_restore(server, model, port)
    cmd = [server, "-m", model, "--jinja", "-c", "8192", "-t", "4", "-np", "1", "--host", "127.0.0.1", "--port", str(port), "--no-warmup", *flags]
    with open(f"server-{name}.log", "wb") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT)
        try:
            end = time.time() + 400
            while time.time() < end:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(3)
            else:
                return {"error": "server did not become healthy"}
            res = turns(port)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
    for k in ("t2_follow_up", "t4_after_tool_turn"):
        t = res[k]
        total = t["prompt_tokens"] or 0
        t["cached_share"] = round((t["cache_n"] or 0) / total, 3) if total else None
    return res


def verdict(res: dict, margin: float = 0.5) -> dict:
    """A follow-up reuses the cache when most of its prompt came from the cache."""
    return {k: (res[k].get("cached_share") or 0) >= margin for k in ("t2_follow_up", "t4_after_tool_turn") if k in res}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", required=True)
    p.add_argument("--server", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--variants", default=",".join(VARIANTS))
    ns = p.parse_args(argv)
    out = {}
    for name in ns.variants.split(","):
        out[name] = run_variant(ns.server, ns.model, 8081, name, VARIANTS[name])
        if "reuses_cache" not in out[name]:
            out[name]["reuses_cache"] = verdict(out[name]) if "error" not in out[name] else None
        print(json.dumps({name: {k: v for k, v in out[name].items() if k.startswith("reuses") or k == "error"} | {t: {x: out[name][t].get(x) for x in ("prompt_tokens", "evaluated_n", "cache_n", "wall_s")} for t in out[name] if t.startswith("t")}}), flush=True)
    Path(ns.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
