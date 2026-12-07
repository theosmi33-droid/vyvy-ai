#!/usr/bin/env python3
"""Safety checks of the pinned whisper.cpp revision, one cause at a time (Vyvy tickets 39; upstream issues 4229, 3923, 4113 / pull request 4122).

cli:    every crafted file of tools/audio_cases.py goes through `whisper-cli` built with address and undefined-behaviour sanitisers, WITHOUT the gate. Outcome per case:
        sanitizer_report (the decoder has a memory fault on this file), crash_signal, clean_rejection (non-zero exit without a sanitizer report), ok.
vad:    one `whisper-server` process, requests in sequence with different VAD settings; the answer for a request without VAD must equal the answer of a fresh server for the same
        file (issue 4113: state of the previous VAD call must not leak into later segment times). Also checks that the segment times of the known sample are plausible.

    python tools/audio_safety.py cli --bin build-asan/bin/whisper-cli --model m.bin --out cli.json
    python tools/audio_safety.py vad --server build/bin/whisper-server --model m.bin --vad-model v.bin --sample jfk.wav --out vad.json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audio_cases  # noqa: E402


def classify(rc: int, err: str) -> str:
    if "ERROR: AddressSanitizer" in err or "runtime error:" in err:
        return "sanitizer_report"
    if rc < 0 or rc in (134, 139):
        return "crash_signal"
    return "ok" if rc == 0 else "clean_rejection"


MODES = {"plain": [], "diarize": ["-di"]}  # issue 4229 names the diarisation path (stereo buffer sized from the header frame count)


def cli(binary: str, model: str, out: str) -> dict:
    results = []
    with tempfile.TemporaryDirectory() as d:
        for c in audio_cases.cases():
            f = Path(d) / f"{c['name']}.wav"
            f.write_bytes(c["data"])
            for mode, flags in MODES.items():
                try:
                    p = subprocess.run([binary, "-m", model, "-f", str(f), "-nt", "-l", "de", "-t", "2", *flags], capture_output=True, text=True, timeout=300,
                                       env={"ASAN_OPTIONS": "detect_leaks=0:abort_on_error=0", "UBSAN_OPTIONS": "print_stacktrace=1", "PATH": "/usr/bin:/bin"})
                    outcome, rc, err = classify(p.returncode, p.stderr), p.returncode, p.stderr
                except subprocess.TimeoutExpired:
                    outcome, rc, err = "timeout", None, ""
                first = next((ln for ln in err.splitlines() if "ERROR: AddressSanitizer" in ln or "runtime error" in ln or "terminate called" in ln or "what()" in ln), "")
                results.append({"case": c["name"], "mode": mode, "cause": c["cause"], "gate_accepts": c["accepted"], "outcome": outcome, "returncode": rc, "reason_line": first[:240]})
    bad = ("sanitizer_report", "crash_signal", "timeout")
    summary = {"runs": len(results), "sanitizer_reports": sum(r["outcome"] == "sanitizer_report" for r in results), "crashes": sum(r["outcome"] == "crash_signal" for r in results),
               "control_ok": all(r["outcome"] == "ok" for r in results if r["case"] == "control_valid"),
               "faulting_cases": sorted({f"{r['case']}/{r['mode']}" for r in results if r["outcome"] in bad}),
               "gate_would_have_stopped_every_fault": all(not r["gate_accepts"] for r in results if r["outcome"] in bad)}
    Path(out).write_text(json.dumps({"summary": summary, "results": results}, indent=1), encoding="utf-8")
    return summary


def multipart(fields: dict[str, str], file_name: str, file_bytes: bytes) -> tuple[bytes, str]:
    boundary = "----vyvy" + str(int(time.time() * 1000))
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file_name}"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + file_bytes + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


SRT = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+) --> (\d+):(\d+):(\d+)[,.](\d+)")


def segments(srt: str) -> list[tuple[float, float]]:
    out = []
    for m in SRT.finditer(srt):
        g = list(map(int, m.groups()))
        out.append((g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000))
    return out


def ask(port: int, wav: bytes, vad: bool, extra: dict[str, str] | None = None) -> list[tuple[float, float]]:
    fields = {"response_format": "srt", "temperature": "0", "language": "en", "vad": "true" if vad else "false", **(extra or {})}
    body, ctype = multipart(fields, "a.wav", wav)
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/inference", data=body, headers={"Content-Type": ctype}), timeout=600) as r:
        return segments(r.read().decode("utf-8", "replace"))


def start(server: str, model: str, vad_model: str, port: int, log: str) -> subprocess.Popen:
    lf = open(log, "wb")
    proc = subprocess.Popen([server, "-m", model, "--vad-model", vad_model, "--host", "127.0.0.1", "--port", str(port), "-t", "2"], stdout=lf, stderr=subprocess.STDOUT)
    end = time.time() + 120
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2)
            return proc
        except OSError:
            time.sleep(1)
    proc.terminate()
    raise RuntimeError("server did not start")


def stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()


def silence_then(sample: bytes, seconds: float) -> bytes:
    """20 s (or `seconds`) of silence before the sample, same format, as in the upstream report."""
    import io

    with wave.open(io.BytesIO(sample)) as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    out = io.BytesIO()
    with wave.open(out, "wb") as o:
        o.setparams(params)
        o.writeframes(bytes(int(seconds * params.framerate) * params.sampwidth * params.nchannels) + frames)
    return out.getvalue()


def close(a: list[tuple[float, float]], b: list[tuple[float, float]], tol: float = 0.06) -> bool:
    return len(a) == len(b) and all(abs(x[0] - y[0]) <= tol and abs(x[1] - y[1]) <= tol for x, y in zip(a, b))


def vad(server: str, model: str, vad_model: str, sample: str, out: str) -> dict:
    wav = silence_then(Path(sample).read_bytes(), 20.0)
    rows: dict = {}
    fresh = start(server, model, vad_model, 8191, "server-fresh.log")
    try:
        ref_novad = ask(8191, wav, False)
    finally:
        stop(fresh)
    rows["fresh_no_vad"] = ref_novad
    shared = start(server, model, vad_model, 8192, "server-shared.log")
    try:
        seq = [("vad_default", True, {}), ("no_vad_after_vad", False, {}), ("vad_strict", True, {"vad_threshold": "0.9", "vad_min_speech_duration_ms": "600"}),
               ("vad_loose", True, {"vad_threshold": "0.2", "vad_min_silence_duration_ms": "30"}), ("no_vad_again", False, {})]
        for name, flag, extra in seq:
            rows[name] = ask(8192, wav, flag, extra)
    finally:
        stop(shared)
    plausible = bool(ref_novad) and ref_novad[-1][1] >= 30.0 and ref_novad[-1][0] >= 19.5
    summary = {"no_vad_after_vad_equals_fresh": close(rows["no_vad_after_vad"], ref_novad), "no_vad_again_equals_fresh": close(rows["no_vad_again"], ref_novad),
               "times_plausible_for_20s_silence_plus_sample": plausible,
               "vad_default_inside_speech": bool(rows["vad_default"]) and rows["vad_default"][0][0] >= 19.0}
    Path(out).write_text(json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("cli")
    a.add_argument("--bin", required=True)
    a.add_argument("--model", required=True)
    a.add_argument("--out", required=True)
    b = sub.add_parser("vad")
    for k in ("--server", "--model", "--vad-model", "--sample", "--out"):
        b.add_argument(k, required=True)
    ns = p.parse_args(argv)
    s = cli(ns.bin, ns.model, ns.out) if ns.cmd == "cli" else vad(ns.server, ns.model, ns.vad_model, ns.sample, ns.out)
    print(json.dumps(s))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
