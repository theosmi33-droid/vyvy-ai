#!/usr/bin/env python3
"""Reference hardware profiles (core/hardware_reference.json) and the step from memory bandwidth to tokens per second.

Three tiers of evidence, never mixed: `Herstellerangabe/Rechnung` (theoretical peak = channels x bus bytes x mega-transfers), `Cloud-Messung` (STREAM and a model-like read benchmark on the
runner VM, plus the effective bandwidth that llama-bench shows on the same VM), and `Zielhardware-Messung` (does not exist yet: the hardware acceptance stays open).

Token generation reads every weight once per token: tokens/s <= effective bandwidth / bytes per token. The estimate for a profile = theoretical peak x efficiency (low/typical/high,
an assumption) / bytes per token; the cloud measurement adds the factor `model_over_stream` = (bandwidth the model run reaches) / (STREAM triad on the same VM).

    python tools/hw_profile.py predict [--format Q4_K_M]          estimates for A, B, C
    python tools/hw_profile.py stream STREAM_OUTPUT.txt             parse the STREAM report
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REF = Path(__file__).resolve().parent.parent / "core" / "hardware_reference.json"


def theoretical_gb_s(p: dict) -> float:
    return p["channels"] * p["bus_bits"] / 8 * p["mega_transfers"] / 1000


def variants(ref: dict) -> dict:
    """Every reference profile in every channel configuration it can be bought in: `A` stays the first-assumed configuration, `A-1K` and `A-2K` name the single- and dual-channel ones."""
    out = {}
    for name, p in ref["profiles"].items():
        out[name] = p
        for ch in p.get("channel_variants", []):
            out[f"{name}-{ch}K"] = {**p, "channels": ch, "name": f"{p['name']} ({'Einkanal' if ch == 1 else 'Zweikanal'})"}
    return out


def ram_headroom_gb(ref: dict, profile: str, ram_gb: float | None = None) -> float:
    """RAM left for the AI after the office load (assumption values of `office_load`, not measured): what the class budget has to fit into."""
    p = ref["profiles"][profile]
    ram = ram_gb if ram_gb is not None else float(str(p["system_ram_gb"]).split()[-1])
    return round(ram - sum(ref["office_load"]["components_gb"].values()), 2)


def predict(ref: dict, fmt: str = "Q4_K_M", model_over_stream: float | None = None) -> dict:
    size = ref["memory_bytes_per_token"][fmt]
    eff = ref["assumptions"]["effective_over_theoretical"]
    out = {}
    for name, p in variants(ref).items():
        peak = theoretical_gb_s(p)
        row = {"profile": p["name"], "theoretical_gb_s": round(peak, 1), "evidence": "Rechnung/Annahme, nicht gemessen",
               "tokens_per_s_estimate": {k: round(peak * 1e9 * v / size, 1) for k, v in eff.items()}}
        if model_over_stream:
            row["tokens_per_s_cloud_calibrated"] = round(peak * 1e9 * eff["typical"] * model_over_stream / size, 1)
        out[name] = row
    return out


def predict_from_implicit_bytes(ref: dict, key: str) -> dict:
    """Bandwidth-limited generation rate of every reference configuration with the IMPLICIT estimate of bytes read per token (`implicit_bytes_per_token_estimate`: VM read bandwidth divided by the VM's generation
    rate, not a measurement of the bytes). It is an estimate only if generation is bandwidth-bound; it is no final statement about hardware. Evidence: estimate from a cloud measurement, never a target measurement."""
    m = ref["implicit_bytes_per_token_estimate"][key]
    eff = ref["assumptions"]["effective_over_theoretical"]
    return {name: {"profile": p["name"], "theoretical_gb_s": round(theoretical_gb_s(p), 1), "evidence": "implizite Schätzung (Cloud-VM, Bandbreite durch Rate), nicht gemessen auf Zielhardware",
                   "tokens_per_s_if_bandwidth_bound": {k: round(theoretical_gb_s(p) * 1e9 * v / m["bytes"], 1) for k, v in eff.items()}} for name, p in variants(ref).items()}


def bandwidth_needed(tokens_per_s: float, bytes_per_token: float) -> float:
    return tokens_per_s * bytes_per_token / 1e9


def max_bytes_for(ref: dict, profile: str, tokens_per_s: float, efficiency: float, model_over_stream: float = 1.0) -> float:
    """Largest number of weight bytes read per token at which the profile still reaches `tokens_per_s` (efficiency = share of the theoretical peak)."""
    return theoretical_gb_s(ref["profiles"][profile]) * 1e9 * efficiency * model_over_stream / tokens_per_s


def parse_stream(text: str) -> dict:
    """STREAM prints `Copy:  12345.6  0.01 ...` lines (MB/s best rate)."""
    out = {}
    for name in ("Copy", "Scale", "Add", "Triad"):
        m = re.search(rf"^{name}:\s+([0-9.]+)", text, re.M)
        out[name.lower() + "_mb_s"] = float(m.group(1)) if m else None
    return out


def summarize(stream_text: str, readbw_lines: str, bench_json: str, model_bytes: int, fmt: str, ref: dict) -> dict:
    """Cloud measurement of ONE VM: STREAM, model-like read bandwidth, and the bandwidth that llama-bench token generation reaches on the same VM."""
    st = parse_stream(stream_text)
    rb = [json.loads(ln) for ln in readbw_lines.splitlines() if ln.strip().startswith("{")]
    rows = json.loads(bench_json[bench_json.index("["):bench_json.rindex("]") + 1])
    tg = next((r["avg_ts"] for r in rows if r.get("n_gen") and not r.get("n_prompt")), None)
    model_bw = tg * model_bytes / 1e9 if tg else None
    triad = st.get("triad_mb_s")
    best_read = max((r["best_read_gb_s"] for r in rb), default=None)
    ratio = model_bw / (triad / 1000) if model_bw and triad else None
    return {"evidence": "Cloud-Messung (eine Runner-VM, nicht Zielhardware)", "stream_mb_s": st, "read_bw_gb_s_by_threads": {str(r["threads"]): r["best_read_gb_s"] for r in rb},
            "llama_bench_tg_tokens_per_s": tg, "model_bytes": model_bytes, "model_effective_gb_s": round(model_bw, 1) if model_bw else None,
            "model_over_stream_triad": round(ratio, 2) if ratio else None, "model_over_best_read": round(model_bw / best_read, 2) if model_bw and best_read else None,
            "estimate_for_reference_profiles": predict(ref, fmt, ratio)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("predict")
    a.add_argument("--format", default="Q4_K_M")
    a.add_argument("--model-over-stream", type=float)
    b = sub.add_parser("stream")
    b.add_argument("file", type=Path)
    c = sub.add_parser("summarize")
    for k in ("--stream", "--readbw", "--bench"):
        c.add_argument(k, type=Path, required=True)
    c.add_argument("--model-bytes", type=int, required=True)
    c.add_argument("--format", default="Q4_K_M")
    ns = p.parse_args(argv)
    if ns.cmd == "summarize":
        print(json.dumps(summarize(ns.stream.read_text(errors="replace"), ns.readbw.read_text(), ns.bench.read_text(), ns.model_bytes, ns.format, json.loads(REF.read_text(encoding="utf-8"))), ensure_ascii=False, indent=1))
    elif ns.cmd == "predict":
        print(json.dumps(predict(json.loads(REF.read_text(encoding="utf-8")), ns.format, ns.model_over_stream), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(parse_stream(ns.file.read_text(encoding="utf-8", errors="replace"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
