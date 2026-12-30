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
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import subprocess
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # vyvy_core (the pause cutter) when this file runs as a script from tools/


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


def read_wav(path: Path) -> tuple[int, list[float]]:
    """Mono samples in [-1, 1] and the rate, from a PCM16 or IEEE-float WAV file (the FLEURS clips are float)."""
    import array

    data = path.read_bytes()
    pos, rate, tag, bits = 12, 0, 1, 16
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        body = pos + 8
        if cid == b"fmt ":
            tag, rate, bits = int.from_bytes(data[body:body + 2], "little"), int.from_bytes(data[body + 4:body + 8], "little"), int.from_bytes(data[body + 14:body + 16], "little")
        elif cid == b"data":
            raw = data[body:body + min(size, len(data) - body)]
            if tag == 3 and bits == 32:
                a = array.array("f")
                a.frombytes(raw[: len(raw) // 4 * 4])
                return rate, list(a)
            a = array.array("h")
            a.frombytes(raw[: len(raw) // 2 * 2])
            return rate, [x / 32768.0 for x in a]
        pos = body + size + (size & 1)
    raise ValueError(f"{path.name}: no data chunk")


def write_wav(path: Path, rate: int, samples: list[float]) -> None:
    import array
    import wave

    a = array.array("h", (max(-32768, min(32767, int(x * 32767))) for x in samples))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())


def degrade(src: str, out: str, snr_db: float | None, concat: int) -> dict:
    """The same utterances under harder conditions, with the same truth: `snr_db` mixes in babble (the other utterances of the set, shifted, summed) and a little white noise at that signal-to-noise
    ratio (office noise, several people talking); `concat` joins that many utterances into one long recording (reference = the texts in order). Deterministic: no random numbers, the noise is the data itself."""
    d = Path(src)
    ref = json.loads((d / "reference.json").read_text(encoding="utf-8"))
    names = sorted(ref)
    clips = {n: read_wav(d / n) for n in names}
    dest = Path(out)
    dest.mkdir(parents=True, exist_ok=True)

    def rms(x):
        return (sum(v * v for v in x) / max(len(x), 1)) ** 0.5

    def noisy(name: str, k: int) -> tuple[int, list[float]]:
        rate, x = clips[name]
        if snr_db is None:
            return rate, x
        others = [clips[n][1] for n in names if n != name]
        babble = [0.0] * len(x)
        for j in range(3):  # three other speakers at once
            o = others[(k + j * 7) % len(others)]
            for i in range(len(x)):
                babble[i] += o[(i + 3000 * (j + 1)) % len(o)]
        hiss = [((i * 2654435761) % 4294967296) / 2147483648.0 - 1.0 for i in range(len(x))]  # a fixed white-noise sequence
        level = rms(babble) or 1.0
        noise = [b + 0.3 * h * level for b, h in zip(babble, hiss)]
        gain = rms(x) / ((rms(noise) or 1.0) * 10 ** (snr_db / 20.0))
        return rate, [a + gain * b for a, b in zip(x, noise)]

    got: dict[str, str] = {}
    if concat > 1:
        for g in range(0, len(names) - concat + 1, concat):
            group = names[g:g + concat]
            rate = clips[group[0]][0]
            samples: list[float] = []
            for k, n in enumerate(group):
                samples += noisy(n, g + k)[1] + [0.0] * (rate // 2)
            fname = f"long-{g // concat:02d}.wav"
            write_wav(dest / fname, rate, samples)
            got[fname] = " ".join(ref[n] for n in group)
    else:
        for k, n in enumerate(names):
            rate, x = noisy(n, k)
            write_wav(dest / n, rate, x)
            got[n] = ref[n]
    (dest / "reference.json").write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    return {"files": len(got), "snr_db": snr_db, "concat": concat}


def run(cli: str, model: str, audio: str, out: str, threads: int, flags: str = "", split: float = 0.0) -> dict:
    d = Path(audio)
    ref = json.loads((d / "reference.json").read_text(encoding="utf-8"))
    files = sorted(d / n for n in ref)
    total_s = sum(seconds(f) for f in files)
    pieces: dict[Path, list[Path]] = {}
    if split:  # cut every recording at pauses (vyvy_core/audio_split.py) and read it piece by piece: the same texts, joined
        from vyvy_core import audio_split

        sd = d / "_split"
        sd.mkdir(exist_ok=True)
        for f in files:
            rate, x = read_wav(f)
            pieces[f] = []
            for k, (a, b) in enumerate(audio_split.pause_cuts(x, rate, split)):
                q = sd / f"{f.stem}-{k:02d}.wav"
                write_wav(q, rate, x[a:b])
                pieces[f].append(q)
    run_files = [q for f in files for q in pieces.get(f, [f])]
    t0 = time.time()
    proc = subprocess.run([cli, "-m", model, "-l", "de", "-t", str(threads), "-nt", "-otxt", *flags.split(), *map(str, run_files)], capture_output=True, text=True, timeout=5400)
    wall = time.time() - t0
    peak_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024  # Linux: KiB -> MiB (largest child so far)
    errs = words = 0
    worst = []
    for f in files:
        parts = [Path(str(q) + ".txt") for q in pieces.get(f, [f])]
        hyp = normalise(" ".join(t.read_text(encoding="utf-8") for t in parts if t.exists()))
        r = normalise(ref[f.name])
        e = word_errors(r, hyp)
        errs += e
        words += len(r)
        worst.append((e / max(len(r), 1), f.name, " ".join(hyp)[:160], " ".join(r)[:160]))
    worst.sort(reverse=True)
    res = {"model": Path(model).name, "utterances": len(files), "audio_seconds": round(total_s, 1), "wall_s": round(wall, 1), "real_time_factor": round(wall / total_s, 3),
           "word_error_rate": round(errs / words, 4) if words else None, "reference_words": words, "peak_rss_mib_children": round(peak_mb), "threads": threads, "flags": flags, "split_s": split,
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
    b.add_argument("--split", type=float, default=0.0, help="cut recordings at pauses into pieces of at most this many seconds (0 = off)")
    b.add_argument("--flags", default="", help="extra whisper-cli flags for this measurement, e.g. \"-mc 0\"")
    c = sub.add_parser("degrade", help="the same utterances with babble noise at a signal-to-noise ratio and/or joined into long recordings")
    c.add_argument("--src", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--snr", type=float, default=None)
    c.add_argument("--concat", type=int, default=1)
    ns = p.parse_args(argv)
    if ns.cmd == "degrade":
        res = degrade(ns.src, ns.out, ns.snr, ns.concat)
    else:
        res = prepare(ns.tar, ns.tsv, ns.n, ns.out) if ns.cmd == "prepare" else run(ns.cli, ns.model, ns.audio, ns.out, ns.threads, ns.flags, ns.split)
    print(json.dumps({k: v for k, v in res.items() if k != "worst"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
