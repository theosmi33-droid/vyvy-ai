#!/usr/bin/env python3
"""One engine, one scenario, one process: the child that tools/engine_pair.py measures from outside.

    python tools/engine_pair_run.py --engine llama  --server build/bin/llama-server --model m.gguf --profile edge-4gb/main/gemma-4-e2b-q40-ple-q3 --load-mode none --pidfile p.txt
    python tools/engine_pair_run.py --engine litert --model m.litertlm --threads 4 --context 4096 --cache-dir /tmp/c --pidfile p.txt

Both engines answer the SAME four German business turns in ONE conversation, greedy sampling, the same output limit, the same thread budget and context size, streaming. Reported per engine: start time
(engine ready), per turn the time to the first text, the decode rate after the first text, the total time and the number of tokens, the texts themselves (so a speed difference can be read next to what was
said), and the stop time. The memory is NOT measured here: the pid of the process that holds the model is written to --pidfile and the parent samples its PSS from outside (never a figure the engine
reports about itself). Only the OpenAI-compatible server (llama) and the native interface (LiteRT-LM, in process) are used; no third interface.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

TURNS = [
    "Schreibe einen höflichen Antwortentwurf (Anrede, Text, Gruß, höchstens 100 Wörter) auf diese E-Mail: Sehr geehrte Frau Muster, wir bestätigen Ihren Auftrag über 12 Hubwagen zum Preis von 4.380,00 Euro. "
    "Lieferung am 18.12.2026, Zahlung innerhalb von 14 Tagen. Bitte bestätigen Sie die Lieferadresse. Mit freundlichen Grüßen, Peter Becker, Lindner Bau",
    "Mach den Entwurf kürzer, höchstens 50 Wörter, und lass die Anrede und den Gruß stehen.",
    "Übersetze den kurzen Entwurf ins Englische.",
    "Fasse die Vereinbarung in einem Satz auf Deutsch zusammen: Was wird geliefert, wann, zu welchem Preis?",
]
MAX_TOKENS = 400  # a ceiling that the four short turns do not reach: the answers end by themselves in both engines (a stream abandoned early is a known crash path of the native interface, E-043)


def pss_kb_of(pid: int) -> int:
    try:
        for ln in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            if ln.startswith("Pss:"):
                return int(ln.split()[1])
    except OSError:
        pass
    return 0


def os_threads(pid: int) -> int:
    """Threads of the process as the kernel counts them at this moment (what the engine really started, not what was asked for)."""
    try:
        for ln in Path(f"/proc/{pid}/status").read_text().splitlines():
            if ln.startswith("Threads:"):
                return int(ln.split()[1])
    except OSError:
        pass
    return 0


def _sse(resp):
    for raw in resp:
        ln = raw.decode("utf-8", "replace").strip()
        if ln.startswith("data:"):
            body = ln[5:].strip()
            if body and body != "[DONE]":
                yield json.loads(body)


def run_llama(a: argparse.Namespace) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from vyvy_core import operating_profile as op
    from vyvy_core import runtime_launcher as rl

    profile = rl.load_profile(a.profile)
    tune = {"threads": a.threads, "ubatch": profile["tuning"]["ubatch"]["default"]}
    port = 18080 + os.getpid() % 500
    argv = op.compose_argv(profile, tune, a.server, a.model, port)
    if a.load_mode:
        argv += ["-lm", a.load_mode]
    work = Path(tempfile.mkdtemp(prefix="engine-pair-srv-"))
    (work / profile["prompt_cache"]["slot_save_path"]).mkdir(parents=True, exist_ok=True)  # the server refuses to start without this directory (exit code 1, measured in the product start path)
    errlog = work / "server.err"
    t0 = time.monotonic()
    srv = subprocess.Popen(argv, cwd=work, stdout=subprocess.DEVNULL, stderr=errlog.open("wb"))
    Path(a.pidfile).write_text(str(srv.pid))
    url = f"http://127.0.0.1:{port}"
    ready = False
    while time.monotonic() - t0 < 300 and srv.poll() is None:
        try:
            with urllib.request.urlopen(url + "/health", timeout=2) as r:
                if r.status == 200:
                    ready = True
                    break
        except OSError:
            time.sleep(0.2)
    start = round(time.monotonic() - t0, 2)
    out: dict = {"engine": "llama.cpp", "argv_flags": [x for x in argv if x.startswith("-")][:40], "argv_values": {argv[i]: argv[i + 1] for i in range(1, len(argv) - 1) if argv[i].startswith("-") and not argv[i + 1].startswith("-") and argv[i] != "-m"},
                 "threads_requested": a.threads, "os_threads_after_start": os_threads(srv.pid), "start_s": start, "ready": ready, "turns": []}
    messages: list[dict] = []
    try:
        for prompt in TURNS if ready else []:
            messages.append({"role": "user", "content": prompt})
            body = json.dumps({"messages": messages, "stream": True, "stream_options": {"include_usage": True}, "temperature": 0.0, "seed": 1, "max_tokens": MAX_TOKENS,
                               "chat_template_kwargs": {"enable_thinking": False}}).encode()
            req = urllib.request.Request(url + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
            t = time.monotonic()
            first, text, usage = None, "", {}
            with urllib.request.urlopen(req, timeout=600) as resp:
                for ev in _sse(resp):
                    if ev.get("usage"):
                        usage = ev["usage"]
                    for ch in ev.get("choices") or []:
                        piece = (ch.get("delta") or {}).get("content") or ""
                        if piece and first is None:
                            first = time.monotonic() - t
                        text += piece
            total = time.monotonic() - t
            n = int(usage.get("completion_tokens") or 0)
            messages.append({"role": "assistant", "content": text})
            out["turns"].append(_row(first, total, n, int(usage.get("prompt_tokens") or 0), text))
        out["os_threads_after_turns"] = os_threads(srv.pid)
    finally:
        t1 = time.monotonic()
        srv.send_signal(signal.SIGTERM)
        try:
            code = srv.wait(timeout=60)
        except subprocess.TimeoutExpired:
            srv.kill()
            code = srv.wait()
        out["stop_s"] = round(time.monotonic() - t1, 2)
        out["server_exit_code"] = code
        if not ready:
            out["server_stderr_tail"] = errlog.read_text(errors="replace")[-600:]
        shutil.rmtree(work, ignore_errors=True)
    return out


def _row(first, total, n, prompt_tokens, text) -> dict:
    f = first or 0.0
    return {"ttft_s": round(f, 3), "total_s": round(total, 3), "completion_tokens": n, "prompt_tokens": prompt_tokens,
            "decode_tok_s": round((n - 1) / max(total - f, 1e-6), 2) if n > 1 else 0.0, "text": text}


def run_litert(a: argparse.Namespace) -> dict:
    import litert_lm as L

    os.makedirs(a.cache_dir, exist_ok=True)
    Path(a.pidfile).write_text(str(os.getpid()))
    base = pss_kb_of(os.getpid())
    t0 = time.monotonic()
    eng = L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir=a.cache_dir, max_num_tokens=a.context)
    start = round(time.monotonic() - t0, 2)
    out: dict = {"threads_requested": a.threads, "os_threads_after_start": os_threads(os.getpid()), "max_num_tokens": a.context, "engine": "LiteRT-LM", "version": getattr(L, "__version__", ""), "start_s": start, "ready": True, "turns": [], "import_pss_mb": round(base / 1024, 1)}
    t1 = time.monotonic()
    try:
        conv = eng.create_conversation(thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1)).__enter__()
        try:
            for prompt in TURNS:
                t = time.monotonic()
                first, text = None, ""
                for chunk in (getattr(conv, "send_message_stream", None) or conv.send_message_async)(prompt):
                    piece = chunk if isinstance(chunk, str) else "".join(p.get("text", "") for p in chunk["content"] if isinstance(p, dict))
                    if piece and first is None:
                        first = time.monotonic() - t
                    text += piece
                total = time.monotonic() - t
                out["turns"].append(_row(first, total, len(eng.tokenize(text)), 0, text))
            out["os_threads_after_turns"] = os_threads(os.getpid())
        finally:
            t1 = time.monotonic()  # the stop time begins when the conversation is closed and covers the release of the engine
            conv.__exit__(None, None, None)
    finally:
        eng.__exit__(None, None, None)
        out["stop_s"] = round(time.monotonic() - t1, 2)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--engine", choices=["llama", "litert"], required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--pidfile", required=True)
    ap.add_argument("--server", default="")
    ap.add_argument("--profile", default="")
    ap.add_argument("--load-mode", default="")
    ap.add_argument("--cache-dir", default="/tmp/litert-cache")
    ap.add_argument("--context", type=int, default=4096)
    a = ap.parse_args(argv)
    res = run_llama(a) if a.engine == "llama" else run_litert(a)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
