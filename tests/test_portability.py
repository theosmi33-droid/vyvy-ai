"""The consumer entry and the assistant must import on every operating system of the product. Found by the lifecycle check on windows-latest (14.12.2026): `vyvy_core/audit.py` imported `fcntl` (Unix only) at the top, so the
assistant could not even be imported on Windows. This test reads the code of every module that the entry and the assistant load and refuses a top-level import of a Unix-only module that is not inside a try block."""

import ast
import json
import subprocess
import sys
from pathlib import Path

UNIX_ONLY = {"fcntl", "resource", "termios", "pwd", "grp", "pty", "syslog"}


def loaded_vyvy_modules() -> list[Path]:
    """The modules the entry and the assistant load, read in a FRESH interpreter (inside a test run other tests have already imported unrelated modules, such as the benchmark, which may use Unix-only modules)."""
    code = ("import sys, json; import vyvy_core.product, vyvy_core.router, vyvy_core.agent_loop, vyvy_core.cycle_path; "
            "print(json.dumps(sorted(getattr(m, '__file__', '') or '' for n, m in sys.modules.items() if n.startswith('vyvy_core.') and m is not None)))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent, timeout=120)
    return [Path(f) for f in json.loads(out.stdout) if f]


def top_level_unix_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    bad = []
    for node in tree.body:  # only unconditional top-level statements: an import inside try, if or a function is a deliberate guard
        names = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else ([node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else [])
        bad += [n for n in names if n in UNIX_ONLY]
    return bad


def test_no_module_of_the_consumer_entry_imports_a_unix_only_module_at_the_top():
    problems = {p.name: top_level_unix_imports(p) for p in loaded_vyvy_modules() if top_level_unix_imports(p)}
    assert problems == {}, problems


def test_the_audit_lock_has_a_windows_fallback():
    src = (Path(__file__).resolve().parent.parent / "vyvy_core" / "audit.py").read_text(encoding="utf-8")
    assert "msvcrt" in src and "_lock_exclusive" in src and "import fcntl\nimport hashlib" not in src
