"""Der Live-Start (tools/live, core/live_start.json, .devcontainer/live): die festen Stände stimmen mit den Plänen überein, der Serverbefehl trägt die Pflicht-Flags, und der Rauchtest läuft gegen den echten
Dienst auf echten Sockets (Ersatz-Modellserver). Nachweisstand: Attrappe; Bau des Modellservers, Download und Tempo auf der Codespace-Maschine sind nicht gemessen."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT))
import live  # noqa: E402
import smoke  # noqa: E402

from tests.test_vyvy_dienst import Modell, starte  # noqa: E402

CFG = live.CFG


def test_modell_und_server_sind_dieselben_wie_in_den_plaenen():
    prov = json.loads((ROOT / "research" / "provenance" / "qwen3.5-4b-gguf-unsloth.json").read_text(encoding="utf-8"))
    datei = next(f for f in prov["files"] if f["path"] == CFG["modell"]["datei"])
    assert (datei["bytes"], datei["sha256"]) == (CFG["modell"]["bytes"], CFG["modell"]["sha256"])
    pack = json.loads((ROOT / "core" / "model_packs.json").read_text(encoding="utf-8"))["packs"][CFG["modell"]["paket"]]
    assert pack["revision"] == CFG["modell"]["revision"] and pack["repo"] == CFG["modell"]["repo"] and pack["license"] == "Apache-2.0" == CFG["modell"]["lizenz"]
    plan = json.loads((ROOT / "research" / "gpu_messtag_plan.json").read_text(encoding="utf-8"))
    assert plan["server"]["commit"] == CFG["server"]["commit"] and plan["server"]["repo"] == CFG["server"]["repo"]
    assert len(CFG["server"]["commit"]) == 40 and len(CFG["modell"]["revision"]) == 40


def test_der_serverbefehl_hoert_nur_auf_loopback_traegt_die_pflicht_flags_und_legt_die_slots_in_den_arbeitsspeicher(monkeypatch):
    monkeypatch.setattr(live, "_hat_dev_shm", lambda: True)  # Linux; ohne /dev/shm (macOS) gilt der private Ordner, siehe tests/test_vyvy_alltag.py
    argv = live.server_befehl("llama-server", "m.gguf", True, 4)
    w = " ".join(argv)
    assert "--host 127.0.0.1" in w and "--cache-ram 0" in w and "--no-cache-idle-slots" in w and "--slot-save-path /dev/shm/" in w and "--jinja" in w and "--reasoning off" in w
    assert f"-b {CFG['batch']} -ub {CFG['batch']}" in w and CFG["batch"] <= 256, "kleiner Stapel: ein Abbruch greift zwischen zwei Stapeln"
    assert f"-np {CFG['slots']}" in w and f"-c {CFG['slots'] * CFG['kontext_je_slot']}" in w
    assert "--reasoning" not in " ".join(live.server_befehl("llama-server", "m.gguf", False, 4))


def test_eine_modelldatei_mit_falscher_pruefsumme_oder_groesse_wird_nicht_gestartet(tmp_path, monkeypatch):
    p = tmp_path / "x.gguf"
    p.write_bytes(b"nicht das Modell")
    assert live.modell_ok(p) is False
    monkeypatch.setitem(live.CFG["modell"], "bytes", p.stat().st_size)
    monkeypatch.setitem(live.CFG["modell"], "sha256", live.sha256(p))
    assert live.modell_ok(p) is True


def test_die_devcontainer_konfiguration_oeffnet_nur_den_privaten_port_und_startet_mit_einem_befehl():
    dc = json.loads((ROOT / ".devcontainer" / "live" / "devcontainer.json").read_text(encoding="utf-8"))
    assert dc["forwardPorts"] == [CFG["ports"]["dienst"]] and dc["portsAttributes"][str(CFG["ports"]["dienst"])]["visibility"] == "private"
    assert "tools/live/start.sh" in dc["postStartCommand"] and "live.py einrichten" in dc["postCreateCommand"]
    assert dc["hostRequirements"]["cpus"] <= 4  # das kostenlose Kontingent: 4 Kerne = 30 Stunden im Monat
    sh = (ROOT / "tools" / "live" / "start.sh").read_text(encoding="utf-8")
    assert "set -euo pipefail" in sh and "live.py" in sh and "0.0.0.0" not in sh + (ROOT / "tools" / "live" / "live.py").read_text(encoding="utf-8")


def test_der_codespace_und_das_dienstabbild_bringen_tesseract_mit_deutsch_mit():
    """Codespace 21.12.2026: die Einrichtung meldete „tesseract mit deu fehlt“, das Paket musste von Hand geholt werden (die Paketlisten des Grundabbilds sind leer, apt-get install ohne update findet nichts)."""
    pakete = {"tesseract-ocr", "tesseract-ocr-deu"}
    dc = json.loads((ROOT / ".devcontainer" / "live" / "devcontainer.json").read_text(encoding="utf-8"))
    befehl = dc.get("onCreateCommand", "")
    assert pakete <= set(befehl.split()) and befehl.index("apt-get update") < befehl.index("apt-get install"), befehl
    stufen = [z.split() for z in (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8").splitlines() if z.startswith("RUN") and "tesseract-ocr" in z]
    assert stufen and all(pakete <= set(z) for z in stufen), "das Abbild des Dienstes führt dieselben Pakete"


def test_die_einrichtung_holt_vor_tesseract_die_paketlisten(monkeypatch):
    befehle = []
    monkeypatch.setattr(live, "ocr_bereit", lambda: False)
    monkeypatch.setattr(live.platform, "system", lambda: "Linux")
    monkeypatch.setattr(live.subprocess, "run", lambda argv, **kw: befehle.append(argv) or type("R", (), {"returncode": 0})())
    live.ocr_einrichten()
    kurz = [" ".join(b) for b in befehle]
    assert "apt-get update" in kurz[0] and "apt-get install" in kurz[1] and "tesseract-ocr-deu" in kurz[1], kurz


@pytest.fixture()
def laufender_dienst(tmp_path):
    m = Modell()
    dienst, httpd, url = starte(m, tmp_path)
    yield url
    httpd.shutdown()
    httpd.server_close()
    m.schliessen()


def test_der_rauchtest_besteht_gegen_den_laufenden_dienst_und_trennt_dienst_von_modell(laufender_dienst, capsys):
    assert smoke.main([laufender_dienst]) == 0
    out = capsys.readouterr().out
    assert ("Hart: 17/17" in out or "Hart: 18/18" in out) and "Weich (Modell)" in out and "Isolation" in out  # die 18. Prüfung läuft nur, wenn der Abbruch den Auftrag noch antrifft (Zeitfrage bei der Attrappe)


def test_der_rauchtest_schlaegt_an_wenn_der_dienst_nicht_da_ist():
    with pytest.raises(OSError):
        smoke.main(["http://127.0.0.1:9"])


def test_start_und_stop_mit_einem_laufenden_modellserver_starten_den_dienst_als_eigenen_prozess_und_loeschen_die_slots(tmp_path, monkeypatch, capsys):
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    m = Modell()
    monkeypatch.setattr(live, "HOME", tmp_path / "live")
    monkeypatch.setitem(live.CFG["ports"], "dienst", port)
    monkeypatch.setenv("VYVY_EXTERN", m.url)
    try:
        assert live.start() == 0
        assert "Läuft. Im Browser öffnen" in capsys.readouterr().out
        assert smoke.main([f"http://127.0.0.1:{port}"]) == 0
        s1 = smoke.rufe(f"http://127.0.0.1:{port}", "/v1/sitzung", "POST", {})[1]["sitzung"]
        smoke.rufe(f"http://127.0.0.1:{port}", "/v1/antwort", "POST", {"frage": "Hallo"}, s1)
        vorher = len(m.erased)
        assert live.stop() == 0
        assert len(m.erased) > vorher  # SIGTERM: der Dienst beendet die Sitzungen und löscht ihre Slots
        assert live.lebt(tmp_path / "live" / "dienst.pid") is False
    finally:
        live.stoppe("dienst")
        m.schliessen()


def test_die_frist_einer_antwort_ist_fuer_die_cpu_ausgelegt_und_geht_an_den_dienst(monkeypatch, tmp_path):
    """Der Lauf service-check.yml (50549421324) zeigte: das Referenzmodell braucht auf vier Kernen rund zwei Minuten je Antwort, die Standardfrist von 120 s lief ab."""
    assert CFG["frist_s"] >= 300
    gestartet = []

    class P:
        pid = 1

    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "warte", lambda *a, **k: True)
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)  # die Prüfung ruft ein Unterprogramm auf; hier geht es nur um den Start des Dienstes
    monkeypatch.setattr(live.subprocess, "Popen", lambda argv, **k: gestartet.append(argv) or P())
    monkeypatch.setenv("VYVY_EXTERN", "http://127.0.0.1:1")
    assert live.start() == 0
    dienst = next(a for a in gestartet if "vyvy_core.dienst" in a)
    assert dienst[dienst.index("--frist") + 1] == str(CFG["frist_s"])


def test_der_start_schaltet_weg_n_ein_und_der_schalter_nativ_0_nimmt_ihn_zurueck(monkeypatch, tmp_path):
    """Befund 21.12.2026: der Dienst lief auf dem JSON-Schritt, die Messung der Rolle MAIN (115/140) ist Weg N."""
    gestartet = []

    class P:
        pid = 1

    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "warte", lambda *a, **k: True)
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.setattr(live.subprocess, "Popen", lambda argv, **k: gestartet.append(argv) or P())
    monkeypatch.setenv("VYVY_EXTERN", "http://127.0.0.1:1")
    monkeypatch.delenv("VYVY_NATIV", raising=False)
    assert live.start() == 0
    assert "--nativ" in next(a for a in gestartet if "vyvy_core.dienst" in a)
    gestartet.clear()
    (tmp_path / "dienst.pid").unlink(missing_ok=True)
    monkeypatch.setenv("VYVY_NATIV", "0")
    assert live.start() == 0
    assert "--nativ" not in next(a for a in gestartet if "vyvy_core.dienst" in a)


def _archiv(pfad, inhalt):
    """Ein kleines Archiv wie das Release: Wurzelordner mit llama-server; inhalt: {Name im Archiv: Bytes}."""
    import tarfile

    with tarfile.open(pfad, "w:gz") as t:
        for name, daten in inhalt.items():
            import io

            info = tarfile.TarInfo(name)
            info.size = len(daten)
            info.mode = 0o755
            t.addfile(info, io.BytesIO(daten))


def _auf_archiv_einstellen(monkeypatch, tmp_path, archiv):
    monkeypatch.setattr(live, "HOME", tmp_path / "home")
    for k, v in (("bytes", archiv.stat().st_size), ("sha256", live.sha256(archiv))):
        monkeypatch.setitem(live.CFG["server"]["binaer"], k, v)
    return archiv.as_uri()


def test_das_vorgebaute_release_ist_gepinnt_und_passt_zu_seinem_namen():
    b = CFG["server"]["binaer"]
    assert b["release"].startswith("b") and b["datei"] == f"llama-{b['release']}-bin-ubuntu-x64.tar.gz" and b["wurzel"] == f"llama-{b['release']}"
    assert b["url"] == f"https://github.com/{CFG['server']['repo']}/releases/download/{b['release']}/{b['datei']}"
    assert len(b["sha256"]) == 64 and int(b["sha256"], 16) >= 0 and b["bytes"] > 1_000_000 and b["plattform"] == "linux x86_64"


def test_das_release_wird_geprueft_entpackt_und_dann_vom_server_pfad_gefunden(tmp_path, monkeypatch):
    b = CFG["server"]["binaer"]
    archiv = tmp_path / "quelle.tar.gz"
    _archiv(archiv, {f"{b['wurzel']}/llama-server": b"#!/bin/sh\n", f"{b['wurzel']}/libggml.so": b"x"})
    url = _auf_archiv_einstellen(monkeypatch, tmp_path, archiv)
    monkeypatch.delenv("VYVY_SERVER_BIN", raising=False)
    assert live.server_pfad() == live.binaer_pfad()
    assert live.binaer_holen(url) == 0
    assert live.binaer_pfad().is_file() and live.server_pfad() == live.binaer_pfad()
    assert live.binaer_holen(url) == 0  # zweiter Aufruf ändert nichts


def test_ein_archiv_mit_falscher_pruefsumme_wird_geloescht_und_nicht_entpackt(tmp_path, monkeypatch):
    b = CFG["server"]["binaer"]
    archiv = tmp_path / "quelle.tar.gz"
    _archiv(archiv, {f"{b['wurzel']}/llama-server": b"echt"})
    url = _auf_archiv_einstellen(monkeypatch, tmp_path, archiv)
    monkeypatch.setitem(live.CFG["server"]["binaer"], "sha256", "0" * 64)
    assert live.binaer_holen(url) == 4
    assert not live.binaer_pfad().exists() and not list((tmp_path / "home" / "llama-bin" / b["release"]).glob("*.tar.gz"))


def test_ein_archiv_mit_pfad_nach_aussen_wird_abgelehnt(tmp_path, monkeypatch):
    b = CFG["server"]["binaer"]
    archiv = tmp_path / "quelle.tar.gz"
    _archiv(archiv, {f"{b['wurzel']}/llama-server": b"x", "../../fremd.txt": b"fremd"})
    url = _auf_archiv_einstellen(monkeypatch, tmp_path, archiv)
    assert live.binaer_holen(url) == 4
    assert not (tmp_path / "fremd.txt").exists() and not (tmp_path / "home" / "fremd.txt").exists()


def test_ohne_linux_x86_64_wird_nichts_geladen_und_der_bauweg_genannt(monkeypatch, capsys):
    monkeypatch.setattr(live.platform, "system", lambda: "Darwin")
    assert live.binaer_holen() == 5
    assert "--bauen" in capsys.readouterr().err


def test_einrichten_baut_nur_mit_dem_schalter_und_der_startbefehl_installiert_nur_dafuer_werkzeuge(tmp_path, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "lauf", lambda argv, **k: aufrufe.append(argv))
    monkeypatch.setattr(live, "server_bauen", lambda: aufrufe.append("bauen") or 0)
    monkeypatch.setattr(live, "binaer_holen", lambda *a: aufrufe.append("binaer") or 0)
    monkeypatch.setattr(live, "modell_ok", lambda *a: True)
    assert live.einrichten() == 0 and live.einrichten(True) == 0
    assert [a for a in aufrufe if isinstance(a, str)] == ["binaer", "bauen"]
    sh = (ROOT / "tools" / "live" / "start.sh").read_text(encoding="utf-8")
    assert "--bauen" in sh and sh.index("apt-get") > sh.index('-n "$bauen"')
    dc = json.loads((ROOT / ".devcontainer" / "live" / "devcontainer.json").read_text(encoding="utf-8"))
    assert "apt-get" not in dc["postCreateCommand"] and "cmake" not in dc["postCreateCommand"]


def test_vulkan_ist_wahlweise_gepinnt_und_liegt_neben_dem_standard(monkeypatch, tmp_path):
    """Eigentümerauftrag 22.12.2026: integrierte Grafik als Wahl, nie als stiller Standard; das zweite Release überschreibt das erste nicht."""
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.delenv("VYVY_VULKAN", raising=False)
    standard = live.binaer_pfad()
    assert live.binaer_cfg() is CFG["server"]["binaer"] and "vulkan" not in str(standard.relative_to(tmp_path))
    monkeypatch.setenv("VYVY_VULKAN", "1")
    v = live.binaer_cfg()
    assert v["release"] == CFG["server"]["binaer"]["release"] and len(v["sha256"]) == 64 and v["bytes"] > 10**7 and v["release"] in v["url"] and v["url"].endswith(v["datei"])
    assert live.binaer_pfad() != standard and "ungemessen" in v["stand"]
    monkeypatch.delenv("VYVY_VULKAN")
    monkeypatch.setattr(live, "status", lambda: 0)
    assert live.main(["status", "--vulkan"]) == 0 and live.os.environ["VYVY_VULKAN"] == "1"
    assert "--vulkan) export VYVY_VULKAN=1" in (ROOT / "tools" / "live" / "start.sh").read_text(encoding="utf-8")
