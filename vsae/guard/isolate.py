"""Run untrusted work (reading a document, converting a file) in a separate process with limits, outside the model's process and memory.

What is enforced, and what is only reported. `run_isolated` starts a fresh interpreter (`python -I`, no site, no user paths) in its own session
and process group, in an empty temporary directory, with a scrubbed environment (no HOME, no tokens, no proxy), and:

  * CPU seconds (RLIMIT_CPU), open files, size of files it may write (RLIMIT_FSIZE), address space (RLIMIT_AS where the system has it),
  * a wall-clock time after which the whole process group is ended,
  * a cap on how much output the parent accepts,
  * no network: Linux `unshare --net` (a user namespace is needed), macOS `sandbox-exec` with a deny-network profile.

Every limit the system could not apply is named in `enforced` of the result, never silently dropped. With `require_network_denial=True` the call
refuses to run when the network cannot be denied (`IsolationUnavailable`). File system: on Linux the child confines itself with Landlock
(vsae/guard/landlock.py) before it calls the target: it may read the interpreter, its libraries, the vsae package and the files named in
`Limits.allow_read`, and write only its temporary directory; `enforced["file_system"]` says "landlock" or why not. With `require_file_confinement=True`
the call refuses to run (`IsolationUnavailable`) when that is not possible. On macOS writes are limited by sandbox-exec to the temporary directory,
reads are not confined. Windows is not covered (job objects are not written).

The parent never trusts the child's answer: it is JSON, size-capped, and the caller validates it (for documents: `schema.validate`).
Only functions of the `vsae.` package can be named as a target, and never a name taken from file content.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_PREFIX = "vsae."


class IsolationUnavailable(RuntimeError):
    """A required restriction cannot be applied on this system."""


class IsolatedFailure(RuntimeError):
    """The child failed or was ended; `reason` says how."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason, self.detail = reason, detail


@dataclass
class Limits:
    cpu_seconds: int = 20
    wall_seconds: float = 60.0
    memory_mb: int = 1024
    open_files: int = 64
    file_write_mb: int = 16
    output_bytes: int = 50 * 1024 * 1024
    require_network_denial: bool = False
    require_file_confinement: bool = False
    confine_files: bool = True
    allow_read: list = field(default_factory=list)  # files or directories the child may read besides its own code (Linux, Landlock)
    enforced: dict = field(default_factory=dict)


def _network_wrapper(command: list[str], tmp: str) -> tuple[list[str], str]:
    """The command prefixed so the child has no network, and what was done: 'unshare', 'sandbox-exec' or 'none'."""
    system = platform.system()
    if system == "Linux" and shutil.which("unshare"):
        probe = subprocess.run(["unshare", "--net", "--map-root-user", "true"], capture_output=True, timeout=10)
        if probe.returncode == 0:
            return ["unshare", "--net", "--map-root-user", *command], "unshare"
    if system == "Darwin" and shutil.which("sandbox-exec"):
        profile = f'(version 1)(allow default)(deny network*)(deny file-write* (require-not (subpath "{tmp}")) (require-not (subpath "/dev")))'
        probe = subprocess.run(["sandbox-exec", "-p", profile, "true"], capture_output=True, timeout=10)
        if probe.returncode == 0:
            return ["sandbox-exec", "-p", profile, *command], "sandbox-exec"
    return command, "none"


def _preexec(limits: Limits):
    def apply() -> None:
        import resource

        os.setsid()
        os.umask(0o077)
        for name, value in (("RLIMIT_CPU", limits.cpu_seconds), ("RLIMIT_NOFILE", limits.open_files), ("RLIMIT_FSIZE", limits.file_write_mb * 1024 * 1024),
                            ("RLIMIT_CORE", 0)):
            lim = getattr(resource, name, None)
            if lim is not None:
                try:
                    resource.setrlimit(lim, (value, value))
                except (ValueError, OSError):
                    pass
        if hasattr(resource, "RLIMIT_AS") and platform.system() != "Darwin":
            try:
                resource.setrlimit(resource.RLIMIT_AS, (limits.memory_mb * 1024 * 1024,) * 2)
            except (ValueError, OSError):
                pass

    return apply


def _applied(limits: Limits) -> dict:
    return {"cpu_seconds": limits.cpu_seconds, "open_files": limits.open_files, "file_write_mb": limits.file_write_mb, "wall_seconds": limits.wall_seconds,
            "memory_mb": limits.memory_mb if platform.system() != "Darwin" else None, "output_bytes": limits.output_bytes}


def run_isolated(target: str, args: dict, limits: Limits | None = None) -> dict:
    """Call `module:function` of the vsae package in an isolated child with one JSON argument; returns {"result": ..., "enforced": {...}}."""
    limits = limits or Limits()
    module, _, func = target.partition(":")
    if not (module.startswith(ALLOWED_PREFIX) and func.isidentifier() and all(p.isidentifier() for p in module.split("."))):
        raise ValueError(f"target {target!r} is not a function of the vsae package")
    if platform.system() == "Windows":
        raise IsolationUnavailable("process isolation is not written for Windows")
    with tempfile.TemporaryDirectory(prefix="vyvy-iso-") as tmp:
        base = [sys.executable, "-I", str(Path(__file__).resolve().parent / "isolate_child.py"), module, func]
        landlock_abi = 0
        if platform.system() == "Linux" and limits.confine_files:
            from . import landlock

            landlock_abi = landlock.abi_version()
            if landlock_abi:
                base += ["--confine", json.dumps({"tmp": tmp, "read": [str(p) for p in limits.allow_read]})]
        if limits.require_file_confinement and platform.system() == "Linux" and not landlock_abi:
            raise IsolationUnavailable("the file system cannot be confined on this kernel (Landlock is not available)")
        if limits.require_file_confinement and platform.system() != "Linux":
            raise IsolationUnavailable("file confinement is written for Linux (Landlock) only")
        command, network = _network_wrapper(base, tmp)
        if network == "none" and limits.require_network_denial:
            raise IsolationUnavailable("the network cannot be denied on this system (no unprivileged namespace, no sandbox-exec)")
        env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": tmp}
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=tmp, env=env,
                                preexec_fn=_preexec(limits))  # noqa: PLW1509  (the limits must be set before the interpreter starts)
        try:
            out, err = proc.communicate(json.dumps(args).encode("utf-8"), timeout=limits.wall_seconds)
        except subprocess.TimeoutExpired:
            _end_group(proc)
            proc.communicate()
            raise IsolatedFailure("wall time exceeded", f"{limits.wall_seconds} s") from None
        finally:
            if proc.poll() is None:
                _end_group(proc)
    marker = [line for line in err.decode("utf-8", "replace").splitlines() if line.startswith("VYVY_FS=")]
    fs = marker[-1][len("VYVY_FS="):] if marker else ("temporary directory only (sandbox-exec writes)" if platform.system() == "Darwin" else "not confined")
    enforced = {**_applied(limits), "network": network, "file_system": fs}
    if limits.require_file_confinement and not fs.startswith("landlock"):
        raise IsolationUnavailable(f"the file system was not confined: {fs}")
    if len(out) > limits.output_bytes:
        raise IsolatedFailure("output too large", f"{len(out)} bytes")
    if proc.returncode != 0:
        signal = -proc.returncode if proc.returncode < 0 else None
        reason = {24: "cpu time exceeded", 9: "ended by the system (memory or time)", 25: "file size limit"}.get(signal, "child failed")
        raise IsolatedFailure(reason, err.decode("utf-8", "replace")[-400:])
    try:
        return {"result": json.loads(out.decode("utf-8")), "enforced": enforced}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IsolatedFailure("the answer is not valid JSON", str(exc)) from exc


def _end_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, 9)
    except (ProcessLookupError, PermissionError, OSError):
        pass
