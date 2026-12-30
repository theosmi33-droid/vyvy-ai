#!/usr/bin/env python3
"""OpenVINO GenAI on the CPU as an independent comparison path: decode rate, time to the first token, prefill rate against the context length, peak memory, optional prompt-lookup speculation.

The same fixed German mail-draft prompt as tools/benchmark/litert_decode_run.py; a fixed number of new tokens (end-of-sequence ignored) so that runs compare per token. Reads the metrics the pipeline itself
reports (`perf_metrics`: time to first token, time per output token, throughput). Prints one JSON object.

    python tools/benchmark/openvino_decode_run.py --model-dir DIR --threads 4 [--repeat 3] [--context-filler 1500] [--prompt-lookup] [--task draft|copy]
"""

from __future__ import annotations

import argparse
import json
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import sys
import time

DRAFT = ("Schreibe einen höflichen Antwortentwurf (Anrede, Text, Gruß, etwa 120 Wörter) auf diese E-Mail: Sehr geehrte Frau Muster, wir bestätigen Ihren Auftrag über 12 Hubwagen zum Preis von "
         "4.380,00 Euro. Lieferung am 18.12.2026, Zahlung innerhalb von 14 Tagen. Bitte bestätigen Sie die Lieferadresse. Mit freundlichen Grüßen, Peter Becker, Lindner Bau")
COPY = ("Gib den folgenden Text wortgleich wieder, ohne etwas zu ändern: Sehr geehrte Frau Muster, wir bestätigen Ihren Auftrag über 12 Hubwagen zum Preis von 4.380,00 Euro. Die Lieferung erfolgt am "
        "18.12.2026 an die bekannte Adresse. Die Zahlung ist innerhalb von 14 Tagen nach Rechnungsdatum fällig. Bitte bestätigen Sie uns die Lieferadresse und den Ansprechpartner vor Ort. Mit freundlichen Grüßen, Peter Becker, Lindner Bau")


def mean(x) -> float:
    return float(getattr(x, "mean", x))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--new-tokens", type=int, default=128)
    ap.add_argument("--context-filler", type=int, default=0)
    ap.add_argument("--prompt-lookup", action="store_true")
    ap.add_argument("--task", choices=["draft", "copy"], default="draft")
    a = ap.parse_args(argv)
    import openvino_genai as ov

    t0 = time.time()
    kw = {"INFERENCE_NUM_THREADS": a.threads}
    if a.prompt_lookup:
        kw["prompt_lookup"] = True
    kind = "LLMPipeline"
    pipe = None
    try:
        pipe = ov.LLMPipeline(a.model_dir, "CPU", **kw)
    except Exception as e:  # noqa: BLE001 report why the text pipeline refused, then try the multimodal one
        kind = "VLMPipeline (LLMPipeline refused: " + f"{type(e).__name__}: {e}"[:200] + ")"
    if pipe is not None:
        try:  # the model has more than the inputs the text pipeline knows (per-layer embeddings): the error only shows at the first call
            probe_cfg = ov.GenerationConfig()
            probe_cfg.max_new_tokens = 2
            pipe.generate("Hallo", probe_cfg)
        except Exception as e:  # noqa: BLE001
            kind = "VLMPipeline (LLMPipeline failed at the first call: " + f"{type(e).__name__}: {e}"[:200] + ")"
            pipe = None
    if pipe is None:
        pipe = ov.VLMPipeline(a.model_dir, "CPU", **kw)
    load = round(time.time() - t0, 2)
    cfg = ov.GenerationConfig()
    cfg.max_new_tokens = a.new_tokens
    cfg.ignore_eos = True
    cfg.do_sample = False
    if a.prompt_lookup:
        cfg.num_assistant_tokens = 5
        cfg.max_ngram_size = 3
    base = DRAFT if a.task == "draft" else COPY
    prompt = (("Dies ist ein neutraler Abschnitt ohne Bedeutung. " * (a.context_filler // 7 + 1)) if a.context_filler else "") + base
    rows = []
    for _ in range(a.repeat + 1):  # the first run warms up and is dropped
        res = pipe.generate(prompt, generation_config=cfg) if kind.startswith("VLM") else pipe.generate(prompt, cfg)
        pm = res.perf_metrics
        rows.append({"input_tokens": int(pm.get_num_input_tokens()), "new_tokens": int(pm.get_num_generated_tokens()), "ttft_ms": round(mean(pm.get_ttft()), 1),
                     "tpot_ms": round(mean(pm.get_tpot()), 2), "decode_tok_s": round(1000.0 / mean(pm.get_tpot()), 2) if mean(pm.get_tpot()) else None, "throughput": round(mean(pm.get_throughput()), 2)})
    print(json.dumps({"kind": kind, "threads": a.threads, "prompt_lookup": a.prompt_lookup, "task": a.task, "context_filler": a.context_filler, "load_s": load,
                      "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1), "warmup": rows[0], "runs": rows[1:]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
