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


# ── file system confinement (Linux, Landlock) ──────────────────────────────────

from vsae.guard import landlock  # noqa: E402

needs_landlock = pytest.mark.skipif(platform.system() != "Linux" or landlock.abi_version() == 0,
                                    reason="needs Linux with Landlock (not available here; the Tests workflow runs it on a Linux runner)")


def test_where_landlock_is_not_available_the_result_says_so_and_never_claims_confinement():
    if platform.system() == "Windows":  # the isolation is not written for Windows: it fails closed instead of running the child unconfined
        with pytest.raises(IsolationUnavailable):
            run_isolated(f"{PROBE}:echo", {"value": 1})
        return
    out = run_isolated(f"{PROBE}:echo", {"value": 1})
    fs = out["enforced"]["file_system"]
    if platform.system() == "Linux" and landlock.abi_version():
        assert fs.startswith("landlock:abi=")
    else:
        assert "landlock" not in fs
    if platform.system() != "Linux" or not landlock.abi_version():
        with pytest.raises(IsolationUnavailable):
            run_isolated(f"{PROBE}:echo", {"value": 1}, Limits(require_file_confinement=True))


@needs_landlock
def test_the_confined_child_cannot_read_outside_what_it_was_given(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("geheim", encoding="utf-8")
    allowed = tmp_path / "erlaubt.txt"
    allowed.write_text("ok", encoding="utf-8")
    other = Path("/etc/hostname")
    denied = run_isolated(f"{PROBE}:read_path", {"path": str(secret)}, Limits(allow_read=[allowed]))
    assert denied["result"] == {"read": False, "error": "PermissionError"} and denied["enforced"]["file_system"].startswith("landlock")
    assert run_isolated(f"{PROBE}:read_path", {"path": str(allowed)}, Limits(allow_read=[allowed]))["result"]["read"] is True
    if other.exists():
        assert run_isolated(f"{PROBE}:read_path", {"path": str(other)}, Limits(allow_read=[allowed]))["result"]["read"] is False


@needs_landlock
def test_the_confined_child_writes_only_in_its_temporary_directory(tmp_path):
    outside = tmp_path / "ausserhalb.txt"
    assert run_isolated(f"{PROBE}:write_path", {"path": str(outside)})["result"] == {"written": False, "error": "PermissionError"}
    assert not outside.exists()
    assert run_isolated(f"{PROBE}:write_path", {"path": "innen.txt"})["result"] == {"written": True}  # relative to its own directory


@needs_landlock
def test_the_confined_child_cannot_list_the_users_directories_and_the_requirement_flag_passes():
    assert run_isolated(f"{PROBE}:list_dir", {"path": str(Path.home())})["result"]["listed"] is False
    assert run_isolated(f"{PROBE}:echo", {"value": 2}, Limits(require_file_confinement=True))["result"]["value"] == 2


@needs_landlock
def test_confinement_can_be_switched_off_and_is_then_reported_as_not_confined(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("a", encoding="utf-8")
    out = run_isolated(f"{PROBE}:read_path", {"path": str(f)}, Limits(confine_files=False))
    assert out["result"]["read"] is True and out["enforced"]["file_system"] == "not confined"
