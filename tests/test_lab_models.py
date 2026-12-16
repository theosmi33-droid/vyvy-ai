"""Wiederherstellung der eingefrorenen Datei aus dem privaten Archiv: Teile prüfen, zusammensetzen, gegen das Profil prüfen, Teile löschen; falsche Dateien werden nicht übernommen."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import lab_models as M  # noqa: E402
from vyvy_core import runtime_launcher as rl  # noqa: E402

DATA = bytes(range(256)) * 400  # 102 400 bytes
PROFILE = {"model": {"file": "q40-ple-q3.gguf", "bytes": len(DATA), "sha256": hashlib.sha256(DATA).hexdigest()}}


def make_release(tmp_path, parts=3, corrupt=False, wrong_entry=False):
    rel = tmp_path / "release"
    rel.mkdir(parents=True)
    name = "artifact-1+++q40-ple-q3.gguf"
    size = -(-len(DATA) // parts)
    files = {}
    for i in range(parts):
        files[f"{name}.part-{i:02d}"] = DATA[i * size:(i + 1) * size]
    if corrupt:
        files[f"{name}.part-01"] = b"x" + files[f"{name}.part-01"][1:]
    sums = {k: hashlib.sha256(v).hexdigest() for k, v in (files | ({f"{name}.part-01": DATA[size:2 * size]} if corrupt else {})).items()}
    for k, v in files.items():
        (rel / k).write_bytes(v)
    (rel / "SHA256SUMS.txt").write_text("".join(f"{h}  {k}\n" for k, h in sums.items()))
    (rel / "PARTS.txt").write_text(name + "\n")
    (rel / "ARCHIVE_MANIFEST.json").write_text(json.dumps({"entries": [{"kind": "model", "path": "artifact-1/q40-ple-q3.gguf", "sha256": "0" * 64 if wrong_entry else PROFILE["model"]["sha256"]}]}))
    return rel


def fake_gh(rel):
    calls = []

    def run(args):
        calls.append(args)
        if args[:2] == ["release", "list"]:
            return json.dumps([{"tagName": "andere"}, {"tagName": "archiv-2026-12-14"}])
        pats = [args[i + 1] for i, a in enumerate(args) if a == "--pattern"]
        d = Path(args[args.index("--dir") + 1])
        for f in rel.iterdir():
            if any(f.name == p for p in pats):
                (d / f.name).write_bytes(f.read_bytes())
        return ""

    return run, calls


def test_the_file_is_reassembled_from_parts_checked_and_the_parts_are_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(rl, "load_profile", lambda pid: PROFILE)
    run, calls = fake_gh(make_release(tmp_path))
    out = M.restore("x", tmp_path / "models", run=run)
    assert out.read_bytes() == DATA and not (tmp_path / "models" / ".teile").exists() and not list((tmp_path / "models").glob("*.teil"))
    assert calls[0][:2] == ["release", "list"] and all(a[:2] in (["release", "list"], ["release", "download"]) for a in calls)  # read only
    n = len(calls)
    assert M.restore("x", tmp_path / "models", run=run) == out and len(calls) == n  # a second call finds the verified file and downloads nothing


def test_a_corrupt_part_or_a_wrong_archive_entry_leaves_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(rl, "load_profile", lambda pid: PROFILE)
    with pytest.raises(SystemExit, match="Teil"):
        M.restore("x", tmp_path / "a", tag="t", run=fake_gh(make_release(tmp_path / "r1", corrupt=True))[0])
    assert not (tmp_path / "a" / "q40-ple-q3.gguf").exists() and not (tmp_path / "a" / ".teile").exists()
    with pytest.raises(SystemExit, match="keine Datei mit der Prüfsumme"):
        M.restore("x", tmp_path / "b", tag="t", run=fake_gh(make_release(tmp_path / "r2", wrong_entry=True))[0])
    assert not (tmp_path / "b" / "q40-ple-q3.gguf").exists()


def test_the_api_route_without_gh_lists_and_downloads_assets_and_drops_the_token_on_the_storage_redirect(tmp_path, monkeypatch):
    """Befund erster echter Codespace 16.12.2026: `gh: command not found`, deshalb fehlten die Modelldateien. Ohne gh über die REST-Schnittstelle, der Token geht nie an den Speicherhost."""
    import http.server
    import threading

    seen = {"storage_auth": None}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith("/repos/o/r/releases?"):
                body = json.dumps([{"tag_name": "archiv-1"}]).encode()
            elif self.path == "/repos/o/r/releases/tags/archiv-1":
                body = json.dumps({"assets": [{"name": "a.txt", "id": 7}, {"name": "b.txt", "id": 8}]}).encode()
            elif self.path == "/repos/o/r/releases/assets/7":
                assert self.headers.get("Authorization") == "Bearer tok"
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_address[1]}/blob/a")
                self.end_headers()
                return
            elif self.path == "/blob/a":
                seen["storage_auth"] = self.headers.get("Authorization")
                body = b"inhalt"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("VYVY_API_BASE", f"http://127.0.0.1:{srv.server_address[1]}")
    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    try:
        assert json.loads(M.api_run(["release", "list", "--repo", "o/r", "--limit", "20", "--json", "tagName"])) == [{"tagName": "archiv-1"}]
        M.api_run(["release", "download", "archiv-1", "--repo", "o/r", "--dir", str(tmp_path), "--pattern", "a.txt"])
        assert (tmp_path / "a.txt").read_bytes() == b"inhalt" and not (tmp_path / "b.txt").exists() and seen["storage_auth"] is None
        with pytest.raises(SystemExit, match="Leseberechtigung"):
            M.api_run(["release", "list", "--repo", "o/missing", "--limit", "1"])
    finally:
        srv.shutdown()


def test_the_release_that_holds_the_file_is_found_among_several_archive_releases(tmp_path, monkeypatch):
    """Befund erster echter Codespace: das erste Release („…-offiziell“) enthielt nur die offiziellen Dateien."""
    monkeypatch.setattr(rl, "load_profile", lambda pid: PROFILE)
    rel = make_release(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "ARCHIVE_MANIFEST.json").write_text(json.dumps({"entries": []}))
    (empty / "SHA256SUMS.txt").write_text("")
    (empty / "PARTS.txt").write_text("")

    def run(args):
        if args[:2] == ["release", "list"]:
            return json.dumps([{"tagName": "archiv-offiziell"}, {"tagName": "archiv-eigene"}])
        src = rel if args[2] == "archiv-eigene" else empty
        d = Path(args[args.index("--dir") + 1])
        pats = [args[i + 1] for i, a in enumerate(args) if a == "--pattern"]
        for f in src.iterdir():
            if f.name in pats:
                (d / f.name).write_bytes(f.read_bytes())
        return ""

    assert M.restore("x", tmp_path / "m", run=run).read_bytes() == DATA
