"""Operating-system protection of the inference process: what the operating system can enforce OUTSIDE the monitored model process, and an explicit statement of what is missing.

Linux (cgroup v2, https://docs.kernel.org/admin-guide/cgroup-v2.html): `memory.max` (hard limit, the kernel kills inside the group instead of the whole machine swapping), `memory.high` (throttling
before that), `memory.swap.max` (0 = the model never goes to the SSD through swap), `memory.pressure` (PSI: how long tasks stalled on memory) and `memory.events` (counters, `oom_kill`). The group
belongs to the supervisor, not to the model process: it is created by the Vyvy Core process, the model process is moved into it and cannot lift the limit.

Rules of this module:
  * `probe` only READS and says what is there and what is not (no cgroup v2, no memory controller for children, no write permission, no pressure file); a missing protection is reported, never assumed.
  * Nothing of the customer's system configuration is changed: `apply` needs `consent=True`, creates ONE child group below the group the process already lives in, writes only the four files above
    and `cgroup.procs`, and refuses when the memory controller is not delegated to children (it never writes the parent's `cgroup.subtree_control`; the operator has to delegate, for example with
    `Delegate=yes` of the service unit).
  * `release` removes the child group after the process has left it.

Windows (Job Objects, https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects): the equivalent is a job with a process or job memory limit, `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` and a
`LowMemoryResourceNotification` for the pressure signal. That part is NOT implemented or tested here: `windows_status` says so, and the profile reports Windows as unmeasured.
"""

from __future__ import annotations

import os
import platform
import re
from dataclasses import dataclass, field
from pathlib import Path

CGROUP_ROOT = Path("/sys/fs/cgroup")
MIB = 1024 * 1024  # what the kernel files are read in
MB = 1_000_000  # the class budgets are decimal (4 GB = 4000 MB): limits are planned in these


@dataclass
class Probe:
    system: str
    cgroup_v2: bool = False
    own_group: str | None = None
    memory_controller_for_children: bool = False
    writable: bool = False
    pressure: bool = False
    swap_control: bool = False
    problems: list[str] = field(default_factory=list)

    @property
    def can_confine(self) -> bool:
        return self.cgroup_v2 and self.memory_controller_for_children and self.writable and self.swap_control


def probe(root: Path = CGROUP_ROOT, proc_cgroup: Path = Path("/proc/self/cgroup"), system: str | None = None) -> Probe:
    system = system or platform.system()
    p = Probe(system)
    if system != "Linux":
        p.problems.append(f"{system}: keine Prüfung von cgroup v2 möglich; {windows_status()['status'] if system == 'Windows' else 'Schutz des Betriebssystems für dieses System nicht umgesetzt'}")
        return p
    if not (root / "cgroup.controllers").is_file():
        p.problems.append("cgroup v2 nicht eingehängt (kein cgroup.controllers): Speicherbegrenzung durch das Betriebssystem nicht verfügbar")
        return p
    p.cgroup_v2 = True
    try:
        line = next(x for x in proc_cgroup.read_text().splitlines() if x.startswith("0::"))
        p.own_group = line[3:].strip() or "/"
    except (OSError, StopIteration):
        p.problems.append("eigene Gruppe nicht lesbar (/proc/self/cgroup)")
        return p
    own = root / p.own_group.lstrip("/")
    if not own.is_dir():
        p.problems.append(f"eigene Gruppe {p.own_group} nicht gefunden")
        return p
    p.writable = os.access(own, os.W_OK)
    if not p.writable:
        p.problems.append(f"keine Schreibrechte in {p.own_group}: ohne Delegation durch den Betreiber (zum Beispiel Delegate=yes) keine eigene Untergruppe")
    sub = (own / "cgroup.subtree_control")
    p.memory_controller_for_children = sub.is_file() and "memory" in sub.read_text().split()
    if not p.memory_controller_for_children:
        p.problems.append("memory-Controller nicht an Untergruppen delegiert: Freigabe des Betreibers nötig, es wird nichts in cgroup.subtree_control geschrieben")
    p.pressure = (own / "memory.pressure").is_file() or Path("/proc/pressure/memory").is_file()
    if not p.pressure:
        p.problems.append("keine Druckanzeige (memory.pressure, PSI): Speicherdruck nur über Speicherstand und Zähler erkennbar")
    p.swap_control = (own / "memory.swap.max").is_file() or p.memory_controller_for_children  # a child gets the file when the controller is delegated
    if not p.swap_control:
        p.problems.append("memory.swap.max nicht vorhanden: Auslagerung des Modells nicht verbietbar (Swap ist nicht aktiviert oder nicht steuerbar)")
    return p


def plan_limits(budget_mb: int, high_ratio: float = 0.9, measured_peak_mb: float | None = None) -> dict[str, str]:
    """The values to write. The hard limit is the class budget (decimal MB: 4 GB = 4,000,000,000 bytes), swap is forbidden. The throttle `memory.high` starts at `high_ratio` of the budget, but NEVER below
    the measured server peak plus 3 %: a profile that needs 97 % of its class budget would otherwise be throttled all the time, and a throttled process that has to stay under the limit is a hung one
    (measured on the CI runner: memory.high freezes instead of ending). The controlling layer is the supervisor's own limit; the kernel's `memory.max` is the last one."""
    if budget_mb <= 0 or not 0.5 <= high_ratio < 1:
        raise ValueError("Budget und Anteil unzulässig")
    high = budget_mb * high_ratio
    if measured_peak_mb:
        high = max(high, measured_peak_mb * 1.03)
    high = min(high, budget_mb * 0.995)
    return {"memory.max": str(budget_mb * MB), "memory.high": str(int(high * MB)), "memory.swap.max": "0"}


def apply(pr: Probe, name: str, limits: dict[str, str], pid: int, *, consent: bool, root: Path = CGROUP_ROOT) -> dict:
    """Create the child group, set the limits, move the process in. Without consent or without the prerequisites nothing is written and the reasons are returned."""
    if not consent:
        return {"applied": False, "reason": "keine Freigabe des Betreibers: es wird nichts verändert", "problems": pr.problems}
    if not pr.can_confine or not pr.own_group:
        return {"applied": False, "reason": "Voraussetzungen fehlen", "problems": pr.problems}
    if not re.fullmatch(r"vyvy-[a-z0-9._-]{1,40}", name):
        raise ValueError("Gruppenname muss mit vyvy- beginnen")
    group = root / pr.own_group.lstrip("/") / name
    group.mkdir(exist_ok=True)
    for k, v in limits.items():
        (group / k).write_text(v)
    (group / "cgroup.procs").write_text(str(pid))
    return {"applied": True, "group": str(group), "limits": limits, "problems": pr.problems}


def release(group: Path) -> bool:
    """Remove the child group (it must be empty: the process has left or ended)."""
    try:
        group.rmdir()
        return True
    except OSError:
        return False


def read_pressure(text: str) -> dict[str, float]:
    """`some avg10=1.23 avg60=0.5 avg300=0.1 total=123` and the `full` line of memory.pressure (PSI) as numbers; {} when the text is not that."""
    out: dict[str, float] = {}
    for kind, rest in re.findall(r"^(some|full)\s+(.*)$", text, re.M):
        for k, v in re.findall(r"(avg10|avg60|avg300|total)=([0-9.]+)", rest):
            out[f"{kind}_{k}"] = float(v)
    return out


def read_events(text: str) -> dict[str, int]:
    """memory.events: `low`, `high`, `max`, `oom`, `oom_kill` counters."""
    return {k: int(v) for k, v in re.findall(r"^(\w+)\s+(\d+)$", text, re.M)}


def snapshot(group: Path) -> dict:
    """What the kernel says about the confined group right now (only the files that exist)."""
    def rd(n):
        try:
            return (group / n).read_text()
        except OSError:
            return None
    cur = rd("memory.current")
    swap = rd("memory.swap.current")
    return {"current_mb": round(int(cur) / MIB, 1) if cur and cur.strip().isdigit() else None, "swap_mb": round(int(swap) / MIB, 1) if swap and swap.strip().isdigit() else None,
            "pressure": read_pressure(rd("memory.pressure") or ""), "events": read_events(rd("memory.events") or "")}


def windows_status() -> dict:
    return {"verified": False, "status": "Windows: Job Objects mit Speicherbegrenzung und LowMemoryResourceNotification sind als Schutz vorgesehen, aber hier nicht umgesetzt und nicht auf Windows geprüft",
            "plan": ["Job Object je Modellprozess, JOB_OBJECT_LIMIT_PROCESS_MEMORY oder JOB_OBJECT_LIMIT_JOB_MEMORY auf das Klassenbudget", "JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: stirbt der Wächter, stirbt das Modell",
                     "CreateMemoryResourceNotification(LowMemoryResourceNotification) als Drucksignal", "Prüfung auf einem Windows-Läufer der freien Cloud, bevor Windows als geschützt gilt", "ein Limit für zugesagten Speicher (Committed Memory) misst die tatsächlich belegte Spitze nicht: im Echtlauf Arbeitsmenge (Working Set) und Spitze des Jobs auslesen (PeakJobMemoryUsed, Prozess-Zähler)"]}
