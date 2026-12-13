"""The package builder and installer (tools/package_app.py): what goes into the zip, what never does, and that nothing is overwritten or deleted that is not a program folder of VYVY."""

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import package_app as PA  # noqa: E402


def test_the_zip_holds_the_engine_and_its_data_files_but_no_models_or_tests(tmp_path):
    info = PA.build(tmp_path / "a.zip")
    names = zipfile.ZipFile(tmp_path / "a.zip").namelist()
    assert "APP_INFO.json" in names and "vyvy_core/product.py" in names and "core/operating_profiles.json" in names
    assert not any(n.startswith(("tests/", ".github/", "research/", "training/", "data/")) or n.endswith((".gguf", ".litertlm", ".pyc")) for n in names)
    assert info["files"] == len(names) - 1 and len(info["sha256"]) == 64


def test_an_existing_folder_is_not_overwritten_and_only_a_program_folder_is_removed(tmp_path):
    PA.build(tmp_path / "a.zip")
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "x.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(SystemExit, match="nicht leer"):
        PA.install(tmp_path / "a.zip", busy)
    with pytest.raises(SystemExit, match="kein Programmordner"):
        PA.remove(busy)
    assert (busy / "x.txt").exists()


def test_a_package_with_a_path_that_leaves_the_folder_is_refused(tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../outside.txt", "x")
    with pytest.raises(SystemExit, match="Unzulässiger Pfad"):
        PA.install(z, tmp_path / "app")
    assert not (tmp_path / "outside.txt").exists()
