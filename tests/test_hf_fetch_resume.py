"""tools/hf_fetch_pinned.download_file: a connection that breaks in the middle of the body continues from the bytes on the disk, a server without Range starts again, attempts are bounded."""

import http.client
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import hf_fetch_pinned as H  # noqa: E402


class Resp:
    def __init__(self, data: bytes, status: int = 200, fail_after: int | None = None):
        self.data, self.status, self.pos, self.fail_after = data, status, 0, fail_after

    def read(self, n):
        if self.fail_after is not None and self.pos >= self.fail_after:
            raise http.client.IncompleteRead(b"")
        end = min(self.pos + n, len(self.data), self.fail_after if self.fail_after is not None else len(self.data))
        chunk, self.pos = self.data[self.pos:end], end
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_opener(full: bytes, plan):
    calls = []

    def opener(req, timeout=None):
        rng = req.headers.get("Range") if hasattr(req, "headers") else None
        start = int(rng.split("=")[1].rstrip("-")) if rng else 0
        calls.append(start)
        step = plan.pop(0) if plan else {}
        if step.get("no_range"):
            return Resp(full, 200, step.get("fail_after"))
        return Resp(full[start:], 206 if start else 200, step.get("fail_after"))

    return opener, calls


def test_a_break_in_the_middle_resumes_from_the_bytes_on_disk(tmp_path):
    full = bytes(range(256)) * 4000
    opener, calls = make_opener(full, [{"fail_after": 300_000}, {"fail_after": 200_000}, {}])
    dest, total = tmp_path / "f.bin", [0]
    H.download_file("https://x/f", dest, len(full), opener=opener, sleep=lambda s: None, log=lambda m: None, counter=total)
    assert dest.read_bytes() == full and calls == [0, 300_000, 500_000] and total[0] == len(full)


def test_a_server_without_range_support_starts_the_file_again(tmp_path):
    full = b"abcdefgh" * 100_000
    opener, calls = make_opener(full, [{"fail_after": 100_000}, {"no_range": True}])
    dest = tmp_path / "f.bin"
    H.download_file("https://x/f", dest, len(full), opener=opener, sleep=lambda s: None, log=lambda m: None)
    assert dest.read_bytes() == full


def test_attempts_are_bounded_and_the_failure_is_an_infrastructure_failure(tmp_path):
    full = b"z" * 1_000_000
    opener, calls = make_opener(full, [{"fail_after": 0}] * 20)
    with pytest.raises(H.InfraError):
        H.download_file("https://x/f", tmp_path / "f.bin", len(full), opener=opener, sleep=lambda s: None, log=lambda m: None)
    assert len(calls) <= H.MAX_ATTEMPTS + 1
