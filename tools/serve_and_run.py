#!/usr/bin/env python3
"""Start a llama-server, wait until it is healthy, run one command against it, stop the server, report its peak memory, return the command's exit code.

    python tools/serve_and_run.py --server build/bin/llama-server --port 8080 --log server.log -- -m model.gguf -c 4096 -- python tools/needle.py --url http://127.0.0.1:8080 --out n.json

Everything between the first `--` and the second `--` goes to the server, everything after the second `--` is the command.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vyvy_core.betriebssystem import privater_ordner  # noqa: E402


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


METRIC_KEYS = ("prompt_tokens_total", "prompt_seconds_total", "tokens_predicted_total", "tokens_predicted_seconds_total", "n_decode_total", "n_tokens_max", "requests_processing", "requests_deferred")


def scrape_metrics(port: int) -> dict[str, float]:
    """The server's own counters (`--metrics`, Prometheus text): what it processed, per second of its own work. {} when the endpoint is not there."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as r:
            text = r.read().decode("utf-8", "replace")
    except OSError:
        return {}
    out = {}
    for m in re.finditer(r"^llamacpp:([a-z_]+)(?:\{[^}]*\})?\s+([0-9.eE+-]+)\s*$", text, re.M):
        if m.group(1) in METRIC_KEYS:
            out[m.group(1)] = float(m.group(2))
    return out


def metrics_report(before: dict, after: dict) -> dict:
    """What the server did during the run: deltas of the counters and the throughputs derived from them (generation and prompt processing apart)."""
    d = {k: round(after.get(k, 0) - before.get(k, 0), 3) for k in METRIC_KEYS if k in after and k not in ("n_tokens_max", "requests_processing", "requests_deferred")}
    d["n_tokens_max"] = after.get("n_tokens_max")
    d["requests_deferred_last"] = after.get("requests_deferred")
    gen_s, pre_s = d.get("tokens_predicted_seconds_total") or 0, d.get("prompt_seconds_total") or 0
    d["generation_tps_server"] = round(d.get("tokens_predicted_total", 0) / gen_s, 2) if gen_s else None
    d["prefill_tps_server"] = round(d.get("prompt_tokens_total", 0) / pre_s, 2) if pre_s else None
    return d


def _busy(stat0: str):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import env_probe

    return env_probe.cpu_busy_fraction(stat0, open("/proc/stat").readline()) if stat0 and os.path.exists("/proc/stat") else None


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
    p.add_argument("--telemetry-out", default="", help="a JSON file: load time of each server, the server's own counters during the command (--metrics is added to the server), peak and final memory")
    a = p.parse_args(opts)
    for i, arg in enumerate(server_args[:-1]):  # the runtime refuses to start when the directory of --slot-save-path does not exist ("not a directory"): created private here (the product's installer does the same)
        if arg == "--slot-save-path":
            privater_ordner(server_args[i + 1])
    if a.telemetry_out and "--metrics" not in server_args:
        server_args = [*server_args, "--metrics"]
    import shlex

    procs = []
    with open(a.log, "wb") as lf:
        try:
            started = time.time()
            procs.append(subprocess.Popen([a.server, *server_args, "--host", "127.0.0.1", "--port", str(a.port)], stdout=lf, stderr=subprocess.STDOUT))
            ports = [a.port]
            if a.route_args:
                procs.append(subprocess.Popen([a.server, *shlex.split(a.route_args), "--host", "127.0.0.1", "--port", str(a.route_port)], stdout=lf, stderr=subprocess.STDOUT))
                ports.append(a.route_port)
            load_seconds = []
            for port in ports:
                ok = healthy(port, a.wait)
                load_seconds.append(round(time.time() - started, 1) if ok else None)
                if not ok:
                    print("server did not become healthy", file=sys.stderr)
                    return 3
            before = scrape_metrics(a.port) if a.telemetry_out else {}
            sampler = None
            if a.telemetry_out:
                import proc_resources  # same folder: sampled from the moment the server is healthy (the load is over), so major faults and device reads from here on are paging while the model WORKS

                sampler = proc_resources.Sampler([pr.pid for pr in procs]).start()
            stat0 = open("/proc/stat").readline() if os.path.exists("/proc/stat") else ""
            rc = subprocess.run(command, env={**os.environ, "VYVY_SERVER_PIDS": ",".join(str(pr.pid) for pr in procs)}).returncode
            if a.telemetry_out:
                if sampler:
                    sampler.stop()
                after = scrape_metrics(a.port)
                report = {"load_seconds": load_seconds, "server_counters": metrics_report(before, after) if after else None, "peak_rss_gb": [peak_rss_gb(pr.pid) for pr in procs], "command_exit": rc,
                          "cpu_busy_fraction": _busy(stat0), "resources": sampler.summary() if sampler else None}
                with open(a.telemetry_out, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=1)
                c = report["server_counters"] or {}
                print(f"server telemetry: load {load_seconds} s, generation {c.get('generation_tps_server')} tok/s, prompt processing {c.get('prefill_tps_server')} tok/s, peak context {c.get('n_tokens_max')} tokens, peak memory {report['peak_rss_gb']} GB")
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
