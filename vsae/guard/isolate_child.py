"""Entry of the isolated child: reads one JSON object from stdin, calls the named function with it, writes the JSON result to stdout.

With `--confine <json>` (Linux) the child first imports the target (all code it needs from the repository is loaded), then confines its own file system with
Landlock: read below the interpreter's prefixes, the vsae package and the listed paths, write only below its temporary directory. A line `VYVY_FS=...` on
stderr tells the parent what was done, including "none: <reason>" when the kernel could not do it.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # the repository root: python -I ignores PYTHONPATH


def confine(spec: dict) -> str:
    try:
        from vsae.guard import landlock

        read = {sys.prefix, sys.base_prefix, sys.exec_prefix, str(ROOT / "vsae"), "/usr", "/lib", "/lib64", "/bin", "/etc/ld.so.cache", "/dev/urandom", *spec.get("read", [])}
        done = landlock.restrict(sorted(read), [spec["tmp"], "/dev/null"])
        return f"landlock:abi={done['abi']}"
    except Exception as exc:  # noqa: BLE001  (the parent decides whether this is acceptable)
        return f"none: {type(exc).__name__}: {str(exc)[:120]}"


def main(argv: list[str]) -> int:
    spec = None
    if "--confine" in argv:
        i = argv.index("--confine")
        spec = json.loads(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    module, func = argv
    if not module.startswith("vsae."):
        print("target outside the vsae package", file=sys.stderr)
        return 2
    target = getattr(importlib.import_module(module), func)  # everything the repository must supply is imported before the confinement
    if spec is not None:
        print("VYVY_FS=" + confine(spec), file=sys.stderr, flush=True)
    args = json.loads(sys.stdin.read() or "{}")
    result = target(**args)
    sys.stdout.write(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
