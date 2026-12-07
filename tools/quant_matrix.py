#!/usr/bin/env python3
"""Decision matrix of the quantisation run: one row per variant from the artifacts of the quantize workflow, judged by the UNCHANGED gate of tools/quant_gate.py (including the tail
limits that were fixed before the results were read). Nothing is re-fitted; a value the log does not contain stays empty and the gate then says `not_assessable`.

Columns: gate verdict, mean KLD, P95 and P99 KLD, same top token, bits per character and its change against the F16 reference, file size, effective bits per weight, prompt
processing and generation speed of the llama-bench run in that job (a GitHub runner whose CPU changes from job to job: compare within a job, not across variants run on different
machines), resident memory after the speed run, and the standard error of the mean KLD and of the top-token share from the last chunk line of the log (the text has only a few chunks:
a verdict close to a limit is not settled).

    python tools/quant_matrix.py ARTIFACT_DIR [--out matrix.md --json matrix.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quant_gate as qg  # noqa: E402

ORDER = ["Q8_0", "Q6_K", "Q5_K_M", "Q4_K_M-mixed", "Q4_K_M", "Q4_K_M-noimatrix", "Q3_K_M", "Q2_K"]


def name_of(path: Path) -> str:
    m = re.search(r"qwen3\.5-[0-9.]+b-(.+?)(?:-imatrix-de)?\.(?:json|log)$", path.name)
    return m.group(1) if m else path.stem


def se_values(log: str) -> dict:
    """Standard errors from the last per-chunk line of the KL report (columns: chunk, PPL, ln ratio, KLD, dp RMS, same top)."""
    lines = [ln for ln in log.splitlines() if re.match(r"\s*\d+\s+[0-9.]+\s+±", ln)]
    if not lines:
        return {}
    nums = [float(x) for x in re.findall(r"±\s+([0-9.]+)", lines[-1])]
    return {"kld_se": nums[2], "same_top_se": nums[4] / 100} if len(nums) >= 5 else {}


def build(art: Path) -> list[dict]:
    res = art / "results"
    ref = json.loads((res / "result-reference-F16.json").read_text(encoding="utf-8"))
    rows = [{"variant": "F16-Referenz", "file_gb": ref["file_gb"], "bits_per_weight": ref["effective_bits_per_weight"], "bpc": ref["bits_per_char"], "prefill_tps": ref["bench"]["pp128"],
             "generation_tps": ref["bench"]["tg32"], "rss_after_bench_gb": ref["rss_after_bench_gb"], "gate": "Referenz"}]
    for f in sorted(res.glob("result-qwen3.5-*b-*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        name = name_of(f)
        prefix = re.match(r"result-(qwen3\.5-[0-9.]+b)-", f.name).group(1)
        log = (art / f"kld-{prefix}-{name}-imatrix-de.log")
        if not log.exists():
            log = art / f"kld-{prefix}-{name}.log"
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        kld = qg.parse_kld(text)
        v = qg.verdict(kld, r["bits_per_char"], ref["bits_per_char"])
        rows.append({"variant": name, "file_gb": r["file_gb"], "bits_per_weight": r["effective_bits_per_weight"], "bpc": r["bits_per_char"], "delta_bpc_pct": round(100 * v["values"]["delta_bpc_rel"], 2)
                     if v["values"].get("delta_bpc_rel") is not None else None, "mean_kld": kld.get("mean_kld"), "p95_kld": kld.get("p95_kld"), "p99_kld": kld.get("p99_kld"),
                     "same_top": kld.get("same_top"), "prefill_tps": r["bench"]["pp128"], "generation_tps": r["bench"]["tg32"], "rss_after_bench_gb": r["rss_after_bench_gb"], "gate": v["verdict"],
                     "missing": v.get("missing"), **se_values(text)})
    order = {n: i for i, n in enumerate(["F16-Referenz"] + ORDER)}
    return sorted(rows, key=lambda r: order.get(r["variant"], 99))


def markdown(rows: list[dict]) -> str:
    def f(x, nd=3):
        return "–" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))

    out = ["| Variante | Tor | KLD (± SE) | P95 | P99 | gleiches Top-1 (± SE) | Bits/Zeichen (Δ%) | Datei GB | Bits/Gewicht | Prefill t/s | Erzeugung t/s | RSS GB |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        kld = f"{f(r.get('mean_kld'), 4)} ± {f(r.get('kld_se'), 4)}" if r.get("mean_kld") is not None else "–"
        top = f"{100 * r['same_top']:.1f} % ± {100 * r.get('same_top_se', 0):.1f}" if r.get("same_top") is not None else "–"
        bpc = f"{f(r.get('bpc'))} ({f(r.get('delta_bpc_pct'), 2)})" if r.get("delta_bpc_pct") is not None else f(r.get("bpc"))
        out.append(f"| {r['variant']} | {r['gate']} | {kld} | {f(r.get('p95_kld'))} | {f(r.get('p99_kld'))} | {top} | {bpc} | {f(r['file_gb'])} | {f(r['bits_per_weight'], 2)} | {f(r['prefill_tps'], 1)} | {f(r['generation_tps'], 1)} | {f(r['rss_after_bench_gb'], 2)} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("artifact", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--json", type=Path)
    a = p.parse_args(argv)
    rows = build(a.artifact)
    text = markdown(rows)
    print(text)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    if a.json:
        a.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
