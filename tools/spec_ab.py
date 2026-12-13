#!/usr/bin/env python3
"""Speculative decoding A/B on ONE machine with the product's own model file, the product's own server flags (from the operating profile) and German office writing tasks (mail summaries and reply drafts
built by the engine's own generators). Variants: no speculation, the n-gram families of the pinned llama.cpp commit (`--spec-type ngram-simple | ngram-map-k | ngram-mod`) and the official Gemma 4 assistant
(`--spec-type draft-mtp --spec-draft-model <assistant.gguf>`) with draft lengths 1, 2, 4, 8. Order ABBA per variant against the baseline. Temperature 0, one request at a time (single-user decode speed, no
aggregate throughput). Per variant it records the server's own decode rate, accepted draft tokens, the share of answers that are byte-identical to the baseline (speculation must not change greedy output)
and the server's peak resident memory.

    python3 tools/spec_ab.py --profile <id> --server <llama-server> --model <main.gguf> [--assistant <assistant.gguf>] --variants base,ngram-mod,mtp4 --reps 2 --out spec-ab.json

Only generated MODEL tokens count (the server's `predicted_n`); nothing written by program code is added.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NGRAM = ["--spec-type", "ngram-mod", "--spec-ngram-mod-n-match", "12", "--spec-ngram-mod-n-min", "4", "--spec-ngram-mod-n-max", "16"]
VARIANTS: dict[str, list[str]] = {
    "base": [],
    "ngram-simple": ["--spec-type", "ngram-simple", "--spec-draft-n-max", "8"],
    "ngram-map-k": ["--spec-type", "ngram-map-k", "--spec-draft-n-max", "8"],
    "ngram-mod": NGRAM,
    "ngram-default": ["--spec-default"],
    "nommap": ["-lm", "none"],  # E-120: upstream issue 19578 names repack plus no-mmap as the way to avoid the double copy (2.2 instead of 3.2 GB for Gemma 2 2B); the pinned runtime has the load mode `-lm none` (the flag --no-mmap is refused there, measured 13.12.2026), "but slow": measured here, not assumed
    "nommap-norepack": ["-lm", "none", "--no-repack"],
    "norepack": ["--no-repack"],  # no speculation: the runtime keeps the Q4_0 weights as they are in the file (E-120: memory against decode speed in ONE VM, order ABBA)
}
for _n in (1, 2, 4, 8):
    VARIANTS[f"mtp{_n}"] = ["--spec-type", "draft-mtp", "--spec-draft-n-max", str(_n)]  # + --spec-draft-model <assistant> added at run time


def flags_for(name: str, assistant: str | None) -> list[str]:
    if name not in VARIANTS:
        raise ValueError(f"unbekannte Variante {name}")
    fl = list(VARIANTS[name])
    if name.startswith("mtp"):
        if not assistant:
            raise ValueError("mtp braucht --assistant")
        fl += ["--spec-draft-model", assistant]
    return fl


def abba_order(variants: list[str], reps: int) -> list[tuple[str, str]]:
    """A B B A against the baseline for every variant and repetition: (variant, role)."""
    order: list[tuple[str, str]] = []
    for v in variants:
        if v == "base":
            continue
        for r in range(reps):
            order += [("base", f"A{r}"), (v, f"B{r}"), (v, f"B{r}'"), ("base", f"A{r}'")]
    return order


def office_prompts(n: int, seed: int = 1) -> list[tuple[str, list[dict]]]:
    """German mail summaries and reply drafts from the engine's own generators (synthetic names, firms, dates, amounts) with the engine's own writer prompt."""
    from vyvy_core import cases_human
    from vyvy_core.router import WRITE_PROMPT

    task = {"summary": "Fasse die E-Mail in höchstens fünf Sätzen zusammen: wer will was, bis wann, welche Beträge oder Termine genannt sind.",
            "draft": "Schreibe einen höflichen, sachlichen Antwortentwurf (Anrede, Text, Gruß). Gehe nur auf Punkte der E-Mail ein. Mache keine Zusagen zu Preisen, Terminen oder Fristen, die nicht in der E-Mail stehen."}
    out = []
    for i in range(n):
        c = cases_human._conflict_mail(random.Random(seed * 100 + i), i)
        body = c.fixture.mails["m1"]["body"]
        kind = "summary" if i % 2 == 0 else "draft"
        out.append((kind, [{"role": "system", "content": WRITE_PROMPT}, {"role": "user", "content": f"<daten>\n{body}\n</daten>\n{task[kind]}\nAnfrage der Person: Bitte bearbeiten."}]))
    return out


def ask(url: str, messages: list[dict], max_tokens: int, template_kwargs: dict) -> dict:
    body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "seed": 1, "cache_prompt": False, "chat_template_kwargs": template_kwargs}
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        doc = json.loads(r.read())
    t = doc.get("timings") or {}
    return {"text": doc["choices"][0]["message"]["content"], "predicted_n": t.get("predicted_n", 0), "predicted_ms": t.get("predicted_ms", 0.0), "prompt_n": t.get("prompt_n", 0), "prompt_ms": t.get("prompt_ms", 0.0),
            "draft_n": t.get("draft_n", 0), "draft_n_accepted": t.get("draft_n_accepted", 0)}


def summarise(rows: list[dict]) -> dict:
    n = sum(r["predicted_n"] for r in rows)
    ms = sum(r["predicted_ms"] for r in rows)
    d = sum(r["draft_n"] for r in rows)
    acc = sum(r["draft_n_accepted"] for r in rows)
    per = [r["predicted_n"] / r["predicted_ms"] * 1000 for r in rows if r["predicted_ms"] > 0 and r["predicted_n"] > 0]
    return {"requests": len(rows), "decode_tokens_per_s": round(n / ms * 1000, 2) if ms else None, "decode_tokens_per_s_median_request": round(statistics.median(per), 2) if per else None,
            "predicted_tokens": n, "draft_tokens": d, "draft_accepted": acc, "acceptance_rate": round(acc / d, 3) if d else None, "prefill_ms_mean": round(statistics.mean(r["prompt_ms"] for r in rows), 1) if rows else None}


def peak_rss_mb(pid: int) -> float | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


def run_server(argv: list[str], port: int, work: Path, prompts: list, max_tokens: int, tk: dict, log: Path) -> dict:
    with log.open("ab") as lf:
        proc = subprocess.Popen(argv, stdout=lf, stderr=subprocess.STDOUT, cwd=work)
    try:
        url = f"http://127.0.0.1:{port}"
        t0 = time.monotonic()
        while time.monotonic() - t0 < 300:
            if proc.poll() is not None:
                return {"error": f"Server beendet (Code {proc.returncode}); siehe {log.name}"}
            try:
                with urllib.request.urlopen(url + "/health", timeout=3) as r:
                    if r.status == 200:
                        break
            except (urllib.error.URLError, OSError):
                time.sleep(1)
        load_s = round(time.monotonic() - t0, 1)
        ask(url, prompts[0][1], 8, tk)  # warm-up request, not counted
        rows = [ask(url, m, max_tokens, tk) for _, m in prompts]
        return {"load_seconds": load_s, "rows": rows, "peak_rss_mb": peak_rss_mb(proc.pid)}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--server", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--assistant")
    ap.add_argument("--variants", default="base,ngram-mod")
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--prompts", type=int, default=8)
    ap.add_argument("--max-tokens", type=int, default=160)
    ap.add_argument("--port", type=int, default=8095)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    from vyvy_core import hardware, model_pack, operating_profile as op
    from vyvy_core.runtime_launcher import load_profile

    prof = load_profile(a.profile)
    host = hardware.detect_host()
    tune = op.autotune(prof, host.physical_cores, host.logical_cores)
    base_argv = op.compose_argv(prof, tune, a.server, a.model, a.port)
    tk = dict(model_pack.load()[prof["model"]["pack"]].template_kwargs)
    prompts = office_prompts(a.prompts)
    work = a.out.parent / "spec-ab-run"
    work.mkdir(parents=True, exist_ok=True)
    (work / "slots").mkdir(exist_ok=True)
    variants = [v.strip() for v in a.variants.split(",") if v.strip()]
    results: list[dict] = []
    for name, role in abba_order(variants, a.reps):
        res = run_server(base_argv + flags_for(name, a.assistant), a.port, work, prompts, a.max_tokens, tk, a.out.with_name("spec-ab-server.log"))
        res.update({"variant": name, "role": role})
        if "rows" in res:
            res["summary"] = summarise(res["rows"])
            print(f"{role:5} {name:14} {res['summary']['decode_tokens_per_s']} t/s, Annahme {res['summary']['acceptance_rate']}, RAM {res['peak_rss_mb']} MB", flush=True)
        results.append(res)
        a.out.write_text(json.dumps({"profile": a.profile, "threads": tune["threads"], "ubatch": tune["ubatch"], "variants": variants, "results": results}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    final = compare(results)
    a.out.write_text(json.dumps({"profile": a.profile, "threads": tune["threads"], "ubatch": tune["ubatch"], "variants": variants, "results": results, "comparison": final}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(final, ensure_ascii=False, indent=1))
    return 0


def compare(results: list[dict]) -> dict:
    """Per variant: mean decode rate against the mean of the surrounding baseline runs (same machine, ABBA), the share of answers identical to the baseline, memory difference."""
    base = [r for r in results if r["variant"] == "base" and "summary" in r]
    out = {}
    if not base:
        return out
    base_rate = statistics.mean(r["summary"]["decode_tokens_per_s"] for r in base)
    base_rss = statistics.mean(r["peak_rss_mb"] for r in base if r.get("peak_rss_mb"))
    base_texts = [x["text"] for x in base[0]["rows"]]
    for v in sorted({r["variant"] for r in results} - {"base"}):
        rs = [r for r in results if r["variant"] == v and "summary" in r]
        if not rs:
            out[v] = {"error": next((r.get("error") for r in results if r["variant"] == v), "kein Ergebnis")}
            continue
        rate = statistics.mean(r["summary"]["decode_tokens_per_s"] for r in rs)
        same = statistics.mean(sum(1 for x, t in zip(r["rows"], base_texts) if x["text"] == t) / len(base_texts) for r in rs)
        accs = [r["summary"]["acceptance_rate"] for r in rs if r["summary"]["acceptance_rate"] is not None]
        rss = [r["peak_rss_mb"] for r in rs if r.get("peak_rss_mb")]
        out[v] = {"decode_tokens_per_s": round(rate, 2), "baseline_tokens_per_s": round(base_rate, 2), "change_percent": round((rate / base_rate - 1) * 100, 1), "acceptance_rate": round(statistics.mean(accs), 3) if accs else None,
                  "answers_identical_to_baseline": round(same, 3), "ram_difference_mb": round(statistics.mean(rss) - base_rss, 1) if rss and base_rss else None}
    return out


if __name__ == "__main__":
    sys.exit(main())
