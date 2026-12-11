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
    a = ap.parse_args(argv)
    res: dict = {"platform": sys.platform, "server": a.server.name, "model": a.model.name, "memory_limit_mb": a.memory_mb}
    port = free_port()
    log = open(a.out.with_suffix(".log"), "wb")  # noqa: SIM115
    proc = subprocess.Popen([str(a.server), "-m", str(a.model), "--host", "127.0.0.1", "--port", str(port), "-c", "2048", "-t", str(a.threads)], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        c = win_job.confine(proc.pid, a.memory_mb)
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
    return 0 if res.get("ready") and res.get("job", {}).get("applied") and res.get("server_gone_after_job_close") and res.get("completion", {}).get("non_empty") else 1


if __name__ == "__main__":
    sys.exit(main())
