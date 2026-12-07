#!/usr/bin/env python3
"""Provider-neutral model store: upload, download, versions, integrity, capacity, permissions, resume, manifest, retention. First backend: private Kaggle datasets.

An artefact counts as SECURED only when it was fetched again from the store (in a fresh session) and every file matched the SHA-256 in its manifest AND in
research/models/registry.json (the independent record in git). A workflow artifact, a Colab file or the upload itself is not a backup.

Rules enforced here, not left to the caller:
  - private only: there is no public switch in this tool; publishing needs a person and another tool
  - capacity before every upload: documented quota minus what the account already holds, with a reserve of 20 %; an unknown figure refuses the upload
  - nothing is deleted: the tool has no delete; retention is a rule on the registry (`retention`), never an action
  - no cost: only free Kaggle storage; no LFS, no paid tier

    python tools/model_store.py capacity
    python tools/model_store.py put   --dir DIR --slug NAME --title TITLE [--notes TEXT] [--registry research/models/registry.json] [--id ID]
    python tools/model_store.py verify --slug NAME --dest DIR --registry research/models/registry.json --id ID
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

DOCUMENTED_PRIVATE_DATASET_BYTES = 200 * 10**9  # Kaggle staff announcement 512322: "200GB for private models and 200GB for private datasets"
RESERVE = 0.20
MANIFEST = "MANIFEST.json"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")
UNITS = {"B": 1, "KB": 10**3, "MB": 10**6, "GB": 10**9, "TB": 10**12}


class StoreError(RuntimeError):
    pass


Runner = Callable[[list[str]], str]


def run_cli(args: list[str]) -> str:
    done = subprocess.run(args, capture_output=True, text=True, env=os.environ.copy())
    if done.returncode != 0:
        raise StoreError(f"{' '.join(args[:4])}: {(done.stderr or done.stdout).strip()[:400]}")
    return done.stdout


def parse_size(text: str) -> int | None:
    """'9GB', '1.5 MB', '312' (bytes) -> bytes; None when it cannot be read (an unknown size is never counted as zero)."""
    m = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?B)?\s*", text or "", re.I)
    if not m:
        return None
    return int(float(m.group(1)) * UNITS[(m.group(2) or "B").upper()])


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(directory: Path, *, parent: dict | None = None, notes: str = "") -> dict:
    files = [{"name": p.relative_to(directory).as_posix(), "bytes": p.stat().st_size, "sha256": sha256_of(p)}
             for p in sorted(directory.rglob("*")) if p.is_file() and p.name != MANIFEST]
    return {"created": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "files": files, "bytes": sum(f["bytes"] for f in files),
            "parent": parent or {}, "notes": notes}


def check_files(directory: Path, manifest: dict) -> dict:
    """Compare a fetched directory with a manifest: missing, wrong size, wrong hash, extra. ok only when all files match."""
    missing, wrong, ok = [], [], []
    for f in manifest["files"]:
        p = directory / f["name"]
        if not p.is_file():
            missing.append(f["name"])
        elif p.stat().st_size != f["bytes"] or sha256_of(p) != f["sha256"]:
            wrong.append(f["name"])
        else:
            ok.append(f["name"])
    known = {f["name"] for f in manifest["files"]} | {MANIFEST}
    extra = sorted(p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file() and p.relative_to(directory).as_posix() not in known)
    return {"ok": not (missing or wrong), "verified": len(ok), "missing": missing, "wrong": wrong, "extra_ignored": extra[:10]}


class KaggleDatasets:
    """Private Kaggle datasets through the kaggle CLI (credentials from the environment of the cloud job; this code never reads a credential file)."""

    name = "kaggle-dataset"

    def __init__(self, owner: str, runner: Runner = run_cli) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", owner or ""):
            raise StoreError("KAGGLE_USERNAME missing or invalid")
        self.owner, self.run = owner, runner

    def ref(self, slug: str) -> str:
        if not SLUG.match(slug):
            raise StoreError(f"invalid slug {slug!r}")
        return f"{self.owner}/{slug}"

    def holdings(self) -> list[dict]:
        """Everything the account owns, page by page. Sizes come as rounded text ('9GB'), so the sum is approximate; a size that cannot be read stays None."""
        seen: dict[str, dict] = {}
        for page in range(1, 21):
            rows = list(csv.DictReader(io.StringIO(self.run(["kaggle", "datasets", "list", "--mine", "--csv", "--page", str(page)]))))
            fresh = [r for r in rows if r.get("ref") and r["ref"] not in seen]
            if not fresh:
                break
            for r in fresh:
                seen[r["ref"]] = {"ref": r["ref"], "bytes": parse_size(r.get("size", ""))}
        return list(seen.values())

    def capacity(self) -> dict:
        held = self.holdings()
        unknown = [h["ref"] for h in held if h["bytes"] is None]
        used = sum(h["bytes"] or 0 for h in held)
        total = DOCUMENTED_PRIVATE_DATASET_BYTES
        usable = int(total * (1 - RESERVE))
        return {"backend": self.name, "documented_total_bytes": total, "source": "Kaggle staff announcement 512322 (private datasets 200 GB); the account's real quota is not exposed by the API",
                "used_bytes": used, "usable_bytes": usable, "free_bytes": max(0, usable - used), "datasets": len(held), "unknown_size": unknown,
                "ok": not unknown, "why": "" if not unknown else f"size unknown for {unknown[:3]}: unknown figures are not counted as zero"}

    def versions(self, slug: str) -> list[dict]:
        out = self.run(["kaggle", "datasets", "status", self.ref(slug)])
        return [{"status": out.strip()}]

    def wait_ready(self, slug: str, timeout_s: int = 3600, every_s: int = 30, sleep: Callable[[float], None] = time.sleep) -> str:
        """A freshly created dataset is not downloadable until Kaggle has processed it (a 9.6 GB dataset answered 404 right after the upload): wait for 'ready'."""
        waited, last = 0, ""
        while waited <= timeout_s:
            try:
                last = self.run(["kaggle", "datasets", "status", self.ref(slug)]).strip().lower()
            except StoreError as e:
                last = str(e).lower()
            if "ready" in last:
                return last
            sleep(every_s)
            waited += every_s
        raise StoreError(f"dataset {self.ref(slug)} not ready after {timeout_s} s (last answer: {last[:120]})")

    def exists(self, slug: str) -> bool:
        try:
            self.run(["kaggle", "datasets", "files", self.ref(slug), "--csv"])
            return True
        except StoreError:
            return False

    def put(self, directory: Path, slug: str, title: str, notes: str, manifest: dict) -> dict:
        if any(x.is_dir() for x in directory.iterdir()):
            raise StoreError("the payload must be flat: Kaggle zips sub-directories, which would break the per-file hashes (use '__' in names)")
        need = manifest["bytes"]
        cap = self.capacity()
        if not cap["ok"]:
            raise StoreError(f"capacity unknown: {cap['why']}")
        if need > cap["free_bytes"]:
            raise StoreError(f"upload of {need / 1e9:.2f} GB refused: {cap['free_bytes'] / 1e9:.2f} GB free below the {int(RESERVE * 100)} % reserve")
        (directory / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
        ref = self.ref(slug)
        meta = {"title": title, "id": ref, "licenses": [{"name": "other"}], "description": notes[:900] or title}
        (directory / "dataset-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
        if self.exists(slug):
            self.run(["kaggle", "datasets", "version", "-p", str(directory), "-m", notes[:200] or "new version", "--dir-mode", "zip"])
            mode = "version"
        else:
            self.run(["kaggle", "datasets", "create", "-p", str(directory), "--dir-mode", "zip"])  # private: the CLI creates private unless --public is given
            mode = "create"
        return {"backend": self.name, "ref": ref, "mode": mode, "bytes": need}

    def get(self, slug: str, dest: Path, manifest: dict | None = None) -> dict:
        """Fetch file by file (the bulk download of a large dataset answered 404 while the files were listed): the manifest first, then every file it names,
        then single files that are missing or wrong again, until the manifest matches or the tries are used. Per-file transfer is also the resume granularity."""
        ref = self.ref(slug)
        dest.mkdir(parents=True, exist_ok=True)
        self.wait_ready(slug)
        if manifest is None:
            self.run(["kaggle", "datasets", "download", ref, "-f", MANIFEST, "-p", str(dest), "--unzip"])
            manifest = json.loads((dest / MANIFEST).read_text(encoding="utf-8"))
        for f in manifest["files"]:
            self.run(["kaggle", "datasets", "download", ref, "-f", f["name"], "-p", str(dest), "--unzip"])
        report = check_files(dest, manifest)
        for _ in range(2):
            if report["ok"]:
                break
            for name in report["missing"] + report["wrong"]:
                (dest / name).unlink(missing_ok=True)
                self.run(["kaggle", "datasets", "download", ref, "-f", name, "-p", str(dest), "--unzip"])
            report = check_files(dest, manifest)
        return report


def load_registry(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema": 1, "note": "Model registry: references and checksums only, never weights. status secured = fetched again from the store and verified.", "entries": {}}


def register(path: Path, entry_id: str, entry: dict) -> dict:
    reg = load_registry(path)
    reg["entries"][entry_id] = entry
    path.write_text(json.dumps(reg, indent=1) + "\n", encoding="utf-8")
    return reg


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("capacity")
    pu = sub.add_parser("put")
    pu.add_argument("--dir", type=Path, required=True)
    pu.add_argument("--slug", required=True)
    pu.add_argument("--title", required=True)
    pu.add_argument("--notes", default="")
    pu.add_argument("--registry", type=Path)
    pu.add_argument("--id")
    pu.add_argument("--parent", default="{}", help="JSON: base model repo and revision, source runs")
    dg = sub.add_parser("diag", help="what Kaggle says about a dataset: status, files, listing row")
    dg.add_argument("--slug", required=True)
    ve = sub.add_parser("verify")
    ve.add_argument("--slug", required=True)
    ve.add_argument("--dest", type=Path, required=True)
    ve.add_argument("--registry", type=Path, required=True)
    ve.add_argument("--id", required=True)
    a = p.parse_args(argv)
    store = KaggleDatasets(os.environ.get("KAGGLE_USERNAME", ""))
    if a.cmd == "capacity":
        cap = store.capacity()
        print(json.dumps(cap, indent=1))
        return 0 if cap["ok"] else 1
    if a.cmd == "diag":
        out = {}
        for key, args in (("status", ["datasets", "status"]), ("files", ["datasets", "files", "--csv"]), ("list_mine", ["datasets", "list", "--mine", "--csv", "-s", a.slug])):
            try:
                out[key] = store.run(["kaggle", *args[:2], *([store.ref(a.slug)] if key != "list_mine" else []), *args[2:]]).strip()[:1500]
            except StoreError as e:
                out[key] = f"ERROR {e}"
        print(json.dumps(out, indent=1))
        return 0
    if a.cmd == "put":
        manifest = build_manifest(a.dir, parent=json.loads(a.parent), notes=a.notes)
        res = store.put(a.dir, a.slug, a.title, a.notes, manifest)
        if a.registry and a.id:
            register(a.registry, a.id, {"store": {"backend": res["backend"], "ref": res["ref"]}, "bytes": manifest["bytes"], "created": manifest["created"],
                                        "files": manifest["files"], "parent": manifest["parent"], "status": "uploaded", "notes": a.notes, "visibility": "private"})
        print(json.dumps(res))
        return 0
    reg = load_registry(a.registry)
    entry = reg["entries"].get(a.id)
    if not entry:
        print(f"unknown id {a.id}", file=sys.stderr)
        return 2
    report = store.get(a.slug, a.dest, manifest={"files": entry["files"]})
    entry["status"] = "secured" if report["ok"] else "uploaded"
    entry["verified_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if report["ok"] else None
    a.registry.write_text(json.dumps(reg, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"id": a.id, **report}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
