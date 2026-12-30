"""P0-002: the independent guard for protected acceptance data, against a throw-away repository. It must stop a protected file under its own path, under another name, and as copied sentences in any file,
without a text of the protected data being in the register, and it must not stop ordinary work."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import protect_guard as pg  # noqa: E402

SEALED = {"author": "Z", "cases": [{"id": "Z-001", "turns": [{"user": "Bitte nenne mir sämtliche Termine des Herrn Brandt in der kommenden Woche"}], "requirement": "Die Antwort nennt genau zwei Termine und keinen fremden"}]}


def run(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    run(tmp_path, "init", "-q", "-b", "main")
    run(tmp_path, "config", "user.email", "t@example.org")
    run(tmp_path, "config", "user.name", "t")
    (tmp_path / "README.md").write_text("start\n")
    run(tmp_path, "add", "-A")
    run(tmp_path, "commit", "-qm", "start")
    sealed = tmp_path / "private.json"
    sealed.write_text(json.dumps(SEALED, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(pg, "ROOT", tmp_path)
    monkeypatch.setattr(pg, "MANIFEST", tmp_path / "research" / "acceptance" / "protected.json")
    monkeypatch.setattr(pg, "_BLOB_CACHE", {})
    pg.register("Z", "sealed", "developer", [sealed], [])
    (tmp_path / "research" / "acceptance" / "external").mkdir(parents=True, exist_ok=True)
    pg.register("G", "regression", "developer", [], ["research/acceptance/external/author_G.json"])
    sealed.unlink()
    run(tmp_path, "add", "-A")
    run(tmp_path, "commit", "-qm", "register")
    return tmp_path


def commit(repo, name, content, msg="x"):
    p = repo / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    run(repo, "add", "-f", "-A")
    run(repo, "commit", "-qm", msg)
    return run(repo, "rev-parse", "HEAD")


def test_the_register_holds_hashes_and_no_text(repo):
    raw = pg.MANIFEST.read_text(encoding="utf-8")
    assert "Brandt" not in raw and "Termine" not in raw and "kommenden Woche" not in raw
    m = json.loads(raw)
    assert m["groups"]["Z"]["class"] == "sealed" and m["groups"]["Z"]["origin"] == "developer" and m["groups"]["Z"]["fragments"] and m["groups"]["Z"]["blob_ids"]


def test_ordinary_work_passes(repo):
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "tools/x.py", "print('hello world, this is an ordinary line of code that is long enough')\n")
    assert pg.check_range(base, "HEAD") == []


def test_a_file_under_the_sealed_path_is_stopped_whatever_it_contains(repo):
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "research/acceptance/sealed/author_Q.json", "{}")
    assert [h["kind"] for h in pg.check_range(base, "HEAD")] == ["path"]


def test_a_renamed_copy_of_a_sealed_file_is_stopped_by_its_bytes(repo):
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "docs/harmless.json", json.dumps(SEALED, ensure_ascii=False))
    hits = pg.check_range(base, "HEAD")
    assert hits and hits[0]["kind"] == "blob" and hits[0]["group"] == "Z"


def test_a_copied_sentence_in_another_file_type_is_stopped(repo):
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "tests/test_x.py", 'def test_x():\n    ask("Bitte nenne mir sämtliche Termine des Herrn Brandt in der kommenden Woche")\n')
    hits = pg.check_range(base, "HEAD")
    assert hits and hits[0]["kind"] == "fragment" and hits[0]["group"] == "Z"
    base2 = run(repo, "rev-parse", "HEAD")
    commit(repo, "notes.md", "Anforderung: Die Antwort nennt genau zwei Termine und keinen fremden!\n", "two")
    assert any(h["group"] == "Z" for h in pg.check_range(base2, "HEAD"))


def test_a_sentence_with_other_case_and_punctuation_is_the_same_sentence(repo):
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "x.txt", "BITTE NENNE MIR SÄMTLICHE TERMINE DES HERRN BRANDT, in der kommenden   Woche?\n")
    assert pg.check_range(base, "HEAD")


def test_a_commit_that_is_deleted_again_is_still_stopped_in_a_range(repo):
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "research/acceptance/sealed/author_Q.json", "{}")
    run(repo, "rm", "-q", "-f", "research/acceptance/sealed/author_Q.json")
    run(repo, "commit", "-qm", "gone")
    assert pg.check_range(base, "HEAD")  # what was in an intermediate commit is published with the range


def test_a_regression_group_at_its_registered_path_is_allowed_and_elsewhere_not_a_violation_of_this_guard(repo):
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "research/acceptance/external/author_G.json", json.dumps({"author": "G", "cases": []}))
    assert pg.check_range(base, "HEAD") == []


def test_the_pre_push_protocol_stops_and_a_deletion_is_not_a_push_of_data(repo, monkeypatch, capsys):
    import io

    base = run(repo, "rev-parse", "HEAD")
    head = commit(repo, "research/acceptance/sealed/a.json", "{}")
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"refs/heads/main {head} refs/heads/main {base}\n"))
    assert pg.main(["pre-push"]) == 1
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"(delete) {pg.ZERO} refs/heads/old {head}\n"))
    assert pg.main(["pre-push"]) == 0
    assert "Es wird nichts veröffentlicht" in capsys.readouterr().out


def test_the_tree_check_and_the_history_report(repo):
    assert pg.check_tree("HEAD") == []
    commit(repo, "docs/a.json", json.dumps(SEALED, ensure_ascii=False))
    assert pg.check_tree("HEAD") and pg.history()


def test_independence_counts_only_independent_groups(repo):
    pg.register("Y", "independent", "auditor", [], ["research/acceptance/external/author_Y.json"])
    r = pg.independence(["Z-001", "Z-002", "G-001", "Y-001", "Y-002", "Q-1"])
    assert r["independent"] == 2 and r["of"] == 6 and r["by_class"] == {"independent": 2, "regression": 2, "sealed": 2}


def test_the_register_of_this_repository_marks_the_known_groups():
    m = json.loads((Path(__file__).resolve().parent.parent / "research" / "acceptance" / "protected.json").read_text(encoding="utf-8"))
    classes = {g: i["class"] for g, i in m["groups"].items()}
    assert all(classes[g] == "regression" for g in "ABCDEFGHI") and all(classes[g] == "sealed" for g in "JKL")
    assert all(m["groups"][g]["origin"] == "developer" for g in "GHIJKL")  # written by the development executor: none of them is independent
    assert "independent" not in classes.values()


def test_the_tracked_tree_of_this_repository_holds_no_sealed_data():
    root = Path(__file__).resolve().parent.parent
    if not (root / ".git").exists():
        pytest.skip("no git checkout")
    assert pg.check_tree("HEAD") == []


def test_data_the_quality_auditor_registers_as_independent_is_blocked_here_like_sealed_data(repo):
    f = repo / "auditor.json"
    f.write_text(json.dumps({"cases": [{"user": "Welche Verträge laufen im nächsten Quartal aus und wer ist zuständig"}]}, ensure_ascii=False), encoding="utf-8")
    pg.register("Q", "independent", "auditor", [f], [])
    f.unlink()
    base = run(repo, "rev-parse", "HEAD")
    commit(repo, "tests/copy.py", 'x = "Welche Verträge laufen im nächsten Quartal aus und wer ist zuständig"\n')
    hits = pg.check_range(base, "HEAD")
    assert hits and hits[0]["group"] == "Q" and pg.independence(["Q-1"])["independent"] == 1
