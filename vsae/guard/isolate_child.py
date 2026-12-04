"""Entry of the isolated child: reads one JSON object from stdin, calls the named function with it, writes the JSON result to stdout."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the repository root: python -I ignores PYTHONPATH


def main(argv: list[str]) -> int:
    module, func = argv
    if not module.startswith("vsae."):
        print("target outside the vsae package", file=sys.stderr)
        return 2
    args = json.loads(sys.stdin.read() or "{}")
    result = getattr(importlib.import_module(module), func)(**args)
    sys.stdout.write(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
