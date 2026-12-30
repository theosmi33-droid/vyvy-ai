"""Modellverwaltung des Cloud-Labors: immer genau EIN Modell im Speicher, kontrollierter Wechsel, Speicherbudget der Klasse im Blick, Streaming.

Zustände: nichts geladen, die eingefrorene Datei der Klasse (Produktstartweg mit SHA-256-Prüfung, Standardmodus ohne zweite Kopie) oder die offizielle Gemma-Datei derselben Klasse (nur bei Bedarf, bei
vergleichbaren Einstellungen). Der Wechsel beendet den alten Server vollständig, bevor der neue startet; die Zeit des Ladens wird mit der Antwort gemeldet. Edge und Professional liegen in getrennten
Verzeichnissen (beide Dateien heißen q40-ple-q3.gguf).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from vyvy_core import runtime_launcher as rl
from vyvy_core.betriebssystem import lebt, prozesse_des_programms

PROFILES = {"edge": "edge-4gb/main/gemma-4-e2b-q40-ple-q3", "professional": "professional-8gb/main/gemma-4-e4b-q40-ple-q3"}
BUDGET_MB = {"edge": 4000, "professional": 8000}  # the AI memory budgets of the classes (core/hardware_profiles); the lab shows every excess


def git_commit(root: Path) -> str:
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=root).stdout.strip()


def start_frozen(profile_id: str, server: str, model: str, port: int, workdir: Path, profile: dict | None = None, host=None):
    """The product's own start path for the frozen file: profile, SHA-256 of the file, resource check, the profile's flags plus the standard mode, supervisor. Returns (runtime, stop event, meta). Paths are made
    absolute: the server runs in its own working directory (run 49746159690 failed on a relative model path)."""
    prof = profile or rl.load_profile(profile_id)
    server, model, workdir = str(Path(server).resolve()), str(Path(model).resolve()), workdir.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    lora = os.environ.get("VYVY_LAB_LORA", "")  # adapter A/B of the measurement only (workflow vyvy-adapter-ab.yml): the server gets --lora, the model file and every other flag stay the profile's; never set in the product
    weitere = {"launch": (lambda argv, **kw: rl.popen_launcher([*argv, "--lora", str(Path(lora).resolve())], **kw))} if lora else {}
    rt = rl.Runtime(prof, server, model, port, allow_development=True, consent_cgroup=False, server_log=str(workdir / "server.log"), workdir=workdir / "run", **weitere, **({"host": host} if host else {}))
    prep = rt.prepare()  # raises StartRefused when the file is not the profile's file or the host cannot carry the class
    rt.start()
    ev = threading.Event()

    def tick():
        while not ev.wait(1.0):
            rt.tick()

    threading.Thread(target=tick, daemon=True).start()
    end = time.monotonic() + 300
    while time.monotonic() < end and rt.sup.state != "NORMAL":
        time.sleep(0.5)
    if rt.sup.state != "NORMAL":
        ev.set()
        log = workdir / "server.log"
        tail = " | ".join(x.strip()[:160] for x in (log.read_text(errors="replace").splitlines()[-4:] if log.is_file() else []))
        raise RuntimeError(f"Modellserver ist nicht bereit (Zustand {rt.sup.state}); Ende des Serverprotokolls: {tail}")
    meta = {"profil": profile_id, "modell": prof["model"]["file"], "modell_sha256": prof["model"]["sha256"][:16] + "…", "geprueft": bool(prep.get("check", {}).get("ok")), "kontext": prof["context"]["qualified_tokens"],
            "laufzeit_commit": prof["runtime"]["commit"][:10], "modus": rt.mode_chosen}
    return rt, ev, meta


def start_official(server: str, model: str, ctx: int, port: int, workdir: Path) -> subprocess.Popen:
    """The official Gemma file at settings comparable to the product's (context, threads, micro batch, load mode, prompt cache); waits until the server answers."""
    workdir = workdir.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([str(Path(server).resolve()), "-m", str(Path(model).resolve()), "-c", str(ctx), "-t", "4", "-np", "1", "-ub", "32", "-lm", "none", "--jinja", "--reasoning-budget", "0", "--reasoning", "off",
                             "--cache-ram", "64", "--port", str(port), "--host", "127.0.0.1"], stdout=(workdir / "official.log").open("w"), stderr=subprocess.STDOUT)
    for _ in range(300):
        if proc.poll() is not None:
            raise RuntimeError("Server der offiziellen Datei beendet sich (Protokoll official.log)")
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2).read()
            return proc
        except OSError:
            time.sleep(1)
    proc.terminate()
    raise RuntimeError("Server der offiziellen Datei wird nicht bereit")


def _running(pid: int) -> bool:
    if sys.platform == "win32":
        return lebt(pid)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


def reap_orphans(server: str) -> list[int]:
    """End model servers of this lab that outlived the lab process (an update or restart ends the Python process, not its child). Such a server keeps the port and the memory: the next start then fails with
    "couldn't bind HTTP server socket" and the supervisor reaches CORE_ONLY (Befund Codespace 16.12.2026: Antwort blieb aus, Vorladen fehlgeschlagen). Only processes whose program is exactly this server file are ended."""
    exe, ended = str(Path(server).resolve()), []
    if sys.platform == "win32":
        treffer = prozesse_des_programms(exe)
    else:
        treffer = []
        for line in subprocess.run(["ps", "-axo", "pid=,args="], capture_output=True, text=True).stdout.splitlines():
            pid, _, args = line.strip().partition(" ")
            if pid.isdigit() and (args.strip() == exe or args.strip().startswith(exe + " ")):
                treffer.append(int(pid))
    for pid in treffer:
        if pid != os.getpid():
            try:
                os.kill(pid, signal.SIGTERM)  # Windows: beendet sofort
                ended.append(pid)
            except OSError:
                pass
    for _ in range(40):
        if not any(_running(x) for x in ended):
            break
        time.sleep(0.25)
    else:
        for x in ended:
            try:
                os.kill(x, getattr(signal, "SIGKILL", signal.SIGTERM))
            except OSError:
                pass
    return ended


class Backend:
    def __init__(self, server: str, models_dir: Path, workdir: Path, official_files: dict[str, str], klass: str = "edge", port: int = 8090, host=None) -> None:
        self.server, self.models, self.workdir, self.official_files, self.port, self.host = server, Path(models_dir), Path(workdir), official_files, port, host
        self.klass, self.active, self.rt, self.ev, self.proc, self.meta = klass, "", None, None, None, {}
        self.load_seconds = 0.0
        self.commit = git_commit(Path(__file__).resolve().parent.parent)
        self.lock = threading.Lock()
        self.reaped = reap_orphans(server)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port if self.active != 'official' else self.port + 1}"

    @property
    def budget_mb(self) -> int:
        return BUDGET_MB[self.klass]

    def pids(self) -> list[int]:
        out = []
        if self.rt is not None and getattr(self.rt.sup, "_handle", None) is not None:
            out.append(self.rt.sup._handle.pid)
        if self.proc is not None and self.proc.poll() is None:
            out.append(self.proc.pid)
        return out

    def stop(self) -> None:
        """Unload completely: the supervisor of the product stops first (it must not restart the server), then the process ends and the memory is returned before anything else is loaded."""
        if self.ev is not None:
            self.ev.set()
        if self.rt is not None:
            self.rt.stop("Wechsel im Labor")
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.rt = self.ev = self.proc = None
        self.active, self.meta = "", {}

    def alive(self) -> bool:
        """Is the loaded server really there and answering? A server that ended (killed by the system, crashed beyond the supervisor's budget) must be loaded again, not reported as loaded."""
        try:
            if self.active == "frozen":
                return self.rt is not None and self.rt.sup.state == "NORMAL" and self.rt.sup.alive()
            if self.active == "official":
                return self.proc is not None and self.proc.poll() is None
        except Exception:  # noqa: BLE001
            return False
        return False

    def select(self, klass: str) -> None:
        if klass not in PROFILES:
            raise ValueError(klass)
        with self.lock:
            if klass != self.klass or not self.active:
                self.stop()
            self.klass = klass

    def ensure(self, kind: str) -> float:
        """Load what the next answer needs (`frozen` or `official`) and unload the other one. Returns the seconds the loading took (0 when it was loaded already)."""
        with self.lock:
            if self.active == kind and self.alive():
                return 0.0
            t0 = time.monotonic()
            self.stop()
            d = self.models / self.klass
            prof = rl.load_profile(PROFILES[self.klass])
            if kind == "frozen":
                self.rt, self.ev, self.meta = start_frozen(PROFILES[self.klass], self.server, str(d / prof["model"]["file"]), self.port, self.workdir / self.klass, host=self.host)
            else:
                import lab_models

                lab_models.official(self.klass, d)  # fetched only now: the official file is loaded only when the comparison asks for it
                self.proc = start_official(self.server, str(d / self.official_files[self.klass]), prof["context"]["qualified_tokens"], self.port + 1, self.workdir / (self.klass + "-official"))
                self.meta = {"profil": "offizielle Gemma-Datei " + self.official_files[self.klass], "modell": self.official_files[self.klass], "kontext": prof["context"]["qualified_tokens"]}
            self.active = kind
            self.load_seconds = round(time.monotonic() - t0, 1)
            self.meta = {**self.meta, "commit": self.commit, "klasse": self.klass, "budget_mb": self.budget_mb}
            return self.load_seconds


class ExternalBackend:
    """An already running model server, for the cloud operation (owner decision 19.12.2026): the GPU instance runs the server, the lab only talks to it. Nothing is started, loaded or stopped here; the weights,
    their SHA-256 and the server flags are those of the deployment and are stated by `meta` (shown with every answer). The URL stays on the loopback address like every model URL of the product
    (`nur_lokal`): the lab runs on the instance next to the server. The comparison with the official file (way O) does not exist here."""

    def __init__(self, url: str, klass: str = "professional", meta: dict | None = None) -> None:
        from urllib.parse import urlsplit

        from vyvy_core.llm import nur_lokal

        self.url = nur_lokal(url).rstrip("/")
        self.port = urlsplit(self.url).port or 80
        self.klass, self.active, self.workdir, self.host = klass, "frozen", Path("lab-run"), None
        self.rt = self.ev = self.proc = None
        self.load_seconds = 0.0
        self.commit = git_commit(Path(__file__).resolve().parent.parent)
        self.meta = {"profil": "externer Server (Cloud-Betrieb)", "klasse": klass, "commit": self.commit, **(meta or {})}
        self.budget_mb = 0  # the memory budget of the cloud operation is the VRAM of the instance, measured by tools/gpu_benchmark.py, not a process budget of the lab

    def pids(self) -> list[int]:
        return []

    def alive(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/health", timeout=5) as r:
                return r.status == 200
        except OSError:
            return False

    def select(self, klass: str) -> None:
        self.klass = klass

    def ensure(self, kind: str) -> float:
        if kind != "frozen":
            raise ValueError("Der Vergleich mit der offiziellen Datei (Weg O) gibt es am externen Server nicht")
        if not self.alive():
            raise OSError("Der externe Modellserver antwortet nicht auf /health")
        return 0.0

    def stop(self) -> None:
        return None


def stream_complete(url: str, messages: list[dict], max_tokens: int, on_token, cancelled, template_kwargs: dict | None = None) -> dict:
    """Streamed answer of a server (server-sent events): `on_token(text so far)` for every piece, `cancelled()` is asked between pieces. Returns text, the server's own timings, usage, time to the first token."""
    body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "seed": 1, "stream": True, "stream_options": {"include_usage": True}, "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": False} if template_kwargs is None else template_kwargs}
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    text, timings, usage, first, t0 = "", None, {}, None, time.monotonic()
    with urllib.request.urlopen(req, timeout=600) as r:
        for raw in r:
            if cancelled():
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            doc = json.loads(payload)
            if isinstance(doc.get("timings"), dict):
                timings = {k: v for k, v in doc["timings"].items() if k in ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "cache_n")}
            if isinstance(doc.get("usage"), dict):
                usage = doc["usage"]
            piece = ((doc.get("choices") or [{}])[0].get("delta") or {}).get("content")
            if piece:
                first = first if first is not None else round(time.monotonic() - t0, 3)
                text += piece
                on_token(text)
    return {"text": text, "timings": timings, "usage": usage, "ttft_s": first, "cancelled": bool(cancelled())}
