#!/usr/bin/env python3
"""Implicit estimate of the bytes one generated token reads, derived on the cloud VM with an OWN model file (owner decision 09.12.2026: measure before deciding the 30 tokens/s question).

For every thread count, `llama-bench` gives the token generation rate `tg` and the prompt processing rate `pp`; `read_bw` gives the best sequential read bandwidth of the same VM. If generation were purely
bandwidth-bound, `implied_bytes_per_token = read_bw / tg`; a value below the file size is a hint, not a proof, that the file is not read completely per token (the per-layer embedding tables are looked up, not streamed): it is an ESTIMATE that depends on the access pattern of `read_bw` and on the generation being bandwidth-bound. Whether
generation is bandwidth-bound shows in the thread scaling (`tg` that stops growing with threads while `read_bw` does not shrink). The result is a CLOUD measurement of one VM, never target hardware.

    python tools/hw_own_model.py check --profile <id> --file <gguf>
    python tools/hw_own_model.py summarize --bench own-bench.jsonl --readbw readbw.txt --file <gguf> --profile <id>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 22):
            h.update(block)
    return h.hexdigest()


def _profile(pid: str) -> dict:
    return next(p for p in json.loads((ROOT / "core" / "operating_profiles.json").read_text(encoding="utf-8"))["profiles"] if p["id"] == pid)


def parse_bench(text: str) -> list[dict]:
    """Every JSON array of the concatenated `llama-bench -o json` outputs."""
    out, dec, i = [], json.JSONDecoder(), 0
    while True:
        j = text.find("[", i)
        if j < 0:
            return out
        try:
            arr, end = dec.raw_decode(text, j)
        except ValueError:
            i = j + 1
            continue
        out += [r for r in arr if isinstance(r, dict)]
        i = end


def parse_readbw(text: str) -> dict[int, float]:
    out = {}
    for ln in text.splitlines():
        if ln.strip().startswith("{"):
            r = json.loads(ln)
            out[int(r["threads"])] = float(r["best_read_gb_s"])
    return out


def summarize(rows: list[dict], readbw: dict[int, float], file_bytes: int) -> dict:
    by_t: dict[int, dict] = {}
    for r in rows:
        t = int(r.get("n_threads") or 0)
        if r.get("n_gen") and not r.get("n_prompt"):
            by_t.setdefault(t, {})["tg_tokens_per_s"] = round(float(r["avg_ts"]), 2)
        elif r.get("n_prompt") and not r.get("n_gen"):
            by_t.setdefault(t, {})["pp_tokens_per_s"] = round(float(r["avg_ts"]), 2)
    for t, row in by_t.items():
        bw = readbw.get(t)
        row["read_gb_s"] = bw
        if bw and row.get("tg_tokens_per_s"):
            row["implied_bytes_per_token_if_bandwidth_bound"] = int(bw * 1e9 / row["tg_tokens_per_s"])
            row["implied_share_of_file"] = round(row["implied_bytes_per_token_if_bandwidth_bound"] / file_bytes, 3)
    tgs = [by_t[t]["tg_tokens_per_s"] for t in sorted(by_t) if "tg_tokens_per_s" in by_t[t]]
    scaling = round(tgs[-1] / tgs[0], 2) if len(tgs) >= 2 and tgs[0] else None
    return {"evidence": "Cloud-Messung der Raten, implizite Schätzung der Bytes (eine Runner-VM, nicht Zielhardware; keine Hardwareaussage allein daraus)", "file_bytes": file_bytes, "by_threads": {str(t): by_t[t] for t in sorted(by_t)}, "tg_scaling_last_over_first_thread_count": scaling,
            "reading": "Wächst die Erzeugung mit den Fäden fast linear, ist sie rechengebunden und die Bandbreite begrenzt hier nicht; stagniert sie bei gleicher Lesebandbreite, ist sie bandbreitengebunden und `implied_*` ist belastbar."}


def ubatch_sweep(rows: list[dict]) -> dict:
    """Prompt processing rate by micro-batch size (one change at a time: threads fixed)."""
    return {str(int(r["n_ubatch"])): round(float(r["avg_ts"]), 2) for r in rows if r.get("n_prompt") and not r.get("n_gen") and r.get("n_ubatch")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--profile", required=True)
    c.add_argument("--file", type=Path, required=True)
    s = sub.add_parser("summarize")
    s.add_argument("--bench", type=Path, required=True)
    s.add_argument("--readbw", type=Path, required=True)
    s.add_argument("--ub", type=Path, default=None, help="llama-bench outputs of a batch-size sweep (prompt processing at fixed threads)")
    s.add_argument("--file", type=Path, required=True)
    s.add_argument("--profile", required=True)
    a = ap.parse_args(argv)
    prof = _profile(a.profile)
    if a.cmd == "check":
        ok = _sha(a.file) == prof["model"]["sha256"]
        print("Prüfsumme stimmt mit dem Betriebsprofil" if ok else "PRÜFSUMME WEICHT AB")
        return 0 if ok else 1
    res = summarize(parse_bench(a.bench.read_text(encoding="utf-8")), parse_readbw(a.readbw.read_text(encoding="utf-8")), a.file.stat().st_size)
    if a.ub and a.ub.is_file():
        res["ubatch_sweep_pp_tokens_per_s"] = ubatch_sweep(parse_bench(a.ub.read_text(encoding="utf-8")))
    res["profile"] = a.profile
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
