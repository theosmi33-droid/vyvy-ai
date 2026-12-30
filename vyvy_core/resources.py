"""Shared resource control (P1-009): ONE budget for everything the AI part of the product holds in memory, and every heavy job has to ask for its share before it starts.

Why: measuring the idle server at 16K or 32K context says what the weights, the key-value cache and the buffers cost when nothing happens. A real day adds document parsing, OCR, audio transcription, vision
and the helper processes, possibly at the same time. The budget is the class limit (Edge 4 GB, Professional 8 GB of AI memory, `core/profiles.json`); the first claim on it is the inference server as it was
MEASURED at the configured context (`hardware.fits_budget`); what is left is shared by helper jobs, each with a reservation in megabytes. A job that does not fit is refused with the reason (never started
and killed by the operating system later); a job that is allowed to wait waits for the release of another. Reservations are measured values (`tools/memory_load.py`), an unmeasured helper has no reservation
and therefore cannot be admitted: it is not guessed.
"""

from __future__ import annotations

import sys
import threading
import time
from contextlib import contextmanager

MB = 1_000_000


class ResourceBusy(Exception):
    """The job does not fit into the remaining budget."""

    def __init__(self, job: str, wanted_mb: int, free_mb: int, reason: str = "") -> None:
        super().__init__(reason or f"{job}: {wanted_mb} MB gewünscht, {free_mb} MB frei")
        self.job, self.wanted_mb, self.free_mb = job, wanted_mb, free_mb


class Unmeasured(Exception):
    """No measured reservation exists for this kind of job."""


class Governor:
    def __init__(self, budget_mb: int, base_mb: int, reservations: dict[str, int] | None = None) -> None:
        if base_mb >= budget_mb:
            raise ValueError("the inference server alone does not fit the budget")
        self.budget_mb, self.base_mb = budget_mb, base_mb
        self.reservations = dict(reservations or {})  # measured peak of one job of this kind, in MB
        self._held: dict[int, tuple[str, int]] = {}
        self._next = 0
        self._cond = threading.Condition()
        self.refused: list[dict] = []

    @property
    def used_mb(self) -> int:
        return self.base_mb + sum(mb for _, mb in self._held.values())

    @property
    def free_mb(self) -> int:
        return self.budget_mb - self.used_mb

    def _take(self, job: str, mb: int) -> int:
        self._next += 1
        self._held[self._next] = (job, mb)
        return self._next

    @contextmanager
    def reserve(self, job: str, wait_seconds: float = 0.0):
        """Hold the reservation of `job` for the duration of the block. Without a measured reservation: Unmeasured. If it does not fit now: wait up to `wait_seconds` for a release, then ResourceBusy."""
        mb = self.reservations.get(job)
        if mb is None:
            raise Unmeasured(f"für „{job}“ liegt keine gemessene Reservierung vor")
        if mb > self.budget_mb - self.base_mb:
            self.refused.append({"job": job, "wanted_mb": mb, "why": "larger than the whole free budget"})
            raise ResourceBusy(job, mb, self.budget_mb - self.base_mb, f"{job} braucht {mb} MB, auch ohne andere Arbeit bleiben nur {self.budget_mb - self.base_mb} MB")
        end = time.monotonic() + wait_seconds
        with self._cond:
            while mb > self.free_mb:
                left = end - time.monotonic()
                if left <= 0:
                    self.refused.append({"job": job, "wanted_mb": mb, "free_mb": self.free_mb, "why": "budget held by other jobs"})
                    raise ResourceBusy(job, mb, self.free_mb)
                self._cond.wait(left)
            token = self._take(job, mb)
        try:
            yield
        finally:
            with self._cond:
                self._held.pop(token, None)
                self._cond.notify_all()

    def report(self) -> dict:
        return {"budget_mb": self.budget_mb, "base_mb": self.base_mb, "held": [{"job": j, "mb": m} for j, m in self._held.values()], "free_mb": self.free_mb, "refused": list(self.refused)}


def context_headroom(prompt_tokens: int, max_new_tokens: int, context: int, margin: int = 64) -> dict:
    """Does the request fit the context window WITHOUT the server having to cut? `fits` False means: shorten the input or lower the answer length before sending, never rely on the server to drop tokens (context
    shift is off in the pinned runtime, so the server would stop the answer at the end of the window: the engine recognises that as `finish_reason == length` and does not show a half text)."""
    need = prompt_tokens + max_new_tokens + margin
    return {"need": need, "context": context, "fits": need <= context, "over_by": max(need - context, 0)}


def arbeitsspeicher_bytes() -> int:
    """Windows: der eingebaute Arbeitsspeicher (Linux und macOS fragen ihre eigenen Stellen, tools/live/live.py ram_gb)."""
    import ctypes
    from ctypes import wintypes

    class Stand(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD), *[(n, ctypes.c_ulonglong) for n in (
            "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]]

    stand = Stand(dwLength=ctypes.sizeof(Stand))
    if not ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(ctypes.byref(stand)):
        raise OSError("GlobalMemoryStatusEx ist gescheitert")
    return stand.ullTotalPhys


def _windows_speicher(pid: int | None = None) -> tuple[float, float] | None:
    """Windows: (Arbeitssatz, Höchstwert) in MiB, für den eigenen Prozess oder den mit der Nummer `pid`; None, wenn er sich nicht befragen lässt."""
    import ctypes
    from ctypes import wintypes

    class Zaehler(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), *[(n, ctypes.c_size_t) for n in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]]

    kern32, psapi = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("psapi", use_last_error=True)
    kern32.GetCurrentProcess.restype = kern32.OpenProcess.restype = wintypes.HANDLE
    kern32.CloseHandle.argtypes = [wintypes.HANDLE]
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Zaehler), wintypes.DWORD]
    griff = kern32.GetCurrentProcess() if pid is None else kern32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not griff:
        return None
    stand = Zaehler(cb=ctypes.sizeof(Zaehler))
    try:
        if not psapi.GetProcessMemoryInfo(griff, ctypes.byref(stand), stand.cb):
            return None
        return stand.WorkingSetSize / 1048576, stand.PeakWorkingSetSize / 1048576
    finally:
        if pid is not None:
            kern32.CloseHandle(griff)


def arbeitssatz_mib(pid: int) -> float | None:
    """Windows: der Arbeitsspeicher, den der Prozess gerade belegt."""
    werte = _windows_speicher(pid)
    return None if werte is None else werte[0]


def spitzen_rss_mib() -> float:
    """Höchstwert des Arbeitsspeichers dieses Prozesses in MiB; unter Windows der größte Arbeitssatz, sonst ru_maxrss."""
    if sys.platform == "win32":
        werte = _windows_speicher()
        if werte is None:
            raise OSError("Der Arbeitsspeicher dieses Prozesses lässt sich nicht lesen")
        return werte[1]
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1048576 if sys.platform == "darwin" else 1024)
