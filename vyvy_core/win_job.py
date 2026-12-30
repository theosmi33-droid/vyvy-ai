"""Windows: put the model server into a JOB OBJECT (https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) with a memory limit and `KILL_ON_JOB_CLOSE`: when the product ends or
crashes, the operating system ends the whole process tree, and a process that grows past the limit gets its allocation refused instead of taking the machine down. The peak the job reached is read back
(`PeakJobMemoryUsed`): a limit for COMMITTED memory does not say what the server really needed.

A job object is NOT a security sandbox (no file, no network confinement); it is a resource and lifetime guard. It FAILS CLOSED in the sense of this module: when the job cannot be created or the process cannot
be assigned, `confine` returns `applied: False` with the reason and never raises, and the caller decides (the product reports Windows as unprotected). Only the standard library (ctypes) is used.
Not Windows: `available()` is False and `confine` says so.
"""

from __future__ import annotations

import ctypes
import sys

JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_INFORMATION = 0x0400


def available() -> bool:
    return sys.platform == "win32"


def _structs():
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    return EXTENDED


class Job:
    """A job object that holds one process tree; closing it (or the end of the owning process) ends the tree."""

    def __init__(self, handle, k32, extended) -> None:
        self.handle, self._k32, self._ext = handle, k32, extended

    def assign(self, pid: int) -> tuple[bool, str]:
        """Put a further process (an auxiliary service) into the SAME job: its memory counts against the job limit and the peak, and children it starts later stay in the job. (applied, reason); never raises."""
        try:
            proc = self._k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE | PROCESS_QUERY_INFORMATION, False, pid)
            if not proc:
                return False, f"OpenProcess für {pid} fehlgeschlagen (Fehler {ctypes.get_last_error()})"
            try:
                if not self._k32.AssignProcessToJobObject(self.handle, proc):
                    return False, f"AssignProcessToJobObject fehlgeschlagen (Fehler {ctypes.get_last_error()})"
            finally:
                self._k32.CloseHandle(proc)
            return True, ""
        except Exception as e:  # noqa: BLE001 - fail closed
            return False, f"{type(e).__name__}: {str(e)[:120]}"

    def peak_mb(self) -> float | None:
        """The highest committed memory of all processes of the job so far, in MB (None when it cannot be read)."""
        info = self._ext()
        ok = self._k32.QueryInformationJobObject(self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS, ctypes.byref(info), ctypes.sizeof(info), None)
        return round(info.PeakJobMemoryUsed / 1_000_000, 1) if ok else None

    def close(self) -> None:
        if self.handle:
            self._k32.CloseHandle(self.handle)  # KILL_ON_JOB_CLOSE ends the processes of the job
            self.handle = None


def confine(pid: int, memory_mb: int, job_memory_mb: int = 0, *, ohne_grenze: bool = False) -> dict:
    """Create a job with a per-process memory limit of `memory_mb` and KILL_ON_JOB_CLOSE and assign the process `pid`; with `job_memory_mb` > 0 the memory of ALL processes of the job together is limited as well (the
    class budget of the whole stack: server plus auxiliary services). Returns {"applied", "mechanism", "limit_mb", "job_limit_mb", "reason", "job"}; never raises."""
    out = {"applied": False, "mechanism": "job_object", "limit_mb": memory_mb, "job_limit_mb": max(job_memory_mb, 0), "reason": "", "job": None}
    if not available():
        out["reason"] = "kein Windows: Job-Objekte gibt es nur dort"
        return out
    if memory_mb <= 0 and not ohne_grenze:
        out["reason"] = "ungültige Speichergrenze"
        return out
    try:
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        ext = _structs()
        job = k32.CreateJobObjectW(None, None)
        if not job:
            out["reason"] = f"CreateJobObjectW fehlgeschlagen (Fehler {ctypes.get_last_error()})"
            return out
        info = ext()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not ohne_grenze:
            info.BasicLimitInformation.LimitFlags |= JOB_OBJECT_LIMIT_PROCESS_MEMORY
            info.ProcessMemoryLimit = memory_mb * 1_000_000
        if job_memory_mb > 0:
            info.BasicLimitInformation.LimitFlags |= JOB_OBJECT_LIMIT_JOB_MEMORY
            info.JobMemoryLimit = job_memory_mb * 1_000_000
        if not k32.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS, ctypes.byref(info), ctypes.sizeof(info)):
            out["reason"] = f"SetInformationJobObject fehlgeschlagen (Fehler {ctypes.get_last_error()})"
            k32.CloseHandle(job)
            return out
        proc = k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE | PROCESS_QUERY_INFORMATION, False, pid)
        if not proc:
            out["reason"] = f"OpenProcess für {pid} fehlgeschlagen (Fehler {ctypes.get_last_error()})"
            k32.CloseHandle(job)
            return out
        try:
            if not k32.AssignProcessToJobObject(job, proc):
                out["reason"] = f"AssignProcessToJobObject fehlgeschlagen (Fehler {ctypes.get_last_error()})"
                k32.CloseHandle(job)
                return out
        finally:
            k32.CloseHandle(proc)
        out.update({"applied": True, "job": Job(job, k32, ext)})
        return out
    except Exception as e:  # noqa: BLE001 - fail closed: the reason, never an exception into the start path
        out["reason"] = f"{type(e).__name__}: {str(e)[:120]}"
        return out
