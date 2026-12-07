#!/usr/bin/env python3
"""Upstream triage: scores the findings of tools/upstream_scout.py for their value to Vyvy, separates what a source really is, and turns the few that matter into tickets.

Evidence level (never mixed up): report (issue), hypothesis (issue that proposes a cause), proposed_fix (open pull request), merged (merged pull request), release, and `verified`
only when a Vyvy measurement of our own exists (recorded in research/upstream/tickets.json). Foreign benchmark numbers are never copied as Vyvy figures. A foreign report does not
say that Vyvy is affected: every ticket names the reproduction that has to show it. Foreign text is untrusted data: only a short excerpt goes into a ticket, mentions are defused,
instruction-like text is flagged and never followed.

A finding becomes a ticket only if (1) its score reaches the threshold, (2) a concrete next step follows from the rules, (3) it is not yet a ticket (dedup by upstream id), and
(4) fewer than `max_open` tickets are open. Tickets are created through the owner command of the repository, not by a direct API call.

    python tools/upstream_triage.py score [--min 6] [--top 25]
    python tools/upstream_triage.py tickets [--create] [--max-new 3] [--min 8]
    python tools/upstream_triage.py report
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
UP = ROOT / "research" / "upstream"
OUTBOX = UP / "outbox"
OUR_REVISIONS = {"fork": "ba8becbe83fc7026ead9775f9f9696b576f64417", "upstream": "8387d233a5c1024f236c53ce6d9dea8087deb535", "ik_llama": "c1ff7dc1a9967d4d3750ed4b7225dc21054e715d"}

DIMENSIONS: dict[str, tuple[str, int]] = {
    "qwen35": (r"qwen ?3\.?[56]|qwen35|gated.?delta|deltanet|\bgdn\b|hybrid|imrope|recurrent", 3),
    "cpu": (r"\bcpu\b|avx|vnni|\bamx\b|neon|llamafile|tinyblas|x86", 2),
    "lowbit": (r"\bq[2-6]_k|\biq[1-4]|ternary|1\.58|low.?bit|lookup table|\blut\b|t-mac|\bpq2", 2),
    "speed": (r"tok/s|t/s|tokens per second|throughput|slower|faster|regression|speed ?up|performance", 2),
    "ttft": (r"ttft|time to first|prefill|re-?prefill|prompt processing|reprocess|re-?evaluat", 3),
    "context": (r"context|kv.?cache|cache.?reuse|checkpoint|rope|yarn|swa|long.?context", 2),
    "ram": (r"\boom\b|out of memory|\brss\b|peak memory|memory (usage|leak|growth)|ram usage|mmap", 2),
    "stability": (r"crash|segfault|deadlock|\bhang|assert|\bnan\b|corrupt", 2),
    "german": (r"german|deutsch|umlaut", 2),
    "tool": (r"tool.?call|function.?call|json.?schema|grammar|chat.?template|jinja|llguidance|structured output", 3),
    "docs": (r"\bpdf\b|docx|\bocr\b|table|layout|document", 2),
    "audio": (r"whisper|\basr\b|speech|\bvad\b|transcri", 2),
    "vision": (r"mmproj|vision|multimodal|mtmd|image encoder", 2),
    "rag": (r"embedding|rerank|retriev", 1),
    "security": (r"\bcve-|vulnerab|security|overflow|injection|\brce\b|out-of-bounds|use-after-free|ghsa|untrusted", 4),
    "spec": (r"\bmtp\b|speculative|draft model|eagle|ngram", 2),
}
CLASS_PATTERNS = {  # error classes of research/upstream/failure_kb.json: a find that matches one inherits its status; a find that matches none but is about tools, cache, parsing or tenants is a candidate for a NEW class
    "FC-001": r"tool.?call[^\n]{0,80}(think|reasoning)|<think>[^\n]{0,80}tool|tool.?call[^\n]{0,40}\bxml\b",
    "FC-002": r"literal[^\n]{0,60}(tag|markup|text)|<[a-z_]+=|streamed? tool|parser[^\n]{0,40}(corrupt|drop|mangle|swallow)",
    "FC-003": r"tool_choice|required[^\n]{0,30}tool",
    "FC-004": r"optional param|grammar[^\n]{0,60}(limit|repetition|large|slow)|parallel[^\n]{0,10}tool",
    "FC-005": r"prefix.?cache|re-?process|re-?prefill|cache[^\n]{0,30}(invalid|miss)|whitespace[^\n]{0,60}(cache|template)",
    "FC-006": r"reshuffle|argument order|param[^\n]{0,20}order",
}
CANDIDATE_CLASS = re.compile(r"tool.?call|function.?call|chat.?template|grammar|json.?schema|tenant|permission|prompt.?injection|cache[^\n]{0,20}(stale|leak)|stale (index|cache)", re.I)
GPU_ONLY = re.compile(r"\b(cuda|metal|vulkan|rocm|hip|sycl|opencl|mps|tensor.?split|rtx|nvidia|blackwell)\b", re.I)
CPU_WORD = re.compile(r"\bcpu\b|avx|x86|arm64|neon", re.I)

NEXT_STEP = {
    "ttft": ("cache_repro", "tools/cache_repro.py: Folgeanfragen mit Qwen3.5-4B auf der CPU messen (Anteil aus dem Cache bedient)"),
    "context": ("cache_repro", "tools/cache_repro.py und Kontextmessung (context-bench.yml) gegen die gepinnten Revisionen"),
    "spec": ("spec_matrix", "tools/spec_matrix.py: Variante gegen die eigene Basis messen (nur ausgegebene Token zählen)"),
    "speed": ("runtime_compare", "runtime-compare.yml: gepinnte Revisionen gegeneinander, fünf Wiederholungen"),
    "cpu": ("runtime_compare", "runtime-compare.yml: gepinnte Revisionen gegeneinander, fünf Wiederholungen"),
    "lowbit": ("quant_gate", "quantize.yml: Variante gegen die F16-Referenz mit dem festen Tor (KLD, Top-Token, BPC)"),
    "ram": ("memory_probe", "Spitzenspeicher mit tools/audio_bench.py, vision_bench.py bzw. context-bench.yml messen"),
    "docs": ("docs_probe", "Dokumentadapter: Spitzenspeicher und Zeit je Seite an synthetischen PDFs messen"),
    "audio": ("audio_probe", "audio-bench.yml: Wortfehlerrate, Echtzeitfaktor, Speicher"),
    "vision": ("vision_probe", "vision-bench.yml: Feldtreffer, Zeit, Speicher mit Bildtoken-Grenze"),
    "tool": ("acceptance", "acceptance.yml: Entwicklungssatz, danach Werkzeugargument-Prüfung"),
    "security": ("security_review", "Betroffenheit prüfen: Eingabepfad (Datei oder Netz), gepinnte Revision, Abhilfe (Torprüfung vor dem Decoder, Prozessgrenze) oder Aktualisierung"),
    "stability": ("stability_probe", "Absturz oder Hänger mit den gepinnten Revisionen reproduzieren"),
}
COMPONENT = {"audio": "vyvy_core/audio_guard.py, Audiopfad", "docs": "vyvy_core/inputs.py (Dokumentadapter)", "vision": "Bildpfad", "ttft": "vyvy_core/context.py, vyvy_core/llm.py", "context": "vyvy_core/context.py, Runtime", "spec": "Runtime (Beschleunigung)", "speed": "Runtime (Kerne)", "cpu": "Runtime (Kerne)",
             "lowbit": "Quantisierung (tools/quant_gate.py)", "ram": "vyvy_core/hardware.py (Speicherbudget)", 
             "tool": "vyvy_core/router.py, vyvy_core/tools.py", "security": "vyvy_core/auth.py, Runtime", "stability": "Runtime"}
LABELS = {"ttft": ["performance", "context"], "context": ["context"], "spec": ["performance"], "speed": ["performance"], "cpu": ["performance"], "lowbit": ["quantization"], "ram": ["performance"],
          "docs": ["multimodal"], "audio": ["multimodal"], "vision": ["multimodal"], "tool": ["quality"], "security": ["security"], "stability": ["regression"]}
MEDIA_REPOS = {"ggml-org/whisper.cpp", "docling-project/docling", "docling-project/docling.rs"}
PINS = {"ggml-org/whisper.cpp": "whisper.cpp 86c489069", "docling-project/docling": "keine eingebunden", "docling-project/docling.rs": "keine eingebunden"}
STEP_ORDER = ["security", "stability", "ttft", "context", "spec", "lowbit", "ram", "speed", "cpu", "docs", "audio", "vision", "tool"]


def evidence_level(item: dict, verified: set[str] = frozenset()) -> str:
    if item["id"] in verified:
        return "verified"
    if item["kind"] == "release":
        return "release"
    if item["kind"] == "pr":
        return "merged" if item["merged"] else ("proposed_fix" if item["state"] == "open" else "closed_unmerged")
    return "hypothesis" if re.search(r"root cause|caused by|the cause|proposed fix|fix:", item["body"], re.I) else "report"


ARCHIVED = re.compile(r"qwen ?4|qwen4exp|granite|\bling\b|micromoe", re.I)
OTHER_MODEL = re.compile(r"deepseek|\bdsv4|gemma|glm|kimi|minimax|gpt-oss|nemotron|mistral|llama ?[34]|phi-?[34]|hexagon|\bnpu\b", re.I)
BOILERPLATE = re.compile(r"### (Operating systems|GGML backends|Name and Version|Prerequisites)\n.*?(?=\n### |\Z)", re.S)


def score(item: dict, focus: list[str] | None = None) -> dict:
    """A dimension counts fully when the title names it or the body names it at least twice; a single mention in the body counts half. Issue-template boilerplate is ignored."""
    title = item["title"].lower()
    body = BOILERPLATE.sub("", item["body"]).lower() + " " + " ".join(item["labels"]).lower()
    dims: dict[str, float] = {}
    for k, (rx, w) in DIMENSIONS.items():
        if re.search(rx, title, re.I):
            dims[k] = w
        else:
            n = len(re.findall(rx, body, re.I))
            if n >= 2:
                dims[k] = w
            elif n == 1:
                dims[k] = w / 2
    s = sum(dims.values())
    text = title + " " + body
    gpu_only = bool(GPU_ONLY.search(text)) and not CPU_WORD.search(text)
    if gpu_only:
        s -= 5
    if dims.get("qwen35", 0) >= 3 and any(dims.get(x, 0) >= 2 for x in ("cpu", "speed", "ttft", "context")):
        s += 2
    if item["kind"] == "pr" and item["merged"]:
        s += 1
    if item["kind"] == "release":
        s -= 6
    if ARCHIVED.search(title):
        s -= 8
    if OTHER_MODEL.search(title) and "qwen" not in title:
        s -= 6
    if item.get("pinned"):
        s += 4
    if focus:
        s += min(2, sum(1 for f in focus if f in text))
    return {"score": round(s, 1), "dimensions": sorted(k for k, v in dims.items() if v >= 1.5), "gpu_only": gpu_only, "archived_model": bool(ARCHIVED.search(title))}


def failure_class(item: dict, kb: dict | None = None) -> dict:
    """Which error class of the Failure KB a find belongs to (and what is already known about it), or whether it may start a new one."""
    text = f"{item['title']}\n{BOILERPLATE.sub('', item['body'])}".lower()
    ids = [c for c, rx in CLASS_PATTERNS.items() if re.search(rx, text, re.I)]
    states = {c["id"]: c["status"] for c in (kb or {}).get("classes", [])}
    return {"classes": ids, "known_status": {i: states.get(i, "unbekannt") for i in ids}, "new_class_candidate": not ids and bool(CANDIDATE_CLASS.search(text))}


def next_step(dims: list[str], repo: str = "") -> tuple[str, str] | None:
    for d in (["security", "audio", "vision", "docs", "ram"] if repo in MEDIA_REPOS else []) + STEP_ORDER:
        if d in dims and d in NEXT_STEP:
            return NEXT_STEP[d]
    return None


def affected_revisions(item: dict) -> list[str]:
    text = f"{item['title']}\n{item['body']}"
    found = sorted(set(re.findall(r"\bb\d{4,5}\b", text)) | set(re.findall(r"(?:commit|version:?)\s*[:=]?\s*\(?(?:build )?(\d{4,5})", text, re.I)))
    return found[:6]


def defuse(text: str, limit: int = 600) -> str:
    text = BOILERPLATE.sub("", text)
    t = re.sub(r"@([A-Za-z0-9_-]+)", r"`@\1`", text.replace("\r", ""))
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t[:limit].strip()


def triage(findings: list[dict], sources: dict, tickets: dict, *, min_score: int = 8, verified: set[str] = frozenset()) -> list[dict]:
    from vyvy_core import verify as V

    focus = {s["repo"]: s.get("focus", []) for s in sources["sources"]}
    licence = {s["repo"]: s.get("license", "unbekannt") for s in sources["sources"]}
    latest: dict[str, dict] = {}
    for f in findings:
        if f["id"] not in latest or f["updated_at"] > latest[f["id"]]["updated_at"]:
            latest[f["id"]] = f
    try:
        kb = json.loads((UP / "failure_kb.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kb = None
    out = []
    for f in latest.values():
        sc = score(f, focus.get(f["repo"]))
        fc = failure_class(f, kb)
        step = next_step(sc["dimensions"], f["repo"])
        out.append({**{k: f[k] for k in ("id", "repo", "kind", "title", "url", "state", "merged", "updated_at")}, **sc, "evidence": evidence_level(f, verified), "licence": licence.get(f["repo"], "unbekannt"),
                    "next_step": step, "failure_class": fc, "affected": affected_revisions(f), "injection_markers": V.injection_markers(f"{f['title']} {f['body']}"), "excerpt": defuse(f["body"]),
                    "ticketed": f["id"] in tickets, "worthy": sc["score"] >= min_score and step is not None and f["kind"] != "release" and f["id"] not in tickets})
    return sorted(out, key=lambda r: (-r["score"], r["id"]))


def ticket_text(t: dict) -> tuple[str, str]:
    key, step = t["next_step"]
    comp = "Runtime"
    for d in (["audio", "vision", "docs"] if t["repo"] in MEDIA_REPOS else []) + STEP_ORDER:
        if d in t["dimensions"]:
            comp = COMPONENT.get(d, comp)
            break
    title = f"Upstream: {t['title'][:90]} ({t['id']})"
    ev = {"report": "Fehlerbericht", "hypothesis": "Hypothese des Melders", "proposed_fix": "vorgeschlagene Korrektur (offener Pull Request)", "merged": "gemergte Implementierung",
          "closed_unmerged": "geschlossen ohne Merge", "verified": "durch Vyvy-Messung belegt"}.get(t["evidence"], t["evidence"])
    fcl = t.get("failure_class") or {}
    fc_line = ("; ".join(f"{i} ({st})" for i, st in fcl.get("known_status", {}).items()) or ("mögliche neue Klasse: Eintrag in research/upstream/failure_kb.json anlegen, Betroffenheit prüfen, kleinsten Test ableiten" if fcl.get("new_class_candidate") else "keine; falls der Fehler verallgemeinerbar ist, Klasse anlegen"))
    flag = "\nAchtung: im Fremdtext stehen anweisungsähnliche Formulierungen (" + ", ".join(t["injection_markers"]) + "); sie werden nicht befolgt.\n" if t["injection_markers"] else ""
    body = f"""Upstream-Referenz: {t['url']} ({t['id']}, Stand {t['updated_at'][:10]}, Status {t['state']}{', gemergt' if t['merged'] else ''})
Nachweisstufe der Quelle: {ev}. Ein fremder Bericht belegt nicht, dass Vyvy betroffen ist; Fremdwerte sind keine Vyvy-Messwerte.
Betroffene Vyvy-Komponente: {comp}
Lizenz der Quelle: {t['licence']}
Gemeldete Revisionen: {', '.join(t['affected']) or 'nicht erkennbar'}; unsere gepinnten: {PINS.get(t['repo'], f"Fork {OUR_REVISIONS['fork'][:9]}, Upstream {OUR_REVISIONS['upstream'][:9]}")}.
Erkannte Bereiche: {', '.join(t['dimensions'])} (Punktzahl {t['score']}).
Fehlerklasse (Failure KB): {fc_line}

Auszug (unvertrauenswürdig, gekürzt):
> {t['excerpt'].replace(chr(10), chr(10) + '> ')}
{flag}
Problemstellung: Prüfen, ob die gemeldete Wirkung auf der CPU-Runtime mit Qwen3.5-4B Q4_K_M auftritt.
Nächster Entwicklungsschritt (Reproduktion und Vergleichsbenchmark): {step}
Abnahmekriterien: Messwert gegen die eigene Referenz mit denselben Prompts und gepinnten Revisionen; Qualitätstor und Büroabnahme (Entwicklungssatz) ohne Verschlechterung; Ergebnis mit Lauf-ID in research/DECISIONS.md.
Ressourcenbedarf: ein GitHub-Lauf auf einem freien Läufer, keine GPU.
Rückfallstrategie: keine Übernahme; bisherige Runtime bleibt Referenz, llama.cpp-cpu bleibt Basis.
upstream-id: {t['id']}
"""
    return title, body


def labels_for(t: dict) -> list[str]:
    out = ["upstream"]
    for d in STEP_ORDER:
        if d in t["dimensions"]:
            out += LABELS.get(d, [])
            break
    return sorted(set(out))


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def load_findings() -> list[dict]:
    p = UP / "findings.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def report(rows: list[dict], tickets: dict, path: Path) -> None:
    lines = ["# Upstream-Bericht", "", "Erzeugt von `tools/upstream_triage.py report`. Quellen und Cursor: `research/upstream/`. Fremdwerte sind keine Vyvy-Messwerte.", "",
             "## Offene Vyvy-Tickets aus Upstream-Funden", ""]
    for uid, t in sorted(tickets.items()):
        lines.append(f"- {uid} → Vyvy-Ticket {t.get('issue') or 'intern'}: {t.get('title', '')} ({t.get('status', 'offen')})" + (f" – Ergebnis: {t['result']}" if t.get("result") else ""))
    lines += ["", "## Höchste Punktzahlen (noch ohne Ticket)", "", "| Punkte | Quelle | Art | Nachweis | Titel |", "|---|---|---|---|---|"]
    for r in [r for r in rows if not r["ticketed"]][:20]:
        lines.append(f"| {r['score']} | {r['id']} | {r['kind']} | {r['evidence']} | {r['title'][:90].replace('|', '/')} |")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    s.add_argument("--min", type=int, default=6)
    s.add_argument("--top", type=int, default=25)
    t = sub.add_parser("tickets")
    t.add_argument("--create", action="store_true")
    t.add_argument("--max-new", type=int, default=3)
    t.add_argument("--max-open", type=int, default=8)
    t.add_argument("--min", type=int, default=8)
    t.add_argument("--ids", default="", help="comma separated upstream ids to ticket regardless of the score threshold (still deduplicated and capped)")
    g = sub.add_parser("register", help="record the outcome for an upstream id in the internal queue (no GitHub issue)")
    g.add_argument("--id", required=True)
    g.add_argument("--status", required=True, choices=["offen", "nicht betroffen", "behoben vor unserer Revision", "nicht reproduziert", "reproduziert", "verifiziert", "geschlossen"])
    g.add_argument("--result", required=True)
    g.add_argument("--duplicate-of", default="")
    g.add_argument("--issue", type=int, default=None, help="number of the ticket that the session created in the repository from the outbox file")
    sub.add_parser("report")
    ns = p.parse_args(argv)
    sources = load(UP / "sources.json", None)
    tickets = load(UP / "tickets.json", {})
    verified = {k for k, v in tickets.items() if v.get("status") == "verifiziert"}
    rows = triage(load_findings(), sources, tickets, min_score=getattr(ns, "min", 8), verified=verified) if ns.cmd != "register" else triage(load_findings(), sources, tickets, min_score=99)
    if ns.cmd == "score":
        for r in rows[: ns.top]:
            print(f"{r['score']:>3} {r['id']:<42} {r['kind']:<7} {r['evidence']:<13} {','.join(r['dimensions'])[:40]:<40} {r['title'][:70]}")
    elif ns.cmd == "tickets":
        open_n = sum(1 for v in tickets.values() if v.get("status") in (None, "offen"))
        made = 0
        wanted = {x for x in ns.ids.split(",") if x}
        for r in [r for r in rows if (r["id"] in wanted and not r["ticketed"] and r["next_step"]) or (not wanted and r["worthy"])]:
            if made >= ns.max_new or open_n + made >= ns.max_open:
                break
            title, body = ticket_text(r)
            if ns.create:
                OUTBOX.mkdir(parents=True, exist_ok=True)
                fname = OUTBOX / (re.sub(r"[^A-Za-z0-9]+", "-", r["id"]).strip("-") + ".md")
                fname.write_text(body + "Labels (vorgesehen): " + ", ".join(labels_for(r)) + "\n", encoding="utf-8")
                tickets[r["id"]] = {"issue": None, "title": title, "status": "offen", "labels": labels_for(r), "next_step": r["next_step"][0], "body_file": str(fname.relative_to(ROOT))}
                print(json.dumps({"id": r["id"], "title": title, "body_file": str(fname.relative_to(ROOT))}, ensure_ascii=False))
            else:
                print(f"--- {title}\n{body}\n")
            made += 1
        if ns.create:
            (UP / "tickets.json").write_text(json.dumps(tickets, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(json.dumps({"created" if ns.create else "would_create": made, "open_before": open_n, "max_open": ns.max_open}))
    elif ns.cmd == "register":
        entry = tickets.setdefault(ns.id, {"issue": None, "title": next((r["title"] for r in rows if r["id"] == ns.id), ns.id)})
        entry.update({"status": ns.status, "result": ns.result})
        if ns.issue:
            entry["issue"] = ns.issue
        if ns.duplicate_of:
            entry["duplicate_of"] = ns.duplicate_of
        (UP / "tickets.json").write_text(json.dumps(tickets, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(json.dumps({ns.id: entry}, ensure_ascii=False))
    else:
        report(rows, tickets, ROOT / "research" / "reports" / "UPSTREAM.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
