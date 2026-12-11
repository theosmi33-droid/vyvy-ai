"""upstream_actions: feste Regeln ordnen Meldungen einem Status zu. Positiv- und Negativfälle je Regel (auch Fehlalarme, die der erste Lauf zeigte: Abhängigkeitseinspeisung ist keine Sicherheitslücke, GPU-Fehler betreffen den CPU-Pfad nicht)."""

from __future__ import annotations

import json

from tools import upstream_actions as U

REPO = "google-ai-edge/LiteRT-LM"


def row(**kw):
    base = {"id": f"{REPO}#1", "repo": REPO, "kind": "issue", "state": "open", "title": "", "excerpt": "", "labels": [], "merged": False, "updated_at": "2026-12-05T00:00:00Z", "closed_at": None, "created_at": "2026-12-05T00:00:00Z"}
    return {**base, **kw}


def st(**kw):
    r = row(**kw)
    return U.status_of(r, U.classify_text(f"{r['title']} {r['excerpt']}"))[0]


def test_an_open_clone_pull_request_is_a_backport_candidate_and_never_taken_over_unchecked():
    s, nxt = U.status_of(row(kind="pr", title="Sharing ProcessedContext across cloned ContextHandlers corrupts siblings"), "clone_isolation")
    assert s == "BACKPORT_CANDIDATE" and "keinen fremden nativen Code" in nxt


def test_a_merge_after_the_used_release_is_an_upgrade_candidate_and_a_merge_before_it_is_already_part_of_it():
    assert st(kind="pr", merged=True, state="closed", title="Fix clone state", closed_at="2026-12-08T00:00:00Z") == "UPGRADE_CANDIDATE"
    assert st(kind="pr", merged=True, state="closed", title="Fix clone state", closed_at="2026-11-01T00:00:00Z") == "ALREADY_FIXED"


def test_gpu_npu_and_mobile_findings_are_not_applicable_to_the_cpu_path_unless_they_name_the_cpu():
    assert st(title="Metal GPU backend fails on Gemma 4 with clone") == "NOT_APPLICABLE"
    assert st(title="NPU executor: KV cache never updated") == "NOT_APPLICABLE"
    assert st(title="GPU and CPU: clone state differs") != "NOT_APPLICABLE"


def test_dependency_injection_is_no_security_finding_but_a_use_after_free_in_the_cpu_path_is():
    assert st(title="Implement link-time dependency injection for LiteRT runtime") != "ACTION_REQUIRED"
    assert st(title="Fix use-after-free heap corruption in tokenizer") == "ACTION_REQUIRED"


def test_a_feature_request_is_only_watched_and_an_open_cache_bug_is_reproduced():
    assert st(title="Feature request: save a session's state to a file", labels=["type: feature request"]) == "MONITOR"
    assert st(title="KV cache is not restored after rewind on CPU") == "REPRODUCE"


def test_the_run_counts_per_repository_and_status_from_the_captured_files(tmp_path):
    f = tmp_path / "google-ai-edge__LiteRT-LM.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in (row(title="Sharing context across cloned handlers", kind="pr"), row(id=f"{REPO}#2", title="docs typo"))) + "\n", encoding="utf-8")
    res = U.run(history=tmp_path)
    assert res["total"] == 2 and res["per_repo_status"][f"{REPO}|BACKPORT_CANDIDATE"] == 1 and res["per_repo_status"][f"{REPO}|NOT_APPLICABLE"] == 1
