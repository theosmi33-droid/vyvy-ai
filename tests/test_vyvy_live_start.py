"""Der Live-Start (tools/live, core/live_start.json, .devcontainer/live): die festen Stände stimmen mit den Plänen überein, der Serverbefehl trägt die Pflicht-Flags, und der Rauchtest läuft gegen den echten
Dienst auf echten Sockets (Ersatz-Modellserver). Nachweisstand: Attrappe; Bau des Modellservers, Download und Tempo auf der Codespace-Maschine sind nicht gemessen."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT))
import live  # noqa: E402
import smoke  # noqa: E402

from tests.ersatzprogramm import ersatzprogramm, schreibschutz  # noqa: E402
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
    assert "--host 127.0.0.1" in w and "--cache-ram 0" in w and "--no-cache-idle-slots" in w and f"--slot-save-path {Path('/dev/shm')}{os.sep}" in w and "--jinja" in w and "--reasoning off" in w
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
    assert ("Hart: 18/18" in out or "Hart: 19/19" in out) and "Weich (Modell)" in out and "Isolation" in out  # die 19. Prüfung läuft nur, wenn der Abbruch den Auftrag noch antrifft (Zeitfrage bei der Attrappe)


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


# ---- Vorspann auf der Platte und Rechenkern ----
@pytest.fixture()
def rechner(tmp_path, monkeypatch):
    """Ein Rechner mit einem Ersatz für das Programm llama-server (nur --help und --version) und dem Modell; gibt alle gestarteten Zeilen zurück."""
    programm = tmp_path / "opt" / "llama-server"
    programm.parent.mkdir()
    ersatzprogramm(programm, 'import sys\nif sys.argv[1:2] == ["--help"]:\n    print("--reasoning")\nif sys.argv[1:2] == ["--version"]:\n    print("lade Bibliotheken\\nversion: 1.0 (build 13065, commit abc1234)", file=sys.stderr)\n')
    modell = tmp_path / "m" / CFG["modell"]["datei"]
    modell.parent.mkdir()
    modell.write_bytes(b"modell")
    monkeypatch.setitem(live.CFG["modell"], "bytes", modell.stat().st_size)
    monkeypatch.setitem(live.CFG["modell"], "sha256", live.sha256(modell))
    for name in ("VYVY_EXTERN", "VYVY_PROFIL", "VYVY_VORSPANN_ORDNER", "VYVY_KERN", "VYVY_REPACK", "VYVY_VULKAN", "LLAMA_ARG_CACHE_TYPE_K", "LLAMA_ARG_CACHE_TYPE_V"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VYVY_SERVER_BIN", str(programm))
    monkeypatch.setenv("VYVY_MODELL_ORDNER", str(modell.parent))
    monkeypatch.setattr(live, "HOME", tmp_path / "live")
    monkeypatch.setattr(live, "ram_gb", lambda: 64.0)
    monkeypatch.setattr(live, "slot_ordner", lambda: tmp_path / "slots")
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.setattr(live, "warte", lambda *a, **k: True)
    laufend: set[str] = set()
    monkeypatch.setattr(live, "lebt", lambda p: p.name in laufend)
    zeilen = []

    class P:
        pid = 2**22 + 1  # keinen solchen Prozess gibt es

    echt = live.subprocess.Popen  # subprocess.run (--help, --version) benutzt es auch und soll wirklich laufen
    monkeypatch.setattr(live.subprocess, "Popen", lambda argv, **k: (zeilen.append((argv, k)) or P()) if k.get("start_new_session") else echt(argv, **k))
    zeilen_von = lambda was: next(((a, k) for a, k in reversed(zeilen) if was in " ".join(a)), (None, None))  # noqa: E731
    return type("R", (), {"programm": programm, "laufend": laufend, "zeile": staticmethod(zeilen_von), "zeilen": zeilen})


def _wert(argv, schalter):
    return argv[argv.index(schalter) + 1] if schalter in argv else None


def test_der_start_nennt_dem_dienst_ordner_und_stand_der_vorspann_kopien(rechner, tmp_path, monkeypatch):
    assert live.start() == 0
    dienst, _ = rechner.zeile("vyvy_core.dienst")
    assert _wert(dienst, "--vorspann-ordner") == str(tmp_path / "live" / "vorspann") and _wert(dienst, "--slot-ordner") == str(tmp_path / "slots")
    stand = json.loads(_wert(dienst, "--vorspann-stand"))
    assert stand == {"modell": CFG["modell"]["sha256"], "server": "version: 1.0 (build 13065, commit abc1234)", "kontext": CFG["kontext_je_slot"], "kv": "f16/f16"}
    monkeypatch.setenv("VYVY_VORSPANN_ORDNER", str(tmp_path / "cache"))
    monkeypatch.setenv("LLAMA_ARG_CACHE_TYPE_K", "q8_0")
    assert live.start() == 0
    dienst, _ = rechner.zeile("vyvy_core.dienst")
    assert _wert(dienst, "--vorspann-ordner") == str(tmp_path / "cache") and json.loads(_wert(dienst, "--vorspann-stand"))["kv"] == "q8_0/f16"


def test_leerer_ordner_oder_ein_fremder_modellserver_schalten_die_kopien_ab(rechner, monkeypatch):
    monkeypatch.setenv("VYVY_VORSPANN_ORDNER", "")
    assert live.start() == 0
    assert "--vorspann-ordner" not in rechner.zeile("vyvy_core.dienst")[0]
    monkeypatch.delenv("VYVY_VORSPANN_ORDNER")
    monkeypatch.setenv("VYVY_EXTERN", "http://127.0.0.1:1")  # der Stand vom vorigen Start liegt noch da, gilt für diesen Server aber nicht
    assert live.start() == 0
    assert "--vorspann-ordner" not in rechner.zeile("vyvy_core.dienst")[0]


def test_startet_nur_der_dienst_neu_gilt_der_stand_des_laufenden_modellservers(rechner, monkeypatch):
    assert live.start() == 0
    rechner.laufend.add("modell.pid")
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    assert live.start() == 0
    stand = json.loads(_wert(rechner.zeile("vyvy_core.dienst")[0], "--vorspann-stand"))
    assert stand["modell"] == CFG["modell"]["sha256"] and stand["modell"] != CFG["profile"]["alltag"]["sha256"]


def test_nennt_der_modellserver_keinen_stand_lehnt_der_dienst_die_kopie_ab(rechner, tmp_path, capsys):
    from vyvy_core import vorspann

    ersatzprogramm(rechner.programm, 'import sys\nprint("version: 1.0 (build 0, commit unknown)", file=sys.stderr)\n')
    assert live.start() == 0
    stand = json.loads(_wert(rechner.zeile("vyvy_core.dienst")[0], "--vorspann-stand"))
    assert stand["server"] == "" and vorspann._platte_oeffnen(tmp_path / "platte", tmp_path / "slots", stand) is None
    assert "fehlen" in capsys.readouterr().err


def test_stop_loescht_die_slots_und_laesst_die_kopien_stehen(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "HOME", tmp_path / "live")
    monkeypatch.setattr(live, "slot_ordner", lambda: tmp_path / "slots")
    (tmp_path / "live" / "vorspann").mkdir(parents=True)
    (tmp_path / "slots").mkdir()
    kopie = tmp_path / "live" / "vorspann" / "kopie.bin"
    kopie.write_bytes(b"zustand")
    (tmp_path / "slots" / "vorspann-x.platte").symlink_to(kopie)
    assert live.stop() == 0 and not (tmp_path / "slots").exists() and kopie.read_bytes() == b"zustand"


def test_ohne_schalter_bleiben_aufruf_und_umpacken_wie_sie_waren(rechner, capsys):
    assert live.start() == 0
    argv, kw = rechner.zeile("--slot-save-path")
    assert argv[0] == str(rechner.programm) and argv[1] == "-m" and "--no-repack" not in argv and kw["cwd"] is None
    out = capsys.readouterr().out
    assert "Rechenkern: CPU " in out and "(automatisch), Umpacken der Gewichte an." in out
    assert "Umpacken der Gewichte an." in (live.HOME / "logs" / "modell.log").read_text(encoding="utf-8")


def test_repack_aus_und_ein_unbekannter_wert(rechner, monkeypatch, capsys):
    monkeypatch.setenv("VYVY_REPACK", "aus")
    assert live.start() == 0
    assert "--no-repack" in rechner.zeile("--slot-save-path")[0] and "Umpacken der Gewichte aus." in capsys.readouterr().out
    monkeypatch.setenv("VYVY_REPACK", "nein")
    monkeypatch.setenv("VYVY_KERN", "avx1024")
    assert live.start() == 0
    err = capsys.readouterr().err
    assert "--no-repack" not in rechner.zeile("--slot-save-path")[0] and "VYVY_REPACK=nein ist unbekannt" in err and "VYVY_KERN=avx1024 ist unbekannt" in err


CPUINFO = "processor\t: 0\nmodel name\t: Muster CPU\nflags\t\t: fpu sse4_2 avx f16c fma avx2 bmi2{mehr}\n"
AVX512 = " avx512f avx512dq avx512cd avx512bw avx512vl avx512_vnni"


@pytest.fixture()
def mit_kernen(rechner, tmp_path, monkeypatch):
    """Der Programmordner eines Release, schreibgeschützt wie /opt/llama, und eine CPU mit AVX2 (`cpu(mehr)` ändert sie)."""
    for n in ("base", "vulkan", "cpu-x64", "cpu-haswell", "cpu-alderlake", "cpu-skylakex", "cpu-sapphirerapids"):
        (rechner.programm.parent / f"libggml-{n}.so").write_bytes(b"")
    schreibschutz(rechner.programm.parent, True)
    lader = ersatzprogramm(tmp_path / "ld.so", "import subprocess, sys\nraise SystemExit(subprocess.call(sys.argv[1:]))\n")
    monkeypatch.setattr(live, "LADER", lader)
    echt = live.prozessor

    def cpu(mehr):
        (tmp_path / "cpuinfo").write_text(CPUINFO.format(mehr=mehr))
        monkeypatch.setattr(live, "prozessor", lambda: echt(tmp_path / "cpuinfo"))

    cpu("")
    rechner.cpu = cpu
    yield rechner
    schreibschutz(rechner.programm.parent, False)


@pytest.mark.parametrize("kern, mehr, erwartet", [("avx2", "", {"haswell"}), ("avx2", AVX512, {"haswell"}), ("avx512", AVX512, {"skylakex"}), ("amx", AVX512 + " amx_int8", {"sapphirerapids"})])
def test_der_gewuenschte_rechenkern_steht_allein_zur_wahl_auch_bei_schreibgeschuetztem_programmordner(mit_kernen, monkeypatch, capsys, kern, mehr, erwartet):
    mit_kernen.cpu(mehr)
    monkeypatch.setenv("VYVY_KERN", kern)
    for _ in range(2):  # der zweite Start findet die Links des ersten vor
        assert live.start() == 0
    argv, kw = mit_kernen.zeile("--slot-save-path")
    assert argv[:3] == [str(live.LADER), str(mit_kernen.programm.resolve()), "-m"], "der Lader des Systems startet das unveränderte Programm"
    links = {p.name for p in kw["cwd"].iterdir()}
    assert links == {f"libggml-cpu-{k}.so" for k in erwartet} | {"libggml-base.so", "libggml-vulkan.so"}
    assert all(p.is_symlink() and p.resolve().parent == mit_kernen.programm.parent.resolve() for p in kw["cwd"].iterdir())
    out = capsys.readouterr().out
    assert f"VYVY_KERN={kern}" in out and "CPU Muster CPU, Befehlssatz " + ("AVX-512 mit VNNI" if mehr else "AVX2") in out


def test_auf_einer_cpu_mit_amx_waehlt_der_start_von_selbst_avx512_ohne_amx(mit_kernen, monkeypatch, capsys):
    """Lauf 51051881242: Der Kern mit AMX brauchte beim 9B 13,3 statt 7,9 GB, lagerte auf 16-GB-Rechnern aus und erzeugte langsamer (2,7 statt 3,8 Token/s). Im Container mit 12 GB wäre das ein Abbruch."""
    mit_kernen.cpu(AVX512 + " amx_int8 amx_tile")
    monkeypatch.delenv("VYVY_KERN", raising=False)
    assert live.start() == 0
    argv, kw = mit_kernen.zeile("--slot-save-path")
    assert argv[0] == str(live.LADER) and {p.name for p in kw["cwd"].glob("libggml-cpu-*")} == {"libggml-cpu-skylakex.so"}
    assert "automatisch, ohne AMX" in capsys.readouterr().out
    mit_kernen.cpu(AVX512)  # ohne AMX bleibt die Wahl beim Modellserver
    assert live.start() == 0
    argv, kw = mit_kernen.zeile("--slot-save-path")
    assert argv[0] == str(mit_kernen.programm) and kw["cwd"] is None and "(automatisch)" in capsys.readouterr().out


def test_avx512_ohne_avx512_ist_eine_meldung_und_der_standard(mit_kernen, monkeypatch, capsys):
    monkeypatch.setenv("VYVY_KERN", "avx512")
    assert live.start() == 0
    argv, kw = mit_kernen.zeile("--slot-save-path")
    aus = capsys.readouterr()
    assert argv[0] == str(mit_kernen.programm) and kw["cwd"] is None
    assert "VYVY_KERN=avx512 geht hier nicht, diese CPU kann AVX-512 nicht" in aus.err and "(automatisch)" in aus.out


@pytest.mark.parametrize("fehler, meldung", [("lader", "keine wählbaren"), ("kerne", "keine wählbaren"), ("start", "startet so nicht")])
def test_geht_die_wahl_nicht_startet_der_gewoehnliche_server(mit_kernen, tmp_path, monkeypatch, capsys, fehler, meldung):
    monkeypatch.setenv("VYVY_KERN", "avx2")
    if fehler == "lader":
        monkeypatch.setattr(live, "LADER", tmp_path / "gibt-es-nicht")
    elif fehler == "kerne":
        monkeypatch.setitem(live.KERNE, "avx2", ("gibt-es-nicht",))
    else:
        ersatzprogramm(live.LADER, "raise SystemExit(127)\n")
    assert live.start() == 0
    assert mit_kernen.zeile("--slot-save-path")[0][0] == str(mit_kernen.programm) and meldung in capsys.readouterr().err


@pytest.mark.skipif(not live.LADER.is_file(), reason="nur Linux x86_64 mit glibc")
def test_startet_der_lader_ein_programm_zeigt_proc_self_exe_auf_den_lader(tmp_path):
    """Darauf beruht die Wahl des Rechenkerns: llama-server sucht seine Bibliotheken neben /proc/self/exe und im Arbeitsordner (ggml-backend-reg.cpp)."""
    import subprocess

    programm = Path(sys.executable).resolve()  # nicht readlink: auf neueren Ubuntu-Fassungen ist das ein Sammelprogramm, das seinen Aufrufnamen braucht
    p = subprocess.run([str(live.LADER), str(programm), "-I", "-S", "-c", "import os; print(os.readlink('/proc/self/exe'))"], capture_output=True, text=True, cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    exe = p.stdout.strip()
    assert Path(exe) == live.LADER.resolve() and Path(exe).parent != programm.parent and not list(Path(exe).parent.glob("libggml-cpu-*"))


@pytest.mark.skipif(not Path("/proc/self/maps").is_file(), reason="nur Linux")
def test_das_protokoll_nennt_den_wirklich_geladenen_rechenkern(tmp_path):
    import mmap
    import os

    p = tmp_path / "libggml-cpu-haswell.so.0.9.4"
    p.write_bytes(b"x" * 4096)
    with p.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ):
        assert "gewählt haswell (automatisch)" in live.kern_zeile("Muster CPU", live.AVX2, os.getpid(), "automatisch", True)


# ---- Zugewiesene Kerne und Speichergrenzen ----
def test_die_threads_richten_sich_nach_den_zugewiesenen_kernen(rechner, monkeypatch):
    monkeypatch.setattr(live.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(live.os, "sched_getaffinity", lambda pid: {0, 1, 5}, raising=False)
    assert live.start() == 0
    assert _wert(rechner.zeile("--slot-save-path")[0], "-t") == "3"
    monkeypatch.delattr(live.os, "sched_getaffinity")  # macOS kennt keine Zuweisung
    assert live.start() == 0
    assert _wert(rechner.zeile("--slot-save-path")[0], "-t") == "16"


GB = 1024**3


@pytest.mark.parametrize("eigene, grenzen, erwartet", [
    ("0::/\n", {"": 3 * GB}, 3),  # Container: die eigene Gruppe ist die Wurzel
    ("0::/system.slice/vyvy.service\n", {"system.slice/vyvy.service": 2 * GB}, 2),
    ("0::/system.slice/vyvy.service\n", {"system.slice": GB, "system.slice/vyvy.service": 2 * GB}, 1),  # die engste zählt, auch eine darüber
    ("0::/system.slice/vyvy.service\n", {"system.slice": "max", "system.slice/vyvy.service": "max"}, None),
    ("12:memory:/alt\n0::/user.slice\n", {"user.slice": 2 * GB}, 2),
    ("0::/../fremd\n", {"../fremd": GB}, None),
    (None, {"": 3 * GB}, 3),
])
def test_der_arbeitsspeicher_ist_die_engste_grenze_der_eigenen_gruppe(monkeypatch, eigene, grenzen, erwartet):
    dateien = {"/proc/self/cgroup": eigene, **{f"/sys/fs/cgroup/{g}/memory.max".replace("//", "/"): f"{w}\n" for g, w in grenzen.items()}}

    def lies(self, *a, **k):
        if (text := dateien.get(self.as_posix())) is None:
            raise FileNotFoundError(str(self))
        return text

    monkeypatch.setattr(live.platform, "system", lambda: "Linux")
    monkeypatch.setattr(live.os, "sysconf", lambda name: {"SC_PAGE_SIZE": 4096, "SC_PHYS_PAGES": 16 * GB // 4096}[name], raising=False)  # Windows hat keines
    monkeypatch.setattr(live.Path, "read_text", lies)
    assert live.ram_gb() == (erwartet or 16)
