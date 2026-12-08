#!/usr/bin/env python3
"""Evaluation of the office runs (workflow quant-office.yml): validate, assign to a commit, count per family, compare configurations, write follow-up tickets.

This is the evaluation lane of the existing research controller, not a second controller: the controller (tools/research_controller.py) keeps the queue and the leases of the research
experiments; the office runs are started by dispatch and finish here. The workflow office-evaluate.yml runs this tool when a run completes (event workflow_run), so the result
is there without any session; `collect` does the same by hand from a checkout. Only evaluation is automatic: the tickets are text for a person or the next session, nothing is fixed by this tool.

  python tools/office_eval.py meta --file F --suite S --seed N --flags "…" --parts P --out run-meta-F.json     the run record the workflow writes next to the results
  python tools/office_eval.py evaluate --dir DIR --out OUT.json [--tickets OUT.md]                          every cases-*.json in DIR (with its run-meta-*.json), one summary each
  python tools/office_eval.py compare A.json B.json                                                          what changed between two summaries of the same suite
  python tools/office_eval.py collect RUN_ID [RUN_ID …] [--out-dir research/results/office]                  download the artifacts of finished runs and evaluate them
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_CASES = {"human": 190, "clean": 100, "external": 324, "lab": 1125, "isolation": 80, "dach": 40}  # the size of the suites as the runner builds them; a result with fewer cases is incomplete, not "passed"
TURN_KEYS = {"ok", "status", "tool", "component", "critical"}
MAX_BYTES = 60_000_000  # a result file of the largest suite is a few megabytes; more is not ours
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]")


def clean(s: object, limit: int = 200) -> str:
    """Text from an artifact is data and may carry workflow commands ("::error::…") or control characters: one line, no command prefix, bounded."""
    return re.sub(r"::+", ":", re.sub(r"[\x00-\x1f\x7f]+", " ", str(s)))[:limit]


def safe_name(s: object) -> str:
    """A file name part from an artifact: no path, no dots at the start, bounded."""
    return SAFE_NAME.sub("_", str(s))[:80].lstrip(".") or "x"


def meta(file: str, suite: str, seed: str, flags: str, parts: str, env: dict | None = None, shard: str = "", context: str = "", claim: str = "") -> dict:
    e = env if env is not None else os.environ
    return {"file": file, "suite": suite, "seed": seed, "server_flags": flags, "parts": parts == "1", "context": context == "1", "shard": shard, "commit": e.get("GITHUB_SHA", ""), "run_id": e.get("GITHUB_RUN_ID", ""),
            "run_attempt": e.get("GITHUB_RUN_ATTEMPT", ""), "ref": e.get("GITHUB_REF_NAME", ""), "claim_id": claim, "environment": _environment(file, e)}


def _environment(file: str, e) -> dict:
    """The machine of the run (tools/env_probe.py): a Cloud-Hardwareprofil, recorded so that results of different CPUs are never mixed."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import env_probe

    model = f"ggufs/{file}"
    return env_probe.probe(model if Path(model).is_file() else "", e.get("RUNTIME_REV", ""), 4096)


def validate(doc: object, suite: str, expected: int | None = None) -> list[str]:
    """The defects of a result file. An empty list means: complete and readable, NOT that the cases passed."""
    if not isinstance(doc, dict) or not doc:
        return ["Ergebnisdatei leer oder kein Objekt"]
    bad: list[str] = []
    want = expected if expected is not None else EXPECTED_CASES.get(suite)
    if want and len(doc) != want:
        bad.append(f"{len(doc)} Fälle statt {want}")
    for cid, rounds in doc.items():
        if not isinstance(rounds, list) or not rounds:
            bad.append(f"{cid}: keine Runden")
            continue
        for i, r in enumerate(rounds):
            if not isinstance(r, dict) or "ok" not in r:
                bad.append(f"{cid}: Runde {i} ohne Ergebnis")
            elif r.get("turns") is None and suite != "clean":
                bad.append(f"{cid}: keine Rundenspur (Stand vor dem Rundenprotokoll)")
    return bad[:50]


def family(case_id: str, families: dict[str, str] | None = None) -> str:
    return (families or {}).get(case_id) or case_id.split("-")[0]


def _case_ok(rounds: list[dict]) -> bool:
    return all(bool(r.get("ok")) for r in rounds)


def summarize(doc: dict, families: dict[str, str] | None = None) -> dict:
    per: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    failed: list[dict] = []
    comps: Counter = Counter()
    crit: Counter = Counter()
    seconds: list[float] = []
    tokens: list[int] = []
    ok_cases = 0
    for cid, rounds in sorted(doc.items()):
        ok = _case_ok(rounds)
        ok_cases += ok
        f = family(cid, families)
        per[f][1] += 1
        per[f][0] += ok
        seconds.append(sum(float(r.get("model_seconds") or 0) for r in rounds))
        for r in rounds:
            for c in r.get("critical_classes") or []:
                crit[c] += 1
            for t in r.get("turns") or []:
                tokens.append(int(t.get("completion_tokens") or 0))
        if not ok:
            bad = next(r for r in rounds if not r.get("ok"))
            comp = next((t.get("component") for t in (bad.get("turns") or []) if not t.get("ok")), None) or "unclassified"
            comps[comp] += 1
            failed.append({"id": cid, "family": f, "component": comp, "why": bad.get("why", ""), "utterance": bad.get("last_utterance") or bad.get("utterance"), "status": bad.get("status"), "text": (bad.get("text") or "")[:200]})
    tm = [x.get("timings") or {} for r in doc.values() if isinstance(r, list) for rr in r for x in (rr.get("turns") or [])]
    gen_n, gen_ms = sum(x.get("predicted_n", 0) for x in tm), sum(x.get("predicted_ms", 0) for x in tm)
    pre_n, pre_ms = sum(x.get("prompt_n", 0) for x in tm), sum(x.get("prompt_ms", 0) for x in tm)
    ttft = [x["prompt_ms"] / x["calls"] / 1000 + (x["predicted_ms"] / max(x["predicted_n"], 1)) / 1000 for x in tm if x.get("calls") and x.get("predicted_n") and "prompt_ms" in x]
    speed = {"generation_tokens_per_second": round(gen_n / (gen_ms / 1000), 2) if gen_ms else None, "prefill_tokens_per_second": round(pre_n / (pre_ms / 1000), 2) if pre_ms else None,
             "ttft_seconds_mean": round(statistics.mean(ttft), 2) if ttft else None, "turns": len(tm), "turns_without_model_call": sum(1 for x in tm if not x.get("calls"))}
    seconds_sorted = sorted(seconds)
    p95 = seconds_sorted[min(len(seconds_sorted) - 1, int(0.95 * len(seconds_sorted)))] if seconds_sorted else 0.0
    return {"cases": len(doc), "ok": ok_cases, "failed": len(doc) - ok_cases, "critical": dict(crit), "per_family": {k: v for k, v in sorted(per.items())},
            "failed_components": dict(comps), "failures": failed, "model_seconds_p50": round(statistics.median(seconds), 2) if seconds else 0.0, "model_seconds_p95": round(p95, 2),
            "completion_tokens_per_turn_mean": round(statistics.mean(tokens), 1) if tokens else 0.0, "speed": speed, "independence": _independence(list(doc)), "telemetry": telemetry_by_family(doc, families)}


def telemetry_by_family(doc: dict, families: dict[str, str] | None = None) -> dict:
    """Where the time of a request goes, per task family (vyvy_core/telemetry.py): seconds per turn of the router model, the writing model, the tools (retrieval, calculation), the checks, the rest of the engine, and
    the overhead between client and server (queueing, transport); the dominant consumer is the largest of them. Only turns that carry telemetry count; a run before the telemetry has none and says so."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from vyvy_core.telemetry import speed

    acc: dict[str, dict] = defaultdict(lambda: defaultdict(float))
    seen: list[dict] = []
    for cid, rounds in doc.items():
        for r in rounds if isinstance(rounds, list) else []:
            for t in r.get("turns") or []:
                tel = t.get("telemetry")
                if not tel or "total_s" not in tel:
                    continue
                seen.append(tel)
                a = acc[family(cid, families)]
                calls = tel.get("calls") or []
                router = sum(c["wall_s"] for c in calls if c.get("role") in ("router", "extract"))
                writer = sum(c["wall_s"] for c in calls if c.get("role") == "writer")
                tool, check = (tel.get("spans") or {}).get("tool", 0.0), (tel.get("spans") or {}).get("check", 0.0)
                overhead = sum(c.get("overhead_s", 0.0) for c in calls)
                for k, v in (("turns", 1), ("total_s", tel["total_s"]), ("router_model_s", router), ("writer_model_s", writer), ("tool_s", tool), ("check_s", check), ("overhead_s", overhead),
                             ("engine_other_s", max(tel["total_s"] - router - writer - tool - check, 0.0)), ("prefill_tokens", tel["prefill"]["tokens"]), ("prefill_s", tel["prefill"]["seconds"]),
                             ("generation_tokens", tel["generation"]["tokens"]), ("generation_s", tel["generation"]["seconds"]), ("model_calls", len(calls))):
                    a[k] += v
                if tel.get("rss_mb"):
                    a["rss_mb_max"] = max(a["rss_mb_max"], tel["rss_mb"])
                if tel.get("cache_hit_rate") is not None:
                    a["cache_rate_sum"] += tel["cache_hit_rate"]
                    a["cache_rate_n"] += 1
    if not seen:
        return {"available": False, "note": "no turn of this run carries telemetry (run before P0-003)"}
    parts = ("router_model_s", "writer_model_s", "tool_s", "check_s", "engine_other_s")
    out = {}
    for fam, a in sorted(acc.items()):
        n = a["turns"] or 1
        out[fam] = {"turns": int(a["turns"]), "seconds_per_turn": round(a["total_s"] / n, 3), **{k: round(a[k] / n, 3) for k in parts}, "overhead_s": round(a["overhead_s"] / n, 3),
                    "dominant": max(parts, key=lambda k: a[k]), "share": round(max(a[k] for k in parts) / a["total_s"], 2) if a["total_s"] else None, "model_calls_per_turn": round(a["model_calls"] / n, 2),
                    "prefill_tokens_per_turn": round(a["prefill_tokens"] / n, 1), "generation_tokens_per_turn": round(a["generation_tokens"] / n, 1), "rss_mb_max": a.get("rss_mb_max") or None,
                    "cache_hit_rate": round(a["cache_rate_sum"] / a["cache_rate_n"], 3) if a["cache_rate_n"] else None}
    return {"available": True, "speed": speed(seen), "per_family": out}


def _independence(case_ids: list[str]) -> dict:
    """How many cases of this run stand on independent acceptance data (tools/protect_guard.py): a pass rate on consumed, published or developer-written data is a regression result, never an acceptance."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import protect_guard

    return protect_guard.independence(case_ids)


def compare(a: dict, b: dict) -> dict:
    """Two summaries of the same suite: which cases got fixed, which got worse, per family."""
    fa, fb = {f["id"] for f in a["failures"]}, {f["id"] for f in b["failures"]}
    fam = {k: [b["per_family"].get(k, [0, 0])[0] - v[0], b["per_family"].get(k, [0, 0])[1]] for k, v in a["per_family"].items() if b["per_family"].get(k, [0, 0])[0] != v[0]}
    return {"fixed": sorted(fa - fb), "worse": sorted(fb - fa), "ok_a": a["ok"], "ok_b": b["ok"], "per_family_delta": fam, "critical_a": a["critical"], "critical_b": b["critical"]}


def tickets(summary: dict, run: dict) -> str:
    """One text per family with failures: the cases, the cause the trace names, the next step. Written for a person; nothing here changes code."""
    if not summary["failures"]:
        return f"Keine offenen Fehler in Lauf {run.get('run_id', '?')} ({run.get('suite', '?')}).\n"
    out = [f"# Folgeaufgaben aus Lauf {run.get('run_id', '?')} ({run.get('suite', '?')}, {run.get('file', '?')}, Commit {str(run.get('commit', ''))[:9]}, parts={run.get('parts')}, context={run.get('context')}, shard={run.get('shard') or '-'})\n"]
    by: dict[str, list[dict]] = defaultdict(list)
    for f in summary["failures"]:
        by[f["family"]].append(f)
    for fam, rows in sorted(by.items(), key=lambda kv: -len(kv[1])):
        comp = Counter(r["component"] for r in rows).most_common(1)[0][0]
        out.append(f"## {clean(fam, 40)}: {len(rows)} Fälle, überwiegend Komponente {comp}\n")
        for r in rows[:6]:
            out.append(f"- {clean(r['id'], 20)}: „{clean(r['utterance'], 160)}“ → {clean(r['status'], 30)}; {clean(r['why'], 160)}")
        out.append("- Nächster Schritt: Ursache im Rundenprotokoll bestimmen (model_decision gegen resolved_by_code), allgemein beheben, Regressionstest ergänzen; kein Wortlaut-Eintrag.\n")
    return "\n".join(out)


def _families_from_files(paths: list[Path]) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in paths:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for c in data if isinstance(data, list) else data.get("cases", []):
            if isinstance(c, dict) and c.get("id") and c.get("family"):
                out[c["id"]] = c["family"]
    return out


def evaluate_dir(directory: Path, families: dict[str, str] | None = None) -> list[dict]:
    res = []
    for f in sorted(directory.rglob("cases-*.json")):
        if f.is_symlink() or not f.is_file() or f.stat().st_size > MAX_BYTES:
            res.append({"run": {"file": safe_name(f.name)}, "defects": ["Datei übersprungen: Verknüpfung, keine Datei oder zu groß"], "summary": None})
            continue
        name = f.name.removeprefix("cases-").removesuffix(".json")
        suite = name.split("-", 1)[0]
        meta_file = next(iter(sorted(f.parent.glob("run-meta-*.json"))), None)
        run = {"suite": suite, "file": name.split("-", 1)[-1]}
        vm = re.search(r"\.gguf\.([A-Za-z0-9_]{1,12})$", name)
        variant = vm.group(1) if vm else ""  # a run with several variants on one machine (ab_run.py): the variant is part of the name
        if meta_file and not meta_file.is_symlink() and meta_file.stat().st_size < 100_000:
            try:
                loaded = json.loads(meta_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    run = {k: (v if isinstance(v, bool) else clean(v, 120)) for k, v in loaded.items() if k in ("variant", "file", "suite", "seed", "server_flags", "parts", "context", "shard", "commit", "run_id", "run_attempt", "ref")}
            except ValueError:
                pass
        if variant:
            run["variant"] = variant
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            res.append({"run": run, "defects": [f"nicht lesbar: {e}"], "summary": None})
            continue
        expected = None
        if run.get("shard") and EXPECTED_CASES.get(suite):
            i, k = (int(x) for x in str(run["shard"]).split("/"))
            expected = len(range(i, EXPECTED_CASES[suite], k))
        defects = validate(doc, suite, expected)
        res.append({"run": run, "defects": defects, "summary": summarize(doc, families) if isinstance(doc, dict) and doc else None})
    return res


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout


def collect(run_ids: list[str], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    families = _families_from_files(sorted((ROOT / "research" / "acceptance" / "external").glob("author_*.json")))
    for rid in run_ids:
        info = json.loads(_gh("api", f"repos/{{owner}}/{{repo}}/actions/runs/{rid}"))
        if info.get("status") != "completed":
            print(f"{rid}: noch nicht beendet", file=sys.stderr)
            continue
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["gh", "run", "download", rid, "-D", tmp], capture_output=True, text=True)
            for r in evaluate_dir(Path(tmp), families):
                r["run"].setdefault("commit", info.get("head_sha", ""))
                r["run"].setdefault("run_id", rid)
                target = out_dir / f"{safe_name(rid)}_{safe_name(r['run'].get('suite'))}_{safe_name(str(r['run'].get('file', '')).split('-imatrix')[0])}{('_' + safe_name(r['run']['variant'])) if r['run'].get('variant') else ''}.json"
                target.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                (target.with_suffix(".md")).write_text(tickets(r["summary"], r["run"]) if r["summary"] else "Keine auswertbare Ergebnisdatei.\n", encoding="utf-8")
                written.append(target)
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("meta")
    for k in ("file", "suite", "seed", "flags", "parts", "out", "shard", "context", "claim"):
        m.add_argument(f"--{k}", default="")
    e = sub.add_parser("evaluate")
    e.add_argument("--dir", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--tickets", default="")
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    k = sub.add_parser("collect")
    k.add_argument("runs", nargs="+")
    k.add_argument("--out-dir", default=str(ROOT / "research" / "results" / "office"))
    a = ap.parse_args(argv)
    if a.cmd == "meta":
        Path(a.out).write_text(json.dumps(meta(a.file, a.suite, a.seed, a.flags, a.parts, shard=a.shard, context=a.context, claim=a.claim), ensure_ascii=False) + "\n", encoding="utf-8")
        return 0
    if a.cmd == "evaluate":
        fams = _families_from_files(sorted((ROOT / "research" / "acceptance" / "external").glob("author_*.json")))
        res = evaluate_dir(Path(a.dir), fams)
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        text = "\n".join(tickets(r["summary"], r["run"]) for r in res if r["summary"])
        if a.tickets:
            Path(a.tickets).write_text(text, encoding="utf-8")
        for r in res:
            s = r["summary"]
            print(clean(f"{r['run'].get('suite')} {r['run'].get('file')}: " + (f"{s['ok']}/{s['cases']} kritisch {sum(s['critical'].values())}, unabhängige Fälle {s['independence']['independent']}/{s['independence']['of']}" if s else "nicht auswertbar") + (f" DEFEKTE {r['defects'][:3]}" if r["defects"] else ""), 600))
        return 1 if any(r["defects"] or r["summary"] is None for r in res) else 0
    if a.cmd == "compare":
        sa, sb = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (a.a, a.b))
        pick = lambda d: (d[0] if isinstance(d, list) else d)["summary"]  # noqa: E731
        print(json.dumps(compare(pick(sa), pick(sb)), ensure_ascii=False, indent=1))
        return 0
    for p in collect(a.runs, Path(a.out_dir)):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
