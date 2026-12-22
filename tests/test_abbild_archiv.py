"""tools/abbild_archiv.py: das geprüfte Abbild des Dienstes als Archiv mit seinen Kennungen. Ohne Docker geprüft (kleines Archiv, nachgestellte Befehle); am echten Docker läuft es in service-check.yml."""

import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import abbild_archiv as A  # noqa: E402

FLUSS = (ROOT / ".github" / "workflows" / "service-check.yml").read_text(encoding="utf-8")
KONFIG, MANIFEST = "c" * 64, "d" * 64
BASIS = "docker.io/library/ubuntu:24.04@sha256:" + "b" * 64


def _archiv(ziel: Path) -> None:
    with tarfile.open(ziel, "w") as t:
        for name, inhalt in (("index.json", {"manifests": [{"digest": f"sha256:{MANIFEST}"}]}), ("manifest.json", [{"Config": f"blobs/sha256/{KONFIG}", "RepoTags": ["vyvy-dienst:latest"]}])):
            roh = json.dumps(inhalt).encode()
            info = tarfile.TarInfo(name)
            info.size = len(roh)
            t.addfile(info, io.BytesIO(roh))


@pytest.fixture
def docker(monkeypatch):
    stand = {"Id": f"sha256:{MANIFEST}", "Architecture": "arm64", "Os": "linux", "Size": 195_584_469, "aufrufe": []}

    def nachgestellt(*args):
        stand["aufrufe"].append(args)
        if args[:2] == ("image", "inspect"):
            return json.dumps([{k: stand[k] for k in ("Id", "Architecture", "Os", "Size")}])
        if args[0] == "save":
            _archiv(Path(args[args.index("-o") + 1]))
        return ""

    monkeypatch.setattr(A, "docker", nachgestellt)
    return stand


def test_das_archiv_nennt_kennung_pruefsumme_commit_architektur_serverstand_und_basis(docker, tmp_path, capsys):
    protokoll = tmp_path / "bau.txt"
    protokoll.write_text(f"#5 [quelle 1/4] FROM {BASIS}\n#6 [dienst  1/13] FROM {BASIS}\n", encoding="utf-8")
    assert A.main(["sichern", "vyvy-dienst", str(tmp_path / "abbild"), "--bauprotokoll", str(protokoll)]) == 0
    d = json.loads((tmp_path / "abbild" / "abbild.json").read_text(encoding="utf-8"))
    archiv = tmp_path / "abbild" / d["archiv"]
    assert d["archiv"] == "vyvy-dienst-arm64.tar" and d["archiv_sha256"] == hashlib.sha256(archiv.read_bytes()).hexdigest() and d["archiv_bytes"] == archiv.stat().st_size
    assert d["kennung"] == f"sha256:{MANIFEST}" and d["konfiguration"] == f"sha256:{KONFIG}" and d["manifest"] == f"sha256:{MANIFEST}" and d["groesse_bytes"] == 195_584_469 and d["architektur"] == "linux/arm64"
    assert re.fullmatch(r"[0-9a-f]{40}", d["commit"]) and d["basisabbild"] == [BASIS]
    server = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))["server"]
    assert d["modellserver"] == {"repo": "ggml-org/llama.cpp", "commit": server["commit"]}
    assert "Neubau" in d["hinweis"]
    aus = capsys.readouterr().out
    assert d["archiv_sha256"] in aus and d["kennung"] in aus


def test_ohne_digest_im_bauprotokoll_bleibt_die_basis_offen_statt_geraten(docker, tmp_path):
    A.sichern("vyvy-dienst", tmp_path, [])
    assert json.loads((tmp_path / "abbild.json").read_text(encoding="utf-8"))["basisabbild"] == []


def test_geladen_wird_nur_das_unveraenderte_archiv(docker, tmp_path):
    A.sichern("vyvy-dienst", tmp_path, [])
    A.laden(tmp_path)
    assert ("load", "-i", str(tmp_path / "vyvy-dienst-arm64.tar")) in docker["aufrufe"]
    docker["aufrufe"].clear()
    with (tmp_path / "vyvy-dienst-arm64.tar").open("ab") as f:
        f.write(b"x")
    with pytest.raises(SystemExit) as e:
        A.laden(tmp_path)
    assert "SHA-256" in str(e.value) and not docker["aufrufe"], "ein verändertes Archiv kommt gar nicht erst zu Docker"


def test_ein_docker_mit_anderem_speicher_nennt_eine_andere_kennung_desselben_archivs(docker, tmp_path):
    """Der klassische Speicher von Docker nennt als Kennung die Konfiguration, der von containerd das Manifest; beide stehen im Archiv. Jede andere Kennung ist ein anderes Abbild."""
    A.sichern("vyvy-dienst", tmp_path, [])
    docker["Id"] = f"sha256:{KONFIG}"
    A.laden(tmp_path)
    docker["Id"] = "sha256:" + "e" * 64
    with pytest.raises(SystemExit) as e:
        A.laden(tmp_path)
    assert "anderes Abbild" in str(e.value)


def _auftrag(name: str) -> str:
    return re.split(r"(?m)^  \w+:$", FLUSS.split(f"\n  {name}:\n", 1)[1])[0]


def test_beide_architekturen_uebergeben_genau_das_gepruefte_archiv_fuer_neunzig_tage():
    for auftrag, arch, runner in (("dienst", "amd64", "ubuntu-latest"), ("arm64", "arm64", "ubuntu-24.04-arm")):
        t = _auftrag(auftrag)
        assert f"runs-on: {runner}\n" in t
        hochladen = t.split("actions/upload-artifact@", 1)[1]
        assert f"name: vyvy-dienst-{arch}\n" in hochladen and "retention-days: 90" in hochladen and "path: ${{ runner.temp }}/abbild\n" in hochladen and "if-no-files-found: error" in hochladen
        # erst sichern, dann das Abbild wegwerfen und aus dem Archiv laden, dann prüfen, zuletzt hochladen (ohne grüne Prüfung kein Archiv)
        reihe = [t.index(s) for s in ("abbild_archiv.py sichern vyvy-dienst", "docker image rm vyvy-dienst\n", "abbild_archiv.py laden", "docker run -d --name vyvy --network none --read-only", "tools/live/smoke.py", "actions/upload-artifact@")]
        assert reihe == sorted(reihe), auftrag
        assert "if: always()" not in t
        assert "keine Gewichte im Abbild" in t and t.index("keine Gewichte im Abbild") < reihe[0]
    assert "docker push" not in FLUSS and "docker login" not in FLUSS and "packages:" not in FLUSS and "permissions:\n  contents: read\n" in FLUSS
    assert "ein Neubau ergibt eine andere Kennung" in FLUSS.split("\non:\n", 1)[0]


def test_arm64_belegt_prozessor_modellserver_und_texterkennung():
    t = _auftrag("arm64")
    assert "--entrypoint uname" in t and "grep -qx aarch64" in t and "--entrypoint /opt/llama/llama-server" in t and "--list-langs" in t and "grep -qx deu" in t
    assert "VYVY_PROFIL=referenz" in t and "--verify-sha" in t and "State.Health.Status" in t
