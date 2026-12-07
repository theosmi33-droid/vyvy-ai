#!/usr/bin/env python3
"""German speech recognition on the CPU: word error rate, real-time factor and peak memory of whisper.cpp models on FLEURS German (dev split, CC BY 4.0).

The first N utterances of the dev table are cut out of the archive, run through one whisper-cli process per model, and compared with the reference text after the same
normalisation on both sides (lower case, punctuation removed, umlauts kept). Numbers written as digits by the model count as errors against spelled-out reference words; the
figure is therefore strict, not flattering. Real-time factor = wall time of the whole process (model load included) / audio seconds.

    python tools/audio_bench.py prepare --tar dev.tar.gz --tsv dev.tsv --n 60 --out audio
    python tools/audio_bench.py run --cli build/bin/whisper-cli --model ggml-base-q5_1.bin --audio audio --out result-base.json
"""

from __future__ import annotations

import argparse
import json
import re
import resource
import subprocess
import tarfile
import time
from pathlib import Path


def normalise(text: str) -> list[str]:
    text = text.lower().replace("-", " ")
    text = re.sub(r"[^\wäöüß ]+", " ", text)
    return text.split()


def word_errors(ref: list[str], hyp: list[str]) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def prepare(tar_path: str, tsv: str, n: int, out: str) -> dict:
    rows, seen = [], set()
    for line in Path(tsv).read_text(encoding="utf-8").splitlines():
        c = line.split("\t")
        if len(c) >= 4 and c[3] not in seen and c[1].endswith(".wav"):
            seen.add(c[3])
            rows.append((c[1], c[2]))
        if len(rows) >= n:
            break
    want = {name: ref for name, ref in rows}
    dest = Path(out)
    dest.mkdir(parents=True, exist_ok=True)
    got = {}
    with tarfile.open(tar_path, "r:gz") as tf:
        for m in tf:
            base = Path(m.name).name
            if m.isfile() and base in want and base not in got:
                (dest / base).write_bytes(tf.extractfile(m).read())
                got[base] = want[base]
                if len(got) == len(want):
                    break
    (dest / "reference.json").write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    return {"requested": len(want), "found": len(got)}


def seconds(path: Path) -> float:
    """Length from the RIFF header; reads PCM and IEEE-float files (FLEURS ships float, which the wave module refuses)."""
    data = path.read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError(f"{path.name}: not a WAV file")
    pos, rate, frame = 12, 0, 0
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        body = pos + 8
        if cid == b"fmt ":
            channels, rate = int.from_bytes(data[body + 2:body + 4], "little"), int.from_bytes(data[body + 4:body + 8], "little")
            frame = channels * int.from_bytes(data[body + 14:body + 16], "little") // 8
        elif cid == b"data":
            n = min(size, len(data) - body)
            return n / (rate * frame)
        pos = body + size + (size & 1)
    raise ValueError(f"{path.name}: no data chunk")


def run(cli: str, model: str, audio: str, out: str, threads: int) -> dict:
    d = Path(audio)
    ref = json.loads((d / "reference.json").read_text(encoding="utf-8"))
    files = sorted(d / n for n in ref)
    total_s = sum(seconds(f) for f in files)
    t0 = time.time()
    proc = subprocess.run([cli, "-m", model, "-l", "de", "-t", str(threads), "-nt", "-otxt", *map(str, files)], capture_output=True, text=True, timeout=5400)
    wall = time.time() - t0
    peak_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024  # Linux: KiB -> MiB (largest child so far)
    errs = words = 0
    worst = []
    for f in files:
        txt = Path(str(f) + ".txt")
        hyp = normalise(txt.read_text(encoding="utf-8")) if txt.exists() else []
        r = normalise(ref[f.name])
        e = word_errors(r, hyp)
        errs += e
        words += len(r)
        worst.append((e / max(len(r), 1), f.name, " ".join(hyp)[:160], " ".join(r)[:160]))
    worst.sort(reverse=True)
    res = {"model": Path(model).name, "utterances": len(files), "audio_seconds": round(total_s, 1), "wall_s": round(wall, 1), "real_time_factor": round(wall / total_s, 3),
           "word_error_rate": round(errs / words, 4) if words else None, "reference_words": words, "peak_rss_mib_children": round(peak_mb), "threads": threads,
           "returncode": proc.returncode, "worst": [{"wer": round(w[0], 2), "file": w[1], "hyp": w[2], "ref": w[3]} for w in worst[:5]]}
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prepare")
    a.add_argument("--tar", required=True)
    a.add_argument("--tsv", required=True)
    a.add_argument("--n", type=int, default=60)
    a.add_argument("--out", required=True)
    b = sub.add_parser("run")
    b.add_argument("--cli", required=True)
    b.add_argument("--model", required=True)
    b.add_argument("--audio", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--threads", type=int, default=4)
    ns = p.parse_args(argv)
    res = prepare(ns.tar, ns.tsv, ns.n, ns.out) if ns.cmd == "prepare" else run(ns.cli, ns.model, ns.audio, ns.out, ns.threads)
    print(json.dumps({k: v for k, v in res.items() if k != "worst"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
