import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import failure_kb as kb  # noqa: E402


def test_the_committed_knowledge_base_is_valid_and_its_report_is_current():
    data = kb.load()
    assert kb.validate(data) == []
    assert kb.REPORT.read_text(encoding="utf-8") == kb.render(data), "tools/failure_kb.py report ausführen"


def test_every_start_ticket_is_in_exactly_one_class_with_one_of_the_allowed_states():
    data = kb.load()
    refs = {f"{s['project']}#{s['ref']}": c["id"] for c in data["classes"] for s in c["sources"]}
    for t in ("ggml-org/llama.cpp#20614", "ggml-org/llama.cpp#32348", "ggml-org/llama.cpp#28522", "ggml-org/llama.cpp#30357", "ggml-org/llama.cpp#20164", "ollama/ollama#19694"):
        assert t in refs, t
    assert all(c["status"] in kb.STATUS for c in data["classes"])


def _bad(mutate):
    d = copy.deepcopy(kb.load())
    mutate(d["classes"][1])  # FC-002: "nicht betroffen" with tests
    return kb.validate(d)


def test_not_affected_without_a_test_is_rejected():
    assert any("ohne Test" in b for b in _bad(lambda c: c.update(tests=[])))


def test_a_test_that_does_not_exist_is_rejected():
    assert any("existiert nicht" in b for b in _bad(lambda c: c.update(tests=["test_nirgends.py::test_x"])))


def test_one_source_in_two_classes_is_rejected_as_a_duplicate():
    d = copy.deepcopy(kb.load())
    d["classes"][0]["sources"].append(d["classes"][1]["sources"][0])
    assert any("eine Fehlerklasse" in b for b in kb.validate(d))


def test_not_applicable_needs_a_reason_not_yet_checked_needs_a_next_step_already_fixed_needs_evidence():
    d = copy.deepcopy(kb.load())
    d["classes"][0]["not_applicable_reason"] = "kurz"
    d["classes"][3].pop("next_step")
    d["classes"][5]["upstream_fixes"][0]["evidence"] = ""
    msgs = kb.validate(d)
    assert any("Begründung" in b for b in msgs) and any("next_step" in b for b in msgs) and any("Beleg" in b for b in msgs)


def test_a_status_outside_the_vocabulary_is_rejected():
    assert any("nicht erlaubt" in b for b in _bad(lambda c: c.update(status="wohl in Ordnung")))


def test_recheck_reports_whether_the_fix_commit_is_in_the_given_revisions():
    data = kb.load()

    def api(path):
        if "/pulls/" in path:
            return {"merged": True, "merge_commit_sha": "abc"}
        return {"status": "ahead" if "ggml-org/llama.cpp/compare" in path else "diverged"}

    rows = kb.recheck(data, "forkpin", "uppin", api)
    r33701 = next(r for r in rows if r["fix"].endswith("#33701"))
    assert r33701["upstream"] == "ahead" and r33701["fork"] == "diverged" and r33701["recorded_in_pin"] is False


def test_every_class_names_an_executable_next_step():
    for c in kb.load()["classes"]:
        assert c["next_step"] and any(w in c["next_step"] for w in ("python", "pytest", "tools/", ".yml", "Familie", "Lauf")), c["id"]


def test_a_runtime_pin_change_demands_a_recheck_of_the_fix_commits():
    """The pin in the workflows must equal the pin the base was checked against; a change fails here until `python tools/failure_kb.py recheck --fork <new> --upstream <new>` was run and the base updated."""
    import re

    pinned = kb.load()["pins"]["fork"].split()[-1]
    for wf in ("quant-office.yml",):  # grammar-limits.yml is archived (research/archive/workflows) since 15.12.2026
        text = (kb.ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8")
        m = re.search(r"fork_commit:\s*\n\s*(?:description:.*\n\s*)?type: string\s*\n\s*default: \"([0-9a-f]{40})\"", text)
        assert m and m.group(1) == pinned, f"{wf}: Pin {m and m.group(1)} weicht von der Failure KB ab ({pinned}): recheck ausführen"
