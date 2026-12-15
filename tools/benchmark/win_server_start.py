#!/usr/bin/env python3
"""Real start of the model server on Windows: the official llama-server.exe with a real GGUF model, the process put into a job object (vyvy_core/win_job.py), health until ready, one completion, the peak of the
job read back, then the job closed: the server process must be gone. Prints one JSON line. Nothing here is mocked: this is the evidence that the Windows start path works, or the reason it does not.

    python tools/benchmark/win_server_start.py --server llama-server.exe --model m.gguf --memory-mb 2048 --out win_server.json
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from vyvy_core import win_job  # noqa: E402


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def get(url: str, timeout: float = 2.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 - 127.0.0.1 of the own child
        return r.status, r.read()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--server", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--memory-mb", type=int, default=2048)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--aux", action="store_true", help="after the first answer: the auxiliary load of the product (OCR with Tesseract, PDF extractor, tools/aux_load.py) runs INSIDE THE SAME job; peak of the whole job and a second answer of the server are measured")
    ap.add_argument("--job-memory-mb", type=int, default=0, help="limit of the memory of ALL processes of the job together (0 = none)")
    a = ap.parse_args(argv)
    res: dict = {"platform": sys.platform, "server": a.server.name, "model": a.model.name, "memory_limit_mb": a.memory_mb}
    port = free_port()
    log = open(a.out.with_suffix(".log"), "wb")  # noqa: SIM115
    proc = subprocess.Popen([str(a.server), "-m", str(a.model), "--host", "127.0.0.1", "--port", str(port), "-c", "2048", "-t", str(a.threads)], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        c = win_job.confine(proc.pid, a.memory_mb, a.job_memory_mb)
        job = c.pop("job")
        res["job"] = c
        t0 = time.time()
        ready = False
        while time.time() - t0 < 180 and proc.poll() is None:
            try:
                if get(f"http://127.0.0.1:{port}/health")[0] == 200:
                    ready = True
                    break
            except Exception:  # noqa: BLE001 - not ready yet
                time.sleep(0.5)
        res["ready"], res["ready_seconds"], res["exit_code_before_ready"] = ready, round(time.time() - t0, 1), proc.poll()
        if ready:
            body = {"messages": [{"role": "user", "content": "Nenne die Hauptstadt von Österreich in einem Satz."}], "max_tokens": 32, "temperature": 0}
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310
                d = json.loads(r.read())
            text = (d.get("choices") or [{}])[0].get("message", {}).get("content", "")
            res["completion"] = {"text": text[:160], "tokens": (d.get("usage") or {}).get("completion_tokens"), "predicted_per_second": (d.get("timings") or {}).get("predicted_per_second"), "non_empty": bool(text.strip())}
        if ready and a.aux and job:
            res["job_peak_before_aux_mb"] = job.peak_mb()
            aux = subprocess.Popen([sys.executable, str(ROOT / "tools" / "aux_load.py"), "--ocr", "6", "--pdf-pages", "100", "--seed", "1"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL)
            joined, why = job.assign(aux.pid)  # the helper imports and starts Tesseract after this: its children stay in the job
            t_aux = time.time()
            try:
                out, _ = aux.communicate(timeout=900)
            except subprocess.TimeoutExpired:
                aux.kill()
                out = "TIMEOUT"
            res["aux"] = {"in_job": joined, "reason": why, "exit_code": aux.returncode, "seconds": round(time.time() - t_aux, 1), "output_tail": (out or "")[-600:]}
            res["job_peak_after_aux_mb"] = job.peak_mb()
            try:
                req2 = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps({"messages": [{"role": "user", "content": "Antworte nur mit dem Wort: Ja"}], "max_tokens": 8, "temperature": 0}).encode(), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req2, timeout=120) as r:  # noqa: S310
                    res["answer_after_aux"] = bool(((json.loads(r.read()).get("choices") or [{}])[0].get("message", {}).get("content") or "").strip())
            except Exception as e:  # noqa: BLE001 - the server did not survive the load: a result
                res["answer_after_aux"] = False
                res["answer_after_aux_error"] = f"{type(e).__name__}: {e}"[:160]
        res["job_peak_mb"] = job.peak_mb() if job else None
        if job:
            job.close()
            for _ in range(100):
                if proc.poll() is not None:
                    break
                time.sleep(0.1)
        res["server_gone_after_job_close"] = proc.poll() is not None
    finally:
        if proc.poll() is None:
            proc.terminate()
        log.close()
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
    aux_ok = (not a.aux) or (res.get("aux", {}).get("in_job") and res["aux"].get("exit_code") == 0 and res.get("answer_after_aux"))
    return 0 if res.get("ready") and res.get("job", {}).get("applied") and res.get("server_gone_after_job_close") and res.get("completion", {}).get("non_empty") and aux_ok else 1


if __name__ == "__main__":
    sys.exit(main())
