"""Release gate (tools/ci_gate.py): the verdict for the head of main is decided from the commit that a run really executed, never from "the last run was green"."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import ci_gate as G  # noqa: E402
from tests.ersatzprogramm import bash  # noqa: E402

HEAD = "h" * 40
ANC = {"a" * 40, "b" * 40, "c" * 40}
TESTS_FILTER = ["vyvy_core/**", "tests/**", "tools/**", ".github/workflows/**"]


def run(sha, status="completed", conclusion="success", i=1):
    return {"id": i, "sha": sha, "status": status, "conclusion": conclusion}


def judge(runs, changed=(), patterns=TESTS_FILTER):
    return G.judge(HEAD, runs, lambda sha, h: sha in ANC, lambda a, b: list(changed), patterns)


def test_a_green_run_of_the_head_is_green_and_a_red_one_is_red():
    assert judge([run(HEAD)])["state"] == "GREEN"
    assert judge([run(HEAD, conclusion="failure")])["state"] == "RED"


def test_a_run_that_is_still_running_is_pending_never_green():
    assert judge([run(HEAD, status="in_progress", conclusion="")])["state"] == "PENDING"
    assert judge([run(HEAD, status="queued", conclusion="")])["state"] == "PENDING"


def test_a_green_run_of_an_older_commit_covers_the_head_only_if_no_listened_to_file_changed_since():
    assert judge([run("a" * 40)], changed=["research/state.json"])["state"] == "GREEN"  # a bot commit outside the path filter starts no run
    r = judge([run("a" * 40)], changed=["research/state.json", "vyvy_core/ai_act.py"])
    assert r["state"] == "UNKNOWN" and "1 Datei" in r["why"]  # negative control: the code changed after the green run, nobody tested it


def test_the_twelve_unnoticed_red_landings_cannot_hide_behind_an_older_green_run():
    # newest relevant run is red: it decides, although older runs were green
    assert judge([run("c" * 40, conclusion="failure", i=3), run("b" * 40, i=2), run("a" * 40, i=1)], changed=["vyvy_core/x.py"])["state"] == "RED"


def test_a_cancelled_run_is_ignored_and_a_run_of_a_foreign_commit_does_not_count():
    assert judge([run(HEAD, conclusion="cancelled", i=2), run(HEAD, i=1)])["state"] == "GREEN"
    assert judge([run("z" * 40)])["state"] == "UNKNOWN"
    assert judge([])["state"] == "UNKNOWN"


def test_the_verdict_is_the_worst_of_the_required_workflows():
    s = lambda x: {"state": x}  # noqa: E731
    assert G.combine({"a": s("GREEN"), "b": s("GREEN")}) == "GREEN"
    assert G.combine({"a": s("GREEN"), "b": s("PENDING")}) == "PENDING"
    assert G.combine({"a": s("UNKNOWN"), "b": s("PENDING")}) == "PENDING"
    assert G.combine({"a": s("GREEN"), "b": s("RED"), "c": s("PENDING")}) == "RED"
    assert G.combine({}) == "UNKNOWN"


def test_the_path_filter_is_read_from_the_real_workflow_files():
    tests = G.path_filter((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    assert tests and "vyvy_core/**" in tests and "tests/**" in tests
    assert G.path_filter((ROOT / ".github/workflows/protected-data.yml").read_text(encoding="utf-8")) is None  # every push starts it
    assert G.matches("vyvy_core/ai_act.py", tests) and not G.matches("research/state.json", tests) and G.matches("anything", None)


def test_the_counts_of_a_junit_file_name_skipped_tests_with_their_reasons(tmp_path):
    x = tmp_path / "j.xml"
    x.write_text('<testsuites><testsuite tests="4" failures="1" errors="0" skipped="2">'
                 '<testcase name="a"/><testcase name="b"><failure message="x"/></testcase>'
                 '<testcase name="c"><skipped message="needs model"/></testcase><testcase name="d"><skipped message="needs model"/></testcase></testsuite></testsuites>', encoding="utf-8")
    r = G.summarize(str(x), "abc")
    assert (r["tests"], r["failures"], r["skipped"], r["passed"]) == (4, 1, 2, 1) and r["skip_reasons"] == {"needs model": 2} and r["sha"] == "abc"


def test_the_counts_of_several_parts_are_one_result_with_the_skip_reasons_merged(tmp_path):
    def teil(name, tests, gruende, rot=0):
        faelle = "".join(f'<testcase classname="tests.test_host_contract" name="s{i}"><skipped message="{g}"/></testcase>' for i, g in enumerate(gruende))
        (tmp_path / name).write_text(f'<testsuites><testsuite tests="{tests}" failures="{rot}" errors="0" skipped="{len(gruende)}">{faelle}</testsuite></testsuites>', encoding="utf-8")
        return str(tmp_path / name)

    # six reasons in two parts: the five most frequent of ALL parts count, not the five of each part
    a = teil("a.xml", 10, ["g1", "g2", "g3", "g4", "g5", "g6"])
    b = teil("b.xml", 7, ["g6", "g6"], rot=1)
    r = G.summarize([a, b], "abc")
    assert (r["tests"], r["failures"], r["skipped"], r["passed"], r["sha"]) == (17, 1, 8, 8, "abc")
    assert list(r["skip_reasons"].items())[0] == ("g6", 3) and len(r["skip_reasons"]) == 5
    assert r["skipped_by_class"] == {"host_blocked": 8} and set(r) == set(G.summarize(a, "abc"))


FLUSS = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")


def _auftrag(name: str) -> str:
    return FLUSS.split(f"\n  {name}:\n", 1)[1].split("\n  tests:\n", 1)[0]


def test_the_final_job_tests_is_green_only_when_every_part_is_green():
    import re
    import subprocess

    kopf, schluss = FLUSS.split("\n  tests:\n", 1)
    assert not re.search(r"(?m)^  \S", schluss), "the final job is the last one"
    auftraege = re.findall(r"(?m)^  (\w+):$", kopf.split("\njobs:\n", 1)[1])
    assert re.search(r"(?m)^    needs: \[(.*)\]$", schluss).group(1).split(", ") == auftraege and len(auftraege) == 2
    assert re.search(r"(?m)^    if: always\(\)$", schluss), "without it a failed part would SKIP this job, and a skipped job is not red"
    assert "ERGEBNISSE: ${{ join(needs.*.result, ' ') }}" in schluss
    pruefung = re.search(r"(?m)^        run: (test .*ERGEBNISSE.*)$", schluss).group(1)
    for ergebnisse, gruen in (("success success", True), ("failure success", False), ("success cancelled", False), ("skipped success", False), ("success", False), ("", False)):
        assert (subprocess.run([bash(), "-c", pruefung], env={"ERGEBNISSE": ergebnisse, **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}}).returncode == 0) is gruen, ergebnisse


def test_the_parts_run_independently_and_the_result_keeps_its_name_and_its_commit():
    teil, schluss = _auftrag("teil"), FLUSS.split("\n  tests:\n", 1)[1]
    assert "fail-fast: false" in teil and "TEILE: ${{ strategy.job-total }}" in teil  # the number of parts stands in one place, the matrix
    assert 'python tools/testteile.py "$TEIL" "$TEILE" > dateien.txt' in teil and '"${dateien[@]}"' in teil
    assert "name: tests-teil-${{ matrix.teil }}" in teil and "name: tests-teil-lizenz" in _auftrag("lizenz") and "pattern: tests-teil-*" in schluss
    assert "summarize teile/*/junit.xml --sha \"$GITHUB_SHA\"" in schluss
    assert "name: tests-result\n          path: tests-result.json\n" in schluss
    assert "cancel-in-progress: false" in FLUSS and "group: tests-${{ github.ref }}-${{ github.sha }}" in FLUSS and "permissions:\n  contents: read\n" in FLUSS


def test_every_module_that_can_skip_a_test_is_classified_and_the_classes_are_known():
    # a skip must not disappear into a green run: the module of every skip marker stands in tests/skip_classes.json
    import json
    import re

    data = json.loads((ROOT / "tests" / "skip_classes.json").read_text(encoding="utf-8"))
    mods = data["modules"]
    skippers = {f.name for f in (ROOT / "tests").glob("test_*.py") if re.search(r"importorskip|skipif|pytest\.skip|mark\.skip", f.read_text(encoding="utf-8")) and f.name != "test_ci_gate.py"}
    assert skippers <= set(mods), sorted(skippers - set(mods))
    assert set(mods.values()) <= set(data["classes"]) and all((ROOT / "tests" / m).exists() for m in mods)


def test_skipped_tests_are_counted_by_class_and_an_unknown_module_is_named(tmp_path):
    skips = [{"classname": "tests.test_host_contract", "name": "t[HC-1]", "reason": "x"}, {"classname": "tests.test_host_contract", "name": "t[HC-2]", "reason": "x"},
             {"classname": "tests.test_vsae_isolate", "name": "t", "reason": "y"}, {"classname": "tests.test_new_thing", "name": "t", "reason": "z"}]
    counts, unknown = G.classify_skips(skips)
    assert counts == {"host_blocked": 2, "platform": 1, "unclassified": 1} and unknown == ["test_new_thing.py"]
    x = tmp_path / "j.xml"
    x.write_text('<testsuites><testsuite tests="2" failures="0" errors="0" skipped="1"><testcase classname="tests.test_host_contract" name="a"><skipped message="blocked"/></testcase><testcase classname="tests.test_x" name="b"/></testsuite></testsuites>', encoding="utf-8")
    r = G.summarize(str(x), "s")
    assert r["skipped_by_class"] == {"host_blocked": 1} and r["unclassified_skips"] == []



def test_a_red_public_run_is_a_fail_of_the_matrix_until_a_landing_names_it_as_repaired():
    import json as J
    import sys as S
    from pathlib import Path as P

    S.path.insert(0, str(P(__file__).resolve().parent.parent / "tools"))
    import regression_matrix as M

    rot = M.public_run(lambda cmd: J.dumps([{"databaseId": 4987, "headSha": "2bddb4193f84", "conclusion": "failure"}]))
    ok, line = M.public_run_line(rot)
    assert not ok and line.startswith("FAIL") and "4987" in line
    assert M.public_run_line(rot, "4987")[0] and not M.public_run_line(rot, "1")[0]
    assert M.public_run_line(M.public_run(lambda cmd: J.dumps([{"databaseId": 1, "headSha": "abc", "conclusion": "success"}])))[0]
    assert M.public_run_line(None)[0]  # gh or network missing: nothing claimed, nothing blocked
    # a run cancelled by a newer push decided nothing: the last decided run counts (16.12.2026: the gate blocked on a cancelled run)
    lauf = M.public_run(lambda cmd: J.dumps([{"databaseId": 3, "headSha": "b1bba13b", "conclusion": "cancelled"}, {"databaseId": 2, "headSha": "f91bfd1c", "conclusion": "success"}]))
    assert lauf["databaseId"] == 2 and not M.public_run_line(lauf)[0]  # the cancelled landing has no decided run of its own: unproven, not green
    assert not M.public_run_line(M.public_run(lambda cmd: J.dumps([{"databaseId": 3, "conclusion": "cancelled"}, {"databaseId": 2, "headSha": "x", "conclusion": "failure"}])))[0]



def test_every_landing_needs_its_own_decided_public_run():
    import json as J
    import sys as S
    from pathlib import Path as P

    S.path.insert(0, str(P(__file__).resolve().parent.parent / "tools"))
    import regression_matrix as M

    def liste(n_offen):
        runs = [{"databaseId": 10 + i, "headSha": f"neu{i}", "status": "completed", "conclusion": "cancelled"} for i in range(n_offen)]
        return J.dumps(runs + [{"databaseId": 1, "headSha": "gruen", "status": "completed", "conclusion": "success"}])

    assert M.public_run_line(M.public_run(lambda cmd: liste(0)))[0]
    ok, line = M.public_run_line(M.public_run(lambda cmd: liste(1)))
    assert not ok and "1 Landung(en) ohne entschiedenen Lauf" in line  # already the first landing without its own decided run is unproven
    laufend = J.dumps([{"databaseId": 5, "headSha": "x", "status": "in_progress", "conclusion": ""}, {"databaseId": 1, "headSha": "gruen", "status": "completed", "conclusion": "success"}])
    assert not M.public_run_line(M.public_run(lambda cmd: laufend))[0]  # still running: wait for the result
