"""Compatibility probe: can this runtime load this file, and if not, why. One line of JSON for the research summary.

    python -m vsae.runtime.compat models/model.gguf

Reads the architecture from the file first (gguf_info), then tries a real load with the backend that is installed and
reports the version of that backend. A failed load is a result of the pair (file, runtime version), never a defect of the file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import gguf_info


def runtime_version() -> str | None:
    try:
        from importlib.metadata import version

        return version("llama-cpp-python")
    except Exception:  # noqa: BLE001  (no backend installed)
        return None


def probe(path: Path, threads: int = 2) -> dict:
    out: dict = {"file": Path(path).name, "runtime": "llama-cpp-python", "runtime_version": runtime_version()}
    try:
        info = gguf_info.read(path)
        out.update(architecture=info["architecture"], name=info["name"], file_type=info["file_type"], size_bytes=info["size_bytes"])
    except (gguf_info.GGUFError, OSError) as exc:
        out.update(loads=False, reason=f"not a readable GGUF: {exc}")
        return out
    try:
        try:
            from llama_cpp import Llama
        except ImportError:
            out.update(loads=False, reason="no backend installed (llama-cpp-python is missing)")
            return out
        model = Llama(model_path=str(path), n_ctx=256, n_threads=threads, verbose=False)
        out["loads"] = True
        del model
    except Exception as exc:  # noqa: BLE001  (the reason is the result)
        out.update(loads=False, reason=f"{type(exc).__name__}: {str(exc)[:200]}",
                   verdict=f"architecture '{out['architecture']}' is not loaded by llama-cpp-python {out['runtime_version']}")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m vsae.runtime.compat FILE.gguf", file=sys.stderr)
        return 2
    result = probe(Path(args[0]))
    print(json.dumps(result))
    return 0 if result.get("loads") else 1


if __name__ == "__main__":
    sys.exit(main())
