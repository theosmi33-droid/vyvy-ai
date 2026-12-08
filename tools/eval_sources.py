#!/usr/bin/env python3
"""Independent evaluation signals for the model watch (owner decision 09.12.2026: rankings, downloads and maker benchmarks are a PRE-SELECTION only, never an acceptance).

EuroEval (https://euroeval.com, European language benchmark with a German leaderboard): the site renders its tables in the browser from one data module per language
(`assets/german_all_models_simplified-<hash>.js`, a CSV in a template string); the repository EuroEval/leaderboards holds an older snapshot. This reads the LIVE module (the hash is found in the site's
index script) and falls back to the repository snapshot. Per model: mean rank score (lower is better, with its uncertainty), rank, generation type (📝 instruction without thinking, 🤔 evaluated with
reasoning, 🧠 base model, 🎯 other), parameters, commercial use, open weights.

Honest limits, written into every result: the score is a rank over many tasks, not our office tasks; a reasoning model is evaluated WITH its thinking, the product runs without it; the data of a model that
is not listed is unknown, never "bad".

    python tools/eval_sources.py [--out research/upstream/eval_signals.json]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://euroeval.com"
SNAPSHOT = "https://raw.githubusercontent.com/EuroEval/leaderboards/main/leaderboards/german_all_simplified.csv"
LIMITS = ["Rang über viele Aufgaben, nicht über unsere Büroaufgaben", "Denkmodelle (🤔) werden mit Denken bewertet, das Produkt läuft ohne Denken", "ein nicht gelistetes Modell ist unbekannt, nicht schlecht"]


def http(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "vyvy-watch"}), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def live_csv(get=http) -> tuple[str, str]:
    """The CSV of the live German module and where it came from."""
    index = get(f"{SITE}/leaderboards/Monolingual/german/")
    script = re.search(r'src="(/assets/index-[A-Za-z0-9_-]+\.js)"', index)
    bundle = get(SITE + script.group(1)) if script else ""
    mod = re.search(r"german_all_models_simplified-[A-Za-z0-9_-]+\.js", bundle)
    if not mod:
        raise ValueError("Datenmodul der deutschen Rangliste nicht gefunden")
    js = get(f"{SITE}/assets/{mod.group(0)}")
    m = re.search(r"`(.*)`", js, re.S)
    if not m:
        raise ValueError("keine Tabelle im Datenmodul")
    return m.group(1), f"{SITE}/assets/{mod.group(0)}"


def parse(csv_text: str) -> list[dict]:
    rows = []
    for r in csv.DictReader(io.StringIO(csv_text)):
        name = html.unescape(re.sub(r"<[^>]+>", "", r["model"])).strip()
        score = r.get("mean_rank_score") or r.get("rank")
        try:
            s = float(str(score).split("±")[0])
        except ValueError:
            continue
        try:
            p = float(r["parameters"]) / 1e9 if r.get("parameters") else None
        except ValueError:
            p = None
        rows.append({"name": name, "score": s, "rank": r.get("rank"), "type": r.get("generative_type"), "params_b": round(p, 2) if p else None, "commercial": r.get("commercial") == "✓", "open": r.get("open") in ("✓", "(✓)")})
    return rows


def normal(name: str) -> str:
    """The model id without evaluation suffixes ((val), (zero-shot), #no-thinking, @revision), lower case."""
    n = re.sub(r"\s*\(.*?\)", "", name)
    n = n.split("@")[0].split("#")[0]
    return n.strip().lower()


def lookup(signals: dict, repo: str) -> dict | None:
    """The best (lowest score) entry whose id equals the repository id or the repository name with common suffixes of quantised repositories removed."""
    want = {repo.lower(), repo.lower().replace("-gguf", ""), repo.lower().replace("-4gb", "").replace("-2gb", ""), re.sub(r"-(gguf|bf16|fp8|awq|gptq|mlx.*)$", "", repo.lower())}
    best = None
    for e in signals["models"]:
        if normal(e["name"]) in want and (best is None or e["score"] < best["score"]):
            best = e
    return best


def build(get=http, today: dt.date | None = None) -> dict:
    try:
        text, source = live_csv(get)
        kind = "live"
    except (OSError, ValueError):
        text, source, kind = get(SNAPSHOT), SNAPSHOT, "snapshot"
    rows = parse(text)
    return {"schema": 1, "source": source, "kind": kind, "fetched_on": (today or dt.date.today()).isoformat(), "limits": LIMITS, "benchmark": "EuroEval, deutsche Rangliste (alle Modelle)", "count": len(rows), "models": sorted(rows, key=lambda e: e["score"])}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=ROOT / "research" / "upstream" / "eval_signals.json")
    a = p.parse_args(argv)
    d = build()
    a.out.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{d['count']} Modelle ({d['kind']}) aus {d['source']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
