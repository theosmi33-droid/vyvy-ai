"""File-system confinement of the current process with Linux Landlock (no root, no external program, no mount namespace).

Landlock lets an unprivileged process give up access to the file system for itself and everything it starts, irreversibly: after `restrict()` the process
may read only the listed read directories and write only the listed write directories. It is the file-system boundary the isolated child (isolate.py) was
missing on Linux. The model cannot lift it: it is set in the child before any document is read, and a process cannot widen its own ruleset.

What it is not: not a network boundary (isolate.py uses an own network namespace for that) and not available everywhere. `abi_version()` is 0 where the
kernel has no Landlock (macOS, Windows, old kernels, Landlock not in the active security modules); callers must say so and never claim confinement then.
ABI 1 (Linux 5.13) covers reading, writing, creating and removing files and directories; later ABIs add REFER (2), TRUNCATE (3), which are handled
when the kernel knows them, so the restriction is as tight as the kernel allows.
"""

from __future__ import annotations

import ctypes
import os
import platform
from pathlib import Path

# the same numbers on x86_64 and aarch64 (the generic syscall table)
SYS_CREATE_RULESET, SYS_ADD_RULE, SYS_RESTRICT_SELF = 444, 445, 446
CREATE_RULESET_VERSION = 1
RULE_PATH_BENEATH = 1
PR_SET_NO_NEW_PRIVS = 38

EXECUTE, WRITE_FILE, READ_FILE, READ_DIR = 1 << 0, 1 << 1, 1 << 2, 1 << 3
REMOVE_DIR, REMOVE_FILE, MAKE_CHAR, MAKE_DIR, MAKE_REG, MAKE_SOCK, MAKE_FIFO, MAKE_BLOCK, MAKE_SYM = (1 << n for n in range(4, 13))
REFER, TRUNCATE = 1 << 13, 1 << 14

READ_ACCESS = EXECUTE | READ_FILE | READ_DIR
WRITE_ACCESS = (WRITE_FILE | REMOVE_DIR | REMOVE_FILE | MAKE_CHAR | MAKE_DIR | MAKE_REG | MAKE_SOCK | MAKE_FIFO | MAKE_BLOCK | MAKE_SYM)
FILE_ONLY = EXECUTE | WRITE_FILE | READ_FILE | TRUNCATE  # the rights a rule on a file (not a directory) may carry


class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class _PathBeneath(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def _libc():
    return ctypes.CDLL(None, use_errno=True)


def abi_version() -> int:
    """The Landlock ABI version of this kernel, 0 when it is not available to this process."""
    if platform.system() != "Linux":
        return 0
    libc = _libc()
    version = libc.syscall(SYS_CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint32(CREATE_RULESET_VERSION))
    return int(version) if version > 0 else 0


def handled_mask(abi: int) -> int:
    mask = READ_ACCESS | WRITE_ACCESS
    if abi >= 2:
        mask |= REFER
    if abi >= 3:
        mask |= TRUNCATE
    return mask


def restrict(read_paths: list[str | Path], write_paths: list[str | Path]) -> dict:
    """Confine this process: read (and run) below read_paths, read and write below write_paths, nothing else. Irreversible.

    Paths that do not exist are skipped and listed in the result. Raises OSError when the kernel refuses (the process is then NOT confined)."""
    abi = abi_version()
    if abi == 0:
        raise OSError("Landlock is not available on this system")
    libc = _libc()
    handled = handled_mask(abi)
    attr = _RulesetAttr(handled)
    ruleset = libc.syscall(SYS_CREATE_RULESET, ctypes.byref(attr), ctypes.c_size_t(ctypes.sizeof(attr)), ctypes.c_uint32(0))
    if ruleset < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset failed")
    skipped: list[str] = []
    try:
        for paths, access in ((read_paths, READ_ACCESS), (write_paths, READ_ACCESS | WRITE_ACCESS | (REFER if abi >= 2 else 0) | (TRUNCATE if abi >= 3 else 0))):
            for raw in paths:
                p = str(raw)
                try:
                    fd = os.open(p, os.O_PATH | os.O_CLOEXEC)
                except OSError:
                    skipped.append(p)
                    continue
                try:
                    allowed = access & handled
                    if not os.path.isdir(p):
                        allowed &= FILE_ONLY
                    rule = _PathBeneath(allowed, fd)
                    if libc.syscall(SYS_ADD_RULE, ctypes.c_int(ruleset), ctypes.c_int(RULE_PATH_BENEATH), ctypes.byref(rule), ctypes.c_uint32(0)) != 0:
                        raise OSError(ctypes.get_errno(), f"landlock_add_rule failed for {p}")
                finally:
                    os.close(fd)
        if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "prctl(NO_NEW_PRIVS) failed")
        if libc.syscall(SYS_RESTRICT_SELF, ctypes.c_int(ruleset), ctypes.c_uint32(0)) != 0:
            raise OSError(ctypes.get_errno(), "landlock_restrict_self failed")
    finally:
        os.close(ruleset)
    return {"abi": abi, "read": [str(p) for p in read_paths], "write": [str(p) for p in write_paths], "skipped": skipped}
