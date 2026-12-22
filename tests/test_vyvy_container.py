"""Das Abbild des Dienstes (tools/service), sein Einstieg und die Netzprüfung: feste Stände stimmen mit den Plänen überein, keine Gewichte und kein Fremdcode im Abbild, nicht als Root, Gesundheitsprüfung,
und der Prüfhaken zählt genau die Verbindungsversuche nach außen. Nachweisstand: statisch und auf Prozessebene; den Bau und den Lauf mit echtem Modell ohne Netz zeigt der Arbeitsablauf service-check.yml."""

import json
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT / "tools" / "service"))
sys.path.insert(0, str(ROOT))
import entry  # noqa: E402
import live  # noqa: E402

DOCKERFILE = (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8")
FLUSS = (ROOT / ".github" / "workflows" / "service-check.yml").read_text(encoding="utf-8")


def test_der_serverstand_im_abbild_ist_der_des_plans():
    cfg = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
    assert re.search(rf"^ARG LLAMA_COMMIT={cfg['server']['commit']}$", DOCKERFILE, re.M)
    assert "git rev-parse HEAD" in DOCKERFILE and "ggml-org/llama.cpp" in DOCKERFILE and "-DLLAMA_CURL=OFF" in DOCKERFILE


def test_das_abbild_traegt_keine_gewichte_laeuft_nicht_als_root_und_prueft_die_gesundheit():
    assert not re.search(r"^(COPY|ADD)\b.*\.gguf", DOCKERFILE, re.M) and not re.search(r"^COPY .*modell", DOCKERFILE, re.M)
    assert re.search(r"^USER vyvy$", DOCKERFILE.split("# Nur für die Prüfung")[0], re.M) and "useradd --uid 10001" in DOCKERFILE
    assert "HEALTHCHECK" in DOCKERFILE and "/health" in DOCKERFILE and "--start-period=" in DOCKERFILE
    assert not re.search(r"curl[^\n]*\|\s*(ba)?sh|wget[^\n]*\|\s*(ba)?sh|--privileged|latest", DOCKERFILE)
    ausgeliefert = DOCKERFILE.split("# Nur für die Prüfung")[0]
    assert "pytest" not in ausgeliefert and "COPY tests" not in ausgeliefert, "Prüfwerkzeug nur in der Prüfstufe"


def test_die_pins_des_abbilds_sind_die_der_anforderungen_ohne_laufzeit_und_ladewerkzeug():
    assert "grep '==' /tmp/requirements.txt" in DOCKERFILE and "llama-cpp-python|huggingface_hub" in DOCKERFILE
    assert live.NICHT_NOETIG == {"llama-cpp-python", "huggingface_hub"}


def test_der_arbeitsablauf_startet_ohne_netz_schreibgeschuetzt_und_prueft_kanari_netz_und_ende():
    for muss in ("--network none", "--read-only", "--tmpfs /dev/shm/vyvy-slots", "tests/test_vyvy_vertrag.py", "VYVY_NETZPROTOKOLL", "['lo']", "docker stop", "ExitCode", "hf_fetch_pinned.py", "--verify-sha"):
        assert muss in FLUSS, muss
    assert "secrets." not in FLUSS and "workflow_dispatch" in FLUSS and "runs-on: ubuntu-latest" in FLUSS


def test_serverbinary_und_modellordner_lassen_sich_ueberschreiben_standard_ist_das_geprueft_release_dann_der_eigene_bau(monkeypatch, tmp_path):
    """Seit 20.12.2026 (Nutzerauftrag, Codespace ohne 45-Minuten-Bau): ohne Vorgabe gilt das geprüfte Release; nur wenn es fehlt und ein eigener Bau da ist, dieser."""
    monkeypatch.delenv("VYVY_SERVER_BIN", raising=False)
    monkeypatch.delenv("VYVY_MODELL_ORDNER", raising=False)
    monkeypatch.setattr(live, "HOME", tmp_path / "leer")
    assert live.server_pfad() == live.binaer_pfad() == live.HOME / "llama-bin" / live.CFG["server"]["binaer"]["release"] / live.CFG["server"]["binaer"]["wurzel"] / "llama-server"
    live.gebaut_pfad().parent.mkdir(parents=True)
    live.gebaut_pfad().write_bytes(b"")
    assert live.server_pfad() == live.gebaut_pfad() == live.HOME / "llama.cpp" / "build" / "bin" / "llama-server"
    live.binaer_pfad().parent.mkdir(parents=True)
    live.binaer_pfad().write_bytes(b"")
    assert live.server_pfad() == live.binaer_pfad()
    assert live.modell_pfad() == live.HOME / "modelle" / live.CFG["modell"]["datei"]
    monkeypatch.setenv("VYVY_SERVER_BIN", "/opt/llama/llama-server")
    monkeypatch.setenv("VYVY_MODELL_ORDNER", str(tmp_path))
    assert live.server_pfad() == Path("/opt/llama/llama-server") and live.modell_pfad() == tmp_path / live.CFG["modell"]["datei"]


def test_der_einstieg_bleibt_bis_zum_ende_und_meldet_einen_gestorbenen_prozess(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    lebende = {"dienst.pid": True, "modell.pid": True}
    monkeypatch.setattr(live, "lebt", lambda p: lebende[Path(p).name])
    ende = threading.Event()
    threading.Timer(0.3, ende.set).start()
    assert entry.halten(ende, pruefe_alle_s=0.05) == 0
    lebende["modell.pid"] = False
    assert entry.halten(threading.Event(), pruefe_alle_s=0.05) == 1
    lebende.update({"modell.pid": True, "dienst.pid": False})
    assert entry.halten(threading.Event(), pruefe_alle_s=0.05) == 1


def test_der_einstieg_beendet_beim_scheitern_des_starts_beide_und_gibt_den_code_weiter(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(live, "start", lambda: 2)
    monkeypatch.setattr(live, "stop", lambda: aufrufe.append("stop") or 0)
    assert entry.main() == 2 and aufrufe == ["stop"]


def _lauf_mit_haken(tmp_path, code: str) -> tuple[list[str], subprocess.CompletedProcess]:
    protokoll = tmp_path / "netz.log"
    env = {"PYTHONPATH": str(ROOT / "tools" / "service" / "netz"), "VYVY_NETZPROTOKOLL": str(protokoll), "PATH": "/usr/bin:/bin"}
    p = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    return (protokoll.read_text().splitlines() if protokoll.exists() else []), p


def test_der_pruefhaken_zaehlt_fremde_ziele_und_laesst_loopback_und_unix_aus(tmp_path):
    code = """
import socket, threading
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
threading.Thread(target=lambda: srv.accept(), daemon=True).start()
socket.create_connection(("127.0.0.1", port), timeout=2).close()
socket.getaddrinfo("localhost", port)
u = socket.socket(socket.AF_UNIX)
try:
    u.connect("/nicht/da")
except OSError:
    pass
for ziel in (("192.0.2.1", 9), ("2001:db8::1", 9)):
    try:
        socket.create_connection(ziel, timeout=0.2)
    except OSError:
        pass
try:
    socket.getaddrinfo("fremd.example.invalid", 80)
except OSError:
    pass
"""
    zeilen, p = _lauf_mit_haken(tmp_path, code)
    assert p.returncode == 0, p.stderr
    ziele = " ".join(zeilen)
    assert "192.0.2.1" in ziele and "2001:db8::1" in ziele and "fremd.example.invalid" in ziele
    assert "127.0.0.1" not in ziele and "localhost" not in ziele and "/nicht/da" not in ziele


def test_der_pruefhaken_schweigt_bei_reinem_loopback_verkehr_und_ohne_schalter(tmp_path):
    ruhig = "import socket\ns = socket.socket(); s.bind(('127.0.0.1', 0)); s.close()\nsocket.getaddrinfo('127.0.0.1', 80)\n"
    zeilen, p = _lauf_mit_haken(tmp_path, ruhig)
    assert p.returncode == 0 and zeilen == []
    ohne = subprocess.run([sys.executable, "-c", "import socket; print('ok')"], env={"PYTHONPATH": str(ROOT / "tools" / "service" / "netz"), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=60)
    assert ohne.stdout.strip() == "ok" and not (tmp_path / "netz.log").exists()


def test_die_repository_karte_nennt_den_neuen_arbeitsablauf_und_den_ordner():
    karte = (ROOT / "docs" / "REPO_MAP.md").read_text(encoding="utf-8")
    assert "`service-check.yml`" in karte and "tools/service" in karte


@pytest.mark.parametrize("datei", ["Dockerfile", "entry.py", "netz/sitecustomize.py"])
def test_die_dateien_des_dienstabbilds_sind_da(datei):
    assert (ROOT / "tools" / "service" / datei).is_file()


def test_vulkan_ist_ein_eigenes_ziel_und_der_standard_bleibt_ohne_grafik():
    stufen = {m.group(2): (m.group(1), t) for t in re.split(r"(?m)^(?=FROM )", DOCKERFILE)[1:] if (m := re.match(r"FROM (\S+) AS (\S+)", t))}
    assert list(stufen)[-1] == "auslieferung" and stufen["auslieferung"][0] == "dienst", "ein Bau ohne --target liefert den Dienst"
    for name in ("quelle", "bau", "dienst"):
        assert not re.search(r"vulkan|mesa", stufen[name][1].split("# Nur für")[0], re.I), name
    bau, dienst = stufen["bau_vulkan"][1], stufen["dienst_vulkan"][1]
    assert stufen["bau_vulkan"][0] == "bau" and "-DGGML_VULKAN=ON" in bau and "libggml-vulkan.so /opt/llama/" in dienst, "derselbe Server, nur eine Bibliothek mehr"
    anweisungen = "\n".join(z for z in dienst.splitlines() if not z.startswith("#"))
    assert "mesa-vulkan-drivers" not in anweisungen and not re.search(r"libelf\d|libllvm", anweisungen), "LI-03: nur der Intel-Treiber, ohne libelf (LGPL) und LLVM"
    assert "grep -E 'not found|libelf|LLVM'" in dienst and dienst.rstrip().split("USER ")[-1].startswith("vyvy")
