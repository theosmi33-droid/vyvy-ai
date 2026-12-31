import copy
import hashlib
import json
import socket
import sys
from pathlib import Path

import pytest

from vyvy_core import hardware, os_guard, product, windows_start as ws
from tests.ersatzprogramm import ersatzprogramm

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
    ersatzprogramm(server, f"import runpy\nrunpy.run_path({str(STUB)!r}, run_name='__main__')\n")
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


def _stub_umgebung(tmp_path, monkeypatch, chat):
    p, inhalt = profil_mit_datei(tmp_path)
    modell = tmp_path / "q40-ple-q3.gguf"
    modell.write_bytes(inhalt)
    server = tmp_path / "llama-server"
    ersatzprogramm(server, f"import runpy\nrunpy.run_path({str(STUB)!r}, run_name='__main__')\n")
    monkeypatch.setenv("FAKE_CHAT", chat)
    host = hardware.Host(9 * 10**9, "Intel i5-8500", 6, 6, ("avx2", "fma"), None, None, "Windows 11")
    return p, server, modell, {"host": host, "probe_fn": lambda: os_guard.Probe("Linux", problems=["kein Schutz"])}


@pytest.mark.skipif(sys.platform == "win32", reason="der Attrappenserver ist ein sh-Skript; auf Windows läuft der echte Selbsttest im Arbeitsablauf")
def test_der_selbsttest_trennt_start_laden_modellaufruf_technische_und_fachliche_antwort(tmp_path, monkeypatch):
    p, server, modell, kw = _stub_umgebung(tmp_path, monkeypatch, "ok")
    b = ws.pruefen(p, server, modell, tmp_path / "daten", schreibe=lambda *_: None, warte_s=30, runtime_kwargs=kw)
    s = b["stufen"]
    assert s["server_gestartet"] and s["modell_geladen"] and s["modellaufruf"] >= 1 and s["antwort_technisch"] is True and b["ok"] is True and b["server_beendet"] is True
    assert s["antwort_fachlich"] is False and b["fachlich_ok"] is False  # die Attrappe antwortet "Paris.": technisch in Ordnung, fachlich nicht die erwartete 30
    assert b["direkte_antwort"] == "Paris."


@pytest.mark.skipif(sys.platform == "win32", reason="der Attrappenserver ist ein sh-Skript")
@pytest.mark.parametrize("wie", ["leer", "fehler"])
def test_eine_fehlgeschlagene_modellantwort_ergibt_keinen_erfolgreichen_antworttest(tmp_path, monkeypatch, wie):
    p, server, modell, kw = _stub_umgebung(tmp_path, monkeypatch, wie)
    b = ws.pruefen(p, server, modell, tmp_path / "daten", schreibe=lambda *_: None, warte_s=30, runtime_kwargs=kw)
    s = b["stufen"]
    assert s["server_gestartet"] and s["modell_geladen"] and s["modellaufruf"] >= 1  # der Server lief und wurde gerufen ...
    assert s["antwort_technisch"] is False and b["ok"] is False and b["fachlich_ok"] is False  # ... aber eine leere oder fehlgeschlagene Antwort ist kein Erfolg
    assert b["server_beendet"] is True


@pytest.mark.skipif(sys.platform == "win32", reason="der Attrappenserver ist ein sh-Skript")
def test_ein_nicht_startender_server_ergibt_keine_der_stufen(tmp_path, monkeypatch):
    p, _, modell, kw = _stub_umgebung(tmp_path, monkeypatch, "ok")
    schwach = hardware.Host(2 * 10**9, "alt", 1, 2, (), None, None, "Windows 10")
    b = ws.pruefen(p, tmp_path / "gibt-es-nicht", modell, tmp_path / "daten", schreibe=lambda *_: None, warte_s=5, runtime_kwargs={"host": schwach, "probe_fn": kw["probe_fn"]})
    assert b["ok"] is False and not any(b["stufen"][k] for k in ("server_gestartet", "modell_geladen", "antwort_technisch")) and b["stufen"]["modellaufruf"] == 0


# ---- Erstinstallation: unterbrochener Abruf, halbe Dateien, fehlendes gh, zu wenig Platz, falsche Prüfsumme, Neustart ohne Internet -------------------------------------------------------
def _teilname(i):
    return f"artifact-{ws.TEIL_KENNUNG}+++q40-ple-q3.gguf.part-{i:02d}"


def _hole_aus(inhalt, wie):
    """Ein Abruf-Ersatz: legt die Teile ab; `wie` ist je Versuch "ok", "abgebrochen" (zweiter Teil halb) oder "falsch" (volle Größe, anderer Inhalt)."""
    aufrufe = []

    def hole(ordner, schreibe=print):
        ordner.mkdir(parents=True, exist_ok=True)
        art = wie[min(len(aufrufe), len(wie) - 1)]
        aufrufe.append(art)
        teil0, teil1 = inhalt[:1000], inhalt[1000:]
        if art == "falsch":
            teil1 = b"x" * len(teil1)
        if art == "abgebrochen":
            teil1 = teil1[: len(teil1) // 2]
        (ordner / _teilname(0)).write_bytes(teil0)
        (ordner / _teilname(1)).write_bytes(teil1)

    hole.aufrufe = aufrufe
    return hole


def _ja(_):
    return "j"


def test_ein_unterbrochener_abruf_wird_verworfen_und_einmal_neu_geholt(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    hole = _hole_aus(inhalt, ["abgebrochen", "ok"])
    ziel = ws.modell_bereitstellen(tmp_path / "m", p, lies=_ja, schreibe=lambda *_: None, hole=hole)
    assert ziel.read_bytes() == inhalt and hole.aufrufe == ["abgebrochen", "ok"] and not list((tmp_path / "m" / "laden").glob("*part*"))


def test_zweimal_unterbrochen_endet_mit_klarer_meldung_und_ohne_reste(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    hole = _hole_aus(inhalt, ["abgebrochen", "abgebrochen"])
    with pytest.raises(ws.Abbruch, match="unvollständig"):
        ws.modell_bereitstellen(tmp_path / "m", p, lies=_ja, schreibe=lambda *_: None, hole=hole)
    assert not (tmp_path / "m" / "q40-ple-q3.gguf").exists() and not list((tmp_path / "m" / "laden").glob("*part*")) and not list((tmp_path / "m").glob("*.tmp"))


def test_falsche_pruefsumme_nach_dem_abruf_wird_nicht_wiederholt_und_nichts_bleibt_liegen(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    hole = _hole_aus(inhalt, ["falsch", "ok"])
    with pytest.raises(ws.Abbruch, match="Prüfsumme"):
        ws.modell_bereitstellen(tmp_path / "m", p, lies=_ja, schreibe=lambda *_: None, hole=hole)
    assert hole.aufrufe == ["falsch"]  # ein anderer Inhalt wird nicht durch Wiederholen "repariert"
    assert not (tmp_path / "m" / "q40-ple-q3.gguf").exists() and not list((tmp_path / "m" / "laden").glob("*part*"))


def test_von_hand_abgelegte_defekte_teile_bleiben_unveraendert(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    m = tmp_path / "m"
    m.mkdir()
    (m / _teilname(0)).write_bytes(inhalt[:1000])
    (m / _teilname(1)).write_bytes(inhalt[1000:-5])
    with pytest.raises(ws.Abbruch, match="unverändert"):
        ws.modell_bereitstellen(m, p, lies=lambda _: pytest.fail("keine Frage"), schreibe=lambda *_: None, hole=lambda *a: pytest.fail("kein Abruf"))
    assert (m / _teilname(0)).stat().st_size == 1000 and (m / _teilname(1)).stat().st_size == len(inhalt) - 1000 - 5


def test_eine_halbe_modelldatei_wird_beiseitegelegt_und_nie_benutzt(tmp_path):
    p, inhalt = profil_mit_datei(tmp_path)
    m = tmp_path / "m"
    m.mkdir()
    (m / "q40-ple-q3.gguf").write_bytes(inhalt[: len(inhalt) // 2])
    (m / "q40-ple-q3.gguf.tmp").write_bytes(b"rest")
    hole = _hole_aus(inhalt, ["ok"])
    meldungen: list[str] = []
    ziel = ws.modell_bereitstellen(m, p, lies=_ja, schreibe=meldungen.append, hole=hole)
    assert ziel.read_bytes() == inhalt and (m / "q40-ple-q3.gguf.defekt").is_file() and not (m / "q40-ple-q3.gguf.tmp").exists()
    assert any("beiseitegelegt" in z for z in meldungen)


def test_zu_wenig_speicherplatz_wird_vor_dem_ersten_schreiben_gemeldet(tmp_path, monkeypatch):
    p, inhalt = profil_mit_datei(tmp_path)
    p["model"]["bytes"] = 2_432_011_808
    monkeypatch.setattr(ws.shutil, "disk_usage", lambda _: type("D", (), {"free": 1_000_000_000, "total": 1, "used": 1})())
    with pytest.raises(ws.Abbruch, match=r"1,0 GB frei, 5,1 GB nötig"):
        ws.modell_bereitstellen(tmp_path / "m", p, lies=_ja, schreibe=lambda *_: None, hole=lambda *a: pytest.fail("kein Abruf ohne Platz"))
    assert not list((tmp_path / "m").rglob("*part*"))


def test_fehlendes_oder_nicht_angemeldetes_gh_nennt_den_weg_von_hand(tmp_path, monkeypatch):
    monkeypatch.setattr(ws.shutil, "which", lambda _: None)
    with pytest.raises(ws.Abbruch, match="nicht installiert") as e:
        ws.gh_bereit(tmp_path)
    assert ws.ARCHIV_RELEASE in str(e.value)
    monkeypatch.setattr(ws.shutil, "which", lambda _: "gh")
    monkeypatch.setattr(ws.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 1})())
    with pytest.raises(ws.Abbruch, match="nicht angemeldet"):
        ws.gh_bereit(tmp_path)


def test_der_neustart_ohne_internet_braucht_weder_gh_noch_abruf(tmp_path, monkeypatch):
    p, inhalt = profil_mit_datei(tmp_path)
    m = tmp_path / "m"
    m.mkdir()
    (m / "q40-ple-q3.gguf").write_bytes(inhalt)
    monkeypatch.setattr(ws.shutil, "which", lambda _: pytest.fail("gh wird nicht gesucht"))
    assert ws.modell_bereitstellen(m, p, lies=lambda _: pytest.fail("keine Frage"), hole=lambda *a: pytest.fail("kein Abruf")) == m / "q40-ple-q3.gguf"


def test_vor_jeder_frage_bekommt_ein_abgestuerzter_server_zeit_zum_wiederanlauf_und_sonst_steht_der_grund_da():
    class Sup:
        state, reason = "PROTECTION", "Modellprozess beendet (Code 139)"
        alive = staticmethod(lambda: False)

    class Rt:
        sup, server_log = Sup(), "server.log"

    class Lauf:
        rt = Rt()
        def __init__(self, geht): self.geht = geht
        def bereit(self, s): return self.geht

    zeilen: list[str] = []
    assert ws._vor_jeder_frage(Lauf(True), zeilen.append, 1) is True and "wieder bereit" in zeilen[-1]
    zeilen.clear()
    assert ws._vor_jeder_frage(Lauf(False), zeilen.append, 1) is False and "139" in zeilen[-1] and "server.log" in zeilen[-1]
