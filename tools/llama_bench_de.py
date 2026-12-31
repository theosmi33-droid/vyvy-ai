#!/usr/bin/env python3
"""One GGUF model through the llama.cpp tools on a CPU runner: German text cross-entropy, speed, German generation sample, peak memory, file size.

Measures (all on the machine that runs it, 4 threads unless told otherwise):
  perplexity       llama-perplexity on a fixed German text; bits per character = ln(PPL) / (ln 2 x characters per token), characters per token from the model's own tokenizer
                   (llama-perplexity scores the second half of every window, so this is an approximation that is the same for every model; compare models on the SAME text)
  speed            llama-bench prompt processing and token generation, tokens per second
  generation       llama-completion, greedy, a few German prompts, the raw text kept for reading
  memory, size     peak resident set of the child processes, file size, effective bits per weight (file bits / parameter count from llama-bench)
No number is taken from a model card. The effective bit count is the whole file (scales, masks, embeddings and higher-precision parts included) divided by the parameters.

    python tools/llama_bench_de.py --bin llama/bin --model M.gguf --text eval.txt --out result.json [--threads 4]
"""

from __future__ import annotations

import argparse
import json
import math
import re
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import subprocess
import time
from pathlib import Path

PROMPTS = [
    "Antworte auf Deutsch.\nFrage: Was ist eine Kündigungsfrist in einem Mietvertrag?\nAntwort:",
    "Antworte auf Deutsch.\nFrage: Nenne drei Pflichtangaben einer Rechnung nach deutschem Recht.\nAntwort:",
    "Schreibe auf Deutsch einen höflichen Satz, der einen Termin am Montag um 10 Uhr bestätigt.\nSatz:",
]
GERMAN = (" der ", " die ", " das ", " und ", " ist ", " nicht ", " ein ", " mit ", " für ", " zu ")


def sh(cmd: list[str], timeout: int = 3000) -> tuple[str, float]:
    t = time.time()
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return (done.stdout or "") + "\n" + (done.stderr or ""), time.time() - t


def peak_gb() -> float:
    return round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024**2, 2)  # kilobytes on Linux


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bin", type=Path, required=True)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--text", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--chunks", type=int, default=6)
    p.add_argument("--n-gen", type=int, default=48)
    p.add_argument("--reps", type=int, default=2, help="repetitions of the speed measurement (the runner is shared: more repetitions, less noise)")
    a = p.parse_args(argv)
    b, m, t = a.bin, str(a.model), str(a.threads)
    text = a.text.read_text(encoding="utf-8")
    res: dict = {"model": a.model.name, "file_gb": round(a.model.stat().st_size / 1e9, 3), "threads": a.threads, "chars": len(text)}
    out, _ = sh([str(b / "llama-bench"), "-m", m, "-t", t, "-p", "128", "-n", "32", "-r", str(a.reps), "-o", "json"])
    try:
        rows = json.loads(out[out.index("["):out.rindex("]") + 1])
        res["params"] = rows[0].get("model_n_params")
        res["bench"] = {("pp128" if r.get("n_prompt") else "tg32"): round(r["avg_ts"], 2) for r in rows}
        res["effective_bits_per_weight"] = round(a.model.stat().st_size * 8 / res["params"], 3) if res["params"] else None
    except (ValueError, KeyError, json.JSONDecodeError):
        res["bench_error"] = out[-600:]
    res["rss_after_bench_gb"] = peak_gb()
    out, secs = sh([str(b / "llama-perplexity"), "-m", m, "-f", str(a.text), "-c", "512", "-t", t, "--chunks", str(a.chunks)], timeout=3400)
    ppl = re.search(r"Final estimate: PPL = ([0-9.]+)", out)
    tok = sh([str(b / "llama-tokenize"), "-m", m, "-f", str(a.text), "--no-bos", "--ids"])[0]
    ids = re.findall(r"\[([0-9,\s]+)\]", tok)
    n_tok = len(ids[-1].split(",")) if ids else None
    res["perplexity"] = float(ppl.group(1)) if ppl else None
    res["tokens_in_text"] = n_tok
    if ppl and n_tok:
        res["chars_per_token"] = round(len(text) / n_tok, 3)
        res["bits_per_char"] = round(math.log(float(ppl.group(1))) / (math.log(2) * len(text) / n_tok), 4)
    else:
        res["perplexity_log_tail"] = out[-500:]
    res["perplexity_seconds"] = round(secs, 1)
    res["rss_after_perplexity_gb"] = peak_gb()
    res["answers"] = []
    for prompt in PROMPTS:
        comp = b / "llama-completion"
        cmd = [str(comp), "-m", m, "-p", prompt, "-n", str(a.n_gen), "--temp", "0", "-t", t, "--no-display-prompt"] if comp.exists() else \
              [str(b / "llama-cli"), "-m", m, "-p", prompt, "-n", str(a.n_gen), "--temp", "0", "-t", t, "-no-cnv", "--no-display-prompt"]
        o, secs = sh(cmd, timeout=900)
        gen = re.sub(r"(?s)\n?llama_perf.*$", "", o).strip()
        padded = f" {gen.lower()} "
        res["answers"].append({"prompt": prompt.split("\n")[1][:70], "text": gen[:400], "german_function_words": sum(w in padded for w in GERMAN), "seconds": round(secs, 1)})
    res["rss_peak_gb"] = peak_gb()
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "answers"}, ensure_ascii=False))
    for x in res["answers"]:
        print(f"[{x['german_function_words']} DE words] {x['prompt']} -> {x['text'][:160]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
