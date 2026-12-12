"""Signed model updates: signature, compatibility, hashing while copying, atomic activation, rollback, one model at a time."""

import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import model_update as mu  # noqa: E402

KEY = ed25519.Ed25519PrivateKey.generate()
PRIV = KEY.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
PUB = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def package(tmp_path, name="p", rev="a" * 40, payload=b"weights", with_license=True, **kw):
    src = tmp_path / f"src-{rev[:4]}"
    src.mkdir(exist_ok=True)
    (src / "model.gguf").write_bytes(payload)
    lic = mu.add_license_files(src, "Apache License, Version 2.0 (Testtext)", "Basismodell, Änderung: Quantisierung (Testtext)") if with_license else []
    m = {"package": f"{name}/professional-8gb", "revision": rev, "files": [{"file": "model.gguf", "bytes": len(payload), "sha256": mu.sha256_file(src / "model.gguf")}, *lic], "core_api": [1, 3], "class": "professional-8gb", "memory_limit_mb": 8000,
         "runtime": "r@" + "c" * 40, "license": "apache-2.0", **kw}
    return mu.sign(m, PRIV), src


def test_a_signed_manifest_verifies_and_every_change_or_a_missing_signature_is_refused(tmp_path):
    m, _ = package(tmp_path)
    mu.verify(m, PUB)
    altered = {**m, "revision": "b" * 40}
    with pytest.raises(mu.UpdateError, match="ungültig"):
        mu.verify(altered, PUB)
    with pytest.raises(mu.UpdateError, match="nicht signiert"):
        mu.verify({k: v for k, v in m.items() if k != "signature"}, PUB)
    other = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    with pytest.raises(mu.UpdateError):
        mu.verify(m, other)


def test_compatibility_names_the_reason(tmp_path):
    m, _ = package(tmp_path)
    mu.check_compatibility(m, 2, "professional-8gb", 8000)
    for args, word in (((9, "professional-8gb", 8000), "Kern-Schnittstelle"), ((2, "edge-4gb", 8000), "Klasse"), ((2, "professional-8gb", 6000), "Speicherprofil")):
        with pytest.raises(mu.UpdateError, match=word):
            mu.check_compatibility(m, *args)
    with pytest.raises(mu.UpdateError, match="unvollständig"):
        mu.check_compatibility({"package": "x"}, 2, "professional-8gb", 8000)


def test_install_copies_with_hashing_and_one_wrong_byte_leaves_nothing_behind(tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    m, src = package(tmp_path)
    final = mu.install(m, src, store, PUB, 2, "professional-8gb", 8000)
    assert (final / "model.gguf").read_bytes() == b"weights" and (final / "manifest.json").exists() and not list(store.glob("**/*.staging"))
    with pytest.raises(mu.UpdateError, match="bereits installiert"):
        mu.install(m, src, store, PUB, 2, "professional-8gb", 8000)
    m2, src2 = package(tmp_path, rev="d" * 40, payload=b"other")
    (src2 / "model.gguf").write_bytes(b"othex")  # one byte changed after the manifest was made
    with pytest.raises(mu.UpdateError, match="SHA-256"):
        mu.install(m2, src2, store, PUB, 2, "professional-8gb", 8000)
    assert not list(store.glob("**/*.staging")) and not (store / "p__professional-8gb" / ("d" * 40)).exists()
    unsigned = {k: v for k, v in m2.items() if k != "signature"}
    with pytest.raises(mu.UpdateError, match="nicht signiert"):
        mu.install(unsigned, src2, store, PUB, 2, "professional-8gb", 8000)


class Runtime:
    def __init__(self, healthy_new=True):
        self.log, self.running, self.ok = [], None, healthy_new

    def stop(self, pkg):
        self.log.append(("stop", pkg))
        self.running = None

    def start(self, pkg):
        assert self.running is None, "two large models in memory at once"
        self.log.append(("start", pkg))
        self.running = pkg

    def healthy(self, pkg):
        return self.ok if "d" * 8 in pkg else True


def test_switch_stops_the_old_model_first_changes_the_pointer_only_when_the_new_one_is_healthy(tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    m1, s1 = package(tmp_path)
    d1 = mu.install(m1, s1, store, PUB, 2, "professional-8gb", 8000)
    rt = Runtime()
    r1 = mu.switch(store, d1, stop=rt.stop, start=rt.start, healthy=rt.healthy)
    assert r1["ok"] and mu.read_active(store)["active"] == str(d1.relative_to(store)) and mu.read_active(store)["previous"] is None
    m2, s2 = package(tmp_path, rev="d" * 40, payload=b"new")
    d2 = mu.install(m2, s2, store, PUB, 2, "professional-8gb", 8000)
    rt2 = Runtime(healthy_new=False)
    rt2.running = str(d1.relative_to(store))
    bad = mu.switch(store, d2, stop=rt2.stop, start=rt2.start, healthy=rt2.healthy)
    assert not bad["ok"] and "Gesundheitsprüfung" in bad["reason"] and mu.read_active(store)["active"] == str(d1.relative_to(store)) and rt2.running == str(d1.relative_to(store))  # back on the old, running
    rt3 = Runtime()
    rt3.running = str(d1.relative_to(store))
    good = mu.switch(store, d2, stop=rt3.stop, start=rt3.start, healthy=rt3.healthy)
    assert good["ok"] and mu.read_active(store) == {"active": str(d2.relative_to(store)), "previous": str(d1.relative_to(store))}
    back = mu.rollback(store, stop=rt3.stop, start=rt3.start, healthy=rt3.healthy)
    assert back["ok"] and mu.read_active(store)["active"] == str(d1.relative_to(store)) and rt3.running == str(d1.relative_to(store))


def test_the_store_shows_a_silent_change_of_weights_and_keeps_only_the_active_and_the_previous_package(tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    dirs = []
    for rev, payload in (("a" * 40, b"one"), ("e" * 40, b"two"), ("f" * 40, b"three")):
        m, s = package(tmp_path, rev=rev, payload=payload)
        dirs.append(mu.install(m, s, store, PUB, 2, "professional-8gb", 8000))
    assert mu.verify_store(store, deep=True) == []
    (dirs[0] / "model.gguf").write_bytes(b"ONE")  # same size, other bytes: only the deep check sees it
    assert mu.verify_store(store) == [] and "SHA-256 weicht ab" in mu.verify_store(store, deep=True)[0]
    (dirs[1] / "model.gguf").write_bytes(b"tw")
    assert "andere Größe" in " ".join(mu.verify_store(store))
    rt = Runtime()
    mu.switch(store, dirs[1], stop=rt.stop, start=rt.start, healthy=lambda p: True)
    mu.switch(store, dirs[2], stop=rt.stop, start=rt.start, healthy=lambda p: True)
    removed = mu.prune(store)
    assert removed == [str(dirs[0].relative_to(store))] and not dirs[0].exists() and dirs[1].exists() and dirs[2].exists()


def test_a_package_without_license_text_or_notice_is_not_installed_li02(tmp_path):
    m, src = package(tmp_path, with_license=False)
    assert mu.license_problems(m) == ["LICENSE-Datei fehlt im Paket", "NOTICE-Datei fehlt im Paket"]
    with pytest.raises(mu.UpdateError, match="Lizenzunterlagen fehlen"):
        mu.install(m, src, tmp_path / "store", PUB, 2, "professional-8gb", 8000)
    assert not (tmp_path / "store").exists() or not any((tmp_path / "store").iterdir())
    only_license, src2 = package(tmp_path, rev="b" * 40, with_license=False)
    (src2 / "LICENSE").write_text("Apache License", encoding="utf-8")
    only_license = mu.sign({**only_license, "files": [*only_license["files"], {"file": "LICENSE", "bytes": 14, "sha256": mu.sha256_file(src2 / "LICENSE")}]}, PRIV)
    assert mu.license_problems(only_license) == ["NOTICE-Datei fehlt im Paket"]


def test_a_package_with_both_files_installs_and_the_files_are_part_of_the_signature_li02(tmp_path):
    m, src = package(tmp_path)
    assert mu.license_problems(m) == []
    final = mu.install(m, src, tmp_path / "store", PUB, 2, "professional-8gb", 8000)
    assert (final / "LICENSE").is_file() and (final / "NOTICE").is_file()
    stripped = {**m, "files": [f for f in m["files"] if f["file"] != "NOTICE"]}
    with pytest.raises(mu.UpdateError, match="ungültig"):
        mu.verify(stripped, PUB)


def test_an_expired_package_is_refused_and_a_package_without_expiry_still_installs(tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    m, src = package(tmp_path, rev="e" * 40, expires="2026-12-01T00:00:00Z")
    with pytest.raises(mu.UpdateError, match="abgelaufen"):
        mu.install(m, src, store, PUB, 2, "professional-8gb", 8000, now="2026-12-13T10:00:00Z")
    ok, src2 = package(tmp_path, rev="f" * 40, expires="2027-01-01T00:00:00Z")
    assert mu.install(ok, src2, store, PUB, 2, "professional-8gb", 8000, now="2026-12-13T10:00:00Z").exists()
    plain, src3 = package(tmp_path, rev="1" * 40)
    assert mu.install(plain, src3, store, PUB, 2, "professional-8gb", 8000).exists()


def test_a_signed_older_package_cannot_replace_a_newer_one_but_the_rollback_still_works(tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    new, src = package(tmp_path, rev="2" * 40, sequence=5)
    mu.install(new, src, store, PUB, 2, "professional-8gb", 8000)
    old, src_old = package(tmp_path, rev="3" * 40, payload=b"older", sequence=4)
    with pytest.raises(mu.UpdateError, match="Rückfallangriff"):
        mu.install(old, src_old, store, PUB, 2, "professional-8gb", 8000)
    newer, src_n = package(tmp_path, rev="4" * 40, payload=b"newest", sequence=6)
    assert mu.install(newer, src_n, store, PUB, 2, "professional-8gb", 8000).exists()
