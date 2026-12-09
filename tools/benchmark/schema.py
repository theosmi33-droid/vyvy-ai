"""One result schema for every platform (GitHub runner, Kaggle, Colab, a volunteer's PC). A result is a plain JSON document; a value that was not measured is `null`, never a guess.

Raw data and summary live apart: a RAW file holds every single repetition of one configuration, a SUMMARY row holds the statistics. The CONTENT KEY is a hash over everything that defines WHAT was measured
(code, runtime, model, quantisation, machine class, threads, context, variant) and over nothing that only says WHEN or WHERE it ran, so an identical experiment is recognised and not repeated.
"""

from __future__ import annotations

import hashlib
import json
import statistics

SCHEMA_VERSION = 1
COST_EUR = 0.0

#: field -> accepted types (None is always accepted: "not measured")
FIELDS: dict[str, tuple[type, ...]] = {
    "schema_version": (int,), "experiment_id": (str,), "git_commit": (str,), "runtime_commit": (str,), "model_name": (str,), "model_sha256": (str,), "quantisation": (str,),
    "provider": (str,), "runner_type": (str,), "cpu_model": (str,), "architecture": (str,), "physical_cores": (int,), "virtual_cores": (int,), "threads": (int,), "ram_mb": (int, float),
    "memory_bandwidth_gb_s": (int, float), "simd": (list,), "compiler": (str,), "compiler_flags": (str,), "context_tokens": (int,), "variant": (str,),
    "prefill_tokens_per_s": (int, float), "decode_tokens_per_s": (int, float), "time_to_first_token_s": (int, float), "latency_p50_s": (int, float), "latency_p95_s": (int, float),
    "pss_mb": (int, float), "rss_mb": (int, float), "model_load_s": (int, float), "speculative_acceptance_rate": (int, float), "quality_status": (str,), "security_status": (str,),
    "stddev_decode": (int, float), "repetitions": (int,), "duration_s": (int, float), "cost_eur": (int, float), "measured_at": (str,),
}
REQUIRED = ("schema_version", "experiment_id", "git_commit", "model_sha256", "provider", "runner_type", "cpu_model", "architecture", "threads", "variant", "cost_eur")
#: the fields that define the experiment (not where or when it ran)
KEY_FIELDS = ("git_commit", "runtime_commit", "model_sha256", "quantisation", "provider", "runner_type", "cpu_model", "architecture", "threads", "context_tokens", "variant", "compiler_flags")
QUALITY = ("not_run", "passed", "failed")


class SchemaError(ValueError):
    pass


def content_key(rec: dict) -> str:
    doc = {k: rec.get(k) for k in KEY_FIELDS}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


def validate(rec: dict) -> dict:
    """The record itself when it follows the schema, else SchemaError naming the first problem. The cost is always zero: a record with another cost is refused."""
    for k in REQUIRED:
        if rec.get(k) is None:
            raise SchemaError(f"Pflichtfeld fehlt: {k}")
    for k, v in rec.items():
        if k not in FIELDS:
            raise SchemaError(f"unbekanntes Feld: {k}")
        if v is not None and (not isinstance(v, FIELDS[k]) or isinstance(v, bool)):
            raise SchemaError(f"falscher Typ bei {k}: {type(v).__name__}")
    if rec["schema_version"] != SCHEMA_VERSION:
        raise SchemaError("andere Schemaversion")
    if rec["cost_eur"] != COST_EUR:
        raise SchemaError("Kosten müssen 0 EUR sein")
    if rec.get("quality_status") not in (None, *QUALITY):
        raise SchemaError("quality_status unbekannt")
    return rec


def summarise(raw: list[float]) -> dict:
    """Mean, standard deviation and range of repeated measurements (an empty list gives nulls)."""
    if not raw:
        return {"mean": None, "stddev": None, "min": None, "max": None, "n": 0}
    return {"mean": round(statistics.mean(raw), 3), "stddev": round(statistics.stdev(raw), 3) if len(raw) > 1 else 0.0, "min": round(min(raw), 3), "max": round(max(raw), 3), "n": len(raw)}
