#!/usr/bin/env python3
"""Load a reduced Qwen4 checkpoint directory completely and let it write German: the proof that a candidate is a language model, not only a set of tensors.

Reports peak RSS, load time, tokens per second, characters per second and time to first token for a few fixed German prompts (greedy, fixed length),
the raw texts, and a plain-language note when the text is not German-like. A readable answer is not a quality statement: quality is measured by the
reliability lab against the same questions as every other model.

    python research/qwen4/generate_probe.py --model DIR --tokenizer DIR --out report.json [--max-new 48]
"""

from __future__ import annotations

import argparse
import json
import resource
import time
from pathlib import Path

PROMPTS = [
    "Schreibe einen kurzen, höflichen Satz, mit dem ein Büro einen Termin am Montag um 10 Uhr bestätigt.",
    "Erkläre in zwei Sätzen, was eine Kündigungsfrist in einem Mietvertrag ist.",
    "Nenne drei Dinge, die in einer Rechnung nach deutschem Recht stehen müssen.",
    "Wie viel ist 17 mal 6? Antworte nur mit der Zahl.",
]
GERMAN_HINTS = (" der ", " die ", " das ", " und ", " ist ", " nicht ", " ein ", " mit ", " für ", " zu ")


def peak_rss_gb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(r / (1024**3 if r > 1 << 32 else 1024**2), 2)  # bytes on macOS, kilobytes on Linux


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--tokenizer", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-new", type=int, default=48)
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args(argv)
    import torch  # noqa: PLC0415
    import transformers  # noqa: PLC0415

    torch.set_num_threads(a.threads)
    rep: dict = {"transformers": transformers.__version__, "torch": torch.__version__, "threads": a.threads, "max_new_tokens": a.max_new, "answers": []}
    t0 = time.time()
    tok = transformers.AutoTokenizer.from_pretrained(a.tokenizer)
    model = transformers.AutoModelForCausalLM.from_pretrained(a.model, dtype=torch.bfloat16, low_cpu_mem_usage=True).eval()
    rep["load_s"] = round(time.time() - t0, 1)
    rep["params"] = sum(p.numel() for p in model.parameters())
    rep["rss_after_load_gb"] = peak_rss_gb()
    for prompt in PROMPTS:
        msgs = [{"role": "user", "content": prompt}]
        try:
            text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        except Exception:  # noqa: BLE001
            text = prompt
        ids = tok(text, return_tensors="pt", add_special_tokens=False)
        with torch.no_grad():
            t1 = time.time()
            first = model.generate(**ids, max_new_tokens=1, do_sample=False)
            ttft = time.time() - t1
            t2 = time.time()
            out = model.generate(**ids, max_new_tokens=a.max_new, do_sample=False)
            dt = time.time() - t2
        new = out[0, ids["input_ids"].shape[1]:]
        answer = tok.decode(new, skip_special_tokens=True)
        padded = f" {answer.lower()} "
        rep["answers"].append({"prompt": prompt, "answer": answer, "new_tokens": int(new.numel()), "seconds": round(dt, 2), "tokens_per_s": round(new.numel() / dt, 3),
                               "chars_per_s": round(len(answer) / dt, 2), "ttft_s": round(ttft, 2), "german_function_words": sum(h in padded for h in GERMAN_HINTS),
                               "first_token_id": int(first[0, -1])})
    rep["peak_rss_gb"] = peak_rss_gb()
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in rep["answers"]:
        print(f"[{r['tokens_per_s']} tok/s, ttft {r['ttft_s']} s, {r['german_function_words']} German function words] {r['prompt'][:50]} -> {r['answer'][:160]!r}")
    print(f"peak RSS {rep['peak_rss_gb']} GB, load {rep['load_s']} s, parameters {rep['params']:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
