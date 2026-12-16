"""Product start path of the local model: one entry point that joins what was built piece by piece (operating profile, resource check, operating-system protection, supervisor) and starts the model the
way a QUALIFIED operating profile prescribes. Nothing here is a second infrastructure: it only calls `operating_profile`, `install_check`, `os_guard` and `supervisor`.

What `prepare` does, in this order, and refuses with the reason when a step fails:
  1. the profile must be `freigegeben` (independent acceptance) unless the caller says `allow_development=True` (then the result says `development`); a profile with `UNBELEGT` is never released;
  2. the model file must have exactly the SHA-256 of the profile (a silently changed weight file is refused, not run);
  3. resources: system memory, instruction set, cores, disk (install_check), the protection the operating system can give (os_guard.probe);
  4. threads and micro-batch from the QUALIFIED values only (operating_profile.autotune), the command line built from the profile and compared with it (assert_unchanged): a silent change is refused;
  5. the supervisor with the limits of the class (memory, swap, pressure, reads from the SSD) and the optional, fully qualified FALLBACK.
`start` launches MAIN and, only with the consent of the operator and a delegated memory controller, puts it into a confined group (memory.max, memory.high, no swap). Nothing of the customer's system
configuration is changed without that consent. `tick` reads the process, the health probe and the group's pressure and gives them to the supervisor; `admit` says whether a model request may be sent
(the model-independent core functions never ask).

    python -m vyvy_core.runtime_launcher --profile <id> --server <llama-server> --model <file.gguf> [--port 8080] [--consent-cgroup] [--allow-development] [--seconds N]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import hardware, install_check, model_pack, operating_profile as op, os_guard, runtime_mode
from .supervisor import ModelSpec, Policy, Reading, Supervisor, http_health, popen_launcher, proc_reading


class StartRefused(Exception):
    """The profile may not be started on this machine; the message names the reason."""


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def policy_for(profile: dict, cls: hardware.Profile) -> Policy:
    """The supervisor's limits from the class budget and the profile: the server's resident memory may not exceed the class budget; any swap use, memory stalls over 20 % and more than 200 MB a minute
    read from the SSD after loading stop the model in a controlled way."""
    return Policy(start_timeout_s=240.0, health_failures_to_stop=3, stop_grace_s=15.0, max_restarts=2, restart_window_s=600.0, request_timeout_s=600.0, rss_limit_mb=cls.ai_budget_bytes / 1_000_000,
                  pressure_some_avg10_limit=20.0, allow_swap=False, ssd_read_mb_per_min_limit=200.0, recover_after_s=30.0)


@dataclass
class Runtime:
    profile: dict
    server: str
    model_path: str
    port: int = 8080
    host: hardware.Host | None = None
    classes: dict | None = None
    consent_cgroup: bool = False
    allow_development: bool = False
    verify_hash: bool = True
    launch: object = popen_launcher
    cgroup_root: Path = os_guard.CGROUP_ROOT
    probe_fn: object = os_guard.probe
    fallback: tuple | None = None  # (profile, model_path) of the FALLBACK, started only when fully qualified and suitable
    sup: Supervisor | None = None
    report: dict = field(default_factory=dict)
    protection: dict = field(default_factory=dict)
    _group: Path | None = None
    _probe: object = None
    mode_chosen: str = "performance"
    mode_reason: str = ""
    mode: str = "standard"  # standard | performance | low_ram | auto (runtime_mode.py): chosen at the start, the arguments of the profile stay checked; standard = the mode with measured figures and no measured cost (low_ram where the profile has them)
    server_log: str | None = None  # file for the server's own output (diagnosis); None = discarded
    workdir: Path | None = None  # the product's own working directory: the slot directory the server needs lives here (relative path of the profile's flag)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _spec(self, profile: dict, model_path: str, check: dict, port: int, qualified: bool) -> ModelSpec:
        tune = op.autotune(profile, self.host.physical_cores, self.host.logical_cores)
        argv = op.compose_argv(profile, tune, self.server, model_path, port)
        op.assert_unchanged(profile, argv, model_path)
        argv = argv + runtime_mode.flags(self.mode_chosen)  # the mode only appends its own recorded flags after the check of the profile's arguments
        return ModelSpec(profile["id"], argv, qualified=qualified, hardware_ok=check["ok"])

    def prepare(self) -> dict:
        p = self.profile
        self.host = self.host or hardware.detect_host()
        self.mode_chosen = self.mode
        self.mode_reason = ""
        if self.mode == "standard":
            c = runtime_mode.standard(p["id"])
            self.mode_chosen, self.mode_reason = c.mode, c.reason
        elif self.mode == "auto":
            c = runtime_mode.choose(p["id"], self.host.ram_bytes, hardware.available_bytes(), (self.classes or hardware.load_profiles())[p["class"]].ai_budget_bytes, (self.classes or hardware.load_profiles())[p["class"]].target_system_ram_bytes)
            self.mode_chosen, self.mode_reason = c.mode, c.reason
        self.classes = self.classes or hardware.load_profiles()
        cls = self.classes[p["class"]]
        if p["status"] != "freigegeben" and not self.allow_development:
            raise StartRefused(f"Betriebsprofil {p['id']} ist {p['status']!r}, nicht freigegeben (unabhängige Abnahme fehlt): im Produktbetrieb wird es nicht gestartet")
        if "UNBELEGT" in json.dumps(p, ensure_ascii=False) and p["status"] == "freigegeben":
            raise StartRefused("freigegebenes Profil mit UNBELEGT")
        mp = Path(self.model_path)
        if not mp.is_file():
            raise StartRefused(f"Modelldatei fehlt: {mp}")
        if self.verify_hash and file_sha256(mp) != p["model"]["sha256"]:
            raise StartRefused("Modelldatei weicht von der Prüfsumme des Betriebsprofils ab: stille Änderung der Gewichte, nicht gestartet")
        self.workdir = Path(self.workdir) if self.workdir else mp.parent / "vyvy-run"
        slots = self.workdir / p["prompt_cache"]["slot_save_path"]
        slots.mkdir(parents=True, exist_ok=True)  # the server refuses to start without this directory (measured: exit code 1); it holds nothing unless a client asks for a save, owner only
        slots.chmod(0o700)
        pr = self._probe = self.probe_fn()
        check = install_check.check(p, self.host, cls, pr, shutil.disk_usage(mp.parent).free, None, mp.stat().st_size)
        main = self._spec(p, str(mp), check, self.port, qualified=True)
        fb = None
        if self.fallback:
            fp, fpath = self.fallback
            fb = self._spec(fp, fpath, install_check.check(fp, self.host, self.classes[fp["class"]], pr, shutil.disk_usage(Path(fpath).parent).free, None, Path(fpath).stat().st_size), self.port,
                            qualified=fp["status"] in ("referenz", "freigegeben") and fp["os_compatibility"].get("linux", {}).get("verified") is True)
        self.sup = Supervisor(main, self._launch_and_confine, policy_for(p, cls), fb, explain=self._server_words)
        self.report = {"profile": p["id"], "status": p["status"], "development": p["status"] != "freigegeben", "check": check, "protection_probe": {"can_confine": pr.can_confine, "problems": pr.problems},
                       "tuning": op.autotune(p, self.host.physical_cores, self.host.logical_cores), "policy": self.sup.policy.__dict__, "mode": {"asked": self.mode, "chosen": self.mode_chosen, "reason": self.mode_reason, "extra_flags": runtime_mode.flags(self.mode_chosen)}}
        return self.report

    def _confine(self, pid: int) -> None:
        """Put the freshly started model process into the confined group: the first time the group is created (with consent and a delegated controller), every restart of the supervisor joins the same group."""
        budget_mb = int(self.classes[self.profile["class"]].ai_budget_bytes / 1_000_000)
        if sys.platform == "win32":  # Windows: a job object with a memory limit and KILL_ON_JOB_CLOSE (a resource and lifetime guard, not a sandbox); fails closed with the reason
            from vyvy_core import win_job

            res = win_job.confine(pid, budget_mb)
            self._job = res.pop("job")
            self.protection = {**res, "pid": pid}
            return
        if self._group is not None:
            (self._group / "cgroup.procs").write_text(str(pid))
            self.protection = {**self.protection, "pid": pid}
            return
        out = os_guard.apply(self._probe, f"vyvy-ai-{pid}", os_guard.plan_limits(budget_mb, measured_peak_mb=self.profile['resources'].get('server_peak_rss_mb')), pid, consent=self.consent_cgroup, root=self.cgroup_root)
        self.protection = out
        if out.get("applied"):
            self._group = Path(out["group"])

    def _launch_and_confine(self, argv: list[str]):
        kw = {k: v for k, v in (('log_path', self.server_log), ('cwd', str(self.workdir))) if v}
        h = self.launch(argv, **kw)
        self._confine(h.pid)
        return h

    def start(self) -> dict:
        if self.sup is None:
            self.prepare()
        self.sup.start()
        return self.protection or {"applied": False, "reason": "Modellprozess nicht gestartet"}

    def tick(self) -> str:
        sup = self.sup
        h = sup._handle
        if h is None or h.poll() is not None:
            return sup.tick(Reading())
        r = proc_reading(h.pid, http_health(self.url, 2.0))
        pressure = r.pressure_some_avg10
        if self._group is not None:
            snap = os_guard.snapshot(self._group)
            pressure = snap["pressure"].get("some_avg10", pressure)
        return sup.tick(Reading(r.healthy, r.rss_mb, r.swap_mb, pressure, r.io_read_mb))

    def _server_words(self) -> str:
        """The last lines of the server's own log (why it ended), for the event of a crash."""
        if not self.server_log or not Path(self.server_log).is_file():
            return ""
        lines = [x.strip() for x in Path(self.server_log).read_text(encoding="utf-8", errors="replace").splitlines() if x.strip() and not x.lstrip().startswith(("usage:", "--", "(env:"))]
        return " | ".join(lines[-2:])[:300]

    def admit(self) -> tuple[bool, str]:
        return self.sup.admit()

    def run(self, seconds: float | None = None, interval: float = 2.0, emit=print) -> str:
        seen = 0
        end = time.monotonic() + seconds if seconds else None
        while end is None or time.monotonic() < end:
            self.tick()
            for e in self.sup.events[seen:]:
                emit(json.dumps({"at": round(e.at, 1), "kind": e.kind, "from": e.from_state, "to": e.to_state, "reason": e.reason}, ensure_ascii=False))
            seen = len(self.sup.events)
            time.sleep(interval)
        return self.sup.state

    def stop(self, reason: str = "Beenden") -> None:
        if self.sup:
            self.sup.stop(reason)
        if self._group is not None:
            os_guard.release(self._group)
            self._group = None


def load_profile(profile_id: str) -> dict:
    doc = op.load()
    bad = op.validate(doc, model_pack.load())
    if bad:
        raise StartRefused("Betriebsprofile ungültig: " + "; ".join(bad[:3]))
    for p in doc["profiles"]:
        if p["id"] == profile_id:
            return p
    raise StartRefused(f"Betriebsprofil {profile_id!r} unbekannt")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--server", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--consent-cgroup", action="store_true", help="the operator allows ONE child group with memory limits (never changes the parent's delegation)")
    ap.add_argument("--allow-development", action="store_true", help="start a profile that is not released (development and tests only)")
    ap.add_argument("--seconds", type=float, default=None)
    a = ap.parse_args(argv)
    try:
        rt = Runtime(load_profile(a.profile), a.server, a.model, a.port, consent_cgroup=a.consent_cgroup, allow_development=a.allow_development)
        print(json.dumps(rt.prepare(), ensure_ascii=False, default=str))
        print(json.dumps({"protection": rt.start()}, ensure_ascii=False, default=str))
    except (StartRefused, ValueError, OSError) as e:
        print(json.dumps({"refused": str(e)}, ensure_ascii=False))
        return 2
    try:
        rt.run(a.seconds)
    except KeyboardInterrupt:
        pass
    finally:
        rt.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
