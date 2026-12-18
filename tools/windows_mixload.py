#!/usr/bin/env python3
"""Edge on a Windows office machine with 8 GB under mixed load (owner's order 18.12.2026, P0 for the release candidate): what is left of the machine while Vyvy runs next to the usual office work.

    python tools/windows_mixload.py --profile <id> --server <llama-server.exe> --model <file.gguf> --out mixload.json [--machine-gib 8] [--dauer-min 30]

Scenarios, one after the other, the load grows:
  A  Windows idle                         E  D plus a normal conversation (questions through the product entry and direct to the server)
  B  A plus browser (10 tabs) and office  F  D plus a PDF and a table read and asked about
  C  B plus the Vyvy surface              G  D plus a prompt that fills about 90 % of the context
  D  C plus the loaded model              H  continuous office operation with Vyvy (`--dauer-min`, default 30)
Each second: available physical memory and the commit charge of the machine (GlobalMemoryStatusEx), private bytes and working set of every Vyvy process (psutil), CPU; the Windows counters
Pages Output/sec, Page Reads/sec, Pages Input/sec, Page Writes/sec (typeperf). Per request: time to the first visible token, decode tokens per second, total time.

What this run is and what it is not – said in the report, never hidden:
  - The machine is a cloud runner (Windows Server, more installed memory than 8 GB). The memory above `--machine-gib` is taken away by a separate process that LOCKS it in RAM (VirtualLock with a
    hard minimum working set); whether that worked is measured and reported (`machine.emulated`). It is not a Windows 11 desktop and not the owner's hardware.
  - Word, Excel and Outlook are not installed: their memory is a stand-in process of the size the owner's planning budget leaves for office next to the measured browser (2000 MB for browser and
    office together, minus what the browser really used). The stand-in touches all its pages every 10 s and reports how long that took: when Windows wrote its memory out, the touch gets slow –
    that is the measured "office stays responsive".
  - The browser is the installed Edge without a window (`--headless=new`) with 10 local pages that hold script memory and change their page every second; the Vyvy surface (not in this repository)
    is a separate Edge instance showing the laboratory page, as a stand-in for the embedded system web view.
  - Pages Output/sec counts pages written to the page file: that is real paging out. Page Reads/sec also counts the model file the server maps and reads back; it alone is no proof of paging.
The traffic light per scenario is the owner's diagnostic proposal of 18.12.2026, made measurable here: green = reserve (lowest available memory) at least 750 MB, no sustained paging out (no 10
seconds in a row with Pages Output/sec above 0, less than 64 MB written out), the office stand-in at most twice as slow as in B, every request answered; red = median reserve below 300 MB, paging
out 30 seconds in a row or 256 MB within 5 seconds, the office stand-in more than five times slower WITH its memory taken, or a request failed; yellow = everything in between (`ampel`). The release
gates stay what decides. Whether the run speaks for 8 GB at all (`aussagekraft`): limit reached and held in every sample, all scenarios done, model and context those of the profile.

    python tools/windows_mixload.py --bericht mixload.json     the table again from a report (any system)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

MB = 1_000_000
MIB = 1 << 20
GIB = 1 << 30
COUNTERS = ["\\Memory\\Pages Output/sec", "\\Memory\\Page Reads/sec", "\\Memory\\Pages Input/sec", "\\Memory\\Page Writes/sec", "\\PhysicalDisk(_Total)\\Disk Read Bytes/sec",
            "\\PhysicalDisk(_Total)\\Disk Write Bytes/sec"]
SEITE = 4096  # bytes of one page written out (x64)
PLAN_BROWSER_OFFICE_MB = 2000  # the owner's planning budget for browser and office together (18.12.2026)
FRAGEN = ["Formuliere diesen Satz höflicher: Schick mir die Zahlen heute noch.", "Schreib eine kurze Absage an Herrn Wolf für unser Treffen am Donnerstag.",
          "Erkläre mir kurz, was eine Gutschrift ist.", "Gib mir drei Ideen für ein kleines Teamfrühstück.",
          "Fasse in einem Satz zusammen: Die Lieferung verzögert sich um zwei Wochen, weil ein Bauteil fehlt. Der Kunde bekommt fünf Prozent Rabatt als Entschädigung.",
          "Ein Bürostuhl kostet 249 Euro netto. Was kostet er brutto in Deutschland?"]


# ---- pure parts (tested on every system) -------------------------------------------------------------------------------------------------------------------------------------------------------------
def parse_typeperf(text: str) -> list[dict]:
    """The CSV of typeperf: a header with the counter paths, one row per second; values that Windows leaves empty (first row of a rate) are skipped. -> [{"t": epoch seconds, "<counter>": float}]."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    head = rows[0]
    names = [next((c for c in COUNTERS if h.endswith(c)), h) for h in head[1:]]
    out = []
    for r in rows[1:]:
        if len(r) != len(head):
            continue
        try:
            t = time.mktime(time.strptime(r[0].split(".")[0], "%m/%d/%Y %H:%M:%S"))
        except ValueError:
            continue
        row: dict = {"t": t}
        for n, v in zip(names, r[1:]):
            try:
                row[n] = float(v)
            except ValueError:
                pass
        if len(row) > 1:
            out.append(row)
    return out


def longest_run(values: list[float]) -> int:
    """The most seconds in a row with a value above 0."""
    best = cur = 0
    for v in values:
        cur = cur + 1 if v > 0 else 0
        best = max(best, cur)
    return best


def sse_events(lines) -> list[dict]:
    """The JSON objects of a server-sent event stream (lines `data: {...}`; `[DONE]` and other lines are skipped)."""
    out = []
    for line in lines:
        line = line.decode("utf-8", "replace") if isinstance(line, bytes) else line
        line = line.strip()
        if line.startswith("data:") and line[5:].strip() not in ("", "[DONE]"):
            try:
                out.append(json.loads(line[5:]))
            except ValueError:
                pass
    return out


def ampel(s: dict) -> tuple[str, list[str]]:
    """The owner's diagnostic traffic light for one scenario (see the module text) and its reasons. Paging out counts by duration AND amount (owner 18.12.2026: a few writes over 30 s weigh less
    than a lot within 5 s): red from 256 MB written out within 5 seconds, yellow from 64 MB in the scenario. A slower office stand-in counts as red only when its working set shrank (its memory was
    really taken); slower without that is CPU or memory bandwidth and stays yellow."""
    gruende = []
    rot = gelb = False
    if s.get("reserve_median_mb") is not None and s["reserve_median_mb"] < 300:
        rot = True
        gruende.append(f"Reserve im Median {s['reserve_median_mb']} MB (< 300)")
    if s.get("reserve_min_mb") is not None and s["reserve_min_mb"] < 750:
        gelb = True
        gruende.append(f"niedrigste Reserve {s['reserve_min_mb']} MB (< 750)")
    run = s.get("pages_output_longest_s") or 0
    menge, spitze = s.get("ausgelagert_mb") or 0, s.get("ausgelagert_5s_max_mb") or 0
    if run >= 30:
        rot = True
        gruende.append(f"{run} s in Folge ausgelagert")
    elif run >= 10:
        gelb = True
        gruende.append(f"{run} s in Folge ausgelagert")
    if spitze >= 256:
        rot = True
        gruende.append(f"{spitze} MB in 5 s ausgelagert")
    elif menge >= 64:
        gelb = True
        gruende.append(f"{menge} MB ausgelagert")
    elif menge > 0 and run < 10:
        gruende.append(f"vereinzelt ausgelagert ({menge} MB)")
    f = s.get("office_slowdown")
    geschrumpft = s.get("buero_ws_anteil_min") is not None and s["buero_ws_anteil_min"] < 0.98
    if f is not None and f > 2:
        if f > 5 and geschrumpft:
            rot = True
        else:
            gelb = True
        gruende.append(f"Bürolast {f:.1f}-mal langsamer als in B" + (f", ihr Speicher war zu {100 * (1 - s['buero_ws_anteil_min']):.0f} % ausgelagert" if geschrumpft else ", ohne Auslagerung (CPU oder Speicherbandbreite)"))
    elif geschrumpft:
        gruende.append(f"Bürolast zu {100 * (1 - s['buero_ws_anteil_min']):.0f} % ausgelagert")
    if s.get("requests_failed"):
        rot = True
        gruende.append(f"{s['requests_failed']} Anfragen ohne Antwort")
    return ("rot" if rot else "gelb" if gelb else "grün"), gruende


def fenster_max(werte: list[float], n: int = 5) -> float:
    """The largest sum of n values in a row."""
    return max((sum(werte[i:i + n]) for i in range(max(1, len(werte) - n + 1))), default=0.0)


def zusammenfassen(name: str, t0: float, t1: float, proben: list[dict], zaehler: list[dict], buero: list[dict], anfragen: list[dict], buero_basis_ms: float | None) -> dict:
    """The numbers of one scenario from the samples between t0 and t1."""
    p = [x for x in proben if t0 <= x["t"] <= t1]
    z = [x for x in zaehler if t0 - 1 <= x["t"] <= t1 + 1]
    b = [x["ms"] for x in buero if t0 <= x["t"] <= t1]
    avail = [x["available"] / MB for x in p if x.get("available") is not None]
    out = [x.get(COUNTERS[0], 0.0) for x in z]
    reads = [x.get(COUNTERS[1], 0.0) for x in z]
    med = lambda v: round(statistics.median(v), 1) if v else None  # noqa: E731
    s = {"szenario": name, "sekunden": round(t1 - t0), "proben": len(p),
         "reserve_min_mb": round(min(avail)) if avail else None, "reserve_median_mb": round(statistics.median(avail)) if avail else None,
         "system_belegt_max_mb": round(max((x["total"] - x["available"]) / MB for x in p)) if p else None,
         "commit_max_prozent": round(max(100 * (x["commit_limit"] - x["commit_available"]) / x["commit_limit"] for x in p), 1) if p else None,
         "commit_max_mb": round(max((x["commit_limit"] - x["commit_available"]) / MB for x in p)) if p else None,
         "vyvy_private_max_mb": round(max(x.get("vyvy_private", 0) for x in p) / MB) if p else None, "vyvy_working_set_max_mb": round(max(x.get("vyvy_ws", 0) for x in p) / MB) if p else None,
         "server_private_max_mb": round(max(x.get("server_private", 0) for x in p) / MB) if p else None, "server_working_set_max_mb": round(max(x.get("server_ws", 0) for x in p) / MB) if p else None,
         "cpu_median_prozent": med([x["cpu"] for x in p if x.get("cpu") is not None]),
         "ausgelagert_mb": round(sum(out) * SEITE / MB) if z else None, "ausgelagert_5s_max_mb": round(fenster_max(out) * SEITE / MB) if z else None,
         "datentraeger_lesen_mb": round(sum(x.get(COUNTERS[4], 0.0) for x in z) / MB) if z else None, "datentraeger_schreiben_mb": round(sum(x.get(COUNTERS[5], 0.0) for x in z) / MB) if z else None,
         "buero_ws_anteil_min": round(min(x["buero_ws"] / x["buero_soll"] for x in p if x.get("buero_soll")), 3) if any(x.get("buero_soll") for x in p) else None,
         "pages_output_sum": round(sum(out), 1) if z else None, "pages_output_max_s": round(max(out), 1) if z else None, "pages_output_longest_s": longest_run(out) if z else None,
         "page_reads_sum": round(sum(reads), 1) if z else None, "page_reads_max_s": round(max(reads), 1) if z else None,
         "buero_touch_median_ms": med(b), "buero_touch_max_ms": round(max(b), 1) if b else None,
         "office_slowdown": round(max(b) / buero_basis_ms, 2) if b and buero_basis_ms else None}
    a = [x for x in anfragen if t0 <= x["t"] <= t1]
    if a:
        ok = [x for x in a if x.get("ok")]
        s |= {"anfragen": len(a), "requests_failed": len(a) - len(ok), "ttft_median_s": med([x["ttft_s"] for x in ok if x.get("ttft_s") is not None]),
              "ttft_max_s": round(max((x["ttft_s"] for x in ok if x.get("ttft_s") is not None), default=0), 2) or None,
              "decode_tps_median": med([x["decode_tps"] for x in ok if x.get("decode_tps")]), "gesamt_median_s": med([x["seconds"] for x in ok if x.get("seconds") is not None])}
    s["ampel"], s["gruende"] = ampel(s)
    return s


def datei_art(profil: dict, pfad: str, variante_erlaubt: bool) -> dict:
    """Which model file this is: the frozen one (its hash in the profile), the recorded platform variant (tools/rebuild_frozen.py PLATTFORMVARIANTEN, only when allowed) or an unknown one."""
    from rebuild_frozen import PLATTFORMVARIANTEN

    from vyvy_core.runtime_launcher import file_sha256

    sha = file_sha256(pfad)
    art = "eingefroren" if sha == profil["model"]["sha256"] else "plattformvariante" if variante_erlaubt and sha == PLATTFORMVARIANTEN.get(profil["id"]) else "unbekannt"
    return {"art": art, "sha256": sha}


# ---- Windows parts (run on the measuring machine) ---------------------------------------------------------------------------------------------------------------------------------------------------
def ballast(mb: int) -> int:
    """Child mode: take `mb` of physical memory away from the machine for the whole run and keep it in RAM (hard minimum working set, VirtualLock). Prints one JSON line with what worked (also
    when it failed, with the reason), then waits until its input is closed."""
    try:
        rep = _sperren(mb)
    except Exception as e:  # noqa: BLE001 - the parent must learn why, not read an empty line
        rep = {"angefordert_mb": mb, "gesperrt_mb": 0, "fehler": f"{type(e).__name__}: {str(e)[:200]}"}
    print(json.dumps(rep), flush=True)
    sys.stdin.read()
    return 0


def _sperren(mb: int) -> dict:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32.VirtualAlloc.restype = ctypes.c_void_p
    k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
    k32.VirtualLock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetProcessWorkingSetSizeEx.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]  # without types the pseudo handle (-1 as unsigned 64 bit) overflows a C int
    adv.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    adv.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]

    class LUID(ctypes.Structure):
        _fields_ = [("Low", wintypes.DWORD), ("High", wintypes.LONG)]

    class TP(ctypes.Structure):
        _fields_ = [("Count", wintypes.DWORD), ("Luid", LUID), ("Attr", wintypes.DWORD)]

    rechte = {}
    tok = wintypes.HANDLE()
    if adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0020 | 0x0008, ctypes.byref(tok)):  # TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY
        for name in ("SeIncreaseWorkingSetPrivilege", "SeIncreaseBasePriorityPrivilege", "SeLockMemoryPrivilege"):
            luid = LUID()
            if adv.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
                tp = TP(1, luid, 0x2)
                adv.AdjustTokenPrivileges(tok, False, ctypes.byref(tp), 0, None, None)
                rechte[name] = ctypes.get_last_error() == 0
    size = mb * MIB
    rep: dict = {"angefordert_mb": mb, "rechte": rechte}
    rep["working_set_gesetzt"] = bool(k32.SetProcessWorkingSetSizeEx(k32.GetCurrentProcess(), size + 256 * MIB, size + 512 * MIB, 0x1 | 0x8))  # HARDWS_MIN_ENABLE | HARDWS_MAX_DISABLE
    rep["working_set_fehler"] = ctypes.get_last_error() if not rep["working_set_gesetzt"] else 0
    gesperrt = 0
    chunk = 256 * MIB
    while gesperrt < size:
        n = min(chunk, size - gesperrt)
        addr = k32.VirtualAlloc(None, n, 0x3000, 0x04)  # MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE
        if not addr:
            rep["fehler"] = f"VirtualAlloc {ctypes.get_last_error()}"
            break
        ctypes.memset(addr, 1, n)
        if not k32.VirtualLock(ctypes.c_void_p(addr), n):
            rep["fehler"] = f"VirtualLock {ctypes.get_last_error()}"
            break
        gesperrt += n
    rep["gesperrt_mb"] = gesperrt // MIB
    return rep


def buero(mb: int, log: str) -> int:
    """Child mode: the office stand-in. Holds `mb` of ordinary (pageable) memory and touches every page every 10 s; one JSON line per touch with its duration."""
    buf = bytearray(mb * MIB)
    with open(log, "a", encoding="utf-8") as f:
        while True:
            t = time.perf_counter()
            for i in range(0, len(buf), 4096):
                buf[i] = (buf[i] + 1) & 0xFF
            f.write(json.dumps({"t": time.time(), "ms": round((time.perf_counter() - t) * 1000, 2)}) + "\n")
            f.flush()
            time.sleep(10)


def browser_path() -> str | None:
    for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
        if Path(p).exists():
            return p
    return None


def tab_seite(i: int) -> str:
    """A local page with script memory and a change every second, a stand-in for an open web application."""
    return f"""<!doctype html><meta charset="utf-8"><title>Tab {i}</title><body><h1>Tab {i}</h1><table id="t"></table><script>
const daten = []; for (let k = 0; k < 400000; k++) daten.push({{nr: k, text: "Eintrag " + k + " von Tab {i}", wert: Math.random()}});
const t = document.getElementById("t"); for (let k = 0; k < 3000; k++) {{ const r = t.insertRow(); r.insertCell().textContent = daten[k].text; r.insertCell().textContent = daten[k].wert.toFixed(4); }}
setInterval(() => {{ const k = Math.floor(Math.random() * 3000); t.rows[k].cells[1].textContent = Math.random().toFixed(4); daten.push({{nr: daten.length}}); }}, 1000);
</script></body>"""


def start_browser(exe: str, urls: list[str], profil: Path, port: int) -> subprocess.Popen:
    return subprocess.Popen([exe, "--headless=new", f"--user-data-dir={profil}", "--no-first-run", "--no-default-browser-check", "--disable-gpu", f"--remote-debugging-port={port}", *urls],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def offene_tabs(port: int) -> int | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as r:
            return sum(1 for x in json.loads(r.read()) if x.get("type") == "page")
    except OSError:
        return None


def baum(pid: int) -> list:
    import psutil

    try:
        p = psutil.Process(pid)
        return [p, *p.children(recursive=True)]
    except psutil.Error:
        return []


def speicher(procs: list) -> tuple[int, int]:
    """(private bytes, working set) summed."""
    priv = ws = 0
    for p in procs:
        try:
            m = p.memory_info()
            priv += getattr(m, "private", 0) or getattr(m, "pagefile", 0) or 0
            ws += getattr(m, "wset", 0) or m.rss
        except Exception:  # noqa: BLE001 - a process ended between the listing and the reading
            pass
    return priv, ws


class Proben:
    """One sample per second in a thread: machine memory, CPU, Vyvy processes (the server tree, this process, the surface stand-in)."""

    def __init__(self) -> None:
        import psutil

        from vyvy_core import hardware

        self._hw, self._ps = hardware, psutil
        self.server_pid: int | None = None
        self.oberflaeche_pid: int | None = None
        self.ballast_pid: int | None = None
        self.buero_pid: int | None = None
        self.buero_soll = 0
        self.werte: list[dict] = []
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._lauf, daemon=True)
        psutil.cpu_percent(None)

    def _lauf(self) -> None:
        ich = self._ps.Process()
        while not self._stop.is_set():
            s = self._hw.windows_memory_status() or {}
            server = baum(self.server_pid) if self.server_pid else []
            ober = baum(self.oberflaeche_pid) if self.oberflaeche_pid else []
            sp, sw = speicher(server)
            vp, vw = speicher([ich, *server, *ober])
            extra = {}
            if self.ballast_pid:
                extra["ballast_ws"] = speicher(baum(self.ballast_pid))[1]
            if self.buero_pid:
                extra |= {"buero_ws": speicher(baum(self.buero_pid))[1], "buero_soll": self.buero_soll}
            self.werte.append({"t": time.time(), **s, "cpu": self._ps.cpu_percent(None), "server_private": sp, "server_ws": sw, "vyvy_private": vp, "vyvy_ws": vw, **extra})
            self._stop.wait(1.0)

    def start(self) -> "Proben":
        self._t.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._t.join(timeout=5)


def frage_direkt(url: str, frage: str, max_tokens: int = 200) -> dict:
    """One streamed request straight to the server: time to the first visible token, decode speed (the server's own timing where it sends one), total time."""
    body = json.dumps({"messages": [{"role": "user", "content": frage}], "stream": True, "max_tokens": max_tokens, "temperature": 0}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    ttft = None
    stuecke = 0
    timings = None
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            for line in r:
                for ev in sse_events([line]):
                    if ev.get("timings"):
                        timings = ev["timings"]
                    for ch in ev.get("choices") or []:
                        if (ch.get("delta") or {}).get("content"):
                            stuecke += 1
                            if ttft is None:
                                ttft = time.monotonic() - t0
    except OSError as e:
        return {"t": time.time(), "art": "direkt", "ok": False, "fehler": str(e)[:200], "seconds": round(time.monotonic() - t0, 2)}
    gesamt = time.monotonic() - t0
    tps = (timings or {}).get("predicted_per_second") or (round(stuecke / (gesamt - ttft), 2) if ttft and gesamt > ttft and stuecke > 1 else None)
    return {"t": time.time(), "art": "direkt", "ok": ttft is not None, "ttft_s": round(ttft, 2) if ttft else None, "decode_tps": round(tps, 2) if tps else None, "tps_quelle": "server" if timings else "gezählt",
            "prompt_tokens": (timings or {}).get("prompt_n"), "seconds": round(gesamt, 2)}


def tokens(url: str, text: str) -> int | None:
    try:
        req = urllib.request.Request(url.rstrip("/") + "/tokenize", data=json.dumps({"content": text}).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return len(json.loads(r.read()).get("tokens") or [])
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ballast-mb", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--buero-mb", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--buero-log", help=argparse.SUPPRESS)
    ap.add_argument("--profile")
    ap.add_argument("--server")
    ap.add_argument("--model")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--machine-gib", type=float, default=8.0)
    ap.add_argument("--dauer-min", type=float, default=30.0)
    ap.add_argument("--port", type=int, default=8091)
    ap.add_argument("--plattformvariante", action="store_true", help="the model file may be the recorded platform variant (tools/rebuild_frozen.py): checked here, reported, memory statements only")
    ap.add_argument("--bericht", type=Path, help="print the table of an existing report")
    a = ap.parse_args(argv)
    if a.bericht:
        print(markdown(json.loads(a.bericht.read_text(encoding="utf-8"))))
        return 0
    if a.ballast_mb:
        return ballast(a.ballast_mb)
    if a.buero_mb:
        return buero(a.buero_mb, a.buero_log)
    if sys.platform != "win32" or not (a.profile and a.server and a.model and a.out):
        ap.error("die Messung läuft nur unter Windows und braucht --profile, --server, --model, --out")
    return messen(a)


def messen(a) -> int:
    from vyvy_core import hardware, os_guard, product
    from vyvy_core.runtime_launcher import Runtime, StartRefused, load_profile
    from vyvy_core.supervisor import NORMAL

    import vyvy_core.runtime_launcher as RL

    work = Path(tempfile.mkdtemp(prefix="vyvy-mix-"))
    rep: dict = {"platform": platform.platform(), "profile": a.profile, "cloud": bool(os.environ.get("GITHUB_ACTIONS")), "kein_windows_11_rechner": True, "szenarien": [], "hinweise": []}
    vorher = hardware.windows_memory_status() or {}
    rep["maschine"] = {"installiert_mb": round(vorher.get("total", 0) / MB), "ziel_gib": a.machine_gib, "commit_limit_mb": round(vorher.get("commit_limit", 0) / MB)}
    kinder: list[subprocess.Popen] = []
    zaehler_csv = a.out.with_name("zaehler.csv")
    buero_log = work / "buero.jsonl"
    anfragen: list[dict] = []
    marken: list[tuple[str, float, float]] = []
    proben = None
    rt = None

    def warte(sek: float) -> None:
        ende = time.monotonic() + sek
        while time.monotonic() < ende:
            if rt is not None:
                rt.tick()
            time.sleep(0.5)

    try:
        ballast_mb = int((vorher.get("total", 0) - a.machine_gib * GIB) // MIB)
        if ballast_mb > 0:
            b = subprocess.Popen([sys.executable, __file__, "--ballast-mb", str(ballast_mb)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            kinder.append(b)
            zeile = b.stdout.readline()
            rep["maschine"]["ballast"] = json.loads(zeile) if zeile.strip() else {"fehler": "keine Antwort"}
        time.sleep(5)
        ballast_pid = kinder[0].pid if kinder else None
        nach = hardware.windows_memory_status() or {}
        gesperrt = (rep["maschine"].get("ballast") or {}).get("gesperrt_mb", 0)
        rep["maschine"]["verfuegbar_vor_mb"], rep["maschine"]["verfuegbar_nach_mb"] = round(vorher.get("available", 0) / MB), round(nach.get("available", 0) / MB)
        rep["maschine"]["emuliert"] = ballast_mb <= 0 or gesperrt >= ballast_mb * 0.98
        if not rep["maschine"]["emuliert"]:
            rep["hinweise"].append(f"Die Begrenzung auf {a.machine_gib} GiB hat nicht gegriffen ({gesperrt} von {ballast_mb} MB gesperrt): die Zahlen gelten für mehr Speicher als 8 GB.")

        tp = subprocess.Popen(["typeperf", *COUNTERS, "-si", "1", "-o", str(zaehler_csv), "-f", "CSV", "-y"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        kinder.append(tp)
        proben = Proben()
        proben.ballast_pid = ballast_pid
        proben.start()

        def szenario(name: str, fn) -> None:
            t0 = time.time()
            fn()
            marken.append((name, t0, time.time()))
            print(f"{name} fertig", flush=True)

        szenario("A Windows im Leerlauf", lambda: warte(60))

        exe = browser_path()
        browser_mb = 0
        if exe:
            seiten = []
            for i in range(10):
                p = work / f"tab{i}.html"
                p.write_text(tab_seite(i), encoding="utf-8")
                seiten.append(p.as_uri())
            br = start_browser(exe, seiten, work / "browser", 9333)
            kinder.append(br)
            time.sleep(30)
            rep["browser"] = {"programm": Path(exe).name, "tabs": offene_tabs(9333)}
            browser_mb = round(speicher(baum(br.pid))[1] / MB)
            rep["browser"]["working_set_mb"] = browser_mb
        else:
            rep["hinweise"].append("Kein Browser gefunden: B ohne Browserlast.")
        office_mb = max(0, PLAN_BROWSER_OFFICE_MB - browser_mb)
        rep["buero_stellvertreter_mb"] = office_mb
        if office_mb:
            bp = subprocess.Popen([sys.executable, __file__, "--buero-mb", str(office_mb), "--buero-log", str(buero_log)])
            kinder.append(bp)
            time.sleep(15)  # the stand-in has touched all its pages once
            proben.buero_soll, proben.buero_pid = office_mb * MIB, bp.pid
        szenario("B Browser und Büro", lambda: warte(90))

        if exe:
            ober = start_browser(exe, [(ROOT / "tools" / "lab_web" / "index.html").as_uri()], work / "oberflaeche", 9334)
            kinder.append(ober)
            proben.oberflaeche_pid = ober.pid
        szenario("C mit Vyvy-Oberfläche", lambda: warte(60))

        prof = load_profile(a.profile)
        pr = os_guard.probe()
        orig = RL.install_check.check

        def uebergehen(*x, **k):
            r = orig(*x, **k)
            rep["startpruefung"] = {"ok": r["ok"], "probleme": r["problems"]}
            return {**r, "ok": True}

        RL.install_check.check = uebergehen
        rt = Runtime(prof, a.server, a.model, a.port, allow_development=True, consent_cgroup=False, probe_fn=lambda: pr, server_log=str(a.out.with_name("server.log")), workdir=work / "run")
        rep["modell_datei"] = datei_art(prof, a.model, a.plattformvariante)
        if rep["modell_datei"]["art"] == "unbekannt":
            rep["hinweise"].append(f"Modelldatei weder eingefroren noch die festgehaltene Plattformvariante ({rep['modell_datei']['sha256'][:12]}…): nicht gestartet.")
            return ende(rep, a, marken, proben, zaehler_csv, buero_log, anfragen)
        rt.verify_hash = rep["modell_datei"]["art"] == "eingefroren"  # the variant was checked above against its recorded hash
        try:
            rep["modus"] = rt.prepare().get("mode")
        except StartRefused as e:
            rep["hinweise"].append(f"Start abgelehnt: {e}")
            return ende(rep, a, marken, proben, zaehler_csv, buero_log, anfragen)
        start_orig = rt.launch

        def starten(argv, **kw):
            rep["startbefehl"] = [str(x) for x in argv]
            return start_orig(argv, **kw)

        rt.launch = starten
        t_start = time.monotonic()
        schutz = rt.start()  # ONE start: a second call is refused by the supervisor (control run 50257256881 ended here: the start stood inside a comprehension)
        rep["schutz"] = {k: schutz.get(k) for k in ("applied", "kind", "reason", "limits")}
        while time.monotonic() - t_start < 400 and not (rt.sup.state == NORMAL and rt.sup._handle is not None):
            warte(0.5)
        rep["laden_s"] = round(time.monotonic() - t_start, 1)
        if rt.sup._handle is None or rt.sup.state != NORMAL:
            rep["hinweise"].append(f"Server nicht bereit: {rt.sup.reason}")
            return ende(rep, a, marken, proben, zaehler_csv, buero_log, anfragen)
        proben.server_pid = rt.sup._handle.pid
        szenario("D Modell geladen", lambda: warte(60))

        data = work / "data"
        product.save_state(data, {"schema_version": product.STATE_VERSION, "mode": "model", "profile": a.profile, "backend": "llama_url", "server_url": rt.url, "qualified": False, "packages": [], "datenquelle": "test"})

        def gespraech(fragen: list[str]) -> None:
            for q in fragen:
                t = time.monotonic()
                r = product.chat(data, q, "llama_url")
                anfragen.append({"t": time.time(), "art": "produkt", "ok": bool(r.get("ok")), "status": r.get("status"), "seconds": round(time.monotonic() - t, 2)})
                anfragen.append(frage_direkt(rt.url, q))
                warte(5)

        szenario("E Unterhaltung", lambda: gespraech(FRAGEN))

        def dokumente() -> None:
            from vyvy_core import inputs, virtual_office_files as F

            doc = [[f"Seite {p + 1}", f"Rechnung RE-2026-{1000 + p}", "Netto 1.000,00 EUR", "USt 19 % 190,00 EUR", "Brutto 1.190,00 EUR"] + [f"Position {k}: Leistung {100 + k}" for k in range(30)] for p in range(30)]
            ex = inputs.extract(F.pdf(doc, title="Lasttest"), "last.pdf")
            text = "\n".join(getattr(u, "text", str(u)) for u in ex.units)[:5000]
            anfragen.append(frage_direkt(rt.url, f"Dokument:\n{text}\n\nWelche Rechnungsnummern stehen auf den ersten drei Seiten?"))
            zeilen = ["Datum;Kunde;Betrag"] + [f"{1 + k % 28:02d}.11.2026;Kunde {k % 7};{100 + k * 3},00" for k in range(80)]
            anfragen.append(frage_direkt(rt.url, "Tabelle:\n" + "\n".join(zeilen) + "\n\nWelcher Kunde hat den höchsten Einzelbetrag?"))

        szenario("F PDF und Tabelle", dokumente)

        def lang() -> None:
            ctx = int(prof["context"]["qualified_tokens"])
            satz = "Im Protokoll der Sitzung vom 12. März steht, dass die Abteilung Einkauf die Lieferverträge prüft und die Ergebnisse bis Ende des Quartals vorlegt. "
            n1 = tokens(rt.url, satz) or 30
            text = satz * max(1, int(ctx * 0.9 - 250) // n1)
            rep["langer_prompt"] = {"kontext": ctx, "tokens": tokens(rt.url, text)}
            anfragen.append(frage_direkt(rt.url, text + "\nBis wann legt der Einkauf die Ergebnisse vor? Antworte in einem Satz.", 60))

        szenario("G gefüllter Kontext", lang)

        def dauer() -> None:
            ende_t = time.monotonic() + a.dauer_min * 60
            k = 0
            while time.monotonic() < ende_t:
                anfragen.append(frage_direkt(rt.url, FRAGEN[k % len(FRAGEN)]))
                k += 1
                warte(30)

        szenario(f"H {a.dauer_min:g} Minuten Bürobetrieb", dauer)
        rep["server_lief_durch"] = rt.sup._handle is not None and rt.sup.state == NORMAL
        rep["modell"] = {"sha256_profil": prof["model"]["sha256"], "datei": rep["modell_datei"]["art"], "sha256_datei": rep["modell_datei"]["sha256"], "pruefsumme_geprueft": True,
                         "kontext_profil": prof["context"]["qualified_tokens"], "quantisierung": prof.get("quantisation")}
        return ende(rep, a, marken, proben, zaehler_csv, buero_log, anfragen)
    except Exception as e:  # noqa: BLE001 - an abort keeps what was measured until then; the report says where and why
        import traceback

        rep["abbruch"] = {"fehler": f"{type(e).__name__}: {str(e)[:300]}", "nach": marken[-1][0] if marken else "vor A", "stelle": traceback.format_exc()[-1500:]}
        rep["hinweise"].append(f"Messung abgebrochen nach {rep['abbruch']['nach']}: {rep['abbruch']['fehler']}")
        ende(rep, a, marken, proben, zaehler_csv, buero_log, anfragen)
        return 1
    finally:
        if rt is not None:
            rt.stop("Ende der Messung")
        for k in reversed(kinder):
            try:
                if k.stdin:
                    k.stdin.close()
                k.terminate()
            except OSError:
                pass


def verlauf_fenster(werte: list[dict], anfragen: list[dict], t0: float, t1: float, minuten: float = 5.0) -> list[dict]:
    """The course of a long scenario in windows of `minuten`: what creeps up shows here (reserve, Vyvy's private bytes, the server, first token, speed)."""
    out = []
    w = t0
    while w < t1 - 1:
        e = min(w + minuten * 60, t1)
        p = [x for x in werte if w <= x["t"] < e]
        q = [x for x in anfragen if w <= x["t"] < e and x.get("ok")]
        if p:
            out.append({"ab_min": round((w - t0) / 60), "reserve_median_mb": round(statistics.median(x["available"] for x in p) / MB) if p[0].get("available") is not None else None,
                        "vyvy_private_max_mb": round(max(x.get("vyvy_private", 0) for x in p) / MB), "server_private_max_mb": round(max(x.get("server_private", 0) for x in p) / MB),
                        "ttft_median_s": round(statistics.median(x["ttft_s"] for x in q if x.get("ttft_s")), 2) if any(x.get("ttft_s") for x in q) else None,
                        "decode_tps_median": round(statistics.median(x["decode_tps"] for x in q if x.get("decode_tps")), 2) if any(x.get("decode_tps") for x in q) else None})
        w = e
    return out


def anstieg_mb_je_10min(werte: list[dict], key: str) -> float | None:
    """The slope of a least-squares line through the samples, in MB per 10 minutes: a steady creep, not a single spike."""
    xs = [(x["t"], x.get(key, 0) / MB) for x in werte if x.get(key)]
    if len(xs) < 10:
        return None
    mt, mv = statistics.fmean(t for t, _ in xs), statistics.fmean(v for _, v in xs)
    den = sum((t - mt) ** 2 for t, _ in xs)
    return round(sum((t - mt) * (v - mv) for t, v in xs) / den * 600, 1) if den else None


def aussagekraft(rep: dict, werte: list[dict], marken: list, dauer_min: float) -> dict:
    """Whether the run can speak for an 8 GB machine: the limit was reached and HELD (the ballast's pages stayed in RAM in every sample), every scenario ran (H for its full time), and the model, its
    quantisation and context are those of the profile."""
    b = (rep.get("maschine") or {}).get("ballast") or {}
    soll = b.get("angefordert_mb") or 0
    ws = [x["ballast_ws"] for x in werte if "ballast_ws" in x]
    gehalten = bool(ws) and soll > 0 and min(ws) >= 0.98 * soll * MIB
    namen = [n[0] for n, *_ in marken]
    h = next(((t1 - t0) for n, t0, t1 in marken if n.startswith("H")), 0)
    argv = rep.get("startbefehl") or []
    ctx = next((argv[i + 1] for i, x in enumerate(argv[:-1]) if x in ("-c", "--ctx-size")), None)
    m = rep.get("modell") or {}
    kontext_gleich = ctx is not None and str(ctx) == str(m.get("kontext_profil"))
    out = {"begrenzung_erreicht": bool((rep.get("maschine") or {}).get("emuliert")) and soll > 0, "begrenzung_gehalten": gehalten,
           "ballast_ws_min_mb": round(min(ws) / MIB) if ws else None, "ballast_soll_mb": soll, "ballast_proben": len(ws),
           "szenarien_vollstaendig": namen == list("ABCDEFGH"), "dauerbetrieb_min": round(h / 60, 1), "dauerbetrieb_vollstaendig": h >= 0.95 * dauer_min * 60,
           "modell_bitgleich": m.get("datei") == "eingefroren" and kontext_gleich, "modell_speichergleich": m.get("datei") in ("eingefroren", "plattformvariante") and kontext_gleich,
           "modell_datei": m.get("datei"), "kontext_im_startbefehl": ctx}
    out["gueltig_fuer_8gb"] = all(out[k] for k in ("begrenzung_erreicht", "begrenzung_gehalten", "szenarien_vollstaendig", "dauerbetrieb_vollstaendig", "modell_speichergleich"))  # the variant has the same size
    # and tensor types: what it holds in memory is the same; quality and speed of answers are not stated by such a run
    return out


def ende(rep, a, marken, proben, zaehler_csv: Path, buero_log: Path, anfragen) -> int:
    if proben:
        proben.stop()
    time.sleep(2)
    zaehler = parse_typeperf(zaehler_csv.read_text(encoding="utf-8", errors="replace")) if zaehler_csv.exists() else []
    if not zaehler:
        rep["hinweise"].append("Keine Windows-Zähler gelesen (typeperf): Auslagerung nicht gemessen.")
    buero_w = [json.loads(x) for x in buero_log.read_text(encoding="utf-8").splitlines() if x.strip()] if buero_log.exists() else []
    basis_b = [x["ms"] for name, t0, t1 in marken if name.startswith("B") for x in buero_w if t0 <= x["t"] <= t1]
    basis = statistics.median(basis_b) if basis_b else None
    werte = proben.werte if proben else []
    rep["szenarien"] = [zusammenfassen(name, t0, t1, werte, zaehler, buero_w, anfragen, basis) for name, t0, t1 in marken]
    h = next(((t0, t1) for n, t0, t1 in marken if n.startswith("H")), None)
    if h:
        hw = [x for x in werte if h[0] <= x["t"] <= h[1]]
        rep["dauerbetrieb"] = {"fenster": verlauf_fenster(werte, anfragen, *h), "anstieg_vyvy_private_mb_je_10min": anstieg_mb_je_10min(hw, "vyvy_private"),
                               "anstieg_server_private_mb_je_10min": anstieg_mb_je_10min(hw, "server_private")}
    rep["aussagekraft"] = aussagekraft(rep, werte, marken, a.dauer_min)
    t_null = werte[0]["t"] if werte else 0
    rep["verlauf_spalten"] = ["s", "verfuegbar_mb", "commit_mb", "vyvy_private_mb", "vyvy_ws_mb", "server_private_mb", "ballast_ws_mb", "buero_ws_mb", "cpu"]
    rep["verlauf"] = [[round(x["t"] - t_null), round(x.get("available", 0) / MB), round((x.get("commit_limit", 0) - x.get("commit_available", 0)) / MB), round(x.get("vyvy_private", 0) / MB),
                       round(x.get("vyvy_ws", 0) / MB), round(x.get("server_private", 0) / MB), round(x.get("ballast_ws", 0) / MB), round(x.get("buero_ws", 0) / MB), x.get("cpu")] for x in werte]
    rep["marken"] = [[n, round(t0 - t_null), round(t1 - t_null)] for n, t0, t1 in marken]
    rep["anfragen"] = anfragen
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    print(markdown(rep))
    return 0 if rep["szenarien"] and all(s["ampel"] != "rot" for s in rep["szenarien"]) else 1


ZEILEN = [("RAM verfügbar, Minimum (MB)", "reserve_min_mb"), ("RAM verfügbar, Median (MB)", "reserve_median_mb"), ("Vyvy privat / Working Set (MB)", ("vyvy_private_max_mb", "vyvy_working_set_max_mb")),
          ("Server privat (MB)", "server_private_max_mb"), ("Commit-Auslastung (%)", "commit_max_prozent"), ("Ausgelagert (MB, max. 5 s)", ("ausgelagert_mb", "ausgelagert_5s_max_mb")),
          ("Längste Auslagerungsfolge (s)", "pages_output_longest_s"), ("Page Reads (Summe)", "page_reads_sum"), ("CPU Median (%)", "cpu_median_prozent"),
          ("Zeit bis erstes Token (s)", "ttft_median_s"), ("Token/s", "decode_tps_median"), ("Büroersatz max. (ms)", "buero_touch_max_ms"), ("Büroersatz im RAM (min. %)", "buero_ws_anteil_min"),
          ("Ampel", "ampel")]


def markdown(rep: dict) -> str:
    m, g = rep.get("maschine", {}), rep.get("aussagekraft", {})
    sz = rep.get("szenarien", [])
    z = [f"Edge unter Mischlast, {rep.get('platform', '')} (Cloud-Läufer, kein Windows-11-Rechner), {m.get('installiert_mb')} MB installiert, Ziel {m.get('ziel_gib')} GiB", "",
         "Aussagekraft: " + ", ".join(f"{k} {v}" for k, v in g.items()), "", "| Messwert | " + " | ".join(s["szenario"][0] for s in sz) + " |", "|---|" + "---|" * len(sz)]

    def zelle(s, key):
        if isinstance(key, tuple):
            return " / ".join(str(s.get(k, "–")) for k in key)
        v = s.get(key, "–")
        return f"{100 * v:.0f}" if key == "buero_ws_anteil_min" and isinstance(v, float) else str(v if v is not None else "–")

    for titel, key in ZEILEN:
        z.append(f"| {titel} | " + " | ".join(zelle(s, key) for s in sz) + " |")
    z += ["", *[f"- {s['szenario']}: {s['ampel']}" + (f" ({'; '.join(s['gruende'])})" if s["gruende"] else "") for s in sz]]
    if rep.get("dauerbetrieb"):
        d = rep["dauerbetrieb"]
        z += ["", f"Dauerbetrieb: Anstieg Vyvy privat {d['anstieg_vyvy_private_mb_je_10min']} MB je 10 min, Server {d['anstieg_server_private_mb_je_10min']} MB je 10 min", "",
              "| ab Minute | Reserve Median MB | Vyvy privat MB | Server privat MB | TTFT s | Token/s |", "|---|---|---|---|---|---|"]
        z += [f"| {f['ab_min']} | {f['reserve_median_mb']} | {f['vyvy_private_max_mb']} | {f['server_private_max_mb']} | {f['ttft_median_s']} | {f['decode_tps_median']} |" for f in d["fenster"]]
    return "\n".join(z + [""] + [f"- {h}" for h in rep.get("hinweise", [])])


if __name__ == "__main__":
    sys.exit(main())
