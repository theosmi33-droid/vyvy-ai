"""ab_run.py: Varianten nacheinander gegen denselben Server, jede mit eigener Umgebung und eigener Ausgabedatei."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ab_run  # noqa: E402


def test_each_variant_gets_its_environment_and_its_file(tmp_path):
    script = tmp_path / "w.py"
    script.write_text("import json, os, sys\nout = sys.argv[sys.argv.index('--out') + 1]\nopen(out, 'w').write(json.dumps({'fast': os.environ.get('VYVY_FAST')}))\n", encoding="utf-8")
    rc = ab_run.main(["--variants", "A:VYVY_FAST=0", "B:VYVY_FAST=1", "A2:VYVY_FAST=0", "--out-prefix", str(tmp_path / "cases-x"), "--", sys.executable, str(script)])
    assert rc == 0
    assert [json.loads((tmp_path / f"cases-x.{v}.json").read_text())["fast"] for v in ("A", "B", "A2")] == ["0", "1", "0"]


def test_a_bad_variant_name_is_refused():
    try:
        ab_run.parse_variants(["../x:K=1"])
    except ValueError:
        return
    raise AssertionError("name accepted")
