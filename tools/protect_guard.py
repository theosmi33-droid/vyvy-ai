#!/usr/bin/env python3
"""Independent guard for protected acceptance data (P0-002). It does not depend on .gitignore, on the push tool or on the person who pushes.

What it checks, for every commit that is about to be published (or for a tree, or for the whole history):
  1. PATH       a file under a protected path pattern (research/acceptance/sealed/** and private/**) is in the commit
  2. BLOB       the exact bytes of a registered sealed file (git blob id) are in the commit, under ANY path (a renamed or copied file)
  3. FRAGMENT   a sentence of a registered sealed file (a request, a requirement, an expected text of at least 20 characters, normalised) stands in an added file, under any path and in any file type
                (a copy into a test, a document, a result file)

The register (`research/acceptance/protected.json`) holds only hashes, never a text: the guard can be public, and anyone can verify it without being able to read what it protects. Hashes of sentences are
truncated SHA-256 of the normalised text; they confirm a guessed sentence, they do not reveal an unknown one.

Data classes (decision 08.12.2026, see research/DECISIONS.md):
  independent   written by someone who is not the development executor, never seen by it, run once per frozen configuration. NOT PRESENT at the moment.
  sealed        waiting for the freeze; must not be versioned or published (this guard blocks it). Origin recorded: `developer` means the development executor wrote it, so it is NOT independent.
  regression    published or consumed (A-F were used to fix errors, G-I were published in 0709cc4): regression data only, never an independent quality statement.

    python tools/protect_guard.py register --group J --class sealed --origin developer research/acceptance/sealed/author_J.json
    python tools/protect_guard.py check-range origin/main HEAD          # before every push (exit 1 = stop)
    python tools/protect_guard.py pre-push                              # git pre-push protocol on stdin (for a hook)
    python tools/protect_guard.py check-tree [REV]
    python tools/protect_guard.py history                               # where protected material is already versioned (reports, never rewrites)
    python tools/protect_guard.py classes                               # the data classes and what each may be used for
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "research" / "acceptance" / "protected.json"
MIN_FRAGMENT = 20
MAX_BLOB = 3_000_000
ZERO = "0" * 40
DEFAULT_PATTERNS = ["research/acceptance/sealed/*", "research/acceptance/private/*"]


def git(*args: str, input: bytes | None = None, check: bool = True) -> bytes:
    p = subprocess.run(["git", *args], cwd=ROOT, input=input, capture_output=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.decode('utf-8', 'replace')[:300]}")
    return p.stdout


def normalise(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def fragment_hash(s: str) -> str:
    return hashlib.sha256(normalise(s).encode("utf-8")).hexdigest()[:16]


def strings_of(data: bytes) -> set[str]:
    """Candidate sentences of a file: the string values of a JSON document, and in every file every line."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return set()
    out: set[str] = set()

    def walk(v):
        if isinstance(v, str):
            out.add(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    try:
        walk(json.loads(text))
    except ValueError:
        pass
    out.update(text.split("\n"))
    for s in list(out):  # a sentence inside a longer line or value (after a colon, in quotes, one of several sentences)
        out.update(x.strip() for x in re.split(r"(?<=[.!?;:])\s+|\\n", s))
        out.update(m.group(1) for m in re.finditer(r"[\"'„“«»]([^\"'„“«»]{%d,})[\"'“«»]" % MIN_FRAGMENT, s))
    return {s for s in out if len(normalise(s)) >= MIN_FRAGMENT}


def load() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {"schema": 1, "path_patterns": DEFAULT_PATTERNS, "groups": {}}


def save(m: dict) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(m, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class Index:
    """Lookup tables of the sealed groups: blob ids and sentence hashes -> group."""

    def __init__(self, m: dict) -> None:
        self.patterns = m.get("path_patterns") or DEFAULT_PATTERNS
        self.blobs: dict[str, str] = {}
        self.fragments: dict[str, str] = {}
        self.allowed_paths: set[str] = set()
        for g, info in (m.get("groups") or {}).items():
            if info.get("class") in ("sealed", "independent") and (info.get("blob_ids") or info.get("fragments")):  # protected material: never in this repository
                for b in info.get("blob_ids", []):
                    self.blobs[b] = g
                for h in info.get("fragments", []):
                    self.fragments.setdefault(h, g)
            else:
                self.allowed_paths.update(info.get("paths", []))

    def path_hit(self, path: str) -> bool:
        return any(fnmatch.fnmatch(path, p) for p in self.patterns)

    def blob_hit(self, bid: str) -> str | None:
        return self.blobs.get(bid)

    def fragment_hits(self, data: bytes) -> list[str]:
        if not self.fragments or len(data) > MAX_BLOB:
            return []
        return sorted({self.fragments[h] for h in map(fragment_hash, strings_of(data)) if h in self.fragments})


def commit_files(commit: str) -> list[tuple[str, str]]:
    """(path, blob id) of every file that the commit adds or changes (first parent for a merge)."""
    out = git("diff-tree", "--no-commit-id", "-r", "--root", "--diff-filter=AMCR", "-z", commit).decode("utf-8", "replace").split("\0")
    files, i = [], 0
    while i + 1 < len(out):
        meta, path = out[i], out[i + 1]
        if meta.startswith(":"):
            files.append((path, meta.split()[3]))
        i += 2
    return files


_BLOB_CACHE: dict[str, tuple[str, list[str]]] = {}


def blob_verdict(idx: Index, bid: str) -> tuple[str, list[str]]:
    """('blob', [group]) for a registered file, ('fragment', groups) for copied sentences, ('', []) otherwise; each blob is read once per run (a history repeats blobs thousands of times)."""
    if bid not in _BLOB_CACHE:
        g = idx.blob_hit(bid)
        if g:
            _BLOB_CACHE[bid] = ("blob", [g])
        else:
            groups = idx.fragment_hits(git("cat-file", "blob", bid, check=False)) if idx.fragments else []
            _BLOB_CACHE[bid] = ("fragment", groups) if groups else ("", [])
    return _BLOB_CACHE[bid]


def scan_commit(idx: Index, commit: str) -> list[dict]:
    hits = []
    for path, bid in commit_files(commit):
        if path in idx.allowed_paths:
            continue
        if idx.path_hit(path):
            hits.append({"commit": commit[:12], "path": path, "kind": "path", "group": ""})
            continue
        kind, groups = blob_verdict(idx, bid)
        hits.extend({"commit": commit[:12], "path": path, "kind": kind, "group": g} for g in groups)
    return hits


def check_range(base: str, head: str) -> list[dict]:
    idx = Index(load())
    if base in ("", ZERO):  # a new ref: only what the remote does not know yet
        commits = git("rev-list", "--reverse", head, "--not", "--remotes").decode().split()
    else:
        commits = git("rev-list", "--reverse", f"{base}..{head}").decode().split()
    return [h for c in commits for h in scan_commit(idx, c)]


def check_tree(rev: str = "HEAD") -> list[dict]:
    idx = Index(load())
    hits = []
    for line in git("ls-tree", "-r", "-z", rev).decode("utf-8", "replace").split("\0"):
        if not line:
            continue
        meta, path = line.split("\t", 1)
        bid = meta.split()[2]
        if path in idx.allowed_paths:
            continue
        if idx.path_hit(path):
            hits.append({"commit": rev, "path": path, "kind": "path", "group": ""})
        elif idx.blob_hit(bid):
            hits.append({"commit": rev, "path": path, "kind": "blob", "group": idx.blob_hit(bid)})
        elif idx.fragments:
            for g in idx.fragment_hits(git("cat-file", "blob", bid, check=False)):
                hits.append({"commit": rev, "path": path, "kind": "fragment", "group": g})
    return hits


def history() -> list[dict]:
    idx = Index(load())
    return [h for c in git("rev-list", "--all").decode().split() for h in scan_commit(idx, c)]


def report(hits: list[dict], what: str) -> int:
    if not hits:
        print(f"protect_guard: {what}: keine geschützten Daten gefunden.")
        return 0
    print(f"protect_guard: {what}: {len(hits)} Treffer – geschützte Abnahmedaten würden veröffentlicht bzw. sind versioniert:")
    for h in hits[:40]:
        print(f"  {h['commit']}  {h['kind']:8}  {h['path']}" + (f"  (Gruppe {h['group']})" if h["group"] else ""))
    if len(hits) > 40:
        print(f"  … und {len(hits) - 40} weitere")
    print("Es wird nichts veröffentlicht. Die Dateien aus dem Commit nehmen (neuer Commit davor, keine Historie umschreiben, solange nichts veröffentlicht ist: den lokalen Commit korrigieren).")
    return 1


def public_fragments() -> set[str]:
    """Sentence hashes of every tracked file (what is public already)."""
    out: set[str] = set()
    for line in git("ls-files", "-s", "-z").decode("utf-8", "replace").split("\0"):
        if line:
            meta, _ = line.split("\t", 1)
            out.update(map(fragment_hash, strings_of(git("cat-file", "blob", meta.split()[1], check=False))))
    return out


def register(group: str, cls: str, origin: str, files: list[Path], paths: list[str]) -> None:
    m = load()
    m.setdefault("path_patterns", DEFAULT_PATTERNS)
    g = m.setdefault("groups", {}).setdefault(group, {})
    g.update({"class": cls, "origin": origin})
    if cls == "sealed" or (cls == "independent" and files):
        blobs, frags = set(), set()
        for f in files:
            data = f.read_bytes()
            blobs.add(blob_id(data))
            frags.update(fragment_hash(s) for s in strings_of(data))
        public = public_fragments()
        overlap = frags & public  # a sentence that is already in a tracked file protects nothing and says: this group repeats published wording
        g["blob_ids"], g["fragments"], g["public_overlap"] = sorted(blobs), sorted(frags - overlap), len(overlap)
    else:
        g["paths"] = sorted(set(g.get("paths", [])) | set(paths))
    save(m)
    print(f"Gruppe {group}: Klasse {cls}, Herkunft {origin}, {len(g.get('blob_ids', []))} Dateien, {len(g.get('fragments', []))} Satzprüfsummen, davon {g.get('public_overlap', 0)} Sätze schon öffentlich (keine Texte im Register).")


CLASSES = {
    "independent": "vom separaten Qualitätsauditor geschrieben und verwaltet (nicht vom Entwicklungsausführer), von ihm nie gesehen, einmal je eingefrorener Konfiguration gelaufen: einzige Klasse, die eine Qualitätsaussage tragen darf. Der Auditor trägt nur Prüfsummen ein (`register --class independent <Datei>`), der Wächter blockiert diese Daten dann in diesem Repository (derzeit KEINE Gruppe)",
    "sealed": "wartet auf das Einfrieren; darf nicht versioniert oder veröffentlicht werden (dieser Wächter); Herkunft `developer` = vom Entwicklungsausführer geschrieben, damit NICHT unabhängig",
    "regression": "veröffentlicht oder verbraucht (A–F zum Beheben benutzt, G–I in 0709cc4 veröffentlicht): nur Regression, nie eine unabhängige Qualitätsaussage",
}


def independence(case_ids: list[str]) -> dict:
    """How many of the cases of a run stand on independent data (the group is the letter before the dash of the case id). Used by the evaluation so that a number is never read as acceptance."""
    m = load().get("groups", {})
    classes = {g: i.get("class", "regression") for g, i in m.items()}
    count: dict[str, int] = {}
    for cid in case_ids:
        cls = classes.get(cid.split("-")[0], "regression")
        count[cls] = count.get(cls, 0) + 1
    return {"independent": count.get("independent", 0), "of": len(case_ids), "by_class": dict(sorted(count.items()))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("--group", required=True)
    r.add_argument("--class", dest="cls", choices=["sealed", "regression", "independent"], required=True)
    r.add_argument("--origin", default="", help="who wrote it: developer, auditor, human, external")
    r.add_argument("--path", action="append", default=[], help="regression and independent classes: the tracked paths that are allowed")
    r.add_argument("files", nargs="*", type=Path)
    c = sub.add_parser("check-range")
    c.add_argument("base")
    c.add_argument("head")
    sub.add_parser("pre-push")
    t = sub.add_parser("check-tree")
    t.add_argument("rev", nargs="?", default="HEAD")
    sub.add_parser("history")
    sub.add_parser("classes")
    a = p.parse_args(argv)
    if a.cmd == "register":
        register(a.group, a.cls, a.origin, a.files, a.path)
        return 0
    if a.cmd == "check-range":
        return report(check_range(a.base, a.head), f"{a.base[:12]}..{a.head[:12]}")
    if a.cmd == "pre-push":
        bad = 0
        for line in sys.stdin.read().splitlines():
            parts = line.split()
            if len(parts) == 4 and parts[1] != ZERO:  # a deletion (local sha 0) publishes nothing
                bad |= report(check_range(parts[3], parts[1]), parts[2])
        return bad
    if a.cmd == "check-tree":
        return report(check_tree(a.rev), f"Baum {a.rev}")
    if a.cmd == "history":
        hits = history()
        report(hits, "Historie")
        return 0  # a report: what is already versioned is never rewritten
    if a.cmd == "classes":
        for k, v in CLASSES.items():
            print(f"{k:12} {v}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
