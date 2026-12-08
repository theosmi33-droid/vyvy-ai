"""Historischer Import des Scouts: Seiten, Cursor, Haushalt, Wiederaufnahme, Rate-Limit, schlanke Ablage, Abdeckung. Mit einem erfundenen Client, ohne Netz."""

import json
import re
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
        if path.startswith("search/issues"):
            return 200, {}, {"total_count": len(self.items) if "type:issue" in path else 0}
        m = re.search(r"after=c(\d+)", path)
        page = int(m.group(1)) if m else 0  # cursor c<n> = the n-th page after the first
        chunk = self.items[page * 100:(page + 1) * 100]
        more = (page + 1) * 100 < len(self.items)
        return 200, ({"link": f'<https://api.github.com/x?after=c{page + 1}&page={page + 2}>; rel="next"'} if more else {}), chunk


def test_the_import_pages_through_everything_keeps_only_relevant_items_lean_and_counts_the_rest(tmp_path):
    state, gh = {}, Fake(250)
    rep = us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    s = state["history"]["o/r"]["issues"]
    assert s["done"] and s["seen"] == 250 and s["total"] == 250 and s["next_page"] == 4 and rep["stopped"] is None and s["mode"] == "cursor"
    rows = [json.loads(line) for line in (tmp_path / "o__r.jsonl").read_text(encoding="utf-8").splitlines()]
    issues = [r for r in rows if r["kind"] in ("issue", "pr")]
    assert 0 < len(issues) < 250 and all(r["why"] for r in issues)
    assert all(len(r["excerpt"]) <= us.EXCERPT for r in issues) and all("bug" in r["labels"] or "Crash" in r["title"] for r in issues)  # only what the rules call relevant is kept; the plain questions are counted and never copied
    assert any(r["kind"] == "release" for r in rows) and state["history"]["o/r"]["advisories"]["status"] == 404 and not (tmp_path / "o__ext.jsonl").exists()  # an external tracker is not read here


def test_the_budget_stops_the_import_and_the_next_run_continues_at_the_cursor_without_duplicates(tmp_path):
    state, gh = {}, Fake(250)
    r1 = us.backfill(SOURCES, state, gh, max_requests=3, store=tmp_path)
    assert r1["stopped"] == "request budget used" and not state["history"]["o/r"]["issues"]["done"] and state["history"]["o/r"]["issues"]["after"]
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
    gh.get = lambda path, etag=None: (500, {}, None) if "after=c1" in path and "/issues" in path else orig(path, etag)
    us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    s = state["history"]["o/r"]["issues"]
    assert not s["done"] and s["next_page"] == 2 and any("page 2 status 500" in e for e in s["errors"]) and s["after"] == "c1"


def test_the_coverage_never_claims_more_than_the_cursors_prove(tmp_path):
    state, gh = {}, Fake(250)
    us.backfill(SOURCES, state, gh, max_requests=3, store=tmp_path)
    cov = us.coverage(SOURCES, state, {"classes": [{"sources": [{"project": "o/r"}]}]})
    row = {r["repo"]: r for r in cov["repos"]}
    assert row["o/r"]["done"] is False and 0 < row["o/r"]["captured_share"] < 1 and row["o/r"]["kb_references"] == 1 and "Cursor" in row["o/r"]["not_captured"]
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


def test_only_strong_failure_words_keep_an_item_and_the_compaction_applies_the_rule_to_what_is_stored(tmp_path):
    src = {"repo": "o/r", "focus": ["cache"]}
    assert not us.relevance({"labels": [], "title": "Error when installing, slow startup", "body": "cache error memory"}, src)
    assert us.relevance({"labels": [], "title": "Crash in cache", "body": ""}, src) and us.relevance({"labels": ["bug"], "title": "x", "body": ""}, src)
    f = tmp_path / "o__r.jsonl"
    rows = [{"id": "o/r#1", "repo": "o/r", "kind": "issue", "title": "Error when installing", "labels": [], "excerpt": "memory"}, {"id": "o/r#2", "repo": "o/r", "kind": "issue", "title": "Segfault on start", "labels": [], "excerpt": ""},
            {"id": "o/r@v1", "repo": "o/r", "kind": "release", "title": "v1", "labels": [], "excerpt": ""}]
    f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert us.compact(tmp_path, {"sources": [src]}) == {"kept": 2, "removed": 1}
    assert [json.loads(line)["id"] for line in f.read_text(encoding="utf-8").splitlines()] == ["o/r#2", "o/r@v1"]


def test_a_line_separator_character_inside_a_title_does_not_break_the_stored_lines(tmp_path):
    f = tmp_path / "o__r.jsonl"
    f.write_text(json.dumps({"id": "o/r#1", "repo": "o/r", "kind": "issue", "title": "Absturz\u2028bei Start", "labels": ["bug"], "excerpt": ""}, ensure_ascii=False) + "\n", encoding="utf-8")
    assert us.compact(tmp_path, {"sources": [{"repo": "o/r"}]}) == {"kept": 1, "removed": 0}


def test_capture_is_complete_every_item_has_a_metadata_row_and_relevance_is_decided_downstream(tmp_path):
    state, gh = {}, Fake(250)
    us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    idx = tmp_path.with_name(tmp_path.name + "-index") / "o__r.jsonl"
    rows = [json.loads(line) for line in idx.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 250 and len({r["number"] for r in rows}) == 250  # every item, not only the relevant ones
    assert all(set(r) == {"id", "number", "kind", "state", "merged", "created_at", "updated_at", "labels", "comments", "closed_at", "title", "why"} for r in rows)  # no body, no author, no comment text
    assert any(not r["why"] for r in rows) and any(r["why"] for r in rows)
    assert "secret body" not in idx.read_text(encoding="utf-8")


def test_an_import_of_the_earlier_version_is_read_again_from_the_start_and_adds_the_missing_rows_without_duplicates(tmp_path):
    state, gh = {}, Fake(250)
    us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    idx = tmp_path.with_name(tmp_path.name + "-index") / "o__r.jsonl"
    stored = (tmp_path / "o__r.jsonl").read_text(encoding="utf-8")
    idx.unlink()
    state["history"]["o/r"]["issues"].pop("index")  # the state of the first import: finished, without the index
    us.backfill(SOURCES, state, Fake(250), max_requests=50, store=tmp_path)
    assert len(idx.read_text(encoding="utf-8").splitlines()) == 250 and (tmp_path / "o__r.jsonl").read_text(encoding="utf-8") == stored  # the history gained nothing twice
    s = state["history"]["o/r"]["issues"]
    assert s["done"] and s["seen"] == 250 and s["kept"] > 0


def test_the_selection_applies_the_current_rule_to_the_index_with_three_tiers(tmp_path):
    idx = tmp_path / "idx"
    idx.mkdir()
    rows = [{"id": 1, "title": "Crash on load", "labels": []}, {"id": 2, "title": "Slow prefill with large context", "labels": []}, {"id": 3, "title": "How do I install?", "labels": []}, {"id": 4, "title": "Question", "labels": ["bug"]},
            {"id": 5, "title": "Umlaut encoding in tables", "labels": []}]
    (idx / "o__r.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert us.select(idx, SOURCES) == {"o/r": {"indexed": 5, "strong": 2, "weak": 2, "other": 1}}
    assert us.tier({"title": "Support for new quantization", "labels": []}) == "weak" and us.tier({"title": "hello", "labels": []}) == "other"


def test_a_wrong_stored_total_is_probed_again_and_a_finished_read_is_only_proven_against_a_correct_total(tmp_path):
    state, gh = {}, Fake(250)
    us.backfill(SOURCES, state, gh, max_requests=50, store=tmp_path)
    state["history"]["o/r"]["issues"].update({"total": 1, "done": False, "seen": 0, "next_page": 1, "after": None})  # the state of an earlier version: wrong sum, read again
    us.backfill(SOURCES, state, Fake(250), max_requests=50, store=tmp_path)
    s = state["history"]["o/r"]["issues"]
    assert s["total"] == 250 and s["seen"] == 250 and s["done"]
    md = us.coverage_markdown(us.coverage(SOURCES, state))
    assert "ja, Summe belegt" in md
    state["history"]["o/r"]["issues"]["total"] = 9999
    assert "ja, Summe unbelegt" in us.coverage_markdown(us.coverage(SOURCES, state))
