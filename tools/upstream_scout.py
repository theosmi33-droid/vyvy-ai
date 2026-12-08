#!/usr/bin/env python3
"""Upstream Scout: reads issues, pull requests and releases of the watched open-source projects through the official GitHub REST interface (via the authorised client), keeps
persistent cursors and ETags, deduplicates, and appends normalised findings to research/upstream/findings.jsonl. It decides nothing: tools/upstream_triage.py scores findings.

Rules: foreign text is untrusted data. Titles and bodies are stored cut and sanitised, never executed, never followed. Conditional requests (If-None-Match) cost no rate limit when the
answer is 304. The run stops early when fewer than `reserve` requests are left or a rate-limit answer arrives (backoff stored in the state). A source is read at most every
`min_interval_hours`, unless --force. Only GET requests; nothing here writes to a foreign repository.

    python tools/upstream_scout.py run [--force] [--only owner/repo] [--dry-run]
    python tools/upstream_scout.py backfill [--max-requests 400] [--only owner/repo]      historical import: ALL issues and pull requests (state=all) page by page with a persistent cursor per repository,
                                                                                         all releases, published security advisories; stops at the budget, continues where it stopped
    python tools/upstream_scout.py coverage                                               what was captured, what not, what failed: research/reports/UPSTREAM_COVERAGE.{md,json}

Capture is COMPLETE, relevance is DOWNSTREAM (P1-006): research/upstream/index/<owner>__<repo>.jsonl holds one metadata row of EVERY issue and pull request (id, number, kind, state, merged, dates, labels,
comment count, title cut to 160 characters; no body, no author, no comments); research/upstream/history/<owner>__<repo>.jsonl keeps a short excerpt only for items that the relevance rule selects, plus
releases and advisories. `select` applies the CURRENT rule to the index (strong, weak, other) without a new import. No personal data beyond what GitHub shows as public. Completeness is claimed only for
what the cursor proves. GitHub's search returns at most 1000 results: this reader never uses search for capture (only for the total count), it walks the list interface with a cursor.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UP = ROOT / "research" / "upstream"
BODY_MAX = 2500
MAX_PAGES = 3
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitise(text: str | None, limit: int = BODY_MAX) -> str:
    return CONTROL.sub("", text or "")[:limit]


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_response(raw: str) -> tuple[int, dict, object]:
    """Splits `--include` output into status, lower-case headers and parsed JSON (None when there is no body or it is no JSON)."""
    sep = "\r\n\r\n" if "\r\n\r\n" in raw else "\n\n"
    head, _, body = raw.partition(sep)
    lines = head.splitlines()
    status = int(lines[0].split()[1]) if lines and lines[0].startswith("HTTP") else 0
    headers = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:])}
    data: object = None
    if body.strip():
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            data = None
    return status, headers, data


class GhClient:
    """GET requests through the authorised `gh` client. 304 means unchanged."""

    def __init__(self) -> None:
        self.remaining: int | None = None
        self.reset: int | None = None
        self.calls = 0

    def get(self, path: str, etag: str | None = None) -> tuple[int, dict, object]:
        cmd = ["gh", "api", "--include", "-H", "Accept: application/vnd.github+json", "-H", "X-GitHub-Api-Version: 2022-11-28"]
        if etag:
            cmd += ["-H", f"If-None-Match: {etag}"]
        p = subprocess.run([*cmd, path], capture_output=True, text=True, timeout=120)
        self.calls += 1
        status, headers, data = parse_response(p.stdout)
        if "x-ratelimit-remaining" in headers:
            self.remaining = int(headers["x-ratelimit-remaining"])
            self.reset = int(headers.get("x-ratelimit-reset", "0") or 0)
        return status, headers, data


def normalise_item(repo: str, kind: str, raw: dict) -> dict:
    """kind: issues | pulls | releases. Stable id for deduplication: repo#number (release: repo@tag)."""
    if kind == "releases":
        return {"id": f"{repo}@{raw.get('tag_name')}", "repo": repo, "kind": "release", "number": None, "title": sanitise(raw.get("name") or raw.get("tag_name"), 200), "url": raw.get("html_url"),
                "state": "prerelease" if raw.get("prerelease") else "released", "merged": False, "created_at": raw.get("created_at"), "updated_at": raw.get("published_at") or raw.get("created_at"),
                "labels": [], "comments": 0, "body": sanitise(raw.get("body"))}
    is_pr = kind == "pulls" or "pull_request" in raw
    n = raw.get("number")
    return {"id": f"{repo}#{n}", "repo": repo, "kind": "pr" if is_pr else "issue", "number": n, "title": sanitise(raw.get("title"), 300), "url": raw.get("html_url"), "state": raw.get("state"),
            "merged": bool(raw.get("merged_at") or (raw.get("pull_request") or {}).get("merged_at")), "created_at": raw.get("created_at"), "updated_at": raw.get("updated_at"),
            "labels": [str(lb.get("name", "")) for lb in raw.get("labels", []) if isinstance(lb, dict)][:12], "comments": raw.get("comments", 0), "body": sanitise(raw.get("body")),
            "author_association": raw.get("author_association")}


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def append_findings(path: Path, items: list[dict]) -> int:
    seen = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                r = json.loads(line)
                seen.add((r["id"], r["updated_at"]))
    fresh, keys = [], set()
    for i in items:
        k = (i["id"], i["updated_at"])
        if k not in seen and k not in keys:
            keys.add(k)
            fresh.append(i)
    if fresh:
        with path.open("a", encoding="utf-8") as f:
            for i in fresh:
                f.write(json.dumps(i, ensure_ascii=False) + "\n")
    return len(fresh)


def scout(sources: dict, state: dict, gh, *, force: bool = False, only: str | None = None, reserve: int = 100, clock=now) -> tuple[list[dict], dict]:
    d = sources["defaults"]
    out: list[dict] = []
    log: dict = {"read": [], "skipped": [], "stopped": None}
    st = state.setdefault("sources", {})
    if (state.get("backoff_until") or "") > iso(clock()):
        log["stopped"] = f"backoff until {state['backoff_until']}"
        return out, log
    for src in sources["sources"]:
        repo = src["repo"]
        if only and repo != only:
            continue
        if src.get("status") == "parked" and not only:
            log["skipped"].append((repo, "parked"))
            continue
        s = st.setdefault(repo, {"last_run": None, "etags": {}, "since": None})
        if not force and s["last_run"] and clock() - dt.datetime.fromisoformat(s["last_run"].replace("Z", "+00:00")) < dt.timedelta(hours=d["min_interval_hours"]):
            log["skipped"].append((repo, "interval"))
            continue
        since = s["since"] or iso(clock() - dt.timedelta(days=d["since_days"]))
        newest = since
        for kind in src["watch"]:
            if gh.remaining is not None and gh.remaining < reserve:
                log["stopped"] = f"rate limit reserve reached ({gh.remaining} left)"
                return out, log
            if kind == "releases":
                path = f"repos/{repo}/releases?per_page=10"
            else:
                path = f"repos/{repo}/{'issues' if kind == 'issues' else 'pulls'}?state=all&sort=updated&direction=desc&per_page={min(50, d['max_items_per_run'])}" + (f"&since={since}" if kind == "issues" else "")
            key = path  # an ETag is valid for exactly this URL, including the cursor
            status, headers, data = gh.get(path, s["etags"].get(key))
            if status in (403, 429) and gh.remaining == 0:
                state["backoff_until"] = iso(dt.datetime.fromtimestamp(gh.reset or time.time() + 3600, dt.timezone.utc))
                log["stopped"] = f"rate limited, backoff until {state['backoff_until']}"
                return out, log
            if status == 304:
                log["read"].append((repo, kind, "unchanged"))
                continue
            if status != 200 or not isinstance(data, list):
                log["read"].append((repo, kind, f"status {status}"))
                continue
            if headers.get("etag"):
                s["etags"][key] = headers["etag"]
            rows = [r for r in data if (r.get("updated_at") or r.get("published_at") or "9") >= since] if kind == "pulls" else data
            per_page = min(50, d["max_items_per_run"])
            page = 1
            while kind != "releases" and len(data) == per_page and len(rows) == len(data) and page < MAX_PAGES and (gh.remaining is None or gh.remaining >= reserve):
                page += 1
                status, _, data = gh.get(f"{path}&page={page}")
                if status != 200 or not isinstance(data, list) or not data:
                    break
                more = [r for r in data if (r.get("updated_at") or "9") >= since] if kind == "pulls" else data
                rows += more
                if len(more) < len(data):
                    break
            for raw in rows:
                item = normalise_item(repo, kind, raw)
                out.append(item)
                newest = max(newest, item["updated_at"] or newest)
            log["read"].append((repo, kind, len(rows)))
        for kindname, number in src.get("pinned", []):
            status, _, raw = gh.get(f"repos/{repo}/{'issues' if kindname == 'issues' else 'pulls'}/{number}")
            if status == 200 and isinstance(raw, dict):
                item = normalise_item(repo, kindname, raw)
                item["pinned"] = True
                out.append(item)
            else:
                log["read"].append((repo, f"pinned {kindname}#{number}", f"status {status}"))
        s["last_run"] = iso(clock())
        s["since"] = newest
    return out, log


HISTORY = UP / "history"
INDEX = UP / "index"  # metadata of EVERY issue and pull request (complete capture); the relevance rules decide downstream what also gets an excerpt in HISTORY
FAILURE_WORDS = re.compile(r"(?i)\b(?:crash\w*|segfault\w*|regress\w*|wrong|incorrect\w*|hang\w*|freez\w*|leak\w*|overflow\w*|corrupt\w*|truncat\w*|hallucinat\w*|duplicat\w*|silent\w*|race\s+condition|deadlock\w*|data\s+loss|security|injection|cve-\d+|vulnerab\w*|exploit\w*|oom|out\s+of\s+memory|garbage|infinite|breaking)\b")  # strong words only: error, fail, memory, slow and perf are in a third of all titles
BUG_LABELS = {"bug", "regression", "crash", "security", "performance", "memory", "critical", "high priority", "data loss", "type: bug", "kind/bug", "bug report"}
EXCERPT = 300


def link_last_page(headers: dict) -> int | None:
    """The number of the last page from the Link header: with per_page=1 that is the number of items."""
    m = re.search(r'<[^>]*[?&]page=(\d+)[^>]*>;\s*rel="last"', headers.get("link", ""))
    return int(m.group(1)) if m else None


def relevance(item: dict, src: dict) -> list[str]:
    """Why an item is kept: a bug label, a failure word in the title, or a focus word of the source in title or excerpt together with a failure word. Empty list: counted only."""
    reasons = []
    labels = {lb.lower() for lb in item.get("labels", [])}
    if labels & BUG_LABELS:
        reasons.append("label")
    title = item.get("title", "")
    if FAILURE_WORDS.search(title):
        reasons.append("titel")
    focus = [f.lower() for f in src.get("focus", [])]
    text = (title + " " + item.get("body", "")).lower()
    if focus and any(f in text for f in focus) and FAILURE_WORDS.search(text):
        reasons.append("fokus")
    return reasons


def history_path(repo: str) -> Path:
    return HISTORY / (repo.replace("/", "__") + ".jsonl")


SECRETS = [re.compile(p) for p in (
    r"hf_[A-Za-z0-9]{16,}", r"gh[pousr]_[A-Za-z0-9]{16,}", r"github_pat_[A-Za-z0-9_]{20,}", r"sk-[A-Za-z0-9_-]{16,}", r"AKIA[0-9A-Z]{12,}", r"AIza[0-9A-Za-z_-]{20,}", r"xox[baprs]-[A-Za-z0-9-]{10,}",
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S{6,}",
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")]  # keys, tokens, private keys and e-mail addresses of foreign texts are never stored (push protection rejected a token-like string in an issue on 08.12.2026)


def scrub(text: str | None) -> str:
    out = text or ""
    for rx in SECRETS:
        out = rx.sub("[entfernt]", out)
    return out


def index_row(item: dict, reasons: list[str]) -> dict:
    """The metadata of one issue or pull request, whatever its content: no body, no author, no comments; the title is cut and scrubbed. Capture is complete; what counts as relevant is decided later."""
    out = {k: item.get(k) for k in ("id", "number", "kind", "state", "merged", "created_at", "updated_at", "labels", "comments")}
    out["closed_at"] = item.get("closed_at")
    out["title"] = scrub(item.get("title") or "")[:160]
    out["why"] = reasons
    return out


def lean(item: dict, reasons: list[str]) -> dict:
    out = {k: item.get(k) for k in ("id", "repo", "kind", "number", "title", "url", "state", "merged", "created_at", "updated_at", "labels", "comments")}
    out["title"] = scrub(out["title"])
    out["closed_at"] = item.get("closed_at")
    out["why"] = reasons
    out["excerpt"] = scrub((item.get("body") or ""))[:EXCERPT]
    return out


def backfill(sources: dict, state: dict, gh, *, max_requests: int = 400, reserve: int = 100, only: str | None = None, clock=now, store: Path | None = None, index_store: Path | None = None) -> dict:
    """One budgeted step of the historical import. Per repository and per stream (issues incl. pull requests, releases, advisories) a cursor says which page is next; a request budget and the rate-limit
    reserve stop the run; a rate-limit answer sets a backoff; a failed page is recorded and retried at the next run, never skipped silently."""
    index_store = index_store or (INDEX if store is None else store.with_name(store.name + "-index"))
    store = store or HISTORY
    store.mkdir(parents=True, exist_ok=True)
    index_store.mkdir(parents=True, exist_ok=True)
    hist = state.setdefault("history", {})
    report = {"requests": 0, "stopped": None, "pages": 0, "kept": 0, "counted": 0, "errors": []}
    if (state.get("backoff_until") or "") > iso(clock()):
        report["stopped"] = f"backoff until {state['backoff_until']}"
        return report

    def budget_left() -> bool:
        if report["requests"] >= max_requests:
            report["stopped"] = "request budget used"
            return False
        if gh.remaining is not None and gh.remaining < reserve:
            report["stopped"] = f"rate limit reserve reached ({gh.remaining} left)"
            return False
        return True

    def get(path: str, etag: str | None = None):
        report["requests"] += 1
        status, headers, data = gh.get(path, etag)
        if status in (403, 429) and gh.remaining == 0:
            state["backoff_until"] = iso(dt.datetime.fromtimestamp(gh.reset or time.time() + 3600, dt.timezone.utc))
            report["stopped"] = f"rate limited, backoff until {state['backoff_until']}"
        return status, headers, data

    for src in sources["sources"]:
        repo = src["repo"]
        if only and repo != only:
            continue
        if src.get("status") == "parked" and not only:
            continue
        if src.get("tracker", "github") != "github":
            continue
        h = hist.setdefault(repo, {})
        f = store / (repo.replace("/", "__") + ".jsonl")
        known = {json.loads(line)["id"] for line in f.read_text(encoding="utf-8").split("\n") if line.strip()} if f.exists() else set()
        fi = index_store / (repo.replace("/", "__") + ".jsonl")
        known_index = {json.loads(line)["id"] for line in fi.read_text(encoding="utf-8").split("\n") if line.strip()} if fi.exists() else set()
        # 1. issues and pull requests, oldest first, with the cursor of the Link header (the page number is capped at about 10,000 results by the host: HTTP 422)
        s = h.setdefault("issues", {})
        if s.get("mode") != "cursor" and s.get("done"):  # a repository that was read to the end by the page-number version stays complete
            s["mode"] = "cursor"
            s.setdefault("after", None)
            s.setdefault("total", None)
        if s.get("mode") != "cursor":  # an unfinished state of the page-number version: restart, the ids already stored are not stored twice
            s.clear()
            s.update({"mode": "cursor", "after": None, "next_page": 1, "done": False, "seen": 0, "kept": 0, "oldest": None, "newest": None, "total": None, "errors": [], "index": 1})
        if s.get("index") != 1:  # the first import kept only what its rules called relevant: read once more from the start so that EVERY item gets its metadata row (ids already in the history are not stored twice)
            s.update({"after": None, "next_page": 1, "done": False, "seen": 0, "kept": 0, "oldest": None, "newest": None, "errors": [], "index": 1, "total": None})  # the total is probed again: an earlier version stored wrong sums (1)
        if s["total"] is None or s["total"] < max(s["seen"], 2):  # a sum below what was already read is wrong: probe again
            if not budget_left():
                return report
            counts = 0
            for kind in ("issue", "pr"):
                status, headers, data = get(f"search/issues?q=repo:{repo}+type:{kind}&per_page=1")
                if report["stopped"] and report["stopped"].startswith("rate limited"):
                    return report
                if status == 200 and isinstance(data, dict) and isinstance(data.get("total_count"), int):
                    counts += data["total_count"]
                else:
                    counts = None
                    s["errors"] = (s["errors"] + [f"count {kind} status {status}"])[-5:]
                    break
            s["total"] = counts
        while not s["done"]:
            if not budget_left():
                return report
            status, headers, data = get(f"repos/{repo}/issues?state=all&sort=created&direction=asc&per_page=100" + (f"&after={s['after']}" if s["after"] else ""))
            if report["stopped"] and report["stopped"].startswith("rate limited"):
                return report
            if status != 200 or not isinstance(data, list):
                s["errors"] = (s["errors"] + [f"page {s['next_page']} status {status}"])[-5:]
                break  # retried at the next run
            report["pages"] += 1
            fresh, fresh_index = [], []
            for raw in data:
                item = normalise_item(repo, "issues", raw)
                item["closed_at"] = raw.get("closed_at")
                why = relevance(item, src)
                s["seen"] += 1
                s["oldest"] = min(filter(None, [s["oldest"], item["created_at"]]), default=item["created_at"])
                s["newest"] = max(filter(None, [s["newest"], item["created_at"]]), default=item["created_at"])
                if item["id"] not in known_index:
                    fresh_index.append(index_row(item, why))
                    known_index.add(item["id"])
                if why:
                    s["kept"] += 1
                    if item["id"] not in known:
                        fresh.append(lean(item, why))
                        known.add(item["id"])
                        report["kept"] += 1
                else:
                    report["counted"] += 1
            if fresh_index:
                with fi.open("a", encoding="utf-8") as fh:
                    for r in fresh_index:
                        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            if fresh:
                with f.open("a", encoding="utf-8") as fh:
                    for r in fresh:
                        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            s["next_page"] += 1
            nxt = re.search(r'[?&]after=([^&>]+)[^>]*>;\s*rel="next"', headers.get("link", ""))
            if nxt and data:
                s["after"] = nxt.group(1)
            else:
                s["done"] = True
        # 2. releases (all)
        r = h.setdefault("releases", {"next_page": 1, "done": False, "seen": 0, "errors": []})
        while not r["done"]:
            if not budget_left():
                return report
            status, headers, data = get(f"repos/{repo}/releases?per_page=100&page={r['next_page']}")
            if report["stopped"] and report["stopped"].startswith("rate limited"):
                return report
            if status != 200 or not isinstance(data, list):
                r["errors"] = (r["errors"] + [f"page {r['next_page']} status {status}"])[-5:]
                break
            with f.open("a", encoding="utf-8") as fh:
                for raw in data:
                    item = normalise_item(repo, "releases", raw)
                    if item["id"] not in known:
                        known.add(item["id"])
                        fh.write(json.dumps({**lean(item, ["release"]), "excerpt": scrub(item.get("body") or "")[:400]}, ensure_ascii=False) + "\n")
            r["seen"] += len(data)
            r["next_page"] += 1
            if len(data) < 100:
                r["done"] = True
        # 3. published security advisories (a 404 or 403 is recorded: not every repository exposes them)
        a = h.setdefault("advisories", {"done": False, "seen": 0, "errors": [], "status": None})
        if not a["done"]:
            if not budget_left():
                return report
            status, headers, data = get(f"repos/{repo}/security-advisories?per_page=100&state=published")
            if report["stopped"] and report["stopped"].startswith("rate limited"):
                return report
            a["status"] = status
            if status == 200 and isinstance(data, list):
                with f.open("a", encoding="utf-8") as fh:
                    for raw in data:
                        rid = f"{repo}!{raw.get('ghsa_id')}"
                        if rid not in known:
                            known.add(rid)
                            fh.write(json.dumps({"id": rid, "repo": repo, "kind": "advisory", "title": scrub(sanitise(raw.get("summary"), 200)), "url": raw.get("html_url"), "state": raw.get("state"), "severity": raw.get("severity"),
                                                 "cve": raw.get("cve_id"), "created_at": raw.get("published_at"), "updated_at": raw.get("updated_at"), "why": ["advisory"],
                                                 "affected": [{"package": (v.get("package") or {}).get("name"), "range": v.get("vulnerable_version_range"), "patched": v.get("patched_versions")} for v in raw.get("vulnerabilities", [])][:5]}, ensure_ascii=False) + "\n")
                a["seen"] = len(data)
                a["done"] = True
            elif status in (403, 404):
                a["errors"] = (a["errors"] + [f"status {status}: nicht abrufbar"])[-3:]
                a["done"] = True
            else:
                a["errors"] = (a["errors"] + [f"status {status}"])[-3:]
        h["updated_at"] = iso(clock())
    return report


WEAK_WORDS = re.compile(r"(?i)\b(?:slow\w*|speed\w*|performance|latency|memory|oom|context|token\w*|quant\w*|cache\w*|encod\w*|unicode|umlaut\w*|locale|german|deutsch\w*|table\w*|pdf|ocr|json|schema|grammar|timeout\w*|breaking|deprecat\w*|upgrade|migrat\w*)\b")


def tier(row: dict, src: dict | None = None) -> str:
    """Downstream relevance of an INDEXED item (the capture keeps all): `strong` (the rule of the capture: bug label, failure word in the title, focus word with a failure word), `weak` (a topic of the product:
    speed, memory, context, encoding, tables, documents, grammar, breaking changes, migration, in the title or a label), `other` (indexed, not selected). The rule can change without a new import."""
    if relevance({"labels": row.get("labels", []), "title": row.get("title", ""), "body": ""}, src or {}):
        return "strong"
    if WEAK_WORDS.search(row.get("title", "")) or any(WEAK_WORDS.search(lb) for lb in row.get("labels", [])):
        return "weak"
    return "other"


def select(index_dir: Path = INDEX, sources: dict | None = None) -> dict:
    """Per source: how many items are indexed and how they fall into the tiers of the CURRENT relevance rule."""
    focus = {x["repo"]: x for x in (sources or {"sources": []})["sources"]}
    out = {}
    for f in sorted(index_dir.glob("*.jsonl")) if index_dir.exists() else []:
        repo = f.stem.replace("__", "/", 1)
        counts = {"indexed": 0, "strong": 0, "weak": 0, "other": 0}
        for line in f.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                row = json.loads(line)
                counts["indexed"] += 1
                counts[tier(row, focus.get(repo))] += 1
        out[repo] = counts
    return out


def compact(directory: Path = HISTORY, sources: dict | None = None) -> dict:
    """Applies the current relevance rule to what is stored: a record whose title and excerpt no longer qualify is removed (the first import was too generous). Releases and advisories stay."""
    focus = {s["repo"]: s for s in (sources or {"sources": []})["sources"]}
    removed = kept = 0
    for f in sorted(directory.glob("*.jsonl")):
        rows = [json.loads(line) for line in f.read_text(encoding="utf-8").split("\n") if line.strip()]
        keep = []
        for r in rows:
            if r.get("kind") in ("release", "advisory") or relevance({"labels": r.get("labels", []), "title": r.get("title", ""), "body": r.get("excerpt", "")}, focus.get(r.get("repo"), {})):
                r = {**r, "excerpt": (r.get("excerpt") or "")[:EXCERPT if r.get("kind") != "release" else 400]}
                keep.append(r)
        removed += len(rows) - len(keep)
        kept += len(keep)
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), encoding="utf-8")
    return {"kept": kept, "removed": removed}


def coverage(sources: dict, state: dict, kb: dict | None = None) -> dict:
    """What the cursors prove, per repository. Never more: `captured_share` is seen / total from the probe; a repository without a probe has no share."""
    rows = []
    kb_refs: dict[str, int] = {}
    for c in (kb or {}).get("classes", []):
        for s in c.get("sources", []):
            kb_refs[s.get("project", "")] = kb_refs.get(s.get("project", ""), 0) + 1
    for src in sources["sources"]:
        repo = src["repo"]
        h = state.get("history", {}).get(repo, {})
        i = h.get("issues") or {}
        total = i.get("total")
        rows.append({"repo": repo, "license": src.get("license"), "tracker": src.get("tracker", "github"), "status": src.get("status", "active"), "total_issues_and_prs": total, "seen": i.get("seen", 0), "kept_relevant": i.get("kept", 0),
                     "captured_share": round(min(i["seen"] / total, 1.0), 3) if total and i.get("seen") is not None else None, "period": [i.get("oldest"), i.get("newest")], "next_page": i.get("next_page"), "done": bool(i.get("done")),
                     "releases_seen": (h.get("releases") or {}).get("seen", 0), "releases_done": bool((h.get("releases") or {}).get("done")), "advisories_seen": (h.get("advisories") or {}).get("seen", 0),
                     "advisories_status": (h.get("advisories") or {}).get("status"), "errors": (i.get("errors") or []) + ((h.get("releases") or {}).get("errors") or []), "last_update": h.get("updated_at"),
                     "kb_references": kb_refs.get(repo, 0), "not_captured": (None if i.get("done") else (f"ab Seite {i.get('next_page', 1)} (Cursor)" if h else "noch nicht begonnen")) if src.get("tracker", "github") == "github" else f"Tracker außerhalb von GitHub: {src['tracker']}"})
    cap = [r for r in rows if r["tracker"] == "github" and r["status"] != "parked"]
    return {"generated_at": iso(now()), "repos": rows, "summary": {"repos": len(rows), "github_repos": len(cap), "complete": sum(1 for r in cap if r["done"]), "started": sum(1 for r in cap if r["seen"]), "not_started": sum(1 for r in cap if not r["seen"]),
                                                                       "external_trackers": sum(1 for r in rows if r["tracker"] != "github"), "kept_relevant_total": sum(r["kept_relevant"] for r in rows)}}


def coverage_markdown(cov: dict) -> str:
    out = ["# Upstream-Abdeckung", "", f"Stand {cov['generated_at']}. Zahlen kommen aus den Cursorn des Scouts: erfasst heißt gelesen und gezählt; „relevant“ heißt mit Auszug gespeichert. Nichts hier belegt Vollständigkeit außer der Spalte „fertig“.", "",
           f"Quellen: {cov['summary']['repos']} (GitHub: {cov['summary']['github_repos']}, davon vollständig {cov['summary']['complete']}, begonnen {cov['summary']['started']}, nicht begonnen {cov['summary']['not_started']}; außerhalb von GitHub: {cov['summary']['external_trackers']}).", "",
           "| Quelle | Lizenz | Meldungen gesamt | erfasst | relevant | Zeitraum | fertig | Releases | Sicherheitsmeldungen | KB-Verweise | nicht erfasst / Fehler |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in cov["repos"]:
        per = f"{(r['period'][0] or '-')[:10]} bis {(r['period'][1] or '-')[:10]}" if r["period"][0] else "-"
        err = "; ".join(filter(None, [str(r["not_captured"] or ""), *r["errors"][:2]]))
        out.append(f"| {r['repo']} | {r['license']} | {r['total_issues_and_prs'] if r['total_issues_and_prs'] is not None else '?'} | {r['seen']} | {r['kept_relevant']} | {per} | {('ja, Summe belegt' if r['total_issues_and_prs'] and r['seen'] >= r['total_issues_and_prs'] else 'ja, Summe unbelegt') if r['done'] else 'nein'} | {r['releases_seen']}{'' if r['releases_done'] else '+'} | {r['advisories_seen']} ({r['advisories_status'] or '-'}) | {r['kb_references']} | {err} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select")
    r = sub.add_parser("run")
    r.add_argument("--force", action="store_true")
    r.add_argument("--only")
    r.add_argument("--dry-run", action="store_true")
    b = sub.add_parser("backfill")
    b.add_argument("--max-requests", type=int, default=400)
    b.add_argument("--only")
    sub.add_parser("coverage")
    sub.add_parser("compact")
    ns = p.parse_args(argv)
    sources = load_json(UP / "sources.json", None)
    state = load_json(UP / "state.json", {"schema": 1})
    if ns.cmd == "select":
        print(json.dumps(select(INDEX, sources), ensure_ascii=False, indent=1))
        return 0
    if ns.cmd == "backfill":
        gh = GhClient()
        rep = backfill(sources, state, gh, max_requests=ns.max_requests, only=ns.only)
        state["last_backfill_at"] = iso(now())
        (UP / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(json.dumps({**rep, "api_calls": gh.calls, "rate_remaining": gh.remaining}, ensure_ascii=False))
        return 0
    if ns.cmd == "compact":
        print(json.dumps(compact(HISTORY, sources)))
        return 0
    if ns.cmd == "coverage":
        cov = coverage(sources, state, load_json(UP / "failure_kb.json", {}))
        (ROOT / "research" / "reports").mkdir(exist_ok=True)
        (ROOT / "research" / "reports" / "UPSTREAM_COVERAGE.json").write_text(json.dumps(cov, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        (ROOT / "research" / "reports" / "UPSTREAM_COVERAGE.md").write_text(coverage_markdown(cov), encoding="utf-8")
        print(json.dumps(cov["summary"], ensure_ascii=False))
        return 0
    gh = GhClient()
    items, log = scout(sources, state, gh, force=ns.force, only=ns.only)
    added = 0
    if not ns.dry_run:
        added = append_findings(UP / "findings.jsonl", items)
        state["last_run_at"] = iso(now())
        (UP / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(json.dumps({"fetched": len(items), "new_findings": added, "api_calls": gh.calls, "rate_remaining": gh.remaining, **log}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
