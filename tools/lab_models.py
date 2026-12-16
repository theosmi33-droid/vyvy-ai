#!/usr/bin/env python3
"""Stellt die eingefrorene Modelldatei eines Betriebsprofils aus dem PRIVATEN Archiv wieder her (nur lesend), für das Cloud-Labor.

Der Codespace bekommt über `.devcontainer/devcontainer.json` (customizations.codespaces.repositories) lesenden Zugriff (Contents: read) auf genau ein Archiv-Repository desselben Eigentümers; die Berechtigung
bestätigt die Person beim Anlegen des Codespaces. Kein Personal Access Token, kein Schreibzugriff, keine öffentliche Datei. Ablauf (Format des Arbeitsablaufs private-archive.yml): Manifest, Prüfsummenliste
und Teileliste laden, den Eintrag des Betriebsprofils über dessen SHA-256 finden, nur dessen Teile (je unter 2 GiB) laden, jeden Teil gegen SHA256SUMS prüfen, in einem Zug zusammensetzen (der Teil wird
danach gelöscht), die ganze Datei gegen Größe und SHA-256 des Betriebsprofils prüfen; eine abweichende Datei wird gelöscht.

    python tools/lab_models.py restore --profile edge-4gb/main/gemma-4-e2b-q40-ple-q3 --dest ~/lab-models [--repo theosmi33-droid/vyvy-archive] [--tag <Tag>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEFAULT_REPO = "theosmi33-droid/vyvy-archive"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def gh_run(args: list[str]) -> str:
    p = subprocess.run(["gh", *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("gh " + " ".join(args[:3]) + " fehlgeschlagen: " + (p.stderr.strip().splitlines() or ["?"])[-1][:200] + "\nIst der lesende Zugriff auf das Archiv bestätigt? (Codespace anlegen und die angezeigte Berechtigung bestätigen.)")
    return p.stdout


def api_run(args: list[str]) -> str:
    """The two `gh` commands this module needs (`release list`, `release download`), over the REST API with the token of the environment (GITHUB_TOKEN of the codespace) and the standard library only: the image of the
    codespace has no `gh` (found 16.12.2026 in the first real codespace). Same arguments, same result as `gh`. A redirect to the storage host is followed WITHOUT the token."""
    import fnmatch
    import os
    import urllib.error
    import urllib.request

    base = os.environ.get("VYVY_API_BASE", "https://api.github.com")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    repo = args[args.index("--repo") + 1]
    head = {"Accept": "application/vnd.github+json", "User-Agent": "vyvy-lab", **({"Authorization": f"Bearer {token}"} if token else {})}

    def get(url: str, headers: dict) -> bytes:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise SystemExit(f"GitHub antwortet mit {e.code} auf {url.split('?')[0].replace(base, '')}: " + ("keine Leseberechtigung auf das Archiv oder es gibt es nicht" if e.code in (401, 403, 404) else "Fehler")) from e

    if args[:2] == ["release", "list"]:
        return json.dumps([{"tagName": r["tag_name"]} for r in json.loads(get(f"{base}/repos/{repo}/releases?per_page=30", head))])
    tag, dest = args[2], Path(args[args.index("--dir") + 1])
    pats = [args[i + 1] for i, a in enumerate(args) if a == "--pattern"]
    rel = json.loads(get(f"{base}/repos/{repo}/releases/tags/{tag}", head))
    for a in rel.get("assets", []):
        if not any(fnmatch.fnmatch(a["name"], p) for p in pats):
            continue
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *x, **k):
                return None

        req = urllib.request.Request(f"{base}/repos/{repo}/releases/assets/{a['id']}", headers={**head, "Accept": "application/octet-stream"})
        try:
            urllib.request.build_opener(NoRedirect).open(req, timeout=120)
            url = ""
        except urllib.error.HTTPError as e:
            url = e.headers.get("Location", "") if e.code in (301, 302, 303, 307, 308) else ""
            if not url:
                raise SystemExit(f"Download von {a['name']} fehlgeschlagen ({e.code})") from e
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "vyvy-lab"}), timeout=600) as r, open(dest / a["name"], "wb") as f:
            shutil.copyfileobj(r, f, 1 << 22)
    return ""


def restore(profile_id: str, dest: Path, repo: str = DEFAULT_REPO, tag: str = "", run=None) -> Path:
    run = run or (gh_run if shutil.which("gh") else api_run)
    from vyvy_core import runtime_launcher as rl

    m = rl.load_profile(profile_id)["model"]
    out = dest / m["file"]
    dest.mkdir(parents=True, exist_ok=True)
    if out.is_file() and out.stat().st_size == m["bytes"] and sha256(out) == m["sha256"]:
        print(f"{out.name}: schon vorhanden und geprüft")
        return out
    if not tag:  # the archive has several releases (own files, official files): the one whose manifest holds the file of the profile is taken
        tags = [t["tagName"] for t in json.loads(run(["release", "list", "--repo", repo, "--limit", "20", "--json", "tagName"])) if t["tagName"].startswith("archiv-")]
        if not tags:
            raise SystemExit(f"Kein Archiv-Release in {repo} gefunden")
        last = ""
        for t in tags:
            try:
                return restore(profile_id, dest, repo, t, run)
            except SystemExit as e:
                if "enthält keine Datei" not in str(e):
                    raise
                last = str(e)
        raise SystemExit(f"Keines der Releases {', '.join(tags)} enthält die Datei des Profils {profile_id}")
    work = dest / ".teile"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    try:
        run(["release", "download", tag, "--repo", repo, "--dir", str(work), "--pattern", "ARCHIVE_MANIFEST.json", "--pattern", "SHA256SUMS.txt", "--pattern", "PARTS.txt"])
        man = json.loads((work / "ARCHIVE_MANIFEST.json").read_text(encoding="utf-8"))
        entry = next((e for e in man["entries"] if e.get("kind") == "model" and e.get("sha256") == m["sha256"]), None)
        if entry is None:
            raise SystemExit(f"Das Archiv {repo}@{tag} enthält keine Datei mit der Prüfsumme des Profils {profile_id}")
        name = entry["path"].replace("/", "+++")
        sums = {ln.split()[1].lstrip("*"): ln.split()[0] for ln in (work / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines() if len(ln.split()) == 2}
        split = name in ((work / "PARTS.txt").read_text(encoding="utf-8").split() if (work / "PARTS.txt").is_file() else [])
        parts = sorted(k for k in sums if k.startswith(name + ".part-")) if split else [name]
        if not parts or any(p not in sums for p in parts):
            raise SystemExit("Teileliste und Prüfsummen des Archivs passen nicht zusammen")
        tmp = dest / (m["file"] + ".teil")
        with open(tmp, "wb") as target:
            for p in parts:
                run(["release", "download", tag, "--repo", repo, "--dir", str(work), "--pattern", p])
                f = work / p
                if sha256(f) != sums[p]:
                    raise SystemExit(f"Teil {p}: Prüfsumme weicht vom Archiv ab")
                with open(f, "rb") as src:
                    shutil.copyfileobj(src, target, 1 << 22)
                f.unlink()  # the part is not needed any more: the disk of a codespace is small
        if tmp.stat().st_size != m["bytes"] or sha256(tmp) != m["sha256"]:
            tmp.unlink(missing_ok=True)
            raise SystemExit("Die zusammengesetzte Datei hat nicht Größe und SHA-256 des Betriebsprofils; gelöscht")
        tmp.replace(out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        (dest / (m["file"] + ".teil")).unlink(missing_ok=True)
    print(f"{out.name}: wiederhergestellt und gegen das Betriebsprofil geprüft ({m['bytes']} Bytes, {m['sha256'][:16]}…)")
    return out


OFFICIAL = {  # the official Gemma files of the comparison mode C (Apache-2.0, public, fixed revisions of research/provenance)
    "edge": ("google/gemma-4-E2B-it-qat-q4_0-gguf", "675cff42a74c774d6cb76f76d8eacb49b48c9b93", "gemma-4-E2B_q4_0-it.gguf"),
    "professional": ("google/gemma-4-E4B-it-qat-q4_0-gguf", "4b4a2c1d584be7264f87aac328a1bc739ce81b6c", "gemma-4-E4B_q4_0-it.gguf"),
}


def official(klass: str, dest: Path) -> Path:
    repo, rev, file = OFFICIAL[klass]
    if not (dest / file).is_file():
        subprocess.run([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", repo, "--revision", rev, "--pattern", file, "--out", str(dest), "--max-bytes", "6000000000", "--verify-sha", "--workers", "1"], check=True, stdout=subprocess.DEVNULL)
    return dest / file


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("restore")
    r.add_argument("--profile", required=True)
    r.add_argument("--dest", type=Path, required=True)
    r.add_argument("--repo", default=DEFAULT_REPO)
    r.add_argument("--tag", default="")
    o = sub.add_parser("official")
    o.add_argument("--class", dest="klass", choices=sorted(OFFICIAL), required=True)
    o.add_argument("--dest", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "official":
        print(official(a.klass, a.dest.expanduser()))
        return 0
    restore(a.profile, a.dest.expanduser(), a.repo, a.tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
