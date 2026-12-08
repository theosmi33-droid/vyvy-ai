"""Historischer Import des Scouts: Seiten, Cursor, Haushalt, Wiederaufnahme, Rate-Limit, schlanke Ablage, Abdeckung. Mit einem erfundenen Client, ohne Netz."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import upstream_scout as us  # noqa: E402

SOURCES = {"defaults": {}, "sources": [{"repo": "o/r", "license": "MIT", "focus": ["cache"], "watch": ["issues"]}, {"repo": "o/ext", "license": "GPL-3.0", "tracker": "bugzilla", "watch": []}]}


def issue(n, title="Frage zur Installation", labels=(), body="Hallo, wie geht das?", pr=False):
    d = {"number": n, "title": title, "html_url": f"https://example.invalid/{n}", "state": "closed", "created_at": f"2020-01-{(n % 28) + 1:02d}T00:00:00Z", "updated_at": "2020-02-01T00:00:00Z", "closed_at": "2020-02-01T00:00:00Z",
         "labels": [{"name": x} for x in labels], "comments": 3, "body": body, "author_association": "NONE"}
    if pr:
        d["pull_request"] = {"merged_at": None}
    return d


class Fake:
    def __init__(self, total=250, remaining=4000, rate_limit_at=None):
        self.items = [issue(i + 1, title="Crash bei Cache" if i % 50 == 0 else "Frage zur Installation", labels=["bug"] if i % 70 == 0 else [], body="secret body " * 200 if i % 50 else "cache leak " * 5) for i in range(total)]
        self.remaining, self.reset, self.calls, self.log = remaining, 0, 0, []
        self.rate_limit_at = rate_limit_at

    def get(self, path, etag=None):
        self.calls += 1
        self.log.append(path)
        if self.rate_limit_at and self.calls >= self.rate_limit_at:
            self.remaining = 0
            return 403, {}, None
        if "/releases" in path:
            return 200, {}, [{"tag_name": "v1", "name": "v1", "published_at": "2020-03-01T00:00:00Z", "body": "Breaking change: x", "html_url": "u"}]
        if "/security-advisories" in path:
            return 404, {}, None
        if "per_page=1&" in path or path.endswith("per_page=1"):
            return 200, {"link": f'<https://api.github.com/x?page={len(self.items)}&per_page=1>; rel="last"', "etag": 'W/"1"'}, self.items[:1]
        page = int(path.split("&page=")[1])
        return 200, {}, self.items[(page - 1) * 100:page * 100]


def test_the_import_pages_through_everything_keeps_only_relevant_items_lean_and_counts_the_rest(tmp_path):
    state, gh = {}, Fake(250)
    rep = us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    s = state["history"]["o/r"]["issues"]
    assert s["done"] and s["seen"] == 250 and s["total"] == 250 and s["next_page"] == 4 and rep["stopped"] is None
    rows = [json.loads(line) for line in (tmp_path / "o__r.jsonl").read_text(encoding="utf-8").splitlines()]
    issues = [r for r in rows if r["kind"] in ("issue", "pr")]
    assert 0 < len(issues) < 250 and all(r["why"] for r in issues)
    assert all(len(r["excerpt"]) <= us.EXCERPT for r in issues) and all("bug" in r["labels"] or "Crash" in r["title"] for r in issues)  # only what the rules call relevant is kept; the plain questions are counted and never copied
    assert any(r["kind"] == "release" for r in rows) and state["history"]["o/r"]["advisories"]["status"] == 404 and not (tmp_path / "o__ext.jsonl").exists()  # an external tracker is not read here


def test_the_budget_stops_the_import_and_the_next_run_continues_at_the_cursor_without_duplicates(tmp_path):
    state, gh = {}, Fake(250)
    r1 = us.backfill(SOURCES, state, gh, max_requests=3, store=tmp_path)
    assert r1["stopped"] == "request budget used" and not state["history"]["o/r"]["issues"]["done"] and state["history"]["o/r"]["issues"]["next_page"] == 3
    us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    ids = [json.loads(line)["id"] for line in (tmp_path / "o__r.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(ids) == len(set(ids)) and state["history"]["o/r"]["issues"]["seen"] == 250


def test_a_rate_limit_sets_a_backoff_and_nothing_is_marked_complete(tmp_path):
    state, gh = {}, Fake(250, rate_limit_at=3)
    rep = us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    assert rep["stopped"].startswith("rate limited") and state["backoff_until"] and not state["history"]["o/r"]["issues"]["done"]
    again = us.backfill(SOURCES, state, Fake(250), max_requests=50, store=tmp_path, clock=lambda: us.now().replace(year=2020))
    assert again["stopped"].startswith("backoff")


def test_a_failed_page_is_recorded_and_retried_not_skipped(tmp_path):
    state, gh = {}, Fake(250)
    orig = gh.get
    gh.get = lambda path, etag=None: (500, {}, None) if "&page=2" in path and "/issues" in path else orig(path, etag)
    us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    s = state["history"]["o/r"]["issues"]
    assert not s["done"] and s["next_page"] == 2 and any("page 2 status 500" in e for e in s["errors"])


def test_the_coverage_never_claims_more_than_the_cursors_prove(tmp_path):
    state, gh = {}, Fake(250)
    us.backfill(SOURCES, state, gh, max_requests=3, store=tmp_path)
    cov = us.coverage(SOURCES, state, {"classes": [{"sources": [{"project": "o/r"}]}]})
    row = {r["repo"]: r for r in cov["repos"]}
    assert row["o/r"]["done"] is False and 0 < row["o/r"]["captured_share"] < 1 and row["o/r"]["kb_references"] == 1 and "Seiten ab" in row["o/r"]["not_captured"]
    assert row["o/ext"]["not_captured"].startswith("Tracker außerhalb") and cov["summary"]["complete"] == 0
    assert "nein" in us.coverage_markdown(cov)


def test_keys_tokens_private_keys_and_mail_addresses_of_foreign_texts_are_never_stored():
    fake = ["hf_" + "a" * 34, "ghp_" + "b" * 30, "sk-" + "c" * 30, "AKIA" + "D" * 16, "eyJ" + "e" * 12 + "." + "f" * 12 + "." + "g" * 12, "password: " + "h" * 10, "name.surname@beispiel.example",
            "-----BEGIN RSA PRIVATE KEY-----\nxx\n-----END RSA PRIVATE KEY-----"]
    item = {"id": "o/r#1", "repo": "o/r", "kind": "issue", "number": 1, "title": "Crash " + fake[0], "url": "u", "state": "open", "merged": False, "created_at": "2020-01-01T00:00:00Z", "updated_at": "2020-01-01T00:00:00Z", "labels": ["bug"],
            "comments": 0, "body": " ".join(fake) + " und ein ganz normaler Satz über den Absturz."}
    out = us.lean(item, ["label"])
    blob = json.dumps(out, ensure_ascii=False)
    assert all(f.split("\n")[0][:12] not in blob for f in fake) and "ganz normaler Satz" in blob and "[entfernt]" in blob
