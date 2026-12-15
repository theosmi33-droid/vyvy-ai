#!/usr/bin/env python3
"""Private archive of the own model artifacts and the runtime sources, with checksums and a restore check (owner decision 09.12.2026: secure the own artifacts before they expire on 16.12.2026; no public
publication; private storage only after the owner's approval of the destination).

Nothing leaves this machine: the files are downloaded from the artifacts of the runs (they sit in this repository's Actions for seven days) and written to a directory YOU name; this tool never uploads.

    python tools/archive_artifacts.py plan                         what would be archived (no network, no writing)
    python tools/archive_artifacts.py fetch --dest DIR [--with-official]   download the model files and the runtime sources into DIR, hash them, write DIR/ARCHIVE_MANIFEST.json
    python tools/archive_artifacts.py verify --dest DIR             restore check: every file of the manifest exists and has its recorded SHA-256, model files match the operating profiles

The model files are named in core/operating_profiles.json (run, artifact, file, SHA-256); the runtime sources are the exact commits of the profiles (both runtimes: the Gemma one and the fallback's fork).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def plan(doc: dict, run_of: dict[str, str]) -> dict:
    """What has to be secured. `run_of` maps the profile id of an own file to the run that holds it (the profile names the file and its hash; the run is recorded in its quality evidence)."""
    models, runtimes = [], {}
    for p in doc["profiles"]:
        m = p["model"]
        if m.get("recipe"):  # an own quantisation: only these expire with the artifacts; official files stay fetchable from their repository at the recorded revision
            models.append({"profile": p["id"], "file": m["file"], "bytes": m["bytes"], "sha256": m["sha256"], "artifact": "vyvy-quant-files", "run": run_of.get(p["id"])})
        runtimes[(p["runtime"]["repo"], p["runtime"]["commit"])] = [*runtimes.get((p["runtime"]["repo"], p["runtime"]["commit"]), []), p["id"]]
    official = [{"profile": p["id"], "repo": p["model"]["repo"], "revision": p["model"]["source_revision"], "file": p["model"]["file"], "bytes": p["model"].get("bytes"), "sha256": p["model"]["sha256"]}
                for p in doc["profiles"] if not p["model"].get("recipe") and p["model"].get("repo")]
    return {"models": models, "official_files": official, "runtimes": [{"repo": r, "commit": c, "profiles": ids} for (r, c), ids in sorted(runtimes.items())]}


def runs_of(doc: dict) -> dict[str, str]:
    """The run that produced each own file: the FIRST run of the profile's quality evidence that is a quantisation run is not distinguishable by number alone, so the model manifest names it."""
    out = {}
    for p in doc["profiles"]:
        man = p["model"].get("manifest")
        if man and (ROOT / man).is_file():
            origin = json.loads((ROOT / man).read_text(encoding="utf-8"))["weight_files"][0].get("origin", "")
            digits = "".join(c if c.isdigit() else " " for c in origin).split()
            runs = [d for d in digits if len(d) >= 10]
            if runs:
                out[p["id"]] = runs[0]
    return out


def gh(*args: str) -> None:
    subprocess.run(["gh", *args], check=True)


def fetch(dest: Path, doc: dict, with_official: bool = False, only_official: bool = False) -> dict:
    dest.mkdir(parents=True, exist_ok=True)
    pl = plan(doc, runs_of(doc))
    entries = []
    done_runs: set[str] = set()
    for m in [] if only_official else pl["models"]:  # only_official: the own files are already archived and verified, they are not touched again
        if not m["run"]:
            raise SystemExit(f"{m['profile']}: Lauf des Artefakts unbekannt (Manifest)")
        if m["run"] not in done_runs:
            gh("run", "download", m["run"], "-n", m["artifact"], "-D", str(dest / f"artifact-{m['run']}"))
            done_runs.add(m["run"])
        f = dest / f"artifact-{m['run']}" / m["file"]
        got = sha256(f)
        if got != m["sha256"]:
            raise SystemExit(f"{m['profile']}: Prüfsumme der heruntergeladenen Datei weicht ab ({got[:12]} statt {m['sha256'][:12]})")
        entries.append({"kind": "model", "profile": m["profile"], "path": str(f.relative_to(dest)), "bytes": f.stat().st_size, "sha256": got, "source_run": m["run"]})
    for o in pl["official_files"] if (with_official or only_official) else []:  # the fallback's official files: fetchable from their repository today, archived so that a rebuild never depends on it
        out = dest / "official" / o["profile"].replace("/", "__")
        subprocess.run([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", o["repo"], "--revision", o["revision"], "--pattern", o["file"], "--out", str(out), "--max-bytes", "8000000000", "--verify-sha", "--workers", "1"], check=True)
        f = out / o["file"]
        got = sha256(f)
        if got != o["sha256"]:
            raise SystemExit(f"{o['profile']}: Prüfsumme der offiziellen Datei weicht vom Betriebsprofil ab")
        entries.append({"kind": "official-model", "profile": o["profile"], "path": str(f.relative_to(dest)), "bytes": f.stat().st_size, "sha256": got, "repo": o["repo"], "revision": o["revision"]})
    for r in [] if only_official else pl["runtimes"]:
        tar = dest / f"runtime-{r['repo'].replace('/', '__')}-{r['commit'][:12]}.tar.gz"
        subprocess.run(["gh", "api", f"repos/{r['repo']}/tarball/{r['commit']}"], check=True, stdout=open(tar, "wb"))
        entries.append({"kind": "runtime-source", "repo": r["repo"], "commit": r["commit"], "profiles": r["profiles"], "path": tar.name, "bytes": tar.stat().st_size, "sha256": sha256(tar)})
    man = {"schema": 1, "created": time.strftime("%Y-%m-%d", time.gmtime()), "note": "Privates Archiv der eigenen Modellartefakte und der Laufzeit-Quelltexte (Owner-Entscheid 09.12.2026). Die Ausgangsgewichte gehören nicht Vyvy.", "entries": entries}
    (dest / "ARCHIVE_MANIFEST.json").write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return man


def verify(dest: Path, doc: dict, official_only: bool = False) -> list[str]:
    bad = []
    mf = dest / "ARCHIVE_MANIFEST.json"
    if not mf.is_file():
        return ["ARCHIVE_MANIFEST.json fehlt"]
    man = json.loads(mf.read_text(encoding="utf-8"))
    by_profile = {p["id"]: p["model"]["sha256"] for p in doc["profiles"]}
    seen_models = set()
    for e in man["entries"]:
        f = dest / e["path"]
        if not f.is_file():
            bad.append(f"{e['path']}: fehlt")
        elif f.stat().st_size != e["bytes"] or sha256(f) != e["sha256"]:
            bad.append(f"{e['path']}: Größe oder Prüfsumme weicht vom Manifest ab")
        if e["kind"] == "model":
            seen_models.add(e["profile"])
            if e["sha256"] != by_profile.get(e["profile"]):
                bad.append(f"{e['profile']}: Prüfsumme im Archiv weicht vom Betriebsprofil ab")
    need = set() if official_only else {p["id"] for p in doc["profiles"] if p["model"].get("recipe")}
    bad += [f"{i}: eigene Datei nicht im Archiv" for i in sorted(need - seen_models)]
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    sp = sub.add_parser("fetch")
    sp.add_argument("--dest", type=Path, required=True)
    sp.add_argument("--with-official", action="store_true", help="also the official files of the fallback profiles (pinned revision)")
    sp.add_argument("--only-official", action="store_true", help="ONLY the official files of the fallback profiles; the own files and the sources are not fetched again")
    vp = sub.add_parser("verify")
    vp.add_argument("--dest", type=Path, required=True)
    vp.add_argument("--official-only", action="store_true", help="the archive holds only the official files (no own files expected)")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    from vyvy_core import operating_profile as op

    doc = op.load()
    if a.cmd == "plan":
        print(json.dumps(plan(doc, runs_of(doc)), ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "fetch":
        man = fetch(a.dest, doc, a.with_official, a.only_official)
        print(json.dumps({"archived": len(man["entries"]), "dest": str(a.dest)}))
        return 0
    bad = verify(a.dest, doc, a.official_only)
    print(json.dumps({"problems": bad}, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
