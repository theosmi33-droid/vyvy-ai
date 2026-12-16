#!/usr/bin/env python3
"""Probe of the native image and audio input of the frozen model family (Gemma 4 with its own multimodal projector `mmproj`), on the CPU, with the memory of the WHOLE server process measured.

    python tools/multimodal_probe.py --server llama-server --model q40-ple-q3.gguf --mmproj mmproj-Q8_0.gguf --out probe.json [--audio-dir DIR] [--context 4096]

Question: can the frozen text weights read an invoice image and a German voice note WITHOUT a second model (OCR engine, speech recogniser), and what does it cost in memory and time? The probe starts the
server like the product (the flags of the operating profile; plus `--mmproj`), asks one text question, one image question (a synthetic invoice, the number and the gross amount must be in the answer)
and, if clips are given, one audio question per clip (German transcription, word error rate against the reference text). It samples PSS and RSS of the server every 0.25 s. Nothing here changes the
frozen line: this is an evaluation of a candidate component. A refusal of the server (no image or audio support in the pinned runtime) is a result, not a failure of the probe.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))


def wer(ref: str, hyp: str) -> float:
    norm = lambda s: re.sub(r"[^\wäöüß ]", "", s.lower()).split()  # noqa: E731
    r, h = norm(ref), norm(hyp)
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (rw != hw))
    return d[len(h)] / max(len(r), 1)


def chat(url: str, content: list[dict], max_tokens: int = 200, timeout: float = 900) -> dict:
    body = json.dumps({"messages": [{"role": "user", "content": content}], "max_tokens": max_tokens, "temperature": 0}).encode()
    req = urllib.request.Request(url + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
        return {"ok": True, "text": d["choices"][0]["message"]["content"], "seconds": round(time.monotonic() - t0, 1), "usage": d.get("usage")}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}", "seconds": round(time.monotonic() - t0, 1)}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.monotonic() - t0, 1)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--server", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--mmproj", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--audio-dir", default="")
    ap.add_argument("--clips", type=int, default=3)
    ap.add_argument("--context", type=int, default=4096)
    ap.add_argument("--port", type=int, default=8095)
    ap.add_argument("--load-mode", choices=("auto", "none"), default="auto", help="none = `-lm none`, the product's standard mode (no second copy of the weights)")
    ap.add_argument("--cache-ram", type=int, default=256, help="MB of the server's prompt cache (the profile's own value: 64 for Edge Gemma)")
    a = ap.parse_args(argv)
    import proc_resources
    from aux_load import invoice_image

    rep: dict = {"load_mode": a.load_mode, "cache_ram_mb": a.cache_ram, "model": Path(a.model).name, "mmproj": Path(a.mmproj).name, "mmproj_bytes": Path(a.mmproj).stat().st_size, "context": a.context}
    argv_s = [a.server, "-m", a.model, "--mmproj", a.mmproj, "-c", str(a.context), "-t", "4", "-np", "1", "-ub", "32", "--jinja", "--reasoning-budget", "0", "--reasoning", "off", "--no-warmup", "--cache-ram", str(a.cache_ram),
              "--ctx-checkpoints", "4", "--port", str(a.port), "--host", "127.0.0.1"] + (["-lm", "none"] if a.load_mode == "none" else [])
    log = a.out.with_name("probe-server.log")
    t0 = time.monotonic()
    proc = subprocess.Popen(argv_s, stdout=log.open("w"), stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{a.port}"
    sampler = proc_resources.Sampler([proc.pid], interval=0.25).start()
    ready = False
    while time.monotonic() - t0 < 600 and proc.poll() is None:
        try:
            with urllib.request.urlopen(url + "/health", timeout=3) as r:
                if r.status == 200:
                    ready = True
                    break
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(1)
    rep["server_ready"], rep["load_s"] = ready, round(time.monotonic() - t0, 1)
    if ready:
        rep["text"] = chat(url, [{"type": "text", "text": "Antworte nur mit dem Wort: Ja"}], 8)
        number, total = "RE-2026-4711", "1.234,56"
        png = invoice_image(number, total.replace(".", ""), 1)
        img = chat(url, [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}},
                         {"type": "text", "text": "Lies die Rechnung. Nenne die Rechnungsnummer und die Summe brutto in einem Satz."}], 120)
        img["number_found"] = bool(img.get("ok") and number in img.get("text", ""))
        rep["image"] = img
        rep["audio"] = []
        if a.audio_dir:
            ref = json.loads((Path(a.audio_dir) / "reference.json").read_text(encoding="utf-8"))
            for wav in sorted(Path(a.audio_dir).glob("*.wav"))[: a.clips]:
                res = chat(url, [{"type": "input_audio", "input_audio": {"data": base64.b64encode(wav.read_bytes()).decode(), "format": "wav"}},
                                 {"type": "text", "text": "Schreibe auf, was in der Aufnahme gesagt wird, auf Deutsch, ohne Kommentar."}], 300)
                if res.get("ok"):
                    res["wer"] = round(wer(ref.get(wav.stem) or ref.get(wav.name) or "", res["text"]), 3)
                res["file"] = wav.name
                rep["audio"].append(res)
    sampler.stop()
    proc.terminate()
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
    summ = {k: v for k, v in sampler.summary().items() if k != "timeline_rss_mb"}
    rep["server_memory"] = {k: summ.get(k) for k in ("peak_pss_mb", "peak_rss_mb", "peak_swap_mb", "major_faults")}
    rep["server_log_tail"] = log.read_text(errors="replace")[-600:] if log.is_file() else ""
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: rep.get(k) for k in ("server_ready", "load_s", "server_memory")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
