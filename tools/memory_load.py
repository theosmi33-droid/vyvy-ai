#!/usr/bin/env python3
"""Memory under LOAD (P1-009): what the AI part holds while it works, not only while it waits. Each scenario runs while the resident memory of the named processes is sampled; the result is the peak and the
increase over the idle baseline per scenario, and what a combined day needs against the class budget (Edge 4 GB, Professional 8 GB).

Scenarios (a scenario whose tool is not installed says `not_measured` with the reason; nothing is estimated):
  documents      parse a generated multi-page document with the product's own reader (vyvy_core.inputs)
  long_prompt    a prompt that fills a given share of the context window, sent to the server (needs --url)
  parallel       several requests at the same time (needs --url)
  ocr, audio, vision   the helper processes, when their tools are present (tesseract, VYVY_WHISPER, an image model)

    python tools/memory_load.py --pids 1234,1235 [--url http://127.0.0.1:8080 --context 16384] [--budget-mb 4000] [--out load.json]

The pids are the inference server(s) (`tools/serve_and_run.py` exports them as VYVY_SERVER_PIDS); the helper scenarios run in THIS process, whose own memory is sampled as well.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vyvy_core.telemetry import rss_mb  # noqa: E402


class Sampler:
    """Samples the resident memory of the given processes (and this one) until stopped; keeps the peak."""

    def __init__(self, pids: list[int], interval: float = 0.1) -> None:
        self.pids, self.interval, self.peak, self._stop = list(pids) + [os.getpid()], interval, 0.0, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.peak = max(self.peak, rss_mb(self.pids) or 0.0)
            time.sleep(self.interval)

    def __enter__(self):
        self.peak = rss_mb(self.pids) or 0.0
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join()
        self.peak = max(self.peak, rss_mb(self.pids) or 0.0)


def docx_bytes(paragraphs: int) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>Absatz {i}: Die Kündigungsfrist beträgt drei Monate zum Quartalsende, die Vergütung wird monatlich in Rechnung gestellt.</w:t></w:r></w:p>" for i in range(paragraphs))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def scenario_documents(pids: list[int], paragraphs: int = 20000) -> dict:
    from vyvy_core import inputs

    data = docx_bytes(paragraphs)
    with Sampler(pids) as s:
        base = s.peak
        ex = inputs.extract(data, "")
    return {"peak_mb": round(s.peak, 1), "baseline_mb": round(base, 1), "delta_mb": round(s.peak - base, 1), "input_kb": len(data) // 1024, "status": ex.status, "units": len(ex.units)}


def scenario_long_prompt(pids: list[int], url: str, context: int, fill: float = 0.75) -> dict:
    from vyvy_core.llm import LlamaServer

    words = int(context * fill / 1.6)  # about 1.6 tokens per German word
    text = " ".join(f"Wort{i % 500}" for i in range(words))
    with Sampler(pids) as s:
        base = s.peak
        out = LlamaServer(url).complete([{"role": "user", "content": f"Zähle nichts. Antworte nur mit OK.\n{text}"}], max_tokens=8)
    return {"peak_mb": round(s.peak, 1), "baseline_mb": round(base, 1), "delta_mb": round(s.peak - base, 1), "prompt_tokens": out.prompt_tokens, "context": context, "finish_reason": out.finish_reason}


def scenario_parallel(pids: list[int], url: str, n: int = 4) -> dict:
    from vyvy_core.llm import LlamaServer

    errors: list[str] = []

    def one(i: int) -> None:
        try:
            LlamaServer(url).complete([{"role": "user", "content": f"Nenne drei Büroaufgaben, Nummer {i}."}], max_tokens=60)
        except OSError as e:
            errors.append(str(e)[:80])

    with Sampler(pids) as s:
        base = s.peak
        ts = [threading.Thread(target=one, args=(i,)) for i in range(n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    return {"peak_mb": round(s.peak, 1), "baseline_mb": round(base, 1), "delta_mb": round(s.peak - base, 1), "requests": n, "errors": errors}


def helper_scenarios(pids: list[int]) -> dict:
    out = {}
    out["ocr"] = {"not_measured": "tesseract nicht installiert"} if not shutil.which("tesseract") else {"not_measured": "tesseract vorhanden, Messfall noch nicht geschrieben"}
    out["audio"] = {"not_measured": "VYVY_WHISPER nicht gesetzt"} if not os.environ.get("VYVY_WHISPER") else {"not_measured": "Messfall noch nicht geschrieben"}
    out["vision"] = {"not_measured": "kein Bildmodell eingerichtet"}
    return out


def combined(budget_mb: int, server_peak_mb: float, deltas: dict[str, float]) -> dict:
    """What a busy moment needs if every measured helper runs at its peak at the same time, against the class budget. Unmeasured helpers are NOT part of the sum: the statement is only as complete as the list."""
    total = server_peak_mb + sum(deltas.values())
    return {"server_peak_mb": round(server_peak_mb, 1), "helpers_mb": {k: round(v, 1) for k, v in deltas.items()}, "total_mb": round(total, 1), "budget_mb": budget_mb, "fits": total <= budget_mb, "headroom_mb": round(budget_mb - total, 1)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--pids", default=os.environ.get("VYVY_SERVER_PIDS", ""))
    p.add_argument("--url", default="")
    p.add_argument("--context", type=int, default=16384)
    p.add_argument("--budget-mb", type=int, default=4000)
    p.add_argument("--out", default="")
    a = p.parse_args(argv)
    pids = [int(x) for x in a.pids.split(",") if x.strip().isdigit()]
    res: dict = {"documents": scenario_documents(pids)}
    if a.url:
        res["long_prompt"] = scenario_long_prompt(pids, a.url, a.context)
        res["parallel"] = scenario_parallel(pids, a.url)
    res.update(helper_scenarios(pids))
    server_peak = max([v["peak_mb"] for k, v in res.items() if k in ("long_prompt", "parallel") and "peak_mb" in v] or [rss_mb(pids) or 0.0])
    deltas = {k: v["delta_mb"] for k, v in res.items() if "delta_mb" in v and k not in ("long_prompt", "parallel")}
    res["combined"] = combined(a.budget_mb, server_peak, deltas)
    res["not_measured"] = sorted(k for k, v in res.items() if isinstance(v, dict) and "not_measured" in v)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
