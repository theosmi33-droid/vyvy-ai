#!/usr/bin/env python3
"""Run the case runner several times against the SAME server in one job, one variant after the other (A, B, A again): the variants share the machine, the model and the server, so only the setting differs;
the repeated A shows the drift of the machine during the run.

    python tools/ab_run.py --variants A:VYVY_FAST=0 B:VYVY_FAST=1 A2:VYVY_FAST=0 --out-prefix cases-human-model.gguf -- python -m vyvy_core.cases --url ... --suite human --seed 1 --n 5

Each variant is `NAME:KEY=VALUE[,KEY=VALUE]`; the output file of a variant is `<out-prefix>.<NAME>.json` (the command gets `--out` added). The exit code is the first non-zero one.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys


def parse_variants(specs: list[str]) -> list[tuple[str, dict[str, str]]]:
    out = []
    for s in specs:
        name, _, rest = s.partition(":")
        env = dict(kv.split("=", 1) for kv in rest.split(",") if "=" in kv)
        if not name or not name.replace("_", "").isalnum():
            raise ValueError(f"Variantenname: {name!r}")
        out.append((name, env))
    return out


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" not in argv:
        print("usage: ab_run.py --variants A:K=V B:K=V --out-prefix P -- <command>", file=sys.stderr)
        return 2
    i = argv.index("--")
    p = argparse.ArgumentParser()
    p.add_argument("--variants", nargs="+", required=True)
    p.add_argument("--out-prefix", required=True)
    a = p.parse_args(argv[:i])
    command = argv[i + 1:]
    rc = 0
    for name, env in parse_variants(a.variants):
        print(f"== Variante {name} {env}", flush=True)
        r = subprocess.run([*command, "--out", f"{a.out_prefix}.{name}.json"], env={**os.environ, **env}).returncode
        rc = rc or r
    return rc


if __name__ == "__main__":
    sys.exit(main())
