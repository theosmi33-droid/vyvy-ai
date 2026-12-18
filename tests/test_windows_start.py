import copy
import hashlib
import json
import socket
import sys
from pathlib import Path

import pytest

from vyvy_core import hardware, os_guard, product, windows_start as ws

ROOT = Path(__file__).resolve().parent.parent
STUB = ROOT / "tests" / "fixtures" / "fake_llama_server.py"


def profil_mit_datei(tmp_path, inhalt=b"kein echtes modell" * 100):
    p = copy.deepcopy(ws.load_profile(ws.profil_id()))
    p["model"]["bytes"], p["model"]["sha256"] = len(inhalt), hashlib.sha256(inhalt).hexdigest()
    return p, inhalt


def test_das_profil_der_beta_ist_das_eingefrorene_edge_profil():
    p = ws.load_profile(ws.profil_id())
    assert p["status"] == "entwicklung" and p["model"]["sha256"].startswith("eef9da96") and p["model"]["bytes"] == 2432011808
    assert p["runtime"]["commit"] == "8387d233a5c1024f236c53ce6d9dea8087deb535"


def test_teile_werden_zusammengesetzt_und_gegen_das_profil_geprueft(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    ordner = tmp_path / "modelle"
    ordner.mkdir()
    (ordner / f"artifact-{ws.TEIL_KENNUNG}+++q40-ple-q3.gguf.part-00").write_bytes(inhalt[:1000])
    (ordner / f"artifact-{ws.TEIL_KENNUNG}+++q40-ple-q3.gguf.part-01").write_bytes(inhalt[1000:])
    (ordner / "artifact-48224502178+++q40-ple-q3.gguf.part-00").write_bytes(b"anderes Profil")
    teile = ws.teile_finden(ordner)
    assert [t.name[-2:] for t in teile] == ["00", "01"]
    ziel = ordner / p["model"]["file"]
    ws.zusammensetzen(teile, ziel, p, schreibe=lambda *_: None)
    assert ziel.read_bytes() == inhalt and not list(ordner.glob("*.tmp"))
    assert ws.modell_bereitstellen(ordner, p, lies=lambda _: pytest.fail("nichts zu fragen")) == ziel


def test_falsche_groesse_oder_pruefsumme_legt_nichts_ab_und_erzeugt_nichts_neu(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    ordner = tmp_path / "modelle"
    ordner.mkdir()
    teil = ordner / f"artifact-{ws.TEIL_KENNUNG}+++q40-ple-q3.gguf.part-00"
    teil.write_bytes(inhalt[:-1])
    with pytest.raises(ws.Abbruch, match="Byte"):
        ws.zusammensetzen([teil], ordner / "q40-ple-q3.gguf", p, schreibe=lambda *_: None)
    teil.write_bytes(b"x" * len(inhalt))
    with pytest.raises(ws.Abbruch, match="Prüfsumme"):
        ws.zusammensetzen([teil], ordner / "q40-ple-q3.gguf", p, schreibe=lambda *_: None)
    assert not (ordner / "q40-ple-q3.gguf").exists() and not list(ordner.glob("*.tmp"))


def test_luecke_in_den_teilen_gilt_als_nicht_vorhanden(tmp_path):
    (tmp_path / f"artifact-{ws.TEIL_KENNUNG}+++q40-ple-q3.gguf.part-01").write_bytes(b"x")
    assert ws.teile_finden(tmp_path) == []


def test_fehlt_die_datei_und_die_person_lehnt_ab_steht_der_weg_von_hand_im_hinweis(tmp_path):
    p, _ = profil_mit_datei(tmp_path)
    with pytest.raises(ws.Abbruch) as e:
        ws.modell_bereitstellen(tmp_path / "modelle", p, lies=lambda _: "n", schreibe=lambda *_: None)
    assert ws.ARCHIV in str(e.value) and ws.ARCHIV_RELEASE in str(e.value) and str(tmp_path / "modelle") in str(e.value)


def test_die_serverdatei_wird_gegen_die_pruefsumme_im_paket_geprueft(tmp_path):
    (tmp_path / "llama").mkdir()
    exe = tmp_path / "llama" / "llama-server.exe"
    exe.write_bytes(b"server")
    with pytest.raises(ws.Abbruch, match="unvollständig"):
        ws.server_pruefen(tmp_path)
    (tmp_path / "bundle.json").write_text(json.dumps({"server_sha256": hashlib.sha256(b"server").hexdigest()}))
    assert ws.server_pruefen(tmp_path) == exe
    exe.write_bytes("verfälscht".encode())
    with pytest.raises(ws.Abbruch, match="Prüfsumme"):
        ws.server_pruefen(tmp_path)


def test_der_offlinewaechter_laesst_nur_den_eigenen_rechner_zu():
    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    try:
        ws.offline_waechter()
        with socket.socket() as s, pytest.raises(OSError, match="Offlinebetrieb"):
            s.connect(("93.184.216.34", 80))
        with socket.socket() as s, pytest.raises(OSError, match="Offlinebetrieb"):
            s.connect_ex(("example.com", 443))
        with socket.socket() as srv:
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            with socket.socket() as c:
                c.connect(srv.getsockname())
    finally:
        socket.socket.connect, socket.socket.connect_ex = connect, connect_ex


def test_nur_eine_instanz_je_datenordner(tmp_path):
    with ws.Einzelinstanz(tmp_path):
        with pytest.raises(ws.Abbruch, match="läuft schon"), ws.Einzelinstanz(tmp_path):
            pass
    with ws.Einzelinstanz(tmp_path):
        pass


@pytest.mark.skipif(sys.platform == "win32", reason="der Attrappenserver ist ein sh-Skript; auf Windows läuft der echte Start im Arbeitsablauf")
def test_der_start_laeuft_unter_dem_produktstartweg_bis_zum_gespraech_und_beendet_den_server(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    modell = tmp_path / "q40-ple-q3.gguf"
    modell.write_bytes(inhalt)
    server = tmp_path / "llama-server"
    server.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{STUB}" "$@"\n')
    server.chmod(0o755)
    host = hardware.Host(9 * 10**9, "Intel i5-8500", 6, 6, ("avx2", "fma"), None, None, "Windows 11")
    zeilen: list[str] = []
    eingaben = iter(["", ])
    rc = ws.starten(p, server, modell, tmp_path / "daten", lies=lambda _: next(eingaben), schreibe=zeilen.append, warte_s=30,
                    runtime_kwargs={"host": host, "probe_fn": lambda: os_guard.Probe("Linux", problems=["kein Schutz"])})
    assert rc == 0 and "Bereit." in zeilen
    state = product.load_state(tmp_path / "daten")
    assert state["profile"] == ws.profil_id() and state["backend"] == "llama_url" and state["qualified"] is False and state["entwicklungsversion"] is True


def test_ein_rechner_unter_den_voraussetzungen_startet_nicht_und_nennt_den_grund(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    modell = tmp_path / "q40-ple-q3.gguf"
    modell.write_bytes(inhalt)
    zeilen: list[str] = []
    schwach = hardware.Host(2 * 10**9, "alt", 1, 2, (), None, None, "Windows 10")
    rc = ws.starten(p, tmp_path / "gibt-es-nicht", modell, tmp_path / "daten", schreibe=zeilen.append, runtime_kwargs={"host": schwach, "probe_fn": lambda: os_guard.Probe("Windows")})
    assert rc == 2 and "Arbeitsspeicher" in "\n".join(zeilen)
