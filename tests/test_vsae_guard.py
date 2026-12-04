"""vsae.guard: default deny, validated arguments, confined paths and hosts, confirmation bound to the exact arguments, stop switch, audit chain."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.guard.gate import IRREVERSIBLE, MODEL, READ, UNTRUSTED, USER, WRITE, Audit, Gate, Param, Request, Tool  # noqa: E402

TOOLS = [Tool("read_note", READ, {"path": Param("path")}),
         Tool("write_note", WRITE, {"path": Param("path"), "text": Param("str", max_len=100)}),
         Tool("send_mail", IRREVERSIBLE, {"to": Param("str", pattern=r"[^@\s]+@[^@\s]+"), "subject": Param("str", max_len=80)}),
         Tool("fetch", READ, {"url": Param("url")}),
         Tool("set_count", WRITE, {"n": Param("int", minimum=0, maximum=10), "mode": Param("enum", choices=("a", "b"), required=False)})]
GRANTS = {"acme": {"clerk": {"read_note": True, "write_note": True, "send_mail": True, "fetch": True, "set_count": True}, "guest": {"read_note": True}},
          "other": {"clerk": {"read_note": True}}}


@pytest.fixture
def gate(tmp_path):
    (tmp_path / "acme").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "outside.txt").write_text("secret")
    (tmp_path / "acme" / "link").symlink_to(tmp_path / "outside.txt")
    return Gate(TOOLS, GRANTS, {"acme": tmp_path / "acme", "other": tmp_path / "other"}, hosts={"acme": ["example.org"]}, per_minute=5)


def req(tool, args, tenant="acme", role="clerk", origin=USER):
    return Request(tenant, role, tool, args, origin)


def test_default_deny(gate):
    assert not gate.authorize(req("shell", {"cmd": "ls"})).allowed
    assert not gate.authorize(req("write_note", {"path": "a.txt", "text": "x"}, role="guest")).allowed
    assert not gate.authorize(req("write_note", {"path": "a.txt", "text": "x"}, tenant="nobody")).allowed
    assert gate.authorize(req("read_note", {"path": "a.txt"})).allowed


def test_grants_do_not_cross_tenants(gate):
    assert not gate.authorize(req("write_note", {"path": "a.txt", "text": "x"}, tenant="other")).allowed
    assert not gate.authorize(req("read_note", {"path": "../acme/a.txt"}, tenant="other")).allowed


def test_arguments_are_validated(gate):
    for args in ({"path": "a.txt"}, {"path": "a.txt", "text": "x", "extra": 1}, {"path": "a.txt", "text": 5}, {"path": "a.txt", "text": "x" * 101}, {"path": "a\x00.txt", "text": "x"}):
        assert not gate.authorize(req("write_note", args)).allowed
    assert not gate.authorize(req("set_count", {"n": True})).allowed
    assert not gate.authorize(req("set_count", {"n": 11})).allowed
    assert not gate.authorize(req("set_count", {"n": 1, "mode": "c"})).allowed
    assert gate.authorize(req("set_count", {"n": 1, "mode": "a"})).allowed


def test_paths_stay_in_the_tenant_folder_symlinks_included(gate):
    assert not gate.authorize(req("read_note", {"path": "../outside.txt"})).allowed
    assert not gate.authorize(req("read_note", {"path": "/etc/passwd"})).allowed
    assert not gate.authorize(req("read_note", {"path": "link"})).allowed
    assert gate.authorize(req("read_note", {"path": "sub/ok.txt"})).allowed


@pytest.mark.parametrize("url", ["http://example.org/x", "https://example.org.evil.test/", "https://127.0.0.1/", "https://[::1]/", "https://10.0.0.5/",
                                 "https://localhost/", "https://user:pw@example.org/", "https://other.org/", "ftp://example.org/"])
def test_urls_are_confined(gate, url):
    assert not gate.authorize(req("fetch", {"url": url})).allowed


def test_an_allowed_host_passes(gate):
    assert gate.authorize(req("fetch", {"url": "https://example.org/page"})).allowed


def test_a_write_the_model_or_a_document_asked_for_needs_confirmation_bound_to_its_arguments(gate):
    r = req("write_note", {"path": "a.txt", "text": "hello"}, origin=UNTRUSTED)
    d = gate.authorize(r)
    assert not d.allowed and d.needs_confirmation and d.confirmation_id
    changed = req("write_note", {"path": "a.txt", "text": "other"}, origin=UNTRUSTED)
    assert not gate.approve(d.confirmation_id, changed).allowed
    d2 = gate.authorize(r)
    assert gate.approve(d2.confirmation_id, r).allowed
    assert not gate.approve(d2.confirmation_id, r).allowed  # used once
    assert gate.authorize(req("write_note", {"path": "a.txt", "text": "hello"}, origin=USER)).allowed  # the user's own request needs none
    assert gate.authorize(req("write_note", {"path": "a.txt", "text": "hello"}, origin=MODEL)).needs_confirmation


def test_irreversible_actions_always_need_confirmation_even_from_the_user(gate):
    r = req("send_mail", {"to": "a@b.de", "subject": "Hallo"})
    d = gate.authorize(r)
    assert not d.allowed and d.needs_confirmation
    assert gate.approve(d.confirmation_id, r).allowed


def test_confirmations_expire():
    now = [0.0]
    g = Gate(TOOLS, GRANTS, {"acme": "/tmp"}, clock=lambda: now[0], confirm_ttl=10)
    r = req("send_mail", {"to": "a@b.de", "subject": "x"})
    cid = g.authorize(r).confirmation_id
    now[0] = 11
    assert g.approve(cid, r).reason == "confirmation expired"


def test_stop_switch_blocks_everything_including_pending_confirmations(gate):
    r = req("send_mail", {"to": "a@b.de", "subject": "x"})
    cid = gate.authorize(r).confirmation_id
    gate.stop()
    assert not gate.authorize(req("read_note", {"path": "a.txt"})).allowed
    assert not gate.approve(cid, r).allowed
    gate.resume()
    assert gate.authorize(req("read_note", {"path": "a.txt"})).allowed


def test_rate_limit_per_tenant(gate):
    results = [gate.authorize(req("read_note", {"path": "a.txt"})).allowed for _ in range(7)]
    assert results == [True] * 5 + [False] * 2
    assert gate.authorize(req("read_note", {"path": "a.txt"}, tenant="other")).allowed


def test_audit_chain_detects_changes_and_survives_a_restart(tmp_path):
    log = tmp_path / "audit.jsonl"
    g = Gate(TOOLS, GRANTS, {"acme": tmp_path}, audit=Audit(log))
    for i in range(3):
        g.authorize(req("read_note", {"path": f"{i}.txt"}))
    assert g.audit.verify() and Audit(log).verify() and len(Audit(log).entries) == 3
    reloaded = Audit(log)
    reloaded.entries[1]["allowed"] = False
    assert not reloaded.verify()
    del reloaded.entries[0]
    assert not reloaded.verify()
    assert "hello" not in log.read_text()  # arguments are logged as a hash, never as text
