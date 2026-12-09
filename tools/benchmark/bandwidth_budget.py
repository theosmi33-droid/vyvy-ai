#!/usr/bin/env python3
"""Performance budget per reference profile (core/hardware_reference.json: A, B, C): what the memory alone allows. Calculation, not a measurement, so every line names its inputs.

For a model that reads B bytes per token (tools/benchmark/active_bytes.py) on a machine with peak memory bandwidth P and a measured share `eff` of it that decode really reaches:
  ceiling      = P / B                      tokens/s if decode used the whole theoretical bandwidth (100 %)
  expected     = eff * P / B                tokens/s at the share measured on a runner (`eff` = measured decode bandwidth / STREAM triad)
  needed_tokens_per_read = target / expected   how many tokens one read of the weights must produce (speculative verification, accepted drafts) to reach the target

    python tools/benchmark/bandwidth_budget.py --bytes e2b=1283000000 --bytes e4b=2700000000 [--eff 0.65] [--target 50] [--md out.md]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def peak_gb_s(profile: dict, channels: int) -> float:
    """Channels x bus bytes x mega-transfers (theoretical peak, GB/s)."""
    return round(channels * profile["bus_bits"] / 8 * profile["mega_transfers"] / 1000, 1)


def budget(bytes_per_token: int, peak: float, eff: float, target: float) -> dict:
    ceiling = peak * 1e9 / bytes_per_token
    expected = eff * ceiling
    return {"ceiling_tokens_per_s": round(ceiling, 1), "expected_tokens_per_s": round(expected, 1), "needed_tokens_per_read": round(target / expected, 2), "ceiling_reaches_target": ceiling >= target}


def table(models: dict[str, int], eff: float, target: float, profiles: dict | None = None) -> list[dict]:
    profiles = profiles or json.loads((ROOT / "core" / "hardware_reference.json").read_text(encoding="utf-8"))["profiles"]
    rows = []
    for pid, p in profiles.items():
        for ch in p["channel_variants"]:
            peak = peak_gb_s(p, ch)
            for name, b in models.items():
                rows.append({"profile": pid, "channels": ch, "peak_gb_s": peak, "model": name, "bytes_per_token": b, **budget(b, peak, eff, target)})
    return rows


def render(rows: list[dict], eff: float, target: float) -> str:
    out = [f"Rechnung (keine Messung): Bytes je Token aus `active_bytes.py`, theoretische Spitzenbandbreite Kanäle x 8 Byte x MT/s, erreichter Anteil {eff:.0%} (Annahme, durch Messung zu ersetzen), Ziel {target:g} tok/s.", "",
           "| Profil | Kanäle | Spitze GB/s | Modell | Bytes/Token | Obergrenze tok/s (100 %) | erwartet tok/s | nötige Tokens je Lesevorgang | Ziel bei 100 % möglich |", "|---|---:|---:|---|---:|---:|---:|---:|---|"]
    for r in rows:
        out.append(f"| {r['profile']} | {r['channels']} | {r['peak_gb_s']} | {r['model']} | {r['bytes_per_token'] / 1e9:.2f} GB | {r['ceiling_tokens_per_s']} | {r['expected_tokens_per_s']} | {r['needed_tokens_per_read']} | {'ja' if r['ceiling_reaches_target'] else 'nein'} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bytes", action="append", required=True, help="name=bytes read per token, e.g. e2b=1283000000")
    ap.add_argument("--eff", type=float, default=0.65)
    ap.add_argument("--target", type=float, default=50.0)
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    models = {k: int(v) for k, v in (x.split("=", 1) for x in a.bytes)}
    text = render(table(models, a.eff, a.target), a.eff, a.target)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
