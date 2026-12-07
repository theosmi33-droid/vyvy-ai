"""Regression for the upstream finding llama.cpp #32316 / #21903 (Vyvy ticket 38).

Measured on the CPU runtime (run 47824653174, Qwen3.5-4B Q4_K_M, pinned fork and current upstream): with default flags a follow-up turn is served 98.6 % from the cache (3 s against 80 s
for the cold prompt of 3063 tokens), also after a tool-call turn. With `--ctx-checkpoints 0` every turn evaluates the whole conversation again (80 s each). The hybrid Qwen3.5 can only
reuse a prefix through checkpoints. So no server start that Vyvy ships may switch checkpoints off.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OFF = re.compile(r"--ctx-checkpoints(?:\s+|=)['\"]?0\b")
ALLOWED = {"tools/cache_repro.py", ".github/workflows/cache-repro.yml", "tests/test_runtime_flags.py"}  # the reproduction switches it off on purpose, to show the effect


def test_no_shipped_server_start_disables_context_checkpoints():
    offenders = []
    for base in ("vyvy_core", ".github/workflows", "tools", "core"):
        for p in (ROOT / base).rglob("*"):
            if p.is_file() and p.suffix in {".py", ".yml", ".yaml", ".json", ".sh"}:
                rel = p.relative_to(ROOT).as_posix()
                if rel in ALLOWED or "research/" in rel:
                    continue
                if OFF.search(p.read_text(encoding="utf-8", errors="ignore")):
                    offenders.append(rel)
    assert not offenders, f"--ctx-checkpoints 0 in {offenders}: follow-up turns would re-evaluate the whole prompt"


def test_the_reproduction_keeps_its_deliberate_off_variant():
    text = (ROOT / "tools" / "cache_repro.py").read_text(encoding="utf-8")
    assert OFF.search(text.replace('"--ctx-checkpoints", "0"', "--ctx-checkpoints 0"))
