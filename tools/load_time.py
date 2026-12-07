#!/usr/bin/env python3
"""Model load time: seconds from process start to a healthy server, cold (page cache dropped) and warm (file cached), and the time of the first request after start.

Hypothesis record (docs/hypothesis-record.md): Problem: the first answer after starting the application waits for the model; a 3 to 4 GB file read from a slow disk can take longer than the whole task.
Cause (hypothesis): the cold load is bound by the disk read, the warm load by mapping and by the first touch of the pages. Reference: default flags (mmap). Variants: one extra flag. Method: start
the server, poll /health, send one routing request, stop; cold = after `echo 3 > /proc/sys/vm/drop_caches` (needs root; without it the run is reported as `warm only`). Success: cold and warm load
and first-request time per variant, peak resident memory. Maximum cost: one job. Abort: the server does not start within the wait time.

    python tools/load_time.py --server build/bin/llama-server --model m.gguf --flags "-t 4 -c 4096" --out load.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request


def drop_caches() -> bool:
    try:
        subprocess.run(["sync"], check=False)
        subprocess.run(["sudo", "-n", "sh", "-c", "echo 3 > /proc/sys/vm/drop_caches"], check=True, capture_output=True)
        return True
    except (subprocess.CalledProcessError, OSError):
        return False


def one_start(server: str, model: str, flags: list[str], port: int, wait: int = 600) -> dict:
    t0 = time.time()
    proc = subprocess.Popen([server, "-m", model, *flags, "--host", "127.0.0.1", "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while time.time() - t0 < wait:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.25)
        else:
            return {"error": "server did not become healthy"}
        healthy = time.time() - t0
        body = {"messages": [{"role": "system", "content": "Du wählst ein Werkzeug."}, {"role": "user", "content": "Was steht morgen im Kalender?"}], "max_tokens": 16, "temperature": 0}
        req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        t1 = time.time()
        urllib.request.urlopen(req, timeout=300).read()
        first = time.time() - t1
        rss = None
        for line in open(f"/proc/{proc.pid}/status", encoding="utf-8"):
            if line.startswith("VmHWM:"):
                rss = round(int(line.split()[1]) / 1e6, 2)
        return {"healthy_s": round(healthy, 2), "first_request_s": round(first, 2), "peak_rss_gb": rss}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--flags", default="")
    ap.add_argument("--port", type=int, default=8085)
    ap.add_argument("--out", default="load.json")
    a = ap.parse_args(argv)
    flags = a.flags.split()
    res = {"flags": a.flags}
    if drop_caches():
        res["cold"] = one_start(a.server, a.model, flags, a.port)
    else:
        res["cold"] = "page cache could not be dropped (no root): cold load not measured"
    res["warm"] = one_start(a.server, a.model, flags, a.port)
    res["warm_again"] = one_start(a.server, a.model, flags, a.port)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
