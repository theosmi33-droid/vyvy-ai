"""Der Start ohne Container (tools/live/live.py start): Beendet sich der Modellserver oder der Dienst, endet der Start nach Sekunden mit der Ursache statt nach der Frist von 30 Minuten; ein langsamer, gesunder
Start und ein fremder Modellserver (VYVY_EXTERN) bleiben, wie sie waren. Nachweisstand: echte Prozesse und Sockets, statt des Modellservers und des Dienstes ein kleines Ersatzprogramm."""

import os
import subprocess
import sys
import time

import pytest

from tests.ersatzprogramm import ersatzprogramm
from tests.test_vyvy_container import _freier_port, live

ERSATZ = """import http.server, os, socketserver, sys, time
if "--help" in sys.argv or "--version" in sys.argv:
    raise SystemExit(0)
plan = os.environ["ERSATZ_PLAN"].split(":")
if plan[0] == "stirbt":
    print("Modell wird geladen", flush=True)
    time.sleep(float(plan[1]))
    print("letzte Zeile vor dem Ende", flush=True)
    with open(os.environ["ERSATZ_ENDE"], "w") as f:
        f.write(str(time.time()))
    os._exit(1)
time.sleep(float(plan[1]))
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers()
    def log_message(self, *a): pass
socketserver.TCPServer.allow_reuse_address = True
socketserver.TCPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
"""


@pytest.fixture()
def rechner(tmp_path, monkeypatch):
    """Der echte Start; `plaene` sagt, ob das Ersatzprogramm nach einigen Sekunden stirbt oder gesund ist."""
    for k in ("VYVY_PROFIL", "VYVY_EXTERN", "VYVY_START_FRIST_S", "VYVY_VORSPANN_ORDNER", "VYVY_KERN", "VYVY_REPACK", "CODESPACE_NAME"):
        monkeypatch.delenv(k, raising=False)
    programm = ersatzprogramm(tmp_path / "llama-server", ERSATZ)
    monkeypatch.setenv("VYVY_SERVER_BIN", str(programm))
    monkeypatch.setenv("VYVY_MODELL_ORDNER", str(tmp_path))
    (tmp_path / live.CFG["modell"]["datei"]).write_bytes(b"")
    monkeypatch.setattr(live, "HOME", tmp_path / "live")
    monkeypatch.setattr(live, "ram_gb", lambda: 64.0)
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.setattr(live, "modell_ok", lambda *a: True)
    monkeypatch.setattr(live, "slot_ordner", lambda: tmp_path / "slots")
    for name in ("modell", "dienst"):
        monkeypatch.setitem(live.CFG["ports"], name, _freier_port())
    plaene, kinder, echt = {"modell": "gesund:0", "dienst": "gesund:0"}, [], subprocess.Popen

    def popen(argv, **kw):
        if not kw.get("start_new_session"):
            return echt(argv, **kw)  # --help und --version
        ist_dienst = "vyvy_core.dienst" in argv
        kinder.append(echt([str(programm), *argv[1:]] if ist_dienst else argv, **{**kw, "env": {**os.environ, "ERSATZ_PLAN": plaene["dienst" if ist_dienst else "modell"], "ERSATZ_ENDE": str(tmp_path / "ende")}}))
        return kinder[-1]

    monkeypatch.setattr(live.subprocess, "Popen", popen)
    yield type("R", (), {"home": tmp_path / "live", "plaene": plaene, "kinder": kinder, "programm": programm, "ende": tmp_path / "ende"})
    for p in kinder:
        if p.poll() is None:
            p.kill()
        p.wait()


def starte() -> tuple[int, float]:
    t0 = time.monotonic()
    return live.main(["start"]), time.monotonic() - t0


def seit_dem_ende(rechner) -> float:
    """Sekunden vom Ende des Ersatzprogramms bis jetzt; die Dauer des ganzen Starts hinge an der Last des Testrechners."""
    return time.time() - float(rechner.ende.read_text())


def test_beendet_sich_der_modellserver_beim_laden_endet_der_start_sofort_mit_ursache_und_protokoll(rechner, monkeypatch, capsys):
    monkeypatch.setenv("VYVY_START_FRIST_S", "30")
    (rechner.home / "logs").mkdir(parents=True)
    (rechner.home / "logs" / "modell.log").write_text("Zeile von gestern\n", encoding="utf-8")
    rechner.plaene["modell"] = "stirbt:1"
    rc, _ = starte()
    assert rc == live.BEENDET and rc not in range(8) and seit_dem_ende(rechner) < 5
    err = capsys.readouterr().err
    assert "Modellserver hat sich" in err and "Arbeitsspeicher" in err and str(rechner.home / "logs" / "modell.log") in err and "noch laden" not in err
    assert "letzte Zeile vor dem Ende" in err and "Zeile von gestern" not in err
    assert not (rechner.home / "modell.pid").exists() and not (rechner.home / "dienst.pid").exists() and len(rechner.kinder) == 1
    rechner.plaene["modell"] = "gesund:0"
    assert starte()[0] == 0, "der nächste Start beginnt von vorn"


def test_der_modellserver_aus_einem_frueheren_start_wird_an_seiner_pid_erkannt(rechner, monkeypatch, capsys):
    monkeypatch.setenv("VYVY_START_FRIST_S", "30")
    rechner.home.mkdir()
    start = "import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(2)'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid)"
    pid = subprocess.run([sys.executable, "-c", start], capture_output=True, text=True, check=True).stdout.strip()  # gehört nicht zu diesem Prozess
    (rechner.home / "modell.pid").write_text(pid)
    rc, dauer = starte()
    assert rc == live.BEENDET and dauer < 2 + 5 and not (rechner.home / "modell.pid").exists() and rechner.kinder == []
    assert "Modellserver hat sich" in capsys.readouterr().err


def test_beendet_sich_der_dienst_nennt_der_start_ihn_und_laesst_den_modellserver_laufen(rechner, capsys):
    rechner.plaene["dienst"] = "stirbt:1"
    rc, _ = starte()
    err = capsys.readouterr().err
    assert rc == live.BEENDET, err
    assert seit_dem_ende(rechner) < 5
    assert "Der Dienst hat sich" in err and "letzte Zeile vor dem Ende" in err and str(rechner.home / "logs" / "dienst.log") in err
    assert not (rechner.home / "dienst.pid").exists() and live.lebt(rechner.home / "modell.pid")


def test_ein_langsamer_aber_gesunder_start_wartet_weiter(rechner, capsys):
    rechner.plaene["modell"] = "gesund:5"
    rc, dauer = starte()
    assert rc == 0 and dauer >= 5 and "Läuft. Im Browser öffnen" in capsys.readouterr().out
    assert live.lebt(rechner.home / "modell.pid") and live.lebt(rechner.home / "dienst.pid")


def test_ein_noch_ladender_server_behaelt_nach_der_frist_seine_meldung_und_seine_pid(rechner, monkeypatch, capsys):
    monkeypatch.setattr(live, "start_frist_s", lambda: 3.0)
    rechner.plaene["modell"] = "gesund:60"
    rc, _ = starte()
    assert rc == 1 and "noch laden" in capsys.readouterr().err and live.lebt(rechner.home / "modell.pid")


def test_bei_einem_fremden_modellserver_zaehlt_nur_seine_adresse(rechner, monkeypatch, capsys):
    fremd = subprocess.Popen([str(rechner.programm), "--port", str(live.CFG["ports"]["modell"])], env={**os.environ, "ERSATZ_PLAN": "gesund:3"})
    try:
        monkeypatch.setenv("VYVY_EXTERN", f"http://127.0.0.1:{live.CFG['ports']['modell']}")
        rechner.home.mkdir()
        (rechner.home / "modell.pid").write_text(str(2**22 + 1))  # Rest eines eigenen Servers, den es nicht mehr gibt
        assert starte()[0] == 0 and (rechner.home / "modell.pid").exists() and len(rechner.kinder) == 1
    finally:
        fremd.kill()
        fremd.wait()


def test_im_container_bleiben_code_und_pid_datei_fuer_dessen_eigene_aufsicht(rechner, monkeypatch):
    """tools/service/entry.py ruft `start()` ohne Angabe auf und entscheidet an Code 1 und PID-Datei über den Rückfall von der Grafik auf die CPU."""
    monkeypatch.setattr(live, "warte", lambda url, bis: False)
    rechner.plaene["modell"] = "stirbt:0"
    assert live.start() == 1 and (rechner.home / "modell.pid").exists()
