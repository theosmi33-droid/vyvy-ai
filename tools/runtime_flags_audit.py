#!/usr/bin/env python3
"""No hidden default parameters (owner decision 09.12.2026): which options a SPECIFIC runtime revision has for memory, loading, cache, threads and context, and what their defaults are, read from the source of exactly that
commit (common/arg.cpp and common/common.h), not from memory of another version. A flag that exists in one revision and not in another (`--mlock`/`--no-mmap` against `--load-mode`) is shown as such.

    python tools/runtime_flags_audit.py --repo ggml-org/llama.cpp --commit <40 hex> [--out report.json] [--md report.md]

Only an immutable commit is accepted (40 hexadecimal digits). The default is taken from the help text of the option, or from the field the help text prints (`params.cache_ram_mib`) in the struct of common.h; where neither
is readable the report says "unbekannt" and never guesses.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request

RAW = "https://raw.githubusercontent.com/{repo}/{commit}/{path}"
WATCH = ["cache-ram", "ctx-checkpoints", "cache-idle-slots", "kv-unified", "parallel", "mlock", "no-mmap", "mmap", "load-mode", "lazy-mode", "direct-io", "swa-full", "cache-type-k", "cache-type-v", "flash-attn", "threads",
         "threads-batch", "batch-size", "ubatch-size", "numa", "slot-save-path", "reasoning", "ctx-size", "no-warmup", "context-shift", "no-context-shift", "repack", "no-repack", "fit", "no-host", "cpu-strict", "prio"]
MEMORY_RELEVANT = {"cache-ram": "Obergrenze des RAM-Prompt-Caches (zählt in den belegten Speicher)", "ctx-checkpoints": "Prüfpunkte je Platz (je Prüfpunkt Speicher)", "lazy-mode": "Tensoren (z. B. Per-Layer-Embeddings) bei Bedarf von der SSD lesen statt resident halten: Auslagerung",
                   "load-mode": "mmap, mlock oder Direct-IO beim Laden", "mlock": "Modell im RAM festhalten", "no-mmap": "ohne Speicherabbildung laden", "cache-type-k": "Genauigkeit des KV-Caches (Schlüssel)", "cache-type-v": "Genauigkeit des KV-Caches (Werte)",
                   "parallel": "Anzahl paralleler Plätze (je Platz KV-Speicher)", "kv-unified": "gemeinsamer KV-Speicher aller Plätze", "ctx-size": "Kontextlänge (KV-Speicher)", "swa-full": "volle KV-Größe bei Gleitfenster-Aufmerksamkeit"}


def fetch(repo: str, commit: str, path: str) -> str:
    with urllib.request.urlopen(RAW.format(repo=repo, commit=commit, path=path), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def _strings(block: str) -> str:
    return " ".join(re.findall(r'"((?:[^"\\]|\\.)*)"', block))


def parse_options(arg_cpp: str) -> dict[str, dict]:
    """Every `add_opt(common_arg({names}, [metavar,] help ...` block: names, help text (string literals joined) and the `params.<field>` the help prints, if any. Keyed by every name without the leading dashes."""
    out: dict[str, dict] = {}
    for m in re.finditer(r"add_opt\(common_arg\(\s*((?:\{[^}]*\}\s*,?\s*)+)(.*?)(?=add_opt\(common_arg\(|\Z)", arg_cpp, re.S):  # one or several brace groups of names ({"--warmup"}, {"--no-warmup"})
        names = re.findall(r'"(-{1,2}[^"]+)"', m.group(1))
        body = m.group(2)
        head = body.split("[](")[0]  # help text and its arguments come before the lambda
        entry = {"names": names, "help": re.sub(r"\s+", " ", _strings(head))[:400], "field": (re.search(r"params\.([A-Za-z_0-9]+)", head) or [None, None])[1]}
        for n in names:
            out[n.lstrip("-")] = entry
    return out


def default_of(entry: dict, common_h: str) -> str:
    text = entry["help"]
    m = re.search(r"\(default:\s*([^)]*)\)", text)
    if m and "%" not in m.group(1):
        return m.group(1).strip()
    if entry.get("field"):
        d = re.search(rf"\b{re.escape(entry['field'])}\s*=\s*([^;]+);", common_h)
        if d:
            return re.sub(r"\s*//.*$", "", d.group(1)).strip()
    return "unbekannt"


def server_notes(server_cpp: str) -> dict:
    """What the server itself does with its options (it overrides the struct defaults): the automatic number of slots."""
    m = re.search(r"n_parallel is set to auto, using n_parallel = (\d+)( and kv_unified = true)?", server_cpp)
    return {"parallel_auto": f"{m.group(1)} Plätze{', gemeinsamer KV-Speicher' if m.group(2) else ''}" if m else "unbekannt"}


def audit(arg_cpp: str, common_h: str, repo: str, commit: str, server_cpp: str = "") -> dict:
    opts = parse_options(arg_cpp)
    rows = {}
    for w in WATCH:
        e = opts.get(w)
        rows[w] = {"present": e is not None, "names": e["names"] if e else [], "default": default_of(e, common_h) if e else None, "help": e["help"][:220] if e else None, "memory": MEMORY_RELEVANT.get(w)}
    return {"repo": repo, "commit": commit, "server": server_notes(server_cpp), "options_total": len({id(v) for v in opts.values()}), "watched": rows}


def markdown(report: dict) -> str:
    lines = [f"### Laufzeit {report['repo']} @ {report['commit']}", "", f"{report['options_total']} Optionen im Quelltext dieses Commits gelesen. Automatische Plätze des Servers (`-np -1`, so startet er ohne Angabe): {report['server']['parallel_auto']}.", "", "| Option | vorhanden | Standard (aus dem Quelltext dieses Commits) | Bedeutung für den Speicher |", "|---|---|---|---|"]
    for k, v in report["watched"].items():
        lines.append(f"| `--{k}` | {'ja' if v['present'] else 'nein'} | {v['default'] if v['present'] else '-'} | {v['memory'] or ''} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--out")
    p.add_argument("--md")
    a = p.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{40}", a.commit):
        print("nur ein unveränderlicher Commit (40 Hexziffern) ist eine Abnahmereferenz", file=sys.stderr)
        return 2
    try:
        server = fetch(a.repo, a.commit, "tools/server/server.cpp")
    except OSError:
        server = ""
    rep = audit(fetch(a.repo, a.commit, "common/arg.cpp"), fetch(a.repo, a.commit, "common/common.h"), a.repo, a.commit, server)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
    md = markdown(rep)
    if a.md:
        open(a.md, "w", encoding="utf-8").write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
