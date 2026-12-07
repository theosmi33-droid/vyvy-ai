#!/usr/bin/env python3
"""Runs the speculative-decoding variants one server at a time and compares each with its own baseline (tools/spec_bench.py holds the counting rules and the parity check).

Variants: draft-simple with a small draft model at several draft lengths, ngram-mod (no second model), and MTP heads of a model that ships them. Every variant sets --spec-type
explicitly: the server default is no speculation. A server that does not become healthy is reported as a failed variant and the matrix goes on.

    python tools/spec_matrix.py --target T.gguf --draft D.gguf --mtp M.gguf --drafts 2,4,8 --server build/bin/llama-server
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import spec_bench as sb  # noqa: E402


def healthy(port: int, seconds: int = 360) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(3)
    return False


def run_server(server: str, port: int, args: list[str], log: Path) -> list[dict] | None:
    cmd = [server, *args, "-c", "2048", "-t", "4", "--host", "127.0.0.1", "--port", str(port), "--no-warmup"]
    with log.open("wb") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT)
        try:
            if not healthy(port):
                return None
            return [sb.ask(f"http://127.0.0.1:{port}", q, 128) for q in sb.PROMPTS]
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--target", default="")
    p.add_argument("--draft", default="")
    p.add_argument("--self-mtp", default="", help="a GGUF that carries its own MTP head (converted from the original weights): baseline against draft-mtp at --mtp-drafts lengths")
    p.add_argument("--mtp-drafts", default="1,2,3")
    p.add_argument("--mtp", default="")
    p.add_argument("--drafts", default="2,4,8")
    p.add_argument("--server", required=True)
    a = p.parse_args(argv)
    variants: list[tuple[str, list[str], list[str]]] = [("baseline", ["-m", a.target], [])] if a.target else []
    if a.self_mtp:
        variants.append(("self-baseline", ["-m", a.self_mtp], []))
        for d in a.mtp_drafts.split(","):
            variants.append((f"self-mtp-{d}", ["-m", a.self_mtp, "--spec-type", "draft-mtp", "--spec-draft-n-max", d], ["self-baseline"]))
    for d in (a.drafts.split(",") if a.draft and a.target else []):
        variants.append((f"draft-simple-{d}", ["-m", a.target, "-md", a.draft, "--spec-type", "draft-simple", "--spec-draft-n-max", d], ["baseline"]))
    if a.target:
        variants.append(("ngram-mod", ["-m", a.target, "--spec-type", "ngram-mod", "--spec-ngram-mod-n-match", "24", "--spec-ngram-mod-n-min", "48", "--spec-ngram-mod-n-max", "64"], ["baseline"]))
    if a.mtp:
        variants.append(("mtp-baseline", ["-m", a.mtp], []))
        variants.append(("mtp-bonsai-ternary", ["-m", a.mtp, "--spec-type", "draft-mtp", "--spec-draft-n-max", "3"], ["mtp-baseline"]))
    rows: dict[str, list[dict] | None] = {}
    for name, args, needs in variants:
        rows[name] = run_server(a.server, 8080, args, Path(f"server-{name}.log"))
        if rows[name] is not None:
            Path(f"rows-{name}.json").write_text(json.dumps(rows[name]), encoding="utf-8")
        if needs and rows[name] is not None and rows.get(needs[0]) is not None:
            res = sb.compare(rows[needs[0]], rows[name])
            res["variant"] = name
            Path(f"spec-result-{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            print(json.dumps({k: v for k, v in res.items() if k != "differences"}, ensure_ascii=False), flush=True)
        elif rows[name] is None:
            print(json.dumps({"variant": name, "failed": "server did not become healthy, see its log"}), flush=True)
        else:
            print(json.dumps({"variant": name, "summary": sb.summarize(rows[name])}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
