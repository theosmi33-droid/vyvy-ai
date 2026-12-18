#!/usr/bin/env python3
"""Rebuild of a frozen own model file from the pinned original, byte for byte (E-084), checked against the operating profile BEFORE the file is used.

    python tools/rebuild_frozen.py plan  --key edge|professional|<profile id>|<run id of the former artifact>
    python tools/rebuild_frozen.py build --key ... --llama-src DIR --quantize BIN --work DIR --dest DIR

Why: the own files are never stored as public Actions artifacts, caches or release assets (owner decision 15.12.2026). A workflow that needs the file makes it in its own job, on its own runner, and the
file disappears with the runner. The recipe is the profile's own: original (repository and immutable revision, hashes of every weight file from research/provenance), runtime commit, recipe of
core/quant_recipes.json. The chain is: original (BF16) -> GGUF BF16 (converter of the runtime commit) -> llama-quantize with the recipe arguments -> SHA-256 and size against the profile. A file that does
not match is deleted and the exit code is 3: the profile is the truth, never the rebuilt file. Recipes with an importance matrix are refused here (the frozen recipes have none; E-084 documents the chain).
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import quant_recipe  # noqa: E402
from vyvy_core import operating_profile as op  # noqa: E402

SHORT = {"edge": "edge-4gb/main/", "professional": "professional-8gb/main/"}
MAX_ORIGINAL_BYTES = "24000000000"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


ENVIRONMENT = ROOT / "core" / "rebuild_environment.json"


def environment() -> dict:
    return json.loads(ENVIRONMENT.read_text(encoding="utf-8"))


def pins() -> list[str]:
    """requirement lines of the pinned packages (the action installs exactly these after the converter requirements)."""
    return [f"{k}=={v}" for k, v in environment()["packages"].items()]


def environment_drift(python: str | None = None, runner=subprocess.run) -> list[str]:
    """Installed versions in the interpreter of the converter that differ from the pins: a drift ends the run BEFORE the long steps (the same inputs with other package versions give other bytes)."""
    code = "import json,importlib.metadata as m; print(json.dumps({n: m.version(n) for n in %r}))" % list(environment()["packages"])
    r = runner([python or sys.executable, "-c", code], capture_output=True, text=True)
    if r.returncode != 0:
        return [f"Paketstände nicht lesbar: {r.stderr.strip()[-200:]}"]
    got = json.loads(r.stdout)
    return [f"{n}: {got.get(n)} statt {v}" for n, v in environment()["packages"].items() if str(got.get(n, "")).split("+")[0] != v]


def toolchain_drift(runner=subprocess.run, system: str | None = None) -> list[str]:
    """Under Linux the quantiser must be built by the compiler of the proven image: the same inputs give other bytes with another compiler (runs 49500058828 and 49511031308 on ubuntu-24.04 against 49513188879 on
    ubuntu-26.04). Other systems are not checked here; the checksum of the profile decides."""
    if (system or sys.platform) != "linux" and not (system or sys.platform).startswith("linux"):
        return []
    if os.environ.get("VYVY_TOOLCHAIN_EXPERIMENT") == "1":  # a labelled experiment on another compiler or flags: the result is compared with the profile checksum and never used as a product file
        return []
    want = environment()["toolchain"]["linux"]["gcc"]
    try:
        r = runner(["gcc", "-dumpfullversion"], capture_output=True, text=True)
        got = r.stdout.strip() if r.returncode == 0 else f"nicht lesbar ({r.returncode})"
    except OSError as e:
        got = f"nicht lesbar ({e})"
    return [] if got == want else [f"gcc: {got} statt {want} (Läuferabbild {environment()['toolchain']['linux']['runner_image']})"]


def former_runs(doc: dict) -> dict[str, str]:
    """run id of the former public artifact -> profile id (the model manifests name that run; workflows still carry it as input)."""
    from archive_artifacts import runs_of  # the same reading the archive uses

    return {run: pid for pid, run in runs_of(doc).items()}


def find_profile(doc: dict, key: str) -> dict:
    owns = [p for p in doc["profiles"] if p["model"].get("recipe")]
    if key in SHORT:
        hits = [p for p in owns if p["id"].startswith(SHORT[key])]
    elif key.isdigit():
        pid = former_runs(doc).get(key)
        hits = [p for p in owns if p["id"] == pid]
    else:
        hits = [p for p in owns if p["id"] == key]
    if len(hits) != 1:
        raise SystemExit(f"kein eindeutiges eigenes Profil für {key!r} (nur Profile mit eigenem Rezept lassen sich nachbauen)")
    return hits[0]


def original_record(model: dict) -> str:
    for f in sorted((ROOT / "research" / "provenance").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("role") == "original" and d.get("repo") == model["original_repo"] and d.get("revision") == model["original_revision"]:
            return str(f.relative_to(ROOT)).replace("\\", "/")
    raise SystemExit(f"kein Herkunftsnachweis für {model['original_repo']}@{model['original_revision']} in research/provenance")


def plan(doc: dict, key: str) -> dict:
    p = find_profile(doc, key)
    m, rt = p["model"], p["runtime"]
    recipes = quant_recipe.load()
    recipe = recipes["recipes"].get(m["recipe"])
    if recipe is None:
        raise SystemExit(f"Rezept {m['recipe']!r} fehlt in core/quant_recipes.json")
    if recipe["imatrix"]:
        raise SystemExit(f"Rezept {m['recipe']!r} braucht eine Wichtungsmatrix: der Nachbau hier ist nur für Rezepte ohne sie belegt")
    return {"profile": p["id"], "file": m["file"], "bytes": m["bytes"], "sha256": m["sha256"], "recipe": m["recipe"], "original_repo": m["original_repo"], "original_revision": m["original_revision"],
            "record": original_record(m), "runtime_repo": rt["repo"], "runtime_commit": rt["commit"], "quantize_args": quant_recipe.argv(recipes, m["recipe"], "{src}", "{dst}")}


def convert_wrapper() -> list[str]:
    """Optional memory cap of the kernel group for the conversion (VYVY_CONVERT_WRAP, e.g. `sudo systemd-run --scope --quiet --collect -p MemoryHigh=10G -p MemoryMax=13G`). Measured in run 49527896844: the
    conversion of the 10 GB original took 14.5 GB of a 16 GB runner, the free memory fell to 583 MB and the runner's own listener was swapped out (97 to 41 MB). A cap makes the converter, not the runner, the
    one that waits for memory. The conversion result does not depend on it."""
    import shlex

    return shlex.split(os.environ.get("VYVY_CONVERT_WRAP", ""))


def commands(pl: dict, work: Path, llama_src: Path, quantize_bin: str, python: str | None = None) -> list[tuple[str, list[str]]]:
    """The external commands of the chain in order (a list, so that a test reads them without running anything)."""
    orig, bf16, out = work / "orig", work / "model-bf16.gguf", work / pl["file"]
    fetch = [sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", pl["original_repo"], "--revision", pl["original_revision"], "--pattern", "*.safetensors", "--pattern", "*.json",
             "--pattern", "*.jinja", "--pattern", "tokenizer*", "--out", str(orig), "--max-bytes", MAX_ORIGINAL_BYTES, "--verify-sha", "--workers", "2"]
    convert = [*convert_wrapper(), python or sys.executable, str(llama_src / "convert_hf_to_gguf.py"), str(orig), "--outtype", "bf16", "--use-temp-file", "--outfile", str(bf16)]
    quantize = [quantize_bin, *[a.replace("{src}", str(bf16)).replace("{dst}", str(out)) for a in pl["quantize_args"]]]
    return [("fetch", fetch), ("convert", convert), ("quantize", quantize)]


HEARTBEAT_SECONDS = 30


_LAST = {"bytes": 0, "time": 0.0}


def dir_bytes(path: Path | None) -> int:
    if not path or not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def heartbeat_line(stage: str, seconds: float, watch: Path | None = None) -> str:
    """One short line for the live log of a long stage: free memory, used swap, free disk, load, the biggest processes. If the runner dies, the last line shows what it looked like (only if the platform keeps
    the streamed part of the log, which it did not in the earlier losses); numbers and process names only."""
    import runner_monitor as M

    row, _ = M.sample(time.time() - seconds, None, Path(os.environ.get("VYVY_DIAG", ".diag")))
    keep = {k: row.get(k) for k in ("mem_available_mb", "swap_used_mb", "disk_free_gb_root", "disk_free_gb_mnt", "load1", "top_processes") if row.get(k) not in (None, "")}
    extra = ""
    if watch is not None:
        now, got = time.time(), dir_bytes(watch)
        rate = (got - _LAST["bytes"]) / max(now - _LAST["time"], 1e-6) / 1e6 if _LAST["time"] else 0.0
        _LAST.update(bytes=got, time=now)
        extra = f" received_mb={got / 1e6:.0f} rate_mb_s={rate:.1f}"
    return f"[heartbeat] {stage} {int(seconds)}s" + extra + " " + " ".join(f"{k}={v}" for k, v in keep.items())


def progress(line: str) -> None:
    """One line per stage into the progress file of the resource monitor (VYVY_PROGRESS), if there is one."""
    f = os.environ.get("VYVY_PROGRESS")
    if f:
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S', time.gmtime())} {line}\n")


def run(name: str, argv: list[str], watch: Path | None = None) -> None:
    print(f"[rebuild] {name}", flush=True)
    progress(f"rebuild:{name}")
    proc = subprocess.Popen(argv)
    start = time.time()
    while True:
        try:
            code = proc.wait(timeout=HEARTBEAT_SECONDS)
            break
        except subprocess.TimeoutExpired:
            print(heartbeat_line(name, time.time() - start, watch), flush=True)
    if code != 0:
        raise SystemExit(f"Schritt {name} endete mit {code}")


def original_bytes(record: str) -> int:
    d = json.loads((ROOT / record).read_text(encoding="utf-8"))
    return sum(int(f.get("bytes") or 0) for f in d.get("files", []) if f.get("weight"))


def require_free(path: Path, need: int, stage: str, free=None) -> bool:
    """Before a big stage: enough free disk for what the stage will write (numbers in the message). False = stop with INSUFFICIENT_DISK (exit code 5)."""
    have = (free or shutil.disk_usage)(path).free
    if have >= need:
        return True
    print(json.dumps({"verdict": "INSUFFICIENT_DISK", "stage": stage, "free_gb": round(have / 1e9, 1), "need_gb": round(need / 1e9, 1)}), flush=True)
    return False


# The same quantisation compiled without FMA contraction (Windows MinGW gcc 15.2, ubuntu-24.04 gcc 13.3; research/DECISIONS.md 15.12.2026): same BF16 source, same size, same tensor types, other bits.
# Accepted ONLY when a measurement asks for it (--plattformvariante), reported as PLATFORM_VARIANT and never as the frozen file; quality statements do not carry over, memory statements do.
PLATTFORMVARIANTEN = {"edge-4gb/main/gemma-4-e2b-q40-ple-q3": "b2833660c76a69a509f54b7486e7e8d35a9efde1210a418c42835a427d228a27"}


def build(doc: dict, key: str, llama_src: Path, quantize_bin: str, work: Path, dest: Path, python: str | None = None, plattformvariante: bool = False) -> int:
    pl = plan(doc, key)
    target = dest / pl["file"]
    if target.is_file() and target.stat().st_size == pl["bytes"] and sha256(target) == pl["sha256"]:
        print(f"[rebuild] {target} ist schon da und stimmt mit dem Profil überein", flush=True)
        return 0
    drift = environment_drift(python) + toolchain_drift()
    if drift:
        print(json.dumps({"verdict": "ENVIRONMENT_DRIFT", "profile": pl["profile"], "drift": drift}), flush=True)
        return 4
    work.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)
    steps = dict(commands(pl, work, llama_src, quantize_bin, python))
    orig_b = original_bytes(pl["record"])
    if not require_free(work, int(orig_b * 1.05) + 3_000_000_000, "fetch"):
        return 5
    run("fetch", steps["fetch"], watch=work / "orig")
    weights = sorted(glob.glob(str(work / "orig" / "*.safetensors")))
    if not weights:
        raise SystemExit("keine Gewichtsdateien des Originals")
    run("provenance", [sys.executable, str(ROOT / "tools" / "provenance.py"), "verify", str(ROOT / pl["record"]), *weights])
    if not require_free(work, orig_b + 5_000_000_000, "convert"):
        return 5
    run("convert", steps["convert"])
    shutil.rmtree(work / "orig", ignore_errors=True)
    bf16_got = sha256(work / "model-bf16.gguf")
    bf16_want = environment()["bf16_sha256"].get(pl["profile"])
    print(json.dumps({"stage": "bf16", "sha256": bf16_got, "expected": bf16_want, "same": bf16_got == bf16_want if bf16_want else None}), flush=True)
    if not require_free(work, int(pl["bytes"] * 1.2) + 2_000_000_000, "quantize"):
        return 5
    run("quantize", steps["quantize"])
    (work / "model-bf16.gguf").unlink(missing_ok=True)
    out = work / pl["file"]
    got, size = sha256(out), out.stat().st_size
    if plattformvariante and got == PLATTFORMVARIANTEN.get(pl["profile"]) and size == pl["bytes"] and bf16_want and bf16_got == bf16_want:
        shutil.move(str(out), str(target))
        print(json.dumps({"verdict": "PLATFORM_VARIANT", "profile": pl["profile"], "sha256": got, "frozen_sha256": pl["sha256"], "bytes": size, "bf16_same": True,
                          "note": "gleiche Quelle, Größe und Tensortypen, andere Rundung; Speicheraussagen ja, Qualitätsaussagen nein"}), flush=True)
        return 0
    if got != pl["sha256"] or size != pl["bytes"]:
        out.unlink(missing_ok=True)
        print(json.dumps({"verdict": "MISMATCH", "profile": pl["profile"], "expected": pl["sha256"], "got": got, "expected_bytes": pl["bytes"], "got_bytes": size, "bf16_same": bf16_got == bf16_want if bf16_want else None}), flush=True)
        return 3
    shutil.move(str(out), str(target))
    print(json.dumps({"verdict": "IDENTICAL", "profile": pl["profile"], "sha256": got, "bytes": size}), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "build"):
        s = sub.add_parser(name)
        s.add_argument("--key", required=True)
    sub.choices["plan"].add_argument("--github-output", type=Path, default=None)
    sub.add_parser("pins")
    b = sub.choices["build"]
    b.add_argument("--llama-src", type=Path, required=True)
    b.add_argument("--quantize", required=True)
    b.add_argument("--work", type=Path, required=True)
    b.add_argument("--dest", type=Path, required=True)
    b.add_argument("--plattformvariante", action="store_true", help="accept the recorded platform variant of this profile (measurements of memory only; reported as such)")
    b.add_argument("--python", default=None, help="interpreter with the converter requirements (a virtual environment of its own); default: this one")
    a = ap.parse_args(argv)
    doc = op.load()
    if a.cmd == "pins":
        print("\n".join(pins()))
        return 0
    if a.cmd == "plan":
        pl = plan(doc, a.key)
        print(json.dumps(pl, ensure_ascii=False, indent=1))
        if a.github_output:
            with a.github_output.open("a", encoding="utf-8") as f:
                for k in ("profile", "file", "sha256", "runtime_repo", "runtime_commit"):
                    f.write(f"{k}={pl[k]}\n")
        return 0
    return build(doc, a.key, a.llama_src, a.quantize, a.work, a.dest, a.python, a.plattformvariante)


if __name__ == "__main__":
    sys.exit(main())
