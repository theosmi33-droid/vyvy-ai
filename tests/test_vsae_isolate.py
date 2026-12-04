"""Process isolation: limits that the system enforces are tested for their effect; limits it cannot enforce must be reported as such."""

import platform
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vsae.guard.isolate import IsolatedFailure, IsolationUnavailable, Limits, run_isolated  # noqa: E402

posix_only = pytest.mark.skipif(platform.system() == "Windows", reason="process isolation is written for POSIX systems")
PROBE = "vsae.guard._probe"


@posix_only
def test_a_plain_call_returns_its_json_and_reports_what_was_enforced():
    out = run_isolated(f"{PROBE}:echo", {"value": [1, "ä"]})
    assert out["result"] == {"value": [1, "ä"]}
    assert out["enforced"]["cpu_seconds"] == 20 and out["enforced"]["network"] in ("unshare", "sandbox-exec", "none")


@posix_only
def test_the_environment_is_scrubbed_and_the_directory_is_empty():
    keys = run_isolated(f"{PROBE}:environment", {})["result"]
    assert keys["cwd_is_empty"] is True
    assert not set(keys["keys"]) & {"HOME", "GITHUB_TOKEN", "KAGGLE_KEY", "ANTHROPIC_API_KEY", "HTTP_PROXY", "AWS_SECRET_ACCESS_KEY"}


@posix_only
def test_only_vsae_functions_can_be_named():
    for bad in ("os:system", "subprocess:run", "vsae:echo", "vsae.guard._probe:echo;ls", "vsae.guard._probe:__import__x y"):
        with pytest.raises(ValueError):
            run_isolated(bad, {})


@posix_only
def test_wall_time_ends_a_sleeping_child():
    with pytest.raises(IsolatedFailure, match="wall time"):
        run_isolated(f"{PROBE}:sleep", {"seconds": 60}, Limits(wall_seconds=1.5))


@posix_only
def test_cpu_limit_ends_a_spinning_child():
    with pytest.raises(IsolatedFailure, match="cpu time|ended"):
        run_isolated(f"{PROBE}:spin", {"seconds": 60}, Limits(cpu_seconds=1, wall_seconds=30))


@posix_only
@pytest.mark.skipif(platform.system() == "Darwin", reason="macOS does not enforce an address-space limit")
def test_memory_limit_stops_a_hog():
    with pytest.raises(IsolatedFailure):
        run_isolated(f"{PROBE}:hog", {"megabytes": 3000}, Limits(memory_mb=300, wall_seconds=30))


@posix_only
def test_file_size_limit_and_output_cap():
    with pytest.raises(IsolatedFailure):
        run_isolated(f"{PROBE}:write_big", {"megabytes": 64}, Limits(file_write_mb=1))
    with pytest.raises(IsolatedFailure, match="output too large"):
        run_isolated(f"{PROBE}:flood", {"megabytes": 4}, Limits(output_bytes=1024 * 1024))


@posix_only
def test_network_is_denied_where_the_system_can_and_reported_where_it_cannot():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    try:
        out = run_isolated(f"{PROBE}:connect", {"port": port})
        if out["enforced"]["network"] == "none":
            pytest.skip("this system cannot deny the network to a child; the result says so (enforced.network = none)")
        assert out["result"]["connected"] is False
        try:
            run_isolated(f"{PROBE}:echo", {}, Limits(require_network_denial=True))
        except IsolationUnavailable:
            raise AssertionError("it was enforceable a moment ago") from None
    finally:
        server.close()


@posix_only
def test_a_system_without_network_denial_refuses_when_denial_is_required(monkeypatch):
    from vsae.guard import isolate

    monkeypatch.setattr(isolate, "_network_wrapper", lambda command, tmp: (command, "none"))
    with pytest.raises(IsolationUnavailable):
        run_isolated(f"{PROBE}:echo", {}, Limits(require_network_denial=True))


@pytest.mark.skipif(platform.system() != "Darwin", reason="file confinement is only written for sandbox-exec (macOS)")
def test_on_macos_the_child_cannot_write_outside_its_directory(tmp_path):
    target = tmp_path / "outside.txt"
    out = run_isolated(f"{PROBE}:write_outside", {"path": str(target)})
    if out["enforced"]["network"] != "sandbox-exec":
        pytest.skip("sandbox-exec is not available")
    assert out["result"]["written"] is False and not target.exists()
