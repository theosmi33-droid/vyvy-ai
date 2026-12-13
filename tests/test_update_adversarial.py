"""Updates under attack and under failure, at the level of the consumer entry (vyvy_core/product.py): after EVERY failure the active package is the one that was active before, the diagnosis is clean, and nothing
half-installed stays behind. Manipulated packages, wrong signatures, expired and older packages, an update that dies in the middle, a model that does not become healthy, a damaged file."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_product import host, key_file, package, sixteen_gb_machine  # noqa: E402,F401
from vyvy_core import model_update as mu  # noqa: E402
from vyvy_core import product as P  # noqa: E402


@pytest.fixture
def installed(tmp_path, key_file):
    d = tmp_path / "data"
    assert P.setup(d, package(tmp_path, "a1" + "0" * 38, sequence=1), key_file, backend="stand_in")["ok"]
    return d, P.active_package(d), key_file


def unchanged(d, active):
    assert P.active_package(d) == active
    assert P.diagnose(d)["ok"] is True
    assert not list((d / "store").glob("**/*.staging"))


def test_a_package_signed_by_another_signature_is_refused(tmp_path, installed):
    d, active, key = installed
    other = tmp_path / "other.key"
    other.write_text("00" * 32, encoding="utf-8")
    r = P.update(d, package(tmp_path, "b2" + "0" * 38, sequence=2), other)
    assert r["ok"] is False
    unchanged(d, active)


def test_every_changed_field_of_the_manifest_breaks_the_signature(tmp_path, installed):
    d, active, key = installed
    for i, (field, value) in enumerate((("revision", "c3" + "0" * 38), ("class", "edge-4gb"), ("memory_limit_mb", 1), ("sequence", 99), ("runtime", "evil@" + "d" * 40))):
        src = package(tmp_path, f"{0xd0 + i:02x}" + "0" * 38, sequence=2)  # a fresh package folder for each field
        m = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
        m[field] = value
        (src / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        assert P.update(d, src, key)["ok"] is False, field
        unchanged(d, active)


def test_an_expired_and_an_older_package_are_refused_even_with_a_valid_signature(tmp_path, installed):
    d, active, key = installed
    assert P.update(d, package(tmp_path, "f6" + "0" * 38, sequence=2, expires="2020-01-01T00:00:00Z"), key)["ok"] is False
    unchanged(d, active)
    older = P.update(d, package(tmp_path, "07" + "0" * 38, sequence=1), key)  # the same sequence as the installed one: not higher
    assert older["ok"] is False and "Rückfallangriff" in older["message"]
    unchanged(d, active)


def test_an_update_that_dies_in_the_middle_of_the_copy_leaves_nothing_and_the_old_version_runs(tmp_path, installed, monkeypatch):
    d, active, key = installed
    real = mu.hashlib.sha256

    class Dying:
        def __init__(self):
            self.h = real()

        def update(self, b):
            raise OSError("Strom weg")

        def hexdigest(self):
            return self.h.hexdigest()

    pkg = package(tmp_path, "18" + "0" * 38, sequence=2)  # built first: the failure is injected only into the copy of the update
    monkeypatch.setattr(mu.hashlib, "sha256", lambda *a, **k: Dying())
    r = P.update(d, pkg, key)
    monkeypatch.undo()
    assert r["ok"] is False
    unchanged(d, active)


def test_a_new_model_that_does_not_become_healthy_is_taken_back_and_the_old_one_stays_active(tmp_path, installed, monkeypatch):
    d, active, key = installed
    monkeypatch.setattr(P.mu, "switch", lambda store, new, stop, start, healthy: {"active": active, "previous": None, "ok": False, "reason": "Gesundheitsprüfung des neuen Modells fehlgeschlagen"})
    r = P.update(d, package(tmp_path, "29" + "0" * 38, sequence=2), key)
    assert r["ok"] is False and "zurückgenommen" in r["message"]
    assert P.active_package(d) == active


def test_a_model_file_damaged_after_the_update_is_found_and_the_rollback_restores_the_last_working_version(tmp_path, installed):
    d, active, key = installed
    up = P.update(d, package(tmp_path, "3a" + "0" * 38, sequence=2, payload=b"newer weights"), key)
    assert up["ok"]
    new_file = next((d / "store" / up["active_package"]).glob("model.gguf"))
    new_file.write_bytes(b"cosmic ray")
    assert P.diagnose(d)["ok"] is False
    # the rollback checks the OLD package (healthy), so it works while the new one is damaged
    store = d / "store"
    old_dir = store / active
    assert not mu.verify_store(store, deep=True) == [] and old_dir.exists()
    r = mu.rollback(store, stop=lambda x: None, start=lambda x: None, healthy=lambda x: not [p for p in mu.verify_store(store, deep=True) if p.startswith(x)])
    assert r["ok"] and r["active"] == active


def test_a_staging_folder_left_by_an_earlier_crash_does_not_block_or_poison_the_next_update(tmp_path, installed):
    d, active, key = installed
    pkg = package(tmp_path, "4b" + "0" * 38, sequence=2, payload=b"v2")
    leftover = d / "store" / "stand-in__professional-8gb" / ("4b" + "0" * 38 + ".staging")
    leftover.mkdir(parents=True)
    (leftover / "model.gguf").write_bytes(b"half")
    r = P.update(d, pkg, key)
    assert r["ok"] is True and not list((d / "store").glob("**/*.staging"))
