#!/usr/bin/env python3
"""Start a llama-server, wait until it is healthy, run one command against it, stop the server, report its peak memory, return the command's exit code.

    python tools/serve_and_run.py --server build/bin/llama-server --port 8080 --log server.log -- -m model.gguf -c 4096 -- python tools/needle.py --url http://127.0.0.1:8080 --out n.json

Everything between the first `--` and the second `--` goes to the server, everything after the second `--` is the command.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.request


def healthy(port: int, seconds: int) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(3)
    return False


def peak_rss_gb(pid: int) -> float | None:
    try:
        for line in open(f"/proc/{pid}/status", encoding="utf-8"):
            if line.startswith("VmHWM:"):
                return round(int(line.split()[1]) / 1e6, 2)
    except OSError:
        return None
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv.count("--") < 2:
        print("usage: serve_and_run.py [options] -- <server args> -- <command...>", file=sys.stderr)
        return 2
    i = argv.index("--")
    j = argv.index("--", i + 1)
    opts, server_args, command = argv[:i], argv[i + 1:j], argv[j + 1:]
    p = argparse.ArgumentParser()
    p.add_argument("--server", required=True)
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--log", default="server.log")
    p.add_argument("--wait", type=int, default=600)
    p.add_argument("--route-args", default="", help="arguments of a SECOND server (a smaller model that only chooses tools); the sum of both is the total memory of the AI part")
    p.add_argument("--route-port", type=int, default=8083)
    a = p.parse_args(opts)
    import shlex

    procs = []
    with open(a.log, "wb") as lf:
        try:
            procs.append(subprocess.Popen([a.server, *server_args, "--host", "127.0.0.1", "--port", str(a.port)], stdout=lf, stderr=subprocess.STDOUT))
            ports = [a.port]
            if a.route_args:
                procs.append(subprocess.Popen([a.server, *shlex.split(a.route_args), "--host", "127.0.0.1", "--port", str(a.route_port)], stdout=lf, stderr=subprocess.STDOUT))
                ports.append(a.route_port)
            if not all(healthy(port, a.wait) for port in ports):
                print("server did not become healthy", file=sys.stderr)
                return 3
            rc = subprocess.run(command).returncode
            rss = [peak_rss_gb(pr.pid) for pr in procs]
            print(f"server peak resident memory: {rss[0]} GB" if len(rss) == 1 else f"server peak resident memory: writing {rss[0]} GB + routing {rss[1]} GB = {round(sum(x or 0 for x in rss), 2)} GB total")
            return rc
        finally:
            for pr in procs:
                pr.terminate()
            for pr in procs:
                try:
                    pr.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pr.kill()


if __name__ == "__main__":
    raise SystemExit(main())
