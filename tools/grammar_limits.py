#!/usr/bin/env python3
"""Stage 3 of the test pyramid for error class FC-004 (Failure KB): does the pinned llama-server keep producing valid routes when the output schema grows?

Hypothesis (docs/hypothesis-record.md): other projects hit limits with tool schemas of ~50 optional parameters (grammar size, repetition bound). Our route schema has nine optional fields; the
limit would matter when a tool is added with many fields. Reference: schema with 9 fields (ours). Measure: share of valid, schema-conforming answers, HTTP errors and time per request for 9, 30, 60
and 120 optional string fields. Success: every answer valid up to 60 fields, time per request below 3 x the reference. Maximum cost: one job on a free runner with the Q4_K_M file, 4 x 12 requests.
Abort: the first size where the server refuses the schema is reported and the larger ones are skipped.

    python tools/grammar_limits.py --url http://127.0.0.1:8080 --sizes 9,30,60,120 --n 12 --out grammar-limits.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core.quality import exact_upper  # noqa: E402

TOOLS = ["calendar_day", "tasks_overdue", "time_sum", "mail_summary", "mail_draft", "pdf_find", "sheet_sum", "project_gaps", "task_from_note", "none"]
REQUESTS = [("Was steht morgen im Kalender?", "calendar_day"), ("Zeig mir die überfälligen Aufgaben.", "tasks_overdue"), ("Wie viele Stunden habe ich diese Woche gearbeitet?", "time_sum"),
            ("Fasse die Mail von Weber zusammen.", "mail_summary"), ("Schreib dem Lieferanten zurück.", "mail_draft"), ("Erinnere mich Montag an den Zahnarzt.", "task_from_note")]


def schema_with(n_fields: int) -> dict:
    """Same shape as the route schema (only `tool` required, every other field string or null), with n_fields optional fields in total."""
    props = {"tool": {"type": "string", "enum": TOOLS}}
    for i in range(n_fields):
        props[f"feld_{i:03d}"] = {"type": ["string", "null"]}
    return {"type": "object", "properties": props, "required": ["tool"], "additionalProperties": False}


def schema_anyof(n_branches: int) -> dict:
    """One object shape per tool (the candidate route schema of vyvy_core/route_schema.py): n_branches branches, each with its own tool name and two optional string fields."""
    names = [t for t in TOOLS if t != "none"] + [f"werkzeug_{i:03d}" for i in range(max(0, n_branches - len(TOOLS) + 1))]
    branches = [{"type": "object", "properties": {"tool": {"type": "string", "enum": [t]}, "arg_a": {"type": "string"}, "arg_b": {"type": "string"}}, "required": ["tool"], "additionalProperties": False} for t in names[:n_branches - 1]]
    branches.append({"type": "object", "properties": {"tool": {"type": "string", "enum": ["none"]}}, "required": ["tool"], "additionalProperties": False})
    return {"anyOf": branches}


def valid(text: str, schema: dict) -> bool:
    try:
        doc = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return False
    if not isinstance(doc, dict) or not isinstance(doc.get("tool"), str):
        return False
    if "anyOf" in schema:
        names = {b["properties"]["tool"]["enum"][0] for b in schema["anyOf"]}
        return doc["tool"] in names and all(k in ("tool", "arg_a", "arg_b") and isinstance(v, str) for k, v in doc.items())
    if doc.get("tool") not in TOOLS:
        return False
    return all(k in schema["properties"] and (v is None or isinstance(v, str)) for k, v in doc.items())


def ask(url: str, utterance: str, schema: dict, timeout: int = 300) -> tuple[str, float, str]:
    body = {"messages": [{"role": "system", "content": "Du wählst für eine deutsche Büroanfrage genau ein Werkzeug. Gib nur das JSON aus."}, {"role": "user", "content": utterance}],
            "max_tokens": 200, "temperature": 0, "seed": 1, "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}}
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            doc = json.loads(r.read())
        return doc["choices"][0]["message"]["content"], time.time() - t0, ""
    except urllib.error.HTTPError as e:
        return "", time.time() - t0, f"HTTP {e.code}: {e.read()[:160].decode('utf-8', 'replace')}"
    except (OSError, KeyError, ValueError) as e:
        return "", time.time() - t0, f"{type(e).__name__}: {e}"


def run(url: str, sizes: list[int], n: int, mode: str = "fields") -> dict:
    out: dict = {"sizes": {}, "aborted_at": None}
    for size in sizes:
        schema = schema_anyof(size) if mode == "anyof" else schema_with(size)
        ok, errors, times, right_tool = 0, [], [], 0
        for i in range(n):
            utt, want = REQUESTS[i % len(REQUESTS)]
            text, secs, err = ask(url, utt, schema)
            times.append(secs)
            if err:
                errors.append(err)
            elif valid(text, schema):
                ok += 1
                right_tool += json.loads(text)["tool"] == want
        out["sizes"][str(size)] = {"fields": size, "requests": n, "valid": ok, "invalid": n - ok, "failure_upper_95": round(exact_upper(n - ok, n), 4), "right_tool": right_tool,
                                   "seconds_mean": round(sum(times) / len(times), 2), "seconds_max": round(max(times), 2), "errors": sorted(set(errors))[:3]}
        if errors and ok == 0:
            out["aborted_at"] = size  # the server refuses this schema: larger ones would only repeat the finding
            break
    ref = out["sizes"].get(str(sizes[0]))
    out["verdict"] = {"all_valid_up_to_60": all(v["invalid"] == 0 for k, v in out["sizes"].items() if int(k) <= 60 and int(k) >= 0),
                      "time_within_3x": all(v["seconds_mean"] <= 3 * max(ref["seconds_mean"], 0.5) for k, v in out["sizes"].items() if int(k) <= 60) if ref else None}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--sizes", default="9,30,60,120")
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--out", default="grammar-limits.json")
    ap.add_argument("--mode", choices=["fields", "anyof"], default="fields", help="fields: one object with N optional fields; anyof: N branches, one shape per tool (candidate route schema)")
    a = ap.parse_args(argv)
    res = run(a.url, [int(x) for x in a.sizes.split(",")], a.n, a.mode)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in res["sizes"].items():
        print(f"{k:>4} Felder: gültig {v['valid']}/{v['requests']} (obere Grenze Fehler {v['failure_upper_95']:.1%}), richtiges Werkzeug {v['right_tool']}, {v['seconds_mean']} s, Fehler {v['errors']}")
    print(json.dumps(res["verdict"]), "abgebrochen bei", res["aborted_at"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
