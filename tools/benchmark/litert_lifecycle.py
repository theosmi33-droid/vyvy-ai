#!/usr/bin/env python3
"""Life cycle of the native LiteRT-LM runtime, one scenario per child process so that the EXIT CODE of each is seen (a process that wrote its result and then dies with signal 11 is not a success).

Driver (default): runs every scenario `--repeat` times as `python litert_lifecycle.py --scenario NAME`, with Python's faulthandler on, and prints one JSON line per run: scenario, exit code, signal, seconds,
peak RSS, the timings the scenario measured, and the last lines of stderr (the faulthandler stack on a crash). Nothing is suppressed: a non-zero exit stays non-zero.

Scenarios:
  fresh_close          create a conversation, one answer, close it, close the engine
  clone_close          template, one clone, close both, close the engine
  clones_sequential    20 clones one after the other
  clones_parallel      4 clones in 4 threads at once
  cancel_prefill       long prompt, cancel 0.2 s after sending (during prefill); timings: cancel call, end of the stream, close
  cancel_decode        cancel after the 5th chunk (during decode); the same timings
  close_after_cancel   cancel, then close the conversation at once without draining the stream
  engine_before_conv   close the engine while a conversation is still open (the order the isolation probe used)
  exit_without_close   leave conversation and engine open and let the interpreter end
  reuse_after_cancel   cancel, close, then a new conversation on the same engine must answer normally

    python tools/benchmark/litert_lifecycle.py --model m.litertlm [--repeat 3] [--threads 4] [--only a,b]
"""

from __future__ import annotations

import argparse
import faulthandler
import json
import os
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import subprocess
import sys
import threading
import time

SCENARIOS = ["fresh_close", "clone_close", "clones_sequential", "clones_parallel", "cancel_prefill", "cancel_decode", "close_after_cancel", "engine_before_conv", "exit_without_close", "reuse_after_cancel"]
LONG = "Dies ist ein neutraler Abschnitt ohne Bedeutung. " * 260 + "Fasse den Text in einem Satz zusammen."
SHORT = "Schreibe drei Sätze über einen Hubwagen."


def _engine(L, model, threads, cache):
    os.makedirs(cache, exist_ok=True)
    return L.Engine(model, backend=L.Backend.CPU(thread_count=threads), cache_dir=cache).__enter__()


def _conv(L, eng, system="Du bist ein Büroassistent."):
    return eng.create_conversation(system_message=system, thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1)).__enter__()


def _drain(conv, text, out: dict, stop_after: int | None = None, on_chunk=None):
    t0 = time.time()
    n = 0
    stream = getattr(conv, "send_message_stream", None) or conv.send_message_async
    for _ in stream(text):
        n += 1
        out.setdefault("first_chunk_s", round(time.time() - t0, 3))
        if on_chunk:
            on_chunk(n)
        if stop_after and n >= stop_after:
            break
    out["chunks"] = n
    out["stream_s"] = round(time.time() - t0, 3)


def _cancel_run(L, eng, text, when: str, out: dict, close_at_once: bool = False):
    conv = _conv(L, eng)
    cancelled = threading.Event()
    res: dict = {}

    def worker():
        try:
            _drain(conv, text, res, on_chunk=(lambda n: cancelled.set() if n == 5 else None) if when == "decode" else None)
        except Exception as e:  # noqa: BLE001 the error a cancelled stream raises is part of the result
            res["error"] = f"{type(e).__name__}: {e}"[:160]

    th = threading.Thread(target=worker)
    t0 = time.time()
    th.start()
    if when == "prefill":
        time.sleep(0.2)
    else:
        cancelled.wait(120)
    t_req = time.time()
    conv.cancel_process()
    out["cancel_call_ms"] = round((time.time() - t_req) * 1000, 1)
    if close_at_once:
        t_c = time.time()
        conv.__exit__(None, None, None)
        out["close_ms"] = round((time.time() - t_c) * 1000, 1)
        th.join(120)
        out["stream_end_after_cancel_ms"] = round((time.time() - t_req) * 1000, 1)
    else:
        th.join(120)
        out["stream_end_after_cancel_ms"] = round((time.time() - t_req) * 1000, 1)
        t_c = time.time()
        conv.__exit__(None, None, None)
        out["close_ms"] = round((time.time() - t_c) * 1000, 1)
    out["worker"] = res
    out["since_send_s"] = round(t_req - t0, 3)


def child(name: str, model: str, threads: int, cache: str) -> dict:
    import litert_lm as L

    out: dict = {}
    eng = _engine(L, model, threads, cache)
    if name == "fresh_close":
        c = _conv(L, eng)
        _drain(c, SHORT, out)
        c.__exit__(None, None, None)
    elif name == "clone_close":
        t = _conv(L, eng)
        _drain(t, "Bereit?", {})
        k = t.clone()
        _drain(k, SHORT, out)
        k.__exit__(None, None, None)
        t.__exit__(None, None, None)
    elif name == "clones_sequential":
        t = _conv(L, eng)
        _drain(t, "Bereit?", {})
        for _ in range(20):
            k = t.clone()
            _drain(k, "Ja oder nein?", {})
            k.__exit__(None, None, None)
        t.__exit__(None, None, None)
        out["clones"] = 20
    elif name == "clones_parallel":
        t = _conv(L, eng)
        _drain(t, "Bereit?", {})
        errs: list[str] = []

        def one():
            try:
                k = t.clone()
                _drain(k, "Ja oder nein?", {})
                k.__exit__(None, None, None)
            except Exception as e:  # noqa: BLE001
                errs.append(f"{type(e).__name__}: {e}"[:120])

        ths = [threading.Thread(target=one) for _ in range(4)]
        [x.start() for x in ths]
        [x.join(300) for x in ths]
        t.__exit__(None, None, None)
        out["errors"] = errs
    elif name == "cancel_prefill":
        _cancel_run(L, eng, LONG, "prefill", out)
    elif name == "cancel_decode":
        _cancel_run(L, eng, SHORT, "decode", out)
    elif name == "close_after_cancel":
        _cancel_run(L, eng, SHORT, "decode", out, close_at_once=True)
    elif name == "engine_before_conv":
        c = _conv(L, eng)
        _drain(c, SHORT, out)
        eng.__exit__(None, None, None)  # the conversation is still open
        out["order"] = "engine closed first"
        print(json.dumps(out), flush=True)
        return out
    elif name == "exit_without_close":
        c = _conv(L, eng)
        _drain(c, SHORT, out)
        print(json.dumps(out), flush=True)
        return out  # neither closed: the interpreter ends with both alive
    elif name == "reuse_after_cancel":
        _cancel_run(L, eng, SHORT, "decode", out)
        c = _conv(L, eng)
        after: dict = {}
        _drain(c, "Antworte nur mit dem Wort Ja.", after)
        c.__exit__(None, None, None)
        out["after"] = after
    eng.__exit__(None, None, None)
    print(json.dumps(out), flush=True)
    return out


def driver(a) -> int:
    names = a.only.split(",") if a.only else SCENARIOS
    for name in names:
        for rep in range(a.repeat):
            t0 = time.time()
            env = {**os.environ, "PYTHONFAULTHANDLER": "1"}
            p = subprocess.run([sys.executable, __file__, "--scenario", name, "--model", a.model, "--threads", str(a.threads), "--cache-dir", a.cache_dir], capture_output=True, text=True, env=env, timeout=900)
            usage = resource.getrusage(resource.RUSAGE_CHILDREN)
            measured = next((json.loads(x) for x in reversed(p.stdout.splitlines()) if x.startswith("{")), None)
            rec = {"scenario": name, "repeat": rep, "exit": p.returncode, "signal": -p.returncode if p.returncode < 0 else None, "seconds": round(time.time() - t0, 1),
                   "peak_rss_mb_children": round(usage.ru_maxrss / 1024, 1), "result_written": measured is not None, "measured": measured,
                   "stderr_tail": [x for x in p.stderr.splitlines() if x.strip() and not x.startswith(("INFO:", "I0000", "W0000"))][-8:] if p.returncode else []}
            print(json.dumps(rec, ensure_ascii=False), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--cache-dir", default="/tmp/litert-cache")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--only", default="")
    ap.add_argument("--scenario", default="")
    a = ap.parse_args(argv)
    if a.scenario:
        faulthandler.enable()
        child(a.scenario, a.model, a.threads, a.cache_dir)
        return 0
    return driver(a)


if __name__ == "__main__":
    sys.exit(main())
