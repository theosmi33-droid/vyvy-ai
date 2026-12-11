"""Fail-safe supervision of the local model process: three states, a watchdog that lives OUTSIDE the model process, controlled stop and recovery, and the rule that never two large language models are loaded at once.

States (one value at any time, `Supervisor.state`):
  NORMAL      the MAIN model runs and answers its health probe; requests are admitted.
  PROTECTION  the MAIN model is stopped or held back on purpose (memory pressure, swap, too much memory, a hung or crashed process, a start that failed): model requests are refused with the reason,
              the model-independent core functions (calendar, tasks, search, tables, documents, the audit trail) keep working; the supervisor tries to bring MAIN back, within a budget.
  CORE_ONLY   the restart budget is used up or the hardware does not qualify: no further automatic attempt; only a person (`reset`) or a model update (`reset` after `switch`) leaves this state.

Rules (each is a test, tests/test_runtime_failsafe.py, run against real processes):
  * one model process at a time: `start` refuses while another handle is alive; `fallback` first STOPS MAIN (and checks that it is gone), then starts the FALLBACK, and only when the fallback is
    `qualified` and its hardware conditions hold (a fallback that was never qualified is not started);
  * a hang is a failed health probe `health_failures_to_stop` times in a row: the process is terminated, then killed after `stop_grace_s`;
  * a crash (process gone) and a failed start count against `max_restarts` in `restart_window_s`; beyond that CORE_ONLY, visibly, with the reason;
  * a request that runs longer than `request_timeout_s` is reported (`overdue_requests`) and a hung server is stopped; nothing is repeated silently: the caller gets the refusal or the timeout;
  * memory over the limit, any swap use of the model, or memory pressure over the threshold stop MAIN in a controlled way (PROTECTION) BEFORE the operating system has to decide;
  * every transition is an event with time, from, to and reason (`events`), kept in memory and handed to an optional sink (the audit trail takes identifiers only, never contents).
The clock, the process launcher, the health probe and the readings are injected: the same code runs in the tests with real helper processes and in the product with `subprocess.Popen`, `/health` and /proc.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

NORMAL, PROTECTION, CORE_ONLY = "NORMAL", "PROTECTION", "CORE_ONLY"


class Handle(Protocol):
    pid: int

    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...
    def kill(self) -> None: ...
    def wait(self, timeout: float | None = None) -> int: ...


@dataclass(frozen=True)
class Policy:
    start_timeout_s: float = 180.0
    health_failures_to_stop: int = 3
    stop_grace_s: float = 10.0
    max_restarts: int = 2
    restart_window_s: float = 600.0
    request_timeout_s: float = 120.0
    rss_limit_mb: float = 0.0  # 0 = off
    pressure_some_avg10_limit: float = 0.0  # percent of time stalled on memory, 0 = off
    allow_swap: bool = False
    ssd_read_mb_per_min_limit: float = 0.0  # reads from the storage device by the running model per minute (after loading): paging of the model from the SSD, 0 = off
    recover_after_s: float = 30.0  # PROTECTION: how long conditions must be clean before MAIN is started again


@dataclass(frozen=True)
class Reading:
    """What the watchdog sees at one moment. None = unknown (never taken for fine for a limit that is on, never for a violation)."""

    healthy: bool | None = None
    rss_mb: float | None = None
    swap_mb: float | None = None
    pressure_some_avg10: float | None = None
    io_read_mb: float | None = None  # cumulative bytes the process read from the storage device (/proc/<pid>/io read_bytes)


@dataclass
class ModelSpec:
    model_id: str
    argv: list[str]
    qualified: bool = False  # a complete qualification exists for this profile (operating profile released for this hardware)
    hardware_ok: bool = False


@dataclass
class Event:
    at: float
    kind: str
    from_state: str
    to_state: str
    reason: str


class RefusedStart(Exception):
    pass


@dataclass
class Supervisor:
    main: ModelSpec
    launch: Callable[[list[str]], Handle]
    policy: Policy = field(default_factory=Policy)
    fallback: ModelSpec | None = None
    clock: Callable[[], float] = time.monotonic
    sink: Callable[[Event], None] | None = None
    explain: Callable[[], str] | None = None  # the server's own last words (its log), added to the reason of a crash
    state: str = PROTECTION
    events: list[Event] = field(default_factory=list)
    current: ModelSpec | None = None
    _handle: Handle | None = None
    _starts: list[float] = field(default_factory=list)
    _failures: int = 0
    _clean_since: float | None = None
    _started_at: float = 0.0
    _loading: bool = False
    _io_last: tuple[float, float] | None = None
    _hold: bool = False  # stopped for a limit: comes back only after `recover_after_s` of clean readings
    _requests: dict[int, float] = field(default_factory=dict)
    _next_request: int = 0
    reason: str = "noch nicht gestartet"

    # ----- transitions -------------------------------------------------------------------------------------------------------------------------------------------------------
    def _to(self, state: str, kind: str, reason: str) -> None:
        ev = Event(self.clock(), kind, self.state, state, reason)
        self.state, self.reason = state, reason
        self.events.append(ev)
        if self.sink:
            self.sink(ev)

    def alive(self) -> bool:
        return self._handle is not None and self._handle.poll() is None

    # ----- start and stop ----------------------------------------------------------------------------------------------------------------------------------------------------
    def start(self, spec: ModelSpec | None = None) -> None:
        spec = spec or self.main
        if self.alive():
            raise RefusedStart("es läuft schon ein Modellprozess: nie zwei große Sprachmodelle gleichzeitig")
        if not spec.hardware_ok:
            self._to(CORE_ONLY, "start_refused", f"{spec.model_id}: Hardwareanforderungen nicht erfüllt")
            raise RefusedStart(self.reason)
        now = self.clock()
        self._starts = [t for t in self._starts if now - t <= self.policy.restart_window_s]
        if len(self._starts) > self.policy.max_restarts:
            self._to(CORE_ONLY, "restart_budget", f"{len(self._starts)} Starts in {self.policy.restart_window_s:g} s: keine weiteren automatischen Versuche")
            raise RefusedStart(self.reason)
        self._starts.append(now)
        try:
            self._handle = self.launch(spec.argv)
        except OSError as e:
            self._handle = None
            self._to(PROTECTION, "start_failed", f"{spec.model_id}: Start nicht möglich ({type(e).__name__}: {str(e)[:120]})")  # the operating system's own words: without them the reason of a failed start is a class name
            return
        self.current, self._failures, self._clean_since, self._io_last = spec, 0, None, None
        self._started_at, self._loading = now, True
        self._to(PROTECTION, "starting", f"{spec.model_id} wird geladen")

    def stop(self, reason: str, to_state: str = PROTECTION) -> bool:
        """Controlled stop: terminate, wait `stop_grace_s`, then kill. True when the process is gone."""
        h = self._handle
        if h is not None and h.poll() is None:
            h.terminate()
            try:
                h.wait(timeout=self.policy.stop_grace_s)
            except Exception:  # noqa: BLE001  (timeout of any implementation of Handle)
                h.kill()
                try:
                    h.wait(timeout=self.policy.stop_grace_s)
                except Exception:  # noqa: BLE001
                    pass
        gone = h is None or h.poll() is not None
        if gone:
            self._handle = None
        self._to(to_state, "stopped" if gone else "stop_failed", reason if gone else f"{reason}; Prozess lässt sich nicht beenden")
        return gone

    def use_fallback(self, why: str) -> bool:
        """Stop MAIN (checked), then start the FALLBACK; only a qualified fallback on suitable hardware. Returns True when the fallback was started."""
        fb = self.fallback
        if fb is None or not fb.qualified or not fb.hardware_ok:
            self._to(self.state, "fallback_refused", "kein vollständig qualifizierter Rückfall für diese Hardware: " + why)
            return False
        if not self.stop(f"Wechsel auf Rückfall {fb.model_id}: {why}"):
            return False  # the old model is still there: never a second one beside it
        self.start(fb)
        return self.alive()

    def reset(self) -> None:
        """A person (or a completed model update) leaves CORE_ONLY: the restart budget is cleared."""
        self._starts, self._failures, self._clean_since, self._hold = [], 0, None, False
        self._to(PROTECTION, "reset", "Zurücksetzen durch eine Person oder ein abgeschlossenes Update")

    # ----- requests ------------------------------------------------------------------------------------------------------------------------------------------------------------------
    def admit(self) -> tuple[bool, str]:
        """May a model request be sent now? In PROTECTION and CORE_ONLY: no, with the reason; the core functions that need no model are not asked through here."""
        if self.state == NORMAL and self.alive():
            return True, ""
        return False, f"Sprachmodell vorübergehend nicht verfügbar ({self.state}): {self.reason}"

    def begin_request(self) -> int:
        self._next_request += 1
        self._requests[self._next_request] = self.clock()
        return self._next_request

    def end_request(self, rid: int) -> None:
        self._requests.pop(rid, None)

    def overdue_requests(self) -> list[int]:
        now = self.clock()
        return [r for r, t in self._requests.items() if now - t > self.policy.request_timeout_s]

    # ----- the watchdog --------------------------------------------------------------------------------------------------------------------------------------------------------------
    def tick(self, reading: Reading) -> str:
        """One step of the watchdog: look at the process and the reading, decide, act. Returns the state after the step."""
        now, p = self.clock(), self.policy
        if self.state == CORE_ONLY:
            return self.state
        if self._handle is not None and self._handle.poll() is not None:
            code = self._handle.poll()
            self._handle = None
            self._to(PROTECTION, "crashed", f"Modellprozess beendet (Code {code})" + (f": {self.explain()}" if self.explain and self.explain() else ""))
            self._recover(now)
            return self.state
        if self.alive():
            if self._loading:
                if reading.healthy:
                    self._loading = False
                    self._to(NORMAL, "ready", f"{self.current.model_id if self.current else '?'} bereit")
                else:
                    why = self._limit_violation(reading)  # a load that eats more memory than allowed is stopped while it loads, not after
                    if why:
                        self.stop(why + " (beim Laden)")
                        self._hold, self._clean_since = True, None
                    elif now - self._started_at > p.start_timeout_s:
                        self.stop(f"Laden dauerte länger als {p.start_timeout_s:g} s (Modellladefehler)")
                        self._recover(now)
                return self.state
            if reading.healthy is False:
                self._failures += 1
                if self._failures >= p.health_failures_to_stop:
                    self.stop(f"Modellprozess antwortet nicht ({self._failures} Prüfungen in Folge): angehalten")
                    self._recover(now)
                return self.state
            if reading.healthy:
                self._failures = 0
            why = self._limit_violation(reading) or self._ssd_activity(reading, now)
            if why:
                self.stop(why)
                self._hold, self._clean_since = True, None
                return self.state
            if self.overdue_requests() and reading.healthy is not True:
                self.stop("Anfrage über der Zeitgrenze und der Server antwortet nicht")
                self._recover(now)
            return self.state
        # no process: PROTECTION waits for clean conditions, then brings MAIN back within the budget
        self._recover(now, reading)
        return self.state

    def _ssd_activity(self, r: Reading, now: float) -> str:
        """Reads from the storage device per minute since the last sample; the first sample after loading is the baseline (loading itself reads the whole file)."""
        if not self.policy.ssd_read_mb_per_min_limit or r.io_read_mb is None:
            return ""
        last, self._io_last = self._io_last, (now, r.io_read_mb)
        if last is None or now - last[0] <= 0:
            return ""
        rate = (r.io_read_mb - last[1]) / ((now - last[0]) / 60.0)
        return f"das Modell liest {rate:.0f} MB je Minute von der SSD (über {self.policy.ssd_read_mb_per_min_limit:g}): Auslagerung, gestoppt" if rate > self.policy.ssd_read_mb_per_min_limit else ""

    def _limit_violation(self, r: Reading) -> str:
        p = self.policy
        if p.rss_limit_mb and r.rss_mb is not None and r.rss_mb > p.rss_limit_mb:
            return f"Speicher {r.rss_mb:.0f} MB über der Grenze {p.rss_limit_mb:g} MB"
        if not p.allow_swap and r.swap_mb is not None and r.swap_mb > 0:
            return f"das Modell wird ausgelagert ({r.swap_mb:.0f} MB Swap): gestoppt statt zu schleppen"
        if p.pressure_some_avg10_limit and r.pressure_some_avg10 is not None and r.pressure_some_avg10 > p.pressure_some_avg10_limit:
            return f"Speicherdruck {r.pressure_some_avg10:.1f} % über {p.pressure_some_avg10_limit:g} %"
        return ""

    def _recover(self, now: float, reading: Reading | None = None) -> None:
        """Bring MAIN back within the restart budget. After a stop for a limit only when the readings have been clean for `recover_after_s`; after a crash or a hang at once (the budget limits it)."""
        if self.state == CORE_ONLY or self.alive():
            return
        if self._hold:
            if reading is None or self._limit_violation(reading):
                self._clean_since = None
                return
            if self._clean_since is None:
                self._clean_since = now
                return
            if now - self._clean_since < self.policy.recover_after_s:
                return
            self._hold = False
        try:
            self.start()
        except RefusedStart:
            pass


# ----- the real readers (Linux /proc, HTTP health) and the launcher; the tests inject their own for the clock and the readings only ---------------------------------------------------------
def http_health(url: str, timeout: float = 3.0) -> bool:
    """`GET <url>/health` of the llama server: True only for HTTP 200 within the timeout. A hung server answers nothing: that is False, never an exception."""
    import urllib.request
    from urllib.parse import urlsplit

    if urlsplit(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        return False  # the health probe talks to the local model server only (data sovereignty: no other address is ever asked)
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=timeout) as r:
            return r.status == 200
    except OSError:  # includes URLError, connection reset and the socket timeout
        return False


def proc_reading(pid: int, healthy: bool | None = None, proc: str = "/proc") -> Reading:
    """Resident memory and swap of the process from /proc/<pid>/status and the system memory pressure from /proc/pressure/memory (what the platform does not offer stays None)."""
    import re
    from pathlib import Path

    rss = swap = pressure = io = None
    try:
        m = re.search(r"^read_bytes:\s+(\d+)", (Path(proc) / str(pid) / "io").read_text(), re.M)
        io = int(m.group(1)) / (1024 * 1024) if m else None
    except OSError:
        pass
    try:
        st = (Path(proc) / str(pid) / "status").read_text()
        m = re.search(r"VmRSS:\s+(\d+) kB", st)
        rss = int(m.group(1)) / 1024 if m else None
        m = re.search(r"VmSwap:\s+(\d+) kB", st)
        swap = int(m.group(1)) / 1024 if m else None
    except OSError:
        pass
    try:
        m = re.search(r"^some .*avg10=([0-9.]+)", (Path(proc) / "pressure" / "memory").read_text(), re.M)
        pressure = float(m.group(1)) if m else None
    except OSError:
        pass
    return Reading(healthy, rss, swap, pressure, io)


def popen_launcher(argv: list[str], nice: int = 5, log_path: str | None = None, cwd: str | None = None) -> Handle:
    """Start the model process with a LOWER priority than the office applications (nice +5 on POSIX; no effect without contention, protects their responsiveness under load). Its output goes to
    `log_path` when given (diagnosis of a failed load: the server's own error message), else to the null device; no input."""
    import os
    import subprocess

    kw = {"preexec_fn": (lambda: os.nice(nice))} if hasattr(os, "nice") and nice else {}
    out = open(log_path, "ab") if log_path else subprocess.DEVNULL  # noqa: SIM115  (the process owns the file for its lifetime)
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT if log_path else subprocess.DEVNULL, cwd=cwd, **kw)  # noqa: S603  (argv comes from a qualified operating profile)
