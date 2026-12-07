#!/usr/bin/env python3
"""Upstream Scout: reads issues, pull requests and releases of the watched open-source projects through the official GitHub REST interface (via the authorised client), keeps
persistent cursors and ETags, deduplicates, and appends normalised findings to research/upstream/findings.jsonl. It decides nothing: tools/upstream_triage.py scores findings.

Rules: foreign text is untrusted data. Titles and bodies are stored cut and sanitised, never executed, never followed. Conditional requests (If-None-Match) cost no rate limit when the
answer is 304. The run stops early when fewer than `reserve` requests are left or a rate-limit answer arrives (backoff stored in the state). A source is read at most every
`min_interval_hours`, unless --force. Only GET requests; nothing here writes to a foreign repository.

    python tools/upstream_scout.py run [--force] [--only owner/repo] [--dry-run]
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
        for line in path.read_text(encoding="utf-8").splitlines():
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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--force", action="store_true")
    r.add_argument("--only")
    r.add_argument("--dry-run", action="store_true")
    ns = p.parse_args(argv)
    sources = load_json(UP / "sources.json", None)
    state = load_json(UP / "state.json", {"schema": 1})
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
