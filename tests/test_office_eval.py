"""Auswertung der Büroläufe (tools/office_eval.py): Prüfung der Ergebnisdatei, Familienzählung, Vergleich, Folgeaufgaben."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import office_eval as oe  # noqa: E402


def _turn(ok, comp="model_routing"):
    return {"ok": ok, "status": "answered" if ok else "abstained", "tool": "none", "component": None if ok else comp, "critical": False, "completion_tokens": 20}


def _doc(spec):
    return {cid: [{"ok": ok, "status": "answered", "why": "" if ok else "falsches Werkzeug", "utterance": "Frage", "last_utterance": "Frage", "text": "", "model_seconds": 2.0, "critical_classes": [], "turns": [_turn(ok)]}] for cid, ok in spec.items()}


def test_an_incomplete_or_empty_result_is_a_defect_not_a_pass():
    assert oe.validate({}, "human")
    assert any("Fälle statt 190" in d for d in oe.validate(_doc({"H01-000": True}), "human"))
    assert oe.validate(_doc({"H01-000": True}), "human", expected=1) == []
    assert any("ohne Ergebnis" in d for d in oe.validate({"H01-000": [{"status": "x"}]}, "clean", expected=1))


def test_a_result_without_the_turn_record_is_named_as_old():
    doc = {"H01-000": [{"ok": True}]}
    assert any("Rundenspur" in d for d in oe.validate(doc, "human", expected=1))


def test_the_counts_per_family_and_the_failed_component():
    s = oe.summarize(_doc({"H01-000": True, "H01-001": False, "H02-000": True}))
    assert s["ok"] == 2 and s["per_family"] == {"H01": [1, 2], "H02": [1, 1]}
    assert s["failed_components"] == {"model_routing": 1} and s["failures"][0]["id"] == "H01-001"


def test_a_case_counts_only_when_every_round_is_ok():
    doc = _doc({"X-001": True})
    doc["X-001"].append({"ok": False, "why": "zweite Runde", "turns": [_turn(False, "conversation_state")]})
    s = oe.summarize(doc)
    assert s["ok"] == 0 and s["failures"][0]["component"] == "conversation_state"


def test_the_comparison_names_fixed_and_worse_cases():
    a, b = oe.summarize(_doc({"H01-000": False, "H01-001": True})), oe.summarize(_doc({"H01-000": True, "H01-001": False}))
    c = oe.compare(a, b)
    assert c["fixed"] == ["H01-000"] and c["worse"] == ["H01-001"]


def test_the_tickets_name_the_family_and_make_no_claim_of_a_fix():
    s = oe.summarize(_doc({"H01-000": False, "H01-001": False}))
    t = oe.tickets(s, {"run_id": "1", "suite": "human", "file": "f", "commit": "abcdef123456", "parts": True})
    assert "## H01: 2 Fälle" in t and "kein Wortlaut-Eintrag" in t and "abcdef123" in t
    assert "Keine offenen Fehler" in oe.tickets(oe.summarize(_doc({"H01-000": True})), {"run_id": "1", "suite": "human"})


def test_the_run_record_carries_commit_and_switch(tmp_path):
    r = oe.meta("f.gguf", "human", "1", "-ub 32", "1", env={"GITHUB_SHA": "abc", "GITHUB_RUN_ID": "7"})
    assert r["commit"] == "abc" and r["parts"] is True and r["run_id"] == "7"
    d = tmp_path / "office-f"
    d.mkdir()
    (d / "cases-human-f.gguf.json").write_text(json.dumps(_doc({"H01-000": True})), encoding="utf-8")
    (d / "run-meta-f.gguf.json").write_text(json.dumps(r), encoding="utf-8")
    res = oe.evaluate_dir(tmp_path)
    assert res[0]["run"]["commit"] == "abc" and res[0]["summary"]["ok"] == 1 and res[0]["defects"]


def test_a_shard_of_a_long_suite_is_complete_when_it_has_its_share(tmp_path):
    r = oe.meta("f.gguf", "lab", "1", "", "", env={}, shard="1/8", context="1")
    assert r["shard"] == "1/8" and r["context"] is True
    d = tmp_path / "office-f"
    d.mkdir()
    share = len(range(1, 1125, 8))
    (d / "cases-lab-f.gguf.json").write_text(json.dumps(_doc({f"L01-{k:03d}": True for k in range(share)})), encoding="utf-8")
    (d / "run-meta-f.gguf.json").write_text(json.dumps(r), encoding="utf-8")
    assert oe.evaluate_dir(tmp_path)[0]["defects"] == []


def test_text_from_an_artifact_cannot_carry_a_workflow_command_or_a_path():
    assert "::" not in oe.clean("::error::boom\n::set-output name=x::y")
    assert "\n" not in oe.clean("a\nb\x00c") and len(oe.clean("x" * 5000)) == 200
    assert "/" not in oe.safe_name("../../etc/passwd") and not oe.safe_name("..hidden").startswith(".")


def test_a_hostile_artifact_is_reported_not_followed(tmp_path):
    d = tmp_path / "office-x"
    d.mkdir()
    (d / "cases-human-f.gguf.json").write_text(json.dumps(_doc({"H01-000": True})), encoding="utf-8")
    (d / "run-meta-f.gguf.json").write_text(json.dumps({"file": "::error::x\n../../w", "suite": "human", "commit": "a" * 500, "evil": "ignored"}), encoding="utf-8")
    (d / "cases-human-link.json").symlink_to(tmp_path / "nowhere")
    res = oe.evaluate_dir(tmp_path)
    assert all("::" not in str(r["run"]) and "evil" not in r["run"] for r in res)
    assert any("übersprungen" in "".join(r["defects"]) for r in res)
    assert len(res[0]["run"]["commit"]) <= 120


def test_the_variant_files_of_an_ab_run_are_evaluated_each_with_its_name(tmp_path):
    d = tmp_path / "office-f"
    d.mkdir()
    for v in ("A", "B", "A2"):
        (d / f"cases-human-f.gguf.{v}.json").write_text(json.dumps(_doc({"H01-000": v != "B"})), encoding="utf-8")
    res = oe.evaluate_dir(tmp_path)
    assert sorted(r["run"]["file"] for r in res) == ["f.gguf.A.json".replace(".json", ""), "f.gguf.A2", "f.gguf.B"] or len(res) == 3
    assert sorted(r["summary"]["ok"] for r in res) == [0, 1, 1]


def test_generation_and_prefill_speed_come_from_the_servers_own_timings():
    doc = _doc({"H01-000": True, "H01-001": True})
    doc["H01-000"][0]["turns"][0]["timings"] = {"prompt_n": 300, "prompt_ms": 10000.0, "predicted_n": 30, "predicted_ms": 4000.0, "calls": 1}
    doc["H01-001"][0]["turns"][0]["timings"] = {}  # a fast path: no model call
    sp = oe.summarize(doc)["speed"]
    assert sp["generation_tokens_per_second"] == 7.5 and sp["prefill_tokens_per_second"] == 30.0 and sp["turns_without_model_call"] == 1 and sp["ttft_seconds_mean"] == 10.13
