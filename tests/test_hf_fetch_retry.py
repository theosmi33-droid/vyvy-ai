"""Download with a permitted retry (tools/hf_fetch_pinned.py): a rate limit is waited out as the provider says, a wrong request is not repeated, an infrastructure failure is told apart from a wrong file."""

from __future__ import annotations

import io
import sys
import urllib.error
from email.message import Message
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import hf_fetch_pinned as H  # noqa: E402


def http(code, **headers):
    m = Message()
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    return urllib.error.HTTPError("https://x", code, "x", m, io.BytesIO(b""))


class Opener:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def __call__(self, url, timeout):
        self.calls += 1
        o = self.outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        return o


def test_a_rate_limit_is_waited_out_for_the_time_the_provider_names_and_then_succeeds():
    waits = []
    op = Opener(http(429, Retry_After="7"), http(429, RateLimit='"api";r=0;t=12'), "OK")
    assert H.open_with_retry("https://x", 5, opener=op, sleep=waits.append, log=lambda m: None) == "OK"
    assert waits == [7.0, 12.0] and op.calls == 3


def test_the_wait_is_capped_and_without_a_hint_it_grows():
    assert H.wait_seconds(http(429, Retry_After="99999"), 0) == H.MAX_WAIT
    assert [H.wait_seconds(None, a) for a in range(4)] == [5.0, 10.0, 20.0, 40.0]


def test_a_server_error_and_a_timeout_are_retried_a_missing_file_is_not():
    waits = []
    assert H.open_with_retry("u", 5, opener=Opener(http(503), TimeoutError(), "OK"), sleep=waits.append, log=lambda m: None) == "OK" and len(waits) == 2
    op = Opener(http(404), "never")
    try:
        H.open_with_retry("u", 5, opener=op, sleep=waits.append, log=lambda m: None)
        raise AssertionError("404 must be raised at once")
    except urllib.error.HTTPError as e:
        assert e.code == 404 and op.calls == 1  # negative control: waiting does not help against a wrong request


def test_after_five_failed_attempts_the_failure_is_an_infrastructure_failure_with_four_waits():
    waits, logs = [], []
    op = Opener(*[http(429) for _ in range(H.MAX_ATTEMPTS)])
    try:
        H.open_with_retry("u", 5, opener=op, sleep=waits.append, log=logs.append)
        raise AssertionError("must give up")
    except H.InfraError:
        assert op.calls == H.MAX_ATTEMPTS and len(waits) == H.MAX_ATTEMPTS - 1 and all('"infra": "http_429"' in m for m in logs)


def test_the_exit_codes_tell_infrastructure_from_a_wrong_file(tmp_path, monkeypatch):
    import json

    info = json.dumps({"siblings": [{"rfilename": "m.bin", "size": 3, "lfs": {"sha256": "0" * 64}}]}).encode()
    monkeypatch.setattr(H.hf_preflight, "plan_download", lambda *a, **k: {"ok": True, "why": "", "bytes": 3, "files": ["m.bin"]})
    args = ["--repo", "a/b", "--revision", "a" * 40, "--pattern", "m.bin", "--max-bytes", "10", "--verify-sha"]

    def rate_limited(url, timeout, **kw):
        if "/api/" in url:
            return io.BytesIO(info)
        raise H.InfraError("429 after five attempts")

    monkeypatch.setattr(H, "open_with_retry", rate_limited)
    assert H.main([*args, "--out", str(tmp_path / "o")]) == 4  # the provider did not deliver: infrastructure

    monkeypatch.setattr(H, "open_with_retry", lambda url, timeout, **kw: io.BytesIO(info) if "/api/" in url else io.BytesIO(b"abc"))
    assert H.main([*args, "--out", str(tmp_path / "p")]) == 3  # a delivered file with another checksum: a product problem


def test_an_unchanged_file_that_is_already_there_is_not_downloaded_again(tmp_path, monkeypatch):
    import hashlib
    import json

    data = b"model"
    info = json.dumps({"siblings": [{"rfilename": "m.bin", "size": 5, "lfs": {"sha256": hashlib.sha256(data).hexdigest()}}]}).encode()
    out = tmp_path / "o"
    out.mkdir()
    (out / "m.bin").write_bytes(data)
    fetched = []
    monkeypatch.setattr(H.hf_preflight, "plan_download", lambda *a, **k: {"ok": True, "why": "", "bytes": 5, "files": ["m.bin"]})
    monkeypatch.setattr(H, "open_with_retry", lambda url, t, **k: (fetched.append(url), io.BytesIO(info))[1] if "/api/" in url else (_ for _ in ()).throw(AssertionError("downloaded again")))
    assert H.main(["--repo", "a/b", "--revision", "a" * 40, "--pattern", "m.bin", "--out", str(out), "--max-bytes", "10", "--verify-sha"]) == 0
