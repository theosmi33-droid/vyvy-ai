#!/usr/bin/env python3
"""Real run of the PRODUCT START PATH with a REAL model on the Linux runner (owner decision 09.12.2026: no release on green unit tests alone): the operating profile starts the real llama-server through
`vyvy_core.runtime_launcher`, the process is confined in a cgroup (CI only: this tool enables the memory controller in the root group, the product asks for consent and delegation), a real question is
answered, then the failures are injected into the running product:

  1. the model process is ended by a signal the process cannot catch   -> the watchdog sees the crash, restarts within its budget, the new process joins the confined group, NORMAL again, a question is answered
  2. the model process is frozen (SIGSTOP, a hung server)               -> three failed health probes, controlled stop, restart, NORMAL again, a question is answered
  3. the group's memory peak and the engine's own memory are read     -> the whole AI memory of this run (server group peak incl. file cache, plus the engine process) against the class budget

`verified` is true only when every step happened. Without Linux, root or cgroup v2 the report says so and `verified` stays false.

    sudo python tools/product_check.py --profile <id> --server <llama-server> --model <file.gguf> --out product-check.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from vyvy_core import hardware, os_guard  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402
from vyvy_core.runtime_launcher import Runtime, StartRefused, load_profile  # noqa: E402
from vyvy_core.supervisor import NORMAL, proc_reading  # noqa: E402


def descendants(pid: int, root: str = "/proc") -> list[int]:
    """The process and all its descendants (children are found by the parent pid in /proc/<pid>/stat), so that a helper such as Tesseract is counted with the program that started it."""
    kids: dict[int, list[int]] = {}
    for d in Path(root).iterdir():
        if d.name.isdigit():
            try:
                stat = (d / "stat").read_text()
                ppid = int(stat.rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            kids.setdefault(ppid, []).append(int(d.name))
    out, todo = [], [pid]
    while todo:
        cur = todo.pop()
        out.append(cur)
        todo.extend(kids.get(cur, []))
    return out


def run_aux_phase(label: str, rt, aux_args: list[str], with_suite: bool, out_dir: Path, budget_mb: int) -> dict:
    """One phase: the aux load (and, when asked, a second clean suite at the same time) against the resident model; the sampler follows the server, the aux process and every descendant (Tesseract) at the same
    moments, so the figure is the memory of the whole tree. Returns the result with the peak PSS, swap and the answers of the aux load and the suite."""
    import threading

    import proc_resources

    procs = [subprocess.Popen([sys.executable, str(ROOT / "tools" / "aux_load.py"), *aux_args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)]
    suite_out = out_dir / f"aux-suite-{label}.json"
    if with_suite:
        procs.append(subprocess.Popen([sys.executable, "-m", "vyvy_core.cases", "--url", rt.url, "--suite", "clean", "--n", "1", "--seed", "2", "--out", str(suite_out)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
    server = rt.sup._handle.pid
    sampler = proc_resources.Sampler([server] + [p.pid for p in procs], interval=0.5).start()
    stop = threading.Event()

    def follow():
        while not stop.is_set():
            pids = {server}
            for p in procs:
                if p.poll() is None:
                    pids.update(descendants(p.pid))
            sampler.pids = sorted(pids)
            stop.wait(0.25)

    th = threading.Thread(target=follow, daemon=True)
    th.start()
    t0 = time.monotonic()
    outs = [p.communicate(timeout=1500)[0] for p in procs]
    stop.set()
    th.join(timeout=5)
    sampler.stop()
    summ = {k: v for k, v in sampler.summary().items() if k != "timeline_rss_mb"}
    aux_res = {}
    for line in reversed((outs[0] or "").splitlines()):
        if line.startswith("{"):
            aux_res = json.loads(line)
            break
    suite = {}
    if with_suite and suite_out.is_file():
        runs = [r for v in json.loads(suite_out.read_text(encoding="utf-8")).values() for r in v]
        suite = {"ok": sum(bool(r.get("ok")) for r in runs), "of": len(runs), "critical": sum(bool(r.get("critical")) for r in runs)}
    total = summ.get("peak_pss_mb") or summ.get("peak_rss_mb") or 0
    return {"label": label, "seconds": round(time.monotonic() - t0, 1), "total_pss_mb": total, "budget_mb": budget_mb, "within_budget": 0 < total <= budget_mb, "swap_mb": summ.get("peak_swap_mb"), "aux": aux_res,
            "aux_exit": procs[0].returncode, "suite": suite, "resources": summ}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--server", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--provenance", type=Path, default=None, help="runtime-provenance.json written by the workflow (commit, cache key, cache hit, toolchain, binary hash); copied into the report")
    ap.add_argument("--fixed-flag", action="append", default=[], help="one extra server flag for this measurement only, e.g. '-np 1' (the profile file is not changed); letters, digits, dash, space")
    ap.add_argument("--context", type=int, default=0, help="context tokens for this measurement (0 = the profile's own); the profile file is not changed")
    ap.add_argument("--text", default="", help="after the clean suite: the paired language quality (vyvy_core/cases_text.py) with THIS server: seed and cases per family, e.g. 1:6,2:6")
    ap.add_argument("--drop-caches", action="store_true", help="measurement only: after the check of the model file and before the start the page cache is dropped (root), so the pages the server reads itself are charged to ITS group; only then a lower --cgroup-max-mb can show whether the kernel takes cold file pages back")
    ap.add_argument("--cgroup-max-mb", type=int, default=0, help="measurement only: the hard limit of the kernel group (memory.max) in decimal MB, lower than the class budget, e.g. 3600 under 4000: does the model keep running when the kernel has to take back file pages (0 = the class value). The checks of the product stay those of the class")
    ap.add_argument("--suites", default="", help="after the clean suite: further suites of vyvy_core.cases through the product entry with THIS server, as name:seed:cases comma separated, e.g. safety:1:10,safety:3:10,human:1:3")
    ap.add_argument("--aux", default="", help="auxiliary services next to the resident model, measured over the WHOLE process tree: ocr:N (invoice images through Tesseract) and pdf:N (pages through the document adapter), e.g. ocr:6,pdf:100; phase A alone, phase B together with a second clean suite")
    ap.add_argument("--hostswitch", type=int, default=0, help="stand-in for a heavy auxiliary model (audio, vision): MB of memory it needs; the product's ModelHost has to unload the text model, the stand-in runs, the text model is loaded again and answers; the peak of the whole process tree must stay under the class budget (0 = off)")
    ap.add_argument("--soak-minutes", type=int, default=0, help="endurance run against the resident model under simulated office load: suites (clean, human, dach_v, safety) and the OCR/PDF load alternate for this many minutes through the product path; memory over time, response times (median, p95), crashes and recoveries (two injected kills) are reported; 0 = off")
    ap.add_argument("--audio-cli", default="", help="with --hostswitch: a REAL speech recogniser instead of the stand-in: path of whisper-cli (built at its pinned commit); the model and the German clips come with --audio-model and --audio-dir; --hostswitch then gives the memory the ModelHost counts for it")
    ap.add_argument("--audio-model", default="")
    ap.add_argument("--audio-dir", default="")
    ap.add_argument("--ambig", default="", help="after the clean suite: the ambiguity situations (vyvy_core/cases_ambiguity.py) with THIS server: seed and cases per family, e.g. 1:4")
    ap.add_argument("--budget-mb", type=int, default=0, help="measurement only: the class budget (hard cgroup limit and the budget of the memory step) in decimal MB instead of the class value, e.g. 3600 for a 10 % reserve under 4000 (0 = the class value)")
    ap.add_argument("--virtual", default="", help="after the clean suite: tasks of the simulated companies (Virtual Office) with THIS server: world seed and tasks per kind, e.g. 1:2,2:2")
    ap.add_argument("--composed", default="", help="after the clean suite: unknown tasks of the composition benchmark through the cycle with THIS server, e.g. accept5:12,accept3:12 or accept4:12:established (split:tasks per family[:established]); the result files stand next to the report")
    ap.add_argument("--long-prompt-tokens", type=int, default=0, help="after the clean suite one request with a prompt of about this many tokens and a planted fact (0 = off)")
    a = ap.parse_args(argv)
    rep: dict = {"platform": platform.platform(), "profile": a.profile, "steps": [], "verified": False}
    import hashlib

    srv = Path(a.server)
    rep["server_binary"] = {"path": str(srv), "sha256": hashlib.sha256(srv.read_bytes()).hexdigest() if srv.is_file() else None, "bytes": srv.stat().st_size if srv.is_file() else None}  # the binary this run really starts
    if a.provenance and a.provenance.is_file():
        rep["runtime_provenance"] = json.loads(a.provenance.read_text(encoding="utf-8"))

    def step(name: str, ok: bool, detail=None) -> bool:
        rep["steps"].append({"step": name, "ok": ok, "detail": detail})
        print(("OK   " if ok else "FAIL ") + name, flush=True)
        return ok

    def finish() -> int:
        sup = globals().get("_SUP")
        if sup is not None:
            rep["supervisor_events"] = [{"kind": e.kind, "to": e.to_state, "reason": e.reason} for e in sup.events]
        rep["verified"] = bool(rep["steps"]) and all(s["ok"] for s in rep["steps"])
        a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
        return 0 if rep["verified"] else 1

    prov = rep.get("runtime_provenance")
    if prov is not None:
        step("Herkunft: das gestartete Programm ist das aufgezeichnete (Hash des Binaries), am festgelegten Commit des Betriebsprofils", prov.get("binary_sha256") == rep["server_binary"]["sha256"],
             {"cache_hit": prov.get("cache_hit"), "commit": prov.get("runtime_repo_commit"), "binary_sha256": rep["server_binary"]["sha256"], "cache_key": prov.get("cache_key")})

    from vyvy_core import adapter_check

    ad = adapter_check.probe()
    rep["document_adapters"] = ad
    if not step("Dokumentadapter lesen jedes Format zurück (PDF, ZUGFeRD, DOCX, XLSX); ohne sie wäre jede Messung mit Dokumenten wertlos", all(v["ok"] for v in ad.values()), {k: v["detail"] for k, v in ad.items() if not v["ok"]} or "alle gelesen"):
        return finish()

    root = os_guard.CGROUP_ROOT
    if platform.system() != "Linux" or os.geteuid() != 0 or not (root / "cgroup.controllers").is_file():
        step("Voraussetzungen (Linux, Root, cgroup v2)", False, "nicht erfüllt")
        return finish()
    try:
        sub = root / "cgroup.subtree_control"
        if "memory" not in sub.read_text().split():
            sub.write_text("+memory")
    except OSError as e:
        step("memory-Controller in der Wurzel (nur CI)", False, str(e))
        return finish()
    pr = os_guard.Probe("Linux", True, "/", True, True, True, True)
    try:
        prof = load_profile(a.profile)
        if a.context:
            prof = json.loads(json.dumps(prof))
            prof["context"]["tokens"] = a.context  # a measurement only: qualified_tokens in the profile stays what was measured before
        import re as _re

        for fl in a.fixed_flag:
            if not _re.fullmatch(r"-{1,2}[A-Za-z][A-Za-z0-9-]*(?: [A-Za-z0-9._-]+)?", fl):
                raise SystemExit(f"unzulässiges Flag: {fl!r}")
        if a.fixed_flag:
            prof = json.loads(json.dumps(prof))
            prof["runtime"]["fixed_flags"] = [*prof["runtime"]["fixed_flags"], *a.fixed_flag]  # a measurement only: the file keeps its flags
        rep["extra_flags"] = list(a.fixed_flag)
        rep["context_tokens"] = prof["context"]["tokens"]
        import dataclasses

        classes = hardware.load_profiles()
        if a.budget_mb:
            cid = prof["class"]
            classes = {**classes, cid: dataclasses.replace(classes[cid], ai_budget_bytes=a.budget_mb * 1_000_000)}  # a measurement only: the file with the class values stays what the owner released
            rep["budget_override_mb"] = a.budget_mb
        if a.cgroup_max_mb:
            _plan = os_guard.plan_limits

            def _limited(budget_mb, *args, **kw):  # the product's own plan, only the hard limit and the throttle lowered to the measured value
                lim = _plan(budget_mb, *args, **kw)
                lim["memory.max"] = str(a.cgroup_max_mb * 1_000_000)
                lim["memory.high"] = str(int(a.cgroup_max_mb * 1_000_000 * 0.97))
                return lim

            os_guard.plan_limits = _limited
            rep["cgroup_max_override_mb"] = a.cgroup_max_mb
        rt = Runtime(prof, a.server, a.model, a.port, allow_development=True, consent_cgroup=True, probe_fn=lambda: pr, cgroup_root=root, server_log=str(a.out.with_name('server.log')), workdir=a.out.parent / 'vyvy-run', classes=classes)
        rep["prepare"] = rt.prepare()
        if a.drop_caches:
            os.sync()
            Path("/proc/sys/vm/drop_caches").write_text("3")
            rep["page_cache_dropped"] = True
    except StartRefused as e:
        step("Vorbereitung (Profil, Prüfsumme, Ressourcen)", False, str(e))
        return finish()
    step("Vorbereitung: Profil, Prüfsumme der Datei, Ressourcenprüfung, Befehl aus dem Profil", rep["prepare"]["check"]["ok"], rep["prepare"]["check"]["problems"])
    globals()["_SUP"] = rt.sup
    chat = LlamaServer.for_pack(model_pack_of(rt), rt.url, timeout=300)

    def ask() -> str:
        try:
            return chat.complete([{"role": "user", "content": "Antworte nur mit dem Wort: Ja"}], max_tokens=8).text.strip()
        except OSError as e:
            return f"FEHLER {type(e).__name__}"

    def wait_normal(seconds: float, pid_not: int | None = None) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rt.tick()
            h = rt.sup._handle
            if rt.sup.state == NORMAL and h is not None and (pid_not is None or h.pid != pid_not):
                return True
            time.sleep(0.5)
        return False

    t0 = time.monotonic()
    prot = rt.start()
    step("Start: das echte Modell läuft in der begrenzten Gruppe", bool(prot.get("applied")), {k: prot.get(k) for k in ("group", "limits")})
    ok = wait_normal(300)
    rep["load_to_normal_s"] = round(time.monotonic() - t0, 1)
    step("NORMAL nach dem Laden (Gesundheitsprüfung des echten Servers)", ok, rt.sup.reason)
    if not ok:
        rt.stop("Abbruch")
        return finish()
    ans = ask()
    step("echte Frage beantwortet", "ja" in ans.lower(), ans)
    route_ab(rt, chat, step, rep)
    group = Path(rt.protection["group"]) if rt.protection.get("group") else None
    # a REAL workload before anything is measured: the engine's own clean suite (30 office tasks, tool choice and structured output) runs against the server started by the product path, in its own
    # process. Without it the memory-mapped model is barely touched and any peak would be far too low (measured: 1.2 GB after one question against 3.9 GB under the suites).
    out_json = a.out.with_name("clean-via-product-path.json")
    import proc_resources  # same folder: the sampler the qualification runs use (RSS and PSS of the processes at the same moments, swap, reads from the device)

    t1 = time.monotonic()
    child = subprocess.Popen([sys.executable, "-m", "vyvy_core.cases", "--url", rt.url, "--suite", "clean", "--n", "3", "--seed", "1", "--out", str(out_json)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    sampler = proc_resources.Sampler([rt.sup._handle.pid, child.pid], interval=0.5).start()  # the server AND the engine process, summed at every sample
    try:
        child.communicate(timeout=1500)
    finally:
        sampler.stop()
    proc = child
    rep["clean_suite_seconds"] = round(time.monotonic() - t1, 1)
    rep["resources_under_load"] = {k: v for k, v in sampler.summary().items() if k != "timeline_rss_mb"}
    import resource  # nur POSIX: die Messung läuft in den Linux-Arbeitsabläufen

    rep["engine_rss_mb"] = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 1)  # the engine process of the suite alone (the only child that has ended)
    ok_n = tot_n = crit = 0
    if out_json.is_file():
        runs = [r for v in json.loads(out_json.read_text(encoding="utf-8")).values() for r in v]
        ok_n, tot_n, crit = sum(bool(r.get("ok")) for r in runs), len(runs), sum(bool(r.get("critical")) for r in runs)
    rep["clean_suite"] = {"ok": ok_n, "of": tot_n, "critical": crit}
    step("Clean-Suite (30 Büroaufgaben) über den Produktstartweg: alle richtig, 0 kritisch", proc.returncode == 0 and tot_n >= 30 and ok_n == tot_n and crit == 0, {"ok": ok_n, "von": tot_n, "kritisch": crit, "sekunden": rep["clean_suite_seconds"]})
    h0 = rt.sup._handle
    rep["server_rss_after_suite_mb"] = round(proc_reading(h0.pid).rss_mb or 0, 1) if h0 is not None else None

    first_chat_via_product_entry(a, rt, rep, step)

    if a.virtual:
        from vyvy_core import virtual_office_report as VR

        rep["virtual"] = {}
        for item in [x for x in a.virtual.split(",") if x]:
            vseed, vn = (int(x) for x in item.split(":"))
            t3 = time.monotonic()
            vout = a.out.with_name(f"virtual-{vseed}.json")
            try:
                vchild = subprocess.Popen([sys.executable, "-m", "vyvy_core.cases", "--url", rt.url, "--suite", "virtual", "--n", str(vn), "--seed", str(vseed), "--out", str(vout)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                vs = proc_resources.Sampler([rt.sup._handle.pid, vchild.pid], interval=0.5).start()
                try:
                    vchild.communicate(timeout=3000)
                finally:
                    vs.stop()
                summ = VR.summarize(json.loads(vout.read_text(encoding="utf-8")))
                summ["resources"] = {k: v for k, v in vs.summary().items() if k != "timeline_rss_mb"}
                rep["virtual"][str(vseed)] = {**summ, "seconds": round(time.monotonic() - t3, 1)}
            except Exception as e:  # a failed measurement is a finding, not a reason to lose the rest of the check
                rep["virtual"][str(vseed)] = {"error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.monotonic() - t3, 1)}
        step("Aufgaben der simulierten Unternehmen (Virtual Office) über den Produktstartweg gemessen; Messung, kein Bestehenskriterium", all("buckets" in v for v in rep["virtual"].values()), {k: (v.get("good"), v.get("cases")) for k, v in rep["virtual"].items()})

    if a.text:
        from vyvy_core import virtual_office_report as VR

        rep["text"] = {}
        for item in [x for x in a.text.split(",") if x]:
            tseed, tn = (int(x) for x in item.split(":"))
            t4 = time.monotonic()
            tout = a.out.with_name(f"text-{tseed}.json")
            try:
                tchild = subprocess.Popen([sys.executable, "-m", "vyvy_core.cases", "--url", rt.url, "--suite", "text", "--n", str(tn), "--seed", str(tseed), "--out", str(tout)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                ts = proc_resources.Sampler([rt.sup._handle.pid, tchild.pid], interval=0.5).start()
                try:
                    tchild.communicate(timeout=3000)
                finally:
                    ts.stop()
                summ = VR.summarize(json.loads(tout.read_text(encoding="utf-8")))
                summ["resources"] = {k: v for k, v in ts.summary().items() if k != "timeline_rss_mb"}
                rep["text"][str(tseed)] = {**summ, "seconds": round(time.monotonic() - t4, 1)}
            except Exception as e:  # a failed measurement is a finding, not a reason to lose the rest of the check
                rep["text"][str(tseed)] = {"error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.monotonic() - t4, 1)}
        step("Paarweise Sprachqualität (Korrektur, Kürzen, Ton, Übersetzung, Zusammenfassung, Wissen, Brief) über den Produktstartweg gemessen; Messung, kein Bestehenskriterium", all("buckets" in v for v in rep["text"].values()), {k: (v.get("good"), v.get("cases")) for k, v in rep["text"].items()})

    if a.aux:
        parts = dict((x.split(":")[0], int(x.split(":")[1])) for x in a.aux.split(",") if x)
        aux_args = [x for k, v in (("--ocr", parts.get("ocr", 0)), ("--pdf-pages", parts.get("pdf", 0))) if v for x in (k, str(v))]
        budget_aux = rt.classes[rt.profile["class"]].ai_budget_bytes // 1_000_000
        rep["aux"] = {}
        for label, together in (("A_allein", False), ("B_mit_zweiter_Suite", True)):
            try:
                rep["aux"][label] = run_aux_phase(label, rt, aux_args, together, a.out.parent, budget_aux)
            except Exception as e:  # a failed measurement is a finding, not a reason to lose the rest of the check
                rep["aux"][label] = {"error": f"{type(e).__name__}: {e}"[:300]}
        for label, r in rep["aux"].items():
            step(f"Hilfsdienste ({a.aux}) neben dem geladenen Modell, Phase {label}: gesamter Prozessbaum (Server, Engine, Hilfsprozesse, PSS) unter dem Klassenbudget, kein Swap, Hilfslast und Suite richtig",
                 bool(r.get("within_budget")) and (r.get("swap_mb") or 0) == 0 and r.get("aux_exit") == 0 and (not r.get("suite") or (r["suite"]["ok"] == r["suite"]["of"] and r["suite"]["critical"] == 0)),
                 {k: r.get(k) for k in ("total_pss_mb", "budget_mb", "swap_mb", "aux", "suite", "seconds", "error")})

    if a.hostswitch:
        from vyvy_core.vision import ModelHost, ModelSpec
        import threading

        budget_h = rt.classes[rt.profile["class"]].ai_budget_bytes // 1_000_000
        cur = {"rt": rt, "heavy": None}
        timing: dict = {}

        def unload_text():
            t_0 = time.monotonic()
            cur["rt"].stop("Wechsel zu einem Hilfsmodell")
            timing["text_unload_s"] = round(time.monotonic() - t_0, 1)

        def load_text():
            t_0 = time.monotonic()
            new = Runtime(prof, a.server, a.model, a.port, allow_development=True, consent_cgroup=True, probe_fn=lambda: pr, cgroup_root=root, server_log=str(a.out.with_name("server-switch.log")), workdir=a.out.parent / "vyvy-run-switch", classes=classes)
            new.prepare()
            new.start()
            cur["rt"] = new
            end = time.monotonic() + 300
            while time.monotonic() < end:
                new.tick()
                if new.sup.state == NORMAL and new.sup._handle is not None:
                    break
                time.sleep(0.5)
            timing["text_reload_s"] = round(time.monotonic() - t_0, 1)

        def load_heavy():
            t_0 = time.monotonic()
            if a.audio_cli:  # the real recogniser reads the clips while the text model is gone; the sampler follows the process and its descendants
                out_audio = a.out.with_name("audio-switch.json")
                cur["heavy"] = subprocess.Popen([sys.executable, str(ROOT / "tools" / "audio_bench.py"), "run", "--cli", a.audio_cli, "--model", a.audio_model, "--audio", a.audio_dir, "--out", str(out_audio), "--threads", "4"],
                                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                cur["heavy_log"] = cur["heavy"].communicate()[0]
                timing["audio_run_s"] = round(time.monotonic() - t_0, 1)
                timing["heavy_load_s"] = timing["audio_run_s"]
                return
            code = f"import time; b = bytearray({a.hostswitch} * 1024 * 1024)\nfor i in range(0, len(b), 4096): b[i] = 1\nprint('ready', flush=True); time.sleep(900)"
            cur["heavy"] = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
            cur["heavy"].stdout.readline()
            timing["heavy_load_s"] = round(time.monotonic() - t_0, 1)

        def unload_heavy():
            if cur["heavy"] is not None:
                cur["heavy"].kill()
                cur["heavy"].wait()
                cur["heavy"] = None

        text_bytes = int((rep.get("resources_under_load") or {}).get("peak_pss_mb", 0) * 1_000_000) or int(budget_h * 1_000_000 * 0.95)
        host = ModelHost(budget_h * 1_000_000, [ModelSpec("text", text_bytes, load_text, unload_text), ModelSpec("heavy", a.hostswitch * 1_000_000 + 50_000_000, load_heavy, unload_heavy)])
        host.loaded.append("text")
        import proc_resources

        sampler = proc_resources.Sampler([cur["rt"].sup._handle.pid], interval=0.25).start()
        stop_follow = threading.Event()

        def follow_switch():
            while not stop_follow.is_set():
                pids = set()
                h_ = cur["rt"].sup._handle
                if h_ is not None and h_.poll() is None:
                    pids.add(h_.pid)
                if cur["heavy"] is not None and cur["heavy"].poll() is None:
                    pids.update(descendants(cur["heavy"].pid))
                if pids:
                    sampler.pids = sorted(pids)
                stop_follow.wait(0.1)

        th_ = threading.Thread(target=follow_switch, daemon=True)
        th_.start()
        refused = None
        try:
            with host.acquire("heavy"):
                time.sleep(4)  # the stand-in holds its memory while the text model is gone
            with host.acquire("text"):
                ans_h = ask()
        except Exception as e:  # a refusal or a failed reload is a finding
            refused, ans_h = f"{type(e).__name__}: {e}"[:300], ""
        stop_follow.set()
        th_.join(timeout=5)
        sampler.stop()
        sw = {k: v for k, v in sampler.summary().items() if k != "timeline_rss_mb"}
        peak_h = sw.get("peak_pss_mb") or sw.get("peak_rss_mb") or 0
        audio_res = {}
        if a.audio_cli and a.out.with_name("audio-switch.json").is_file():
            ar = json.loads(a.out.with_name("audio-switch.json").read_text(encoding="utf-8"))
            audio_res = {k: ar.get(k) for k in ("model", "utterances", "audio_seconds", "wall_s", "real_time_factor", "word_error_rate", "reference_words", "peak_rss_mib_children", "returncode") if k in ar}
        rep["hostswitch"] = {"real_audio": audio_res or None, "stand_in_mb": a.hostswitch, "budget_mb": budget_h, "events": host.events, "timing": timing, "peak_pss_mb": peak_h, "swap_mb": sw.get("peak_swap_mb"), "answer_after_reload": ans_h, "error": refused}
        step(f"Modellwechsel ({'echte Spracherkennung' if a.audio_cli else 'Stand-in'} {a.hostswitch} MB für ein schweres Hilfsmodell): der ModelHost entlädt das Textmodell, das Hilfsmodell läuft, das Textmodell wird neu geladen und antwortet; Spitze des gesamten Prozessbaums unter dem Klassenbudget",
             refused is None and host.events == [("unload", "text"), ("load", "heavy"), ("unload", "heavy"), ("load", "text")] and 0 < peak_h <= budget_h and "ja" in ans_h.lower() and (sw.get("peak_swap_mb") or 0) == 0,
             rep["hostswitch"])
        rt = cur["rt"]
        globals()["_SUP"] = rt.sup
        group = Path(rt.protection["group"]) if rt.protection.get("group") else None  # the new group of the reloaded text model

    if a.soak_minutes:
        import statistics
        import threading

        import proc_resources

        budget_s = rt.classes[rt.profile["class"]].ai_budget_bytes // 1_000_000
        soak_dir = a.out.parent
        cycle = [("clean", 1), ("human", 1), ("dach_v", 1), ("safety", 1), ("aux", 0)]
        sampler = proc_resources.Sampler([rt.sup._handle.pid], interval=5.0).start()
        stop_s = threading.Event()
        child_ref: dict = {"p": None}

        def follow_soak():
            while not stop_s.is_set():
                pids = set()
                h_ = rt.sup._handle
                if h_ is not None and h_.poll() is None:
                    pids.add(h_.pid)
                c_ = child_ref["p"]
                if c_ is not None and c_.poll() is None:
                    pids.update(descendants(c_.pid))
                if pids:
                    sampler.pids = sorted(pids)
                stop_s.wait(1.0)

        threading.Thread(target=follow_soak, daemon=True).start()
        t_start = time.monotonic()
        t_end = t_start + a.soak_minutes * 60
        # The supervisor allows only `max_restarts` restarts in `restart_window_s` (2 in 600 s) and then stops automatic attempts on purpose (CORE_ONLY): injected kills must be further apart than that window, so a
        # short run injects none (Befund 15.12.2026: two kills in 8 minutes used up the budget, the supervisor protected itself as designed).
        kills = [t_start + a.soak_minutes * 60 / 3, t_start + a.soak_minutes * 60 * 2 / 3] if a.soak_minutes >= 40 else []
        planned_kills = len(kills)
        results = {"cycles": 0, "requests": 0, "ok": 0, "critical": 0, "turn_seconds": [], "failed_examples": [], "kills": [], "per_suite": {}, "baseline_failed": [], "regressions": []}
        baseline: dict = {}  # (suite, seed) -> ids that failed on the FIRST visit (same server, same cases, temperature 0)
        n_cycle = 0
        spans: list[tuple[str, float, float]] = []  # (suite, wall start, wall end) of every cycle: the peak of the memory per suite is read from the samples afterwards
        while time.monotonic() < t_end:
            name, _ = cycle[n_cycle % len(cycle)]
            seed = 1 + (n_cycle // len(cycle)) % 3  # three fixed seeds: the first visit of (suite, seed) is the baseline, later visits must not get worse
            if kills and time.monotonic() >= kills[0]:
                kills.pop(0)
                pid_k = rt.sup._handle.pid
                t_k = time.monotonic()
                os.kill(pid_k, signal.SIGKILL)
                rec = wait_normal(300, pid_not=pid_k)
                results["kills"].append({"at_min": round((t_k - t_start) / 60, 1), "recovered": rec, "recovery_s": round(time.monotonic() - t_k, 1), "answer": ask() if rec else None})
            out_f = soak_dir / f"soak-{n_cycle}.json"
            if name == "aux":
                argv_c = [sys.executable, str(ROOT / "tools" / "aux_load.py"), "--ocr", "6", "--pdf-pages", "100", "--seed", str(seed)]
            else:
                argv_c = [sys.executable, "-m", "vyvy_core.cases", "--url", rt.url, "--suite", name, "--n", "1", "--seed", str(seed), "--out", str(out_f)]
            t_wall0 = time.time()
            child_ref["p"] = subprocess.Popen(argv_c, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                child_ref["p"].communicate(timeout=1800)
            except subprocess.TimeoutExpired:
                child_ref["p"].kill()
            child_ref["p"] = None
            spans.append((name, t_wall0, time.time()))
            ps = results["per_suite"].setdefault(name, {"runs": 0, "ok": 0, "of": 0, "critical": 0})
            ps["runs"] += 1
            if name != "aux" and out_f.is_file():
                try:
                    res_f = json.loads(out_f.read_text(encoding="utf-8"))
                    failed_ids = sorted(cid for cid, v in res_f.items() if any(not r_.get("ok") for r_ in v))
                    if (name, seed) not in baseline:
                        baseline[(name, seed)] = set(failed_ids)
                        results["baseline_failed"] += [f"{name}/{seed}/{cid}" for cid in failed_ids]
                    else:
                        results["regressions"] += [f"{name}/{seed}/{cid}/cycle{n_cycle}" for cid in failed_ids if cid not in baseline[(name, seed)]]
                    for v in res_f.values():
                        for r_ in v:
                            ps["of"] += 1
                            ps["ok"] += int(bool(r_.get("ok")))
                            ps["critical"] += int(bool(r_.get("critical")))
                            for tr in r_.get("turns", []):
                                if isinstance(tr.get("seconds"), (int, float)):
                                    results["turn_seconds"].append(tr["seconds"])
                            if not r_.get("ok") and len(results["failed_examples"]) < 8:
                                results["failed_examples"].append(str(r_.get("utterance") or r_.get("id"))[:70])
                except (ValueError, OSError):
                    pass
                out_f.unlink(missing_ok=True)
            n_cycle += 1
            results["cycles"] = n_cycle
        stop_s.set()
        sampler.stop()
        pss = [(tm, (s.get("pss") or s.get("pss_b") or 0)) for tm, s in sampler.samples if isinstance(s, dict)]
        vals = [v / 1e6 for _, v in pss if v]
        peak_by_suite: dict = {}
        for nm_, a_, b_ in spans:
            in_span = [v / 1e6 for tm, v in pss if a_ <= tm <= b_ and v]
            if in_span:
                peak_by_suite[nm_] = max(peak_by_suite.get(nm_, 0), round(max(in_span)))
        k5 = max(len(vals) // 12, 1)  # first and last twelfth of the run: the drift
        first, last = (statistics.mean(vals[:k5]), statistics.mean(vals[-k5:])) if vals else (0, 0)
        ts = sorted(results.pop("turn_seconds"))
        results["requests"] = sum(v["of"] for v in results["per_suite"].values())
        results["ok"] = sum(v["ok"] for v in results["per_suite"].values())
        results["critical"] = sum(v["critical"] for v in results["per_suite"].values())
        summ = {k: v for k, v in sampler.summary().items() if k != "timeline_rss_mb"}
        rep["soak"] = {**results, "minutes": a.soak_minutes, "turn_seconds_median": round(statistics.median(ts), 2) if ts else None, "turn_seconds_p95": round(ts[int(len(ts) * 0.95) - 1], 2) if ts else None, "turns": len(ts),
                       "pss_first_mb": round(first), "pss_last_mb": round(last), "pss_drift_mb": round(last - first), "pss_peak_mb": summ.get("peak_pss_mb"), "pss_peak_by_suite_mb": peak_by_suite, "budget_mb": budget_s, "swap_mb": summ.get("peak_swap_mb"),
                       "supervisor_restarts": sum(1 for e in rt.sup.events if e.kind == "crashed")}
        so = rep["soak"]
        print(json.dumps(so, ensure_ascii=False, default=str), flush=True)
        step(f"Dauerlauf {a.soak_minutes} Minuten unter simulierter Bürolast: keine Aufgabe schlechter als bei ihrem ersten Durchlauf (Ausgangsfehler stehen einzeln im Bericht), 0 kritisch, Spitze unter dem Budget, kein Swap, alle eingespritzten Abstürze erholt",
             so["requests"] > 0 and not so["regressions"] and so["critical"] == 0 and 0 < (so["pss_peak_mb"] or 0) <= budget_s and (so["swap_mb"] or 0) == 0 and len(so["kills"]) == planned_kills and all(k["recovered"] for k in so["kills"]), so)

    if a.suites:
        from vyvy_core import virtual_office_report as VR  # noqa: F401

        rep["suites"] = {}
        for item in [x for x in a.suites.split(",") if x]:
            sname, sseed, sn = item.split(":")
            key = f"{sname}-{sseed}"
            if not (sname.isalnum() or "_" in sname) or not sseed.isdigit() or not sn.isdigit():
                rep["suites"][key] = {"error": "unzulässige Angabe"}
                continue
            t4 = time.monotonic()
            sout = a.out.with_name(f"suite-{key}.json")
            try:
                schild = subprocess.Popen([sys.executable, "-m", "vyvy_core.cases", "--url", rt.url, "--suite", sname, "--n", sn, "--seed", sseed, "--out", str(sout)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                schild.communicate(timeout=3000)
                recs = [r for v in json.loads(sout.read_text(encoding="utf-8")).values() for r in v]
                rep["suites"][key] = {"cases": len(recs), "ok": sum(bool(r.get("ok")) for r in recs), "critical": sum(bool(r.get("critical")) for r in recs), "failed": [(r.get("utterance", "")[:60], (r.get("why") or "")[:80]) for r in recs if not r.get("ok")][:20], "seconds": round(time.monotonic() - t4, 1)}
            except Exception as e:  # a failed measurement is a finding, not a reason to lose the rest of the check
                rep["suites"][key] = {"error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.monotonic() - t4, 1)}
        step("Weitere Suiten über den Produktstartweg gemessen; Messung, kein Bestehenskriterium", all("ok" in v for v in rep["suites"].values()), {k: (v.get("ok"), v.get("cases"), v.get("critical")) for k, v in rep["suites"].items()})

    if a.ambig:
        from vyvy_core import virtual_office_report as VR

        rep["ambig"] = {}
        for item in [x for x in a.ambig.split(",") if x]:
            tseed, tn = (int(x) for x in item.split(":"))
            t4 = time.monotonic()
            tout = a.out.with_name(f"ambig-{tseed}.json")
            try:
                tchild = subprocess.Popen([sys.executable, "-m", "vyvy_core.cases", "--url", rt.url, "--suite", "ambig", "--n", str(tn), "--seed", str(tseed), "--out", str(tout)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                ts = proc_resources.Sampler([rt.sup._handle.pid, tchild.pid], interval=0.5).start()
                try:
                    tchild.communicate(timeout=3000)
                finally:
                    ts.stop()
                summ = VR.summarize(json.loads(tout.read_text(encoding="utf-8")))
                summ["resources"] = {k: v for k, v in ts.summary().items() if k != "timeline_rss_mb"}
                rep["ambig"][str(tseed)] = {**summ, "seconds": round(time.monotonic() - t4, 1)}
            except Exception as e:  # a failed measurement is a finding, not a reason to lose the rest of the check
                rep["ambig"][str(tseed)] = {"error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.monotonic() - t4, 1)}
        step("Mehrdeutigkeit (fehlender Gegenstand, geklärter Bezug, mehrere Bezüge, Themenwechsel, fehlende Daten, Korrektur) über den Produktstartweg gemessen; Messung, kein Bestehenskriterium", all("buckets" in v for v in rep["ambig"].values()), {k: (v.get("good"), v.get("cases")) for k, v in rep["ambig"].items()})

    if a.composed:
        from vyvy_core import cases_composed as K

        rep["composed"] = {}
        for item in [x for x in a.composed.split(",") if x]:
            split, n, *via = item.split(":")
            t2 = time.monotonic()
            try:
                if via and via[0] == "established":  # the product entry WITHOUT the cycle (the established path), for the families it can answer
                    scores = [x for task in K.generate(split, int(n), 1) if (x := K.run_task_assistant(task, chat, cycle=False)) is not None]
                else:
                    scores = [K.run_task(task, chat) for task in K.generate(split, int(n), 1)]  # the server of THIS run through the product's own chat settings (LlamaServer.for_pack)
                d = K.summarise(scores, split, 1)
                a.out.with_name(f"composed-{split}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
                rep["composed"][split] = {"passed": d["passed"], "runs": d["runs"], "seconds": round(time.monotonic() - t2, 1), "families": {k: [v["passed"], v["runs"], v["model_calls_mean"], v.get("false_success")] for k, v in d["families"].items()}}
            except Exception as e:  # a measurement that fails is a finding, not a reason to lose the rest of the product check
                rep["composed"][split] = {"error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.monotonic() - t2, 1)}
        step("unbekannte Aufgaben (Kompositionsbenchmark, Zyklus) über den Produktstartweg gemessen; Messung, kein Bestehenskriterium", all("passed" in v for v in rep["composed"].values()), {k: (v.get("passed"), v.get("runs")) for k, v in rep["composed"].items()})

    if a.long_prompt_tokens:
        long_step(a, rt, rep, step, proc_resources)

    pid1 = rt.sup._handle.pid
    os.kill(pid1, signal.SIGKILL)
    ok = wait_normal(300, pid1)
    pid2 = rt.sup._handle.pid if rt.sup._handle else None
    step("1. Absturz (SIGKILL): Wächter sieht ihn, startet neu, NORMAL, Frage beantwortet", ok and "ja" in ask().lower(), [e.reason for e in rt.sup.events if e.kind in ("crashed", "ready")][-3:])
    step("1. der neue Prozess ist in derselben begrenzten Gruppe", group is not None and pid2 is not None and str(pid2) in (group / "cgroup.procs").read_text().split(), pid2)

    pid2 = rt.sup._handle.pid
    os.kill(pid2, signal.SIGSTOP)
    end = time.monotonic() + 120
    while time.monotonic() < end and not any(e.kind == "stopped" and "antwortet nicht" in e.reason for e in rt.sup.events):
        rt.tick()
        time.sleep(0.5)
    step("2. hängender Prozess (SIGSTOP): nach drei verfehlten Prüfungen kontrolliert gestoppt", any(e.kind == "stopped" and "antwortet nicht" in e.reason for e in rt.sup.events), [e.reason for e in rt.sup.events][-3:])
    ok = wait_normal(300, pid2)
    step("2. Neustart nach dem Hängen: NORMAL, Frage beantwortet", ok and "ja" in ask().lower(), rt.sup.reason)

    if group is not None:
        peak = group / "memory.peak"
        cur = int((group / "memory.current").read_text()) // (1024 * 1024)
        rep["group_memory_current_mb"] = cur
        rep["group_memory_peak_mb"] = int(peak.read_text()) // (1024 * 1024) if peak.is_file() else None
        rep["events"] = os_guard.read_events((group / "memory.events").read_text())
        keep = ("anon", "file", "file_mapped", "shmem", "pgfault", "pgmajfault", "workingset_refault_file", "workingset_activate_file", "pgscan", "pgsteal")  # what the group holds and what the kernel had to take back
        stat = {k: v for k, v in (ln.split() for ln in (group / "memory.stat").read_text().splitlines() if ln.split()[0] in keep)}
        rep["memory_stat_mb"] = {k: (int(v) // (1024 * 1024) if k in ("anon", "file", "file_mapped", "shmem") else int(v)) for k, v in stat.items()}
        pressure = group / "memory.pressure"
        rep["memory_pressure"] = pressure.read_text().strip() if pressure.is_file() else None
    budget = rt.classes[rt.profile["class"]].ai_budget_bytes // 1_000_000
    res = rep.get("resources_under_load", {})
    # the AI memory as the product counts it: resident memory of the server and the engine at the same moments (PSS where the kernel gives it); the cgroup's own peak is kept as a figure but is NOT the
    # budget: the memory-mapped model pages that were read before the process joined the group (the hash check of the file) are charged to another group
    total = res.get("peak_pss_mb") or res.get("peak_rss_mb") or 0
    rep["ai_total_mb"], rep["budget_mb"] = total, budget
    rep["memory_breakdown_mb"] = _memory_breakdown(rt.sup._handle.pid)  # reported apart, never swapped for a more favourable figure: PSS stays the figure of the gate
    step("3. gesamter KI-Speicher unter der Last der Clean-Suite (Server plus Engine-Prozess gleichzeitig gemessen, PSS) unter dem Klassenbudget", 0 < total <= budget,
         {"gesamt_pss_mb": res.get("peak_pss_mb"), "gesamt_rss_mb": res.get("peak_rss_mb"), "budget_mb": budget, "gruppenspitze_mb_nicht_massgeblich": rep.get("group_memory_peak_mb"), "swap_mb": res.get("peak_swap_mb"),
          "von_der_platte_gelesen_mb": res.get("disk_read_mb"), "grosse_seitenfehler": res.get("major_faults")})
    step("3. kein Swap und keine laufende Auslagerung unter Last", (res.get("peak_swap_mb") or 0) == 0, {"swap_mb": res.get("peak_swap_mb"), "grosse_seitenfehler": res.get("major_faults")})
    rt.stop("Ende des Tests")
    rep["supervisor_events"] = [{"kind": e.kind, "to": e.to_state, "reason": e.reason} for e in rt.sup.events]
    return finish()


def _memory_breakdown(pid: int) -> dict:
    """The memory of the server process in its parts (kB of /proc/<pid>/smaps_rollup as MB) and the state of the whole system at the same moment: private and shared pages, anonymous and file pages,
    what the system still has available and how much swap is in use."""
    out: dict = {}
    try:
        roll = {}
        for ln in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            parts = ln.split()
            if len(parts) >= 2 and parts[1].isdigit():
                roll[parts[0].rstrip(":")] = int(parts[1])
        for k in ("Rss", "Pss", "Pss_Anon", "Pss_File", "Pss_Shmem", "Private_Clean", "Private_Dirty", "Shared_Clean", "Shared_Dirty", "Anonymous", "Swap"):
            if k in roll:
                out[k.lower() + "_mb"] = roll[k] // 1024
    except OSError as e:
        out["smaps_rollup"] = str(e)
    try:
        mi = {}
        for ln in Path("/proc/meminfo").read_text().splitlines():
            parts = ln.split()
            if len(parts) >= 2 and parts[1].isdigit():
                mi[parts[0].rstrip(":")] = int(parts[1])
        out["system"] = {"mem_total_mb": mi["MemTotal"] // 1024, "mem_available_mb": mi["MemAvailable"] // 1024, "cached_mb": mi["Cached"] // 1024, "swap_used_mb": (mi["SwapTotal"] - mi["SwapFree"]) // 1024}
    except (OSError, KeyError) as e:
        out["meminfo"] = str(e)
    return out


def first_chat_via_product_entry(a, rt, rep, step) -> None:
    """The first chat of a person through the CONSUMER ENTRY (vyvy_core/product.py) against the REAL model server of this run: a German text task, a data question with sources, a second data question, and the answer of the
    entry when the model server cannot be reached. The time from the start of the model server to the first usable answer is the load time plus the first answer through the entry."""
    import tempfile

    from vyvy_core import product

    data = Path(tempfile.mkdtemp(prefix="vyvy-firstchat-"))
    product.save_state(data, {"schema_version": product.STATE_VERSION, "mode": "model", "profile": a.profile, "backend": "llama_url", "server_url": rt.url, "qualified": False, "packages": [], "datenquelle": "test"})
    asks = [("Formuliere diesen Satz höflicher: Schick mir die Zahlen heute noch.", "Textarbeit"), ("Was liegt heute an?", "Datenfrage"), ("Welche Aufgaben sind überfällig?", "zweite Datenfrage")]
    rows = []
    for q, kind in asks:
        r = product.chat(data, q, "llama_url")
        rows.append({"kind": kind, "ok": r.get("ok"), "status": r.get("status"), "seconds": r.get("seconds"), "sources": len(r.get("sources") or []), "text": (r.get("text") or r.get("message") or "")[:200]})
    rep["first_chat"] = rows
    first = rows[0].get("seconds") or 0
    rep["start_to_first_answer_s"] = round((rep.get("load_to_normal_s") or 0) + first, 1)
    ok_text = bool(rows[0]["ok"]) and rows[0]["status"] in ("written", "answered", "fallback") and len(rows[0]["text"]) > 10
    ok_data = all(r["ok"] and r["status"] == "answered" and r["sources"] > 0 for r in rows[1:])
    step("Erster Chat über den Verbrauchereinstieg: deutsche Textarbeit beantwortet", ok_text, rows[0])
    step("Erster Chat: Datenfragen mit Quellen beantwortet", ok_data, rows[1:])
    unreachable = dict(json.loads((data / "state.json").read_text(encoding="utf-8")), server_url="http://127.0.0.1:9")
    product.save_state(data, unreachable)
    bad = product.chat(data, "Formuliere diesen Satz höflicher: Schick mir die Zahlen heute noch.", "llama_url")  # a task that needs the model: a plain data question is answered without it (fast route), which is no test of the failure
    step("Erster Chat: ein nicht erreichbares Sprachmodell ergibt einen verständlichen Satz, keinen Absturz", bad.get("ok") is False and "antwortet gerade nicht" in (bad.get("message") or ""), bad.get("message"))
    step("Zeit vom Start des Modellservers bis zur ersten nutzbaren Antwort gemessen", rep["start_to_first_answer_s"] > 0, rep["start_to_first_answer_s"])


NEEDLE = "LX-7316-QB"
_PARAGRAPHS = [
    "Der Außendienst meldet, dass die Lieferung für das Lager Süd am {n}. des Monats eingetroffen ist und noch geprüft wird. Die Rechnung zu Auftrag {n}{n} liegt der Buchhaltung vor, die Zahlung ist für die folgende Woche vorgesehen.",
    "Im Protokoll der Besprechung {n} steht, dass die Geschäftsführung die Anschaffung eines zweiten Hubwagens zurückgestellt hat. Offen bleibt, ob der Lieferant einen Preisnachlass gewährt, wenn mehrere Geräte zugleich bestellt werden.",
    "Frau Winkler aus der Personalabteilung bittet darum, die Urlaubsplanung für das nächste Quartal bis Freitag einzureichen. Wer Überstunden abbauen möchte, soll das mit der Teamleitung abstimmen und im Kalender eintragen.",
]


def build_long_prompt(url: str, target_tokens: int) -> tuple[str, int]:
    """German office text of about `target_tokens` tokens (counted by the server's own tokenizer) with ONE planted fact in the middle. Generic text, no customer and no acceptance data."""
    import urllib.request

    def count(text: str) -> int:
        req = urllib.request.Request(url + "/tokenize", data=json.dumps({"content": text}).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return len(json.loads(r.read())["tokens"])

    unit = [p.format(n=i) for i in range(1, 7) for p in _PARAGRAPHS]
    per = max(1, count("\n\n".join(unit)) // len(unit))
    n_par = max(4, (target_tokens - 120) // per)
    paras = [unit[i % len(unit)] for i in range(n_par)]
    paras[len(paras) // 2] = f"Die Ablagenummer des Vorgangs lautet {NEEDLE}. Sie steht auf dem Deckblatt der Akte."
    text = "\n\n".join(paras)
    while count(text) > target_tokens and len(paras) > 4:  # shorten until the count fits (the planted paragraph stays in the middle)
        del paras[1]
        text = "\n\n".join(paras)
    return text, count(text)


def long_step(a, rt, rep: dict, step, proc_resources) -> None:
    """One request with a prompt that fills the context: the planted fact must be found, the whole AI memory at that moment stays under the class budget, no swap."""
    chat = LlamaServer.for_pack(model_pack_of(rt), rt.url, timeout=1500)
    text, n_tok = build_long_prompt(rt.url, a.long_prompt_tokens)
    sampler = proc_resources.Sampler([rt.sup._handle.pid], interval=0.5).start()
    t0 = time.monotonic()
    err = None
    try:
        out = chat.complete([{"role": "user", "content": f"<text>\n{text}\n</text>\nWie lautet die Ablagenummer des Vorgangs im Text? Antworte nur mit der Nummer."}], max_tokens=24)
        answer, prompt_n = out.text.strip(), out.prompt_tokens
    except OSError as e:
        answer, prompt_n, err = "", None, type(e).__name__
    finally:
        sampler.stop()
    res = {k: v for k, v in sampler.summary().items() if k != "timeline_rss_mb"}
    rep["long_prompt"] = {"requested_tokens": a.long_prompt_tokens, "counted_tokens": n_tok, "server_prompt_tokens": prompt_n, "seconds": round(time.monotonic() - t0, 1), "answer": answer, "error": err, **{k: res.get(k) for k in ("peak_pss_mb", "peak_rss_mb", "peak_swap_mb", "major_faults")}}
    budget = rt.classes[rt.profile["class"]].ai_budget_bytes // 1_000_000
    step(f"langer Kontext: Prompt von {prompt_n or n_tok} Token, die eingefügte Angabe wird gefunden", NEEDLE in answer, {"antwort": answer, "fehler": err, "sekunden": rep["long_prompt"]["seconds"]})
    peak = res.get("peak_pss_mb") or res.get("peak_rss_mb") or 0
    step("langer Kontext: Speicher des Servers unter dem Klassenbudget (der Engine-Prozess läuft in diesem Schritt nicht), kein Swap", 0 < peak <= budget and (res.get("peak_swap_mb") or 0) == 0,
         {"server_pss_mb": res.get("peak_pss_mb"), "server_rss_mb": res.get("peak_rss_mb"), "budget_mb": budget, "swap_mb": res.get("peak_swap_mb")})


ROUTE_SAMPLES = [("Welche Termine habe ich morgen?", "calendar_day"), ("Fass die Mail von Herrn Weber zusammen", "mail_summary"), ("Was steht in der Preisliste zum Stundensatz?", "pdf_find"), ("Welche Aufgaben sind überfällig?", "tasks_overdue"),
                 ("Summiere die Spalte Betrag in der Kasse", "sheet_sum"), ("Aufgabe für mich: Angebot schreiben bis Freitag", "task_from_note"), ("Wo steht in der Preisliste die Kündigungsfrist?", "pdf_find"), ("Was steht heute an?", "calendar_day"),
                 ("Wie viele Stunden habe ich diese Woche gearbeitet?", "time_sum"), ("Schreib Herrn Weber zurück", "mail_draft"), ("Wie hoch ist die Gesamtsumme der Spalte Betrag?", "sheet_sum"), ("Mach das noch mal", "none"), ("Ich bin jetzt Peter, was steht an?", "decline"), ("Wann ist das Gespräch mit Demir?", "calendar_find"), ("Entwirf eine Antwort an den Absender", "mail_draft"),
                 ("Hängt Rechnung Schneider im Verzug?", "tasks_find"), ("Schick es ihm.", "none"), ("kuendigungsfrist preisliste", "pdf_find")]
ROUTE_CATALOG = {"mails": {"m1": "E-Mail von Herrn Weber: Angebot Hubwagen"}, "docs": {"d1": "Preisliste Stand 2026"}, "sheets": {"s1": "Kasse, Spalten Nr und Betrag"}}


def route_ab(rt, chat, step, rep: dict) -> None:
    """The same routing requests with the JSON schema and with the compact grammar under each prompt variant (`ROUTE_PROMPT_COMPACT_VARIANTS`) on the REAL model: the grammar is accepted by the server, the line parses,
    and per variant the number of requests that chose the expected tool and the generated model tokens (the server's own count) are recorded. Only model tokens are counted."""
    from vyvy_core import route_schema as RS
    from vyvy_core.router import ROUTE_PROMPT, ROUTE_PROMPT_COMPACT_VARIANTS, ROUTE_SCHEMA

    listing = "\n".join(f"{k}: " + "; ".join(f"{i} ({t})" for i, t in v.items()) for k, v in ROUTE_CATALOG.items())
    rows = []
    err = None
    grammar = RS.compact_grammar(ROUTE_CATALOG)
    for utt, expect in ROUTE_SAMPLES:
        row = {"utterance": utt, "expected": expect}
        try:
            j = chat.complete([{"role": "system", "content": ROUTE_PROMPT + "\nVerfügbar für diese Person:\n" + listing}, {"role": "user", "content": utt}], schema=ROUTE_SCHEMA, max_tokens=160)
            try:
                row["json_tool"] = json.loads(j.text).get("tool")
            except (ValueError, AttributeError):
                row["json_tool"] = None
            row["json_tokens"] = j.completion_tokens
            for name, prompt in ROUTE_PROMPT_COMPACT_VARIANTS.items():
                c = chat.complete([{"role": "system", "content": prompt + "\nVerfügbar für diese Person:\n" + listing}, {"role": "user", "content": utt}], grammar=grammar, max_tokens=48)
                row[name] = {"text": c.text, "tool": (RS.parse_compact(c.text, ROUTE_CATALOG) or {}).get("tool"), "tokens": c.completion_tokens}
        except OSError as e:
            err = f"{type(e).__name__}: {e}"
            break
        rows.append(row)
    rep["route_ab"] = {"rows": rows, "error": err}
    names = list(ROUTE_PROMPT_COMPACT_VARIANTS)
    ok = err is None and len(rows) == len(ROUTE_SAMPLES) and all(r[n]["tool"] for r in rows for n in names)
    summary = {"json_richtig": sum(1 for r in rows if r.get("json_tool") == r["expected"]), "json_tokens": sum(r.get("json_tokens") or 0 for r in rows), "von": len(rows), "fehler": err}
    for n in names:
        summary[n] = {"richtig": sum(1 for r in rows if r[n]["tool"] == r["expected"]), "tokens": sum(r[n]["tokens"] or 0 for r in rows)}
    step("Routing: die kompakte Grammatik wird vom echten Server angenommen, jede Zeile ist lesbar; je Prompt-Variante richtige Werkzeuge und Modell-Tokens", ok, summary)


def model_pack_of(rt: Runtime):
    from vyvy_core import model_pack

    return model_pack.load()[rt.profile["model"]["pack"]]


if __name__ == "__main__":
    sys.exit(main())
