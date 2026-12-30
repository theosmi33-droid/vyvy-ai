"""Hardware-Matrix (Befehl `matrix` in tools/benchmark/cpu_levers.py, .github/workflows/hardware-matrix.yml): die Begrenzung wird gesehen, eine falsche Maschine abgelehnt, Kaltstart, Swap und Slot-Ordner sind belegt
statt behauptet. Nachweisstand: nachgestellte /proc- und cgroup-Dateien und ein Ersatz-Modellserver; Messwerte entstehen erst auf den Läufern."""

import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "benchmark"))
import cpu_levers as H  # noqa: E402
from tests.ersatzprogramm import ersatzprogramm  # noqa: E402

KERNE = [[0, 1], [2, 3]]
GB = 1024**3


def _cgroup(tmp_path, pfad="/system.slice/run-1.scope", **dateien):
    proc, wurzel = tmp_path / "proc", tmp_path / "cgroup"
    (proc / "self").mkdir(parents=True)
    (proc / "self" / "cgroup").write_text(f"0::{pfad}\n")
    ziel = wurzel / pfad.strip("/")
    ziel.mkdir(parents=True)
    for name, inhalt in dateien.items():
        (ziel / name.replace("_", ".")).write_text(inhalt)
    return proc, wurzel, ziel


# ---- Begrenzung und Klassen ----
def test_die_begrenzung_steht_in_der_eigenen_gruppe_und_die_engste_bis_zur_wurzel_gilt(tmp_path):
    proc, wurzel, ziel = _cgroup(tmp_path, memory_max=f"{8 * GB}\n", memory_swap_max="0\n", cpu_max="max 100000\n")
    (ziel.parent / "memory.max").write_text(f"{12 * GB}\n")
    g = H.begrenzung(proc, wurzel)
    assert (g["ram_gb"], g["swap_gb"], g["cpu_zeit"], g["gruppe"]) == (8.0, 0.0, None, "/system.slice/run-1.scope")
    (ziel.parent / "memory.max").write_text(f"{6 * GB}\n")
    (ziel / "cpu.max").write_text("150000 100000\n")
    g = H.begrenzung(proc, wurzel)
    assert g["ram_gb"] == 6.0 and g["cpu_zeit"] == 1.5


def test_ohne_grenze_oder_ohne_cgroup_ist_nichts_begrenzt(tmp_path):
    proc, wurzel, _ = _cgroup(tmp_path, pfad="/", memory_max="max\n")
    assert H.begrenzung(proc, wurzel)["ram_gb"] is None
    leer = H.begrenzung(tmp_path / "nichts", tmp_path / "nichts")
    assert leer == {"gruppe": None, "ram_gb": None, "swap_gb": None, "cpu_zeit": None}


def test_die_klasse_lehnt_eine_maschine_ab_die_nicht_zu_ihr_passt():
    assert not H.klasse_passt("k1", 2, 8.0) and not H.klasse_passt("k2", 4, 15.61) and not H.klasse_passt("k3", 8, 31.3)
    assert "4 vCPU" in H.klasse_passt("k1", 4, 8.0) and "15,6 GB" in H.klasse_passt("k1", 2, 15.61)
    assert H.klasse_passt("k3", 4, 15.6) and H.klasse_passt("k2", 4, 8.0)


def test_klasse_1_nimmt_das_referenzmodell_und_klasse_2_beide_fassungen_des_9b():
    assert H.KLASSEN["k1"]["modelle"] == ("4b",) and set(H.KLASSEN["k2"]["modelle"]) == {"q6", "q5", "q4"}
    m, r = H.modell_angabe("4b"), H.live.CFG["modell"]
    assert (m["repo"], m["revision"], m["datei"], m["bytes"], m["sha256"]) == (r["repo"], r["revision"], r["datei"], r["bytes"], r["sha256"])


def test_begrenzt_wird_auf_einen_thread_je_echtem_kern_ohne_swap(monkeypatch):
    assert H.cpu_auswahl(KERNE, 2) == [0, 2] and H.cpu_auswahl([[0, 1]], 2) == [0, 1] and H.cpu_auswahl([], 2) == []
    argv = H.begrenzt_argv("k1", KERNE, ["py", "x.py", "matrix"], {"PATH": "/p", "GITHUB_STEP_SUMMARY": "/s", "VYVY_DIENST_TOKEN": "geheim", "HF_TOKEN": "geheim"}, 1001, 118)
    w = " ".join(argv)
    assert argv[:3] == ["sudo", "-n", "systemd-run"] and "--scope" in argv and "--uid=1001" in argv and "--gid=118" in argv
    assert "AllowedCPUs=0,2" in argv and f"MemoryMax={8 * GB}" in argv and "MemorySwapMax=0" in argv
    assert "PATH=/p" in argv and "GITHUB_STEP_SUMMARY=/s" in argv and "geheim" not in w and argv[-3:] == ["py", "x.py", "matrix"]


def test_die_beschreibung_sagt_was_begrenzt_wurde_und_was_nicht():
    t = H.beschreibe([0, 2], KERNE, 4, 8.0, {"gruppe": "/x", "ram_gb": 8.0, "swap_gb": 0.0, "cpu_zeit": None})
    assert "2 von 4 vCPU (0, 2)" in t and "2 echten Kernen" in t and "je ein Thread" in t and "8,0 GB" in t and "Swap gesperrt" in t
    t = H.beschreibe([0, 1, 2, 3], KERNE, 4, 15.61, {"gruppe": "/x", "ram_gb": None, "swap_gb": None, "cpu_zeit": None})
    assert "4 vCPU" in t and "2 echten Kernen" in t and "je zwei Threads" in t and "nicht begrenzt" in t and "von 4" not in t


def test_die_serverzeile_bekommt_die_threads_der_begrenzung_und_behaelt_die_pflicht_flags():
    from vyvy_core.slot_broker import flags_missing

    alt = H.live.server_befehl("s", "m.gguf", True, 4)
    neu = H.server_zeile(alt, 2, 8090, False)
    assert neu[neu.index("-t") + 1] == "2" and neu[neu.index("--port") + 1] == "8090" and not flags_missing(neu) and "--no-repack" not in neu
    assert [a for i, a in enumerate(alt) if i not in (alt.index("-t") + 1, alt.index("--port") + 1)] == [a for i, a in enumerate(neu) if i not in (neu.index("-t") + 1, neu.index("--port") + 1)]
    assert H.server_zeile(alt, 2, 8090, True)[-1] == "--no-repack"


def test_der_produktstart_sieht_ram_und_threads_der_gruppe_und_stellt_danach_alles_zurueck(monkeypatch):
    monkeypatch.setattr(H.live, "ram_gb", lambda: 15.6)
    alt = H.live.server_befehl, H.live.ram_gb
    with H.produktstart(2, 8.0, False):
        assert H.live.ram_gb() == 8.0
        z = H.live.server_befehl("s", "m", True, 4)
        assert z[z.index("-t") + 1] == "2" and z[z.index("--port") + 1] == str(H.PORT_MITSCHRIFT)
    assert (H.live.server_befehl, H.live.ram_gb) == alt


# ---- Rechenkern ----
def test_der_rechenkern_nutzt_die_schalter_des_starts_und_faellt_sonst_auf_die_ordnerkopie_zurueck(monkeypatch):
    for k in ("VYVY_KERN", "VYVY_REPACK", "VYVY_SERVER_BIN"):
        monkeypatch.setenv(k, "alt")
    monkeypatch.setattr(H, "schalter_da", lambda name: False)
    assert H.kern_einstellen("avx2", "aus") == {"weg": "gefilterte Ordnerkopie", "repack_von_hand": True}
    assert Path(os.environ["VYVY_SERVER_BIN"]).as_posix().endswith("-avx2/llama-server") and "VYVY_KERN" not in os.environ
    assert H.kern_einstellen("auto", "auto") == {"weg": "Auswahl des Modellservers", "repack_von_hand": False} and "VYVY_SERVER_BIN" not in os.environ
    monkeypatch.setattr(H, "schalter_da", lambda name: True)
    assert H.kern_einstellen("avx2", "aus") == {"weg": "VYVY_KERN", "repack_von_hand": False}
    assert (os.environ["VYVY_KERN"], os.environ["VYVY_REPACK"]) == ("avx2", "aus") and "VYVY_SERVER_BIN" not in os.environ


def test_verglichen_wird_nur_auf_einer_cpu_mit_avx512():
    assert H.varianten(["avx2", "bmi2", "f16c", "fma"]) == ["auto"]
    assert H.varianten(["avx2", "avx512f", "avx512bw", "avx512dq", "avx512vl"]) == ["auto", "avx2"]
    assert H.kern_stimmt("avx2", "haswell") and not H.kern_stimmt("avx2", "sapphirerapids") and H.kern_stimmt("auto", "zen4") and not H.kern_stimmt("auto", "unbekannt")


# ---- Slot-Ordner ----
def test_ein_zu_kleines_dev_shm_wird_erkannt_und_der_andere_ordner_genannt(tmp_path):
    mounts = tmp_path / "mounts"
    mounts.write_text(f"overlay / overlay rw 0 0\nshm {tmp_path}/shm tmpfs rw 0 0\n/dev/sdb1 {tmp_path}/platte ext4 rw 0 0\n")
    shm, platte = tmp_path / "shm" / "vyvy-slots", tmp_path / "platte" / "slots"
    shm.parent.mkdir()
    platte.parent.mkdir()
    w = H.slot_ordner_waehlen([shm, platte], frei=lambda p: 64 * 1024**2 if p.name == "shm" else 20 * GB, mounts=mounts)
    assert w["pfad"] == str(platte) and w["dateisystem"] == "ext4" and w["im_arbeitsspeicher"] is False and "0,06 GB" in w["grund"]
    w = H.slot_ordner_waehlen([shm, platte], frei=lambda p: 7 * GB, mounts=mounts)
    assert w["pfad"] == str(shm) and w["dateisystem"] == "tmpfs" and w["im_arbeitsspeicher"] is True and w["grund"] == ""


# ---- Speicher und Swap ----
def _proc(tmp_path, *, swap_frei=4000, ein=10, aus=20, frei=9000):
    proc = tmp_path / "proc"
    for pid, (hwm, rss, anon) in {"7": (3000, 2900, 1000), "8": (200, 150, 140)}.items():
        (proc / pid).mkdir(parents=True, exist_ok=True)
        (proc / pid / "status").write_text(f"Name:\tx\nVmHWM:\t{hwm * 1024} kB\nVmRSS:\t{rss * 1024} kB\nRssAnon:\t{anon * 1024} kB\n")
    (proc / "meminfo").write_text(f"MemTotal: 16000000 kB\nMemAvailable: {frei * 1024} kB\nSwapTotal: {4096 * 1024} kB\nSwapFree: {swap_frei * 1024} kB\n")
    (proc / "vmstat").write_text(f"nr_free_pages 1\npswpin {ein}\npswpout {aus}\n")
    return proc


def test_die_swap_zaehler_belegen_ob_etwas_ausgelagert_wurde(tmp_path):
    proc = _proc(tmp_path)
    ram = H.Speicher(lambda: {"server": 7, "dienst": 8}, proc=proc)
    ram.lies()
    _proc(tmp_path, swap_frei=3900, ein=10, aus=50, frei=5000)
    ram.lies()
    w = ram.werte()
    assert w["swap"] == {"groesse_gb": 4.0, "belegt_start_gb": 0.09, "belegt_max_gb": 0.19, "seiten_ein": 0, "seiten_aus": 30}
    assert (w["spitze_rss_gb"], w["spitze_ohne_datei_gb"], w["spitze_dienst_gb"]) == (2.93, 0.98, 0.2) and w["kleinste_freie_menge_gb"] == 4.88
    assert "gruppe" not in w


def test_in_einer_gruppe_zaehlen_ihre_eigene_spitze_und_ihre_ereignisse(tmp_path):
    _, _, ziel = _cgroup(tmp_path, memory_max=f"{8 * GB}\n", memory_swap_max="0\n", memory_peak=f"{6 * GB}\n", memory_current=f"{5 * GB}\n", memory_swap_current="0\n",
                         memory_stat=f"anon {2 * GB}\nfile {3 * GB}\nshmem {1 * GB}\n", memory_events="low 0\nhigh 0\nmax 12\noom 0\noom_kill 0\n")
    slots = tmp_path / "slots"
    slots.mkdir()
    (slots / "vorspann-a.bin").write_bytes(b"x" * 1024**2)
    ram = H.Speicher(lambda: {"server": 7, "dienst": None}, slots=slots, gruppe=ziel, proc=_proc(tmp_path / "p"))
    ram.lies()
    w = ram.werte()
    assert w["gruppe"] == {"grenze_gb": 8.0, "spitze_gb": 6.0, "nicht_verdraengbar_gb": 3.0, "swap_grenze_gb": 0.0, "swap_belegt_max_gb": 0.0, "an_der_grenze": 12, "oom_kill": 0}
    assert w["spitze_slots_gb"] == 0.0 and w["spitze_dienst_gb"] is None, "kein Dienst: nicht gemessen statt 0"


def test_ohne_zaehler_gilt_nichts_als_gemessen(tmp_path):
    w = H.Speicher(lambda: {"server": 7}, proc=tmp_path / "leer").werte()
    assert w["swap"] is None and w["kleinste_freie_menge_gb"] is None and w["spitze_rss_gb"] is None
    t = H.tabelle([*SAETZE[:-1], {"art": "speicher", "variante": "auto", "phase": "kalt", **w}])
    assert "kein Swap benutzt" not in t and re.search(r"\| Swap \| nicht messbar", t)


# ---- Kaltstart ----
def test_der_seitencache_wird_seitenweise_gemessen(tmp_path):
    f = tmp_path / "m.bin"
    f.write_bytes(os.urandom(3 * 1024**2))
    f.read_bytes()
    assert H.im_cache(f) is None or H.im_cache(f) > 0.9
    assert H.im_cache(tmp_path / "fehlt") is None


def test_kalt_heisst_nachgewiesen_leer_und_sonst_steht_es_da(tmp_path, monkeypatch):
    f = tmp_path / "m.bin"
    f.write_bytes(b"x")
    wege, anteile = [], iter([1.0, 0.8, 0.0])
    monkeypatch.setattr(H, "_drop_caches", lambda p: wege.append("drop"))
    monkeypatch.setattr(H, "_fadvise", lambda p: wege.append("fadvise"))
    monkeypatch.setattr(H, "im_cache", lambda p: next(anteile))
    assert H.cache_leeren(f) == {"vorher": 1.0, "nachher": 0.0, "weg": "posix_fadvise", "kalt": True} and wege == ["drop", "fadvise"]
    monkeypatch.setattr(H, "im_cache", lambda p: None)
    assert H.cache_leeren(f)["kalt"] is False, "nicht messbar ist nicht belegt"


def test_bereit_ist_der_vorspann_erst_wenn_alle_dateien_da_sind_und_ruhen(tmp_path, monkeypatch):
    monkeypatch.setattr(H.live, "slot_ordner", lambda: tmp_path)
    monkeypatch.setattr(H, "RUHE_S", 0.3)
    for i in range(2):
        (tmp_path / f"vorspann-{i}.bin").write_bytes(b"x" * 10)
    (tmp_path / "vorspann-3.bin.teil").write_bytes(b"x")
    t0 = H.time.monotonic()
    assert H.vorspann_abwarten(t0, 3, 0.8)["bereit_s"] is None
    v = H.vorspann_abwarten(H.time.monotonic(), 2, 5)
    assert v["bereit_s"] is not None and v["bereit_s"] < 0.3 and v["dateien"] == 2


def test_ein_link_auf_die_platten_kopie_zaehlt_als_bereit_aber_nicht_als_arbeitsspeicher(tmp_path, monkeypatch):
    slots, platte = tmp_path / "slots", tmp_path / "platte"
    slots.mkdir()
    platte.mkdir()
    (platte / "kopie").write_bytes(b"x" * 3 * 1024**2)
    (slots / "vorspann-a.platte").symlink_to(platte / "kopie")
    (slots / "vorspann-b.bin").write_bytes(b"x" * 1024**2)
    (slots / "vorspann-b.platte").symlink_to(platte / "kopie")
    monkeypatch.setattr(H.live, "slot_ordner", lambda: slots)
    monkeypatch.setattr(H, "RUHE_S", 0.2)
    v = H.vorspann_abwarten(H.time.monotonic(), 2, 5)
    assert v["bereit_s"] is not None and v["dateien"] == 2, "dieselbe Fassung als Datei und als Link zählt einmal"
    ram = H.Speicher(lambda: {}, slots=slots, proc=tmp_path / "leer")
    ram.werte()
    assert ram.hoch["slots"] == 1024


# ---- Mitschrift ----
def test_ein_abbruch_des_dienstes_erreicht_den_modellserver(monkeypatch):
    """Rechnet der Dienst im Hintergrund weiter vor und kommt eine Frage, trennt er die Verbindung. Bliebe sie zum Modellserver offen, rechnete der weiter und verfälschte die Zeit der Frage."""
    import socket
    import threading

    horcher = socket.create_server(("127.0.0.1", 0))
    getrennt, da = threading.Event(), threading.Event()

    def server():
        c, _ = horcher.accept()
        while not c.recv(65536).endswith(b"{}"):
            pass
        da.set()
        if c.recv(1) == b"":
            getrennt.set()

    threading.Thread(target=server, daemon=True).start()
    mit = H.Mitschrift(horcht=0, ziel=horcher.getsockname()[1])
    try:
        k = socket.create_connection(("127.0.0.1", mit.httpd.server_address[1]))
        k.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\n\r\n{}")
        assert da.wait(5) and mit.laufend == 1
        k.close()
        assert getrennt.wait(5)
        for _ in range(50):
            if mit.laufend == 0:
                break
            H.time.sleep(0.1)
        assert mit.laufend == 0 and mit.aufrufe == []
    finally:
        mit.ende()
        horcher.close()


def test_was_vor_der_frage_begann_zaehlt_nicht_zu_ihr():
    mit = H.Mitschrift(horcht=0, ziel=1)
    try:
        beginn = H.time.perf_counter()
        mit.leeren()
        mit.merke(beginn, {"prompt_n": 1})
        mit.merke(H.time.perf_counter(), {"prompt_n": 2})
        assert mit.aufrufe == [{"prompt_n": 2}]
    finally:
        mit.ende()


# ---- Tabelle ----
SAETZE = [
    {"art": "maschine", "klasse": "k1", "modell": "4b", "datei": "Qwen3.5-4B-Q4_K_M.gguf", "cpu": "AMD EPYC 7763 64-Core Processor", "befund": "2 von 4 vCPU (0, 2)", "stand": "abc1234", "platten_kopie": False,
     "slot_ordner": {"pfad": "/home/x/slots", "dateisystem": "ext4", "frei_gb": 20.0, "im_arbeitsspeicher": False, "grund": "/dev/shm/vyvy-slots hat nur 0,06 GB frei"}, "befehlssatz": ["avx2"]},
    {"art": "start", "variante": "auto", "phase": "kalt", "kern": "haswell", "dienst_bereit_s": 21.4, "modell_bereit_s": 19.0, "gelesen_gb": 2.5, "datei_gb": 2.55, "seitencache": {"vorher": 1.0, "nachher": 0.0, "weg": "drop_caches", "kalt": True}},
    {"art": "vorspann", "variante": "auto", "phase": "kalt", "bereit_s": 380.2, "dateien": 4, "quelle": "neu gerechnet"},
    {"art": "frage", "variante": "auto", "phase": "kalt", "vorspann": "bereit", "http": 200, "dauer_s": 25.1, "sauber": True, "prefill_tok_s": 20.0, "erzeugung_tok_s": 8.5},
    {"art": "frage", "variante": "auto", "phase": "kalt", "vorspann": "bereit", "http": 200, "dauer_s": 26.3, "sauber": True, "vorrechnen_unterbrochen": True, "prefill_tok_s": 20.0, "erzeugung_tok_s": 8.4},
    {"art": "start", "variante": "auto", "phase": "warm", "kern": "haswell", "dienst_bereit_s": 6.2, "modell_bereit_s": 4.0, "gelesen_gb": 0.0},
    {"art": "vorspann", "variante": "auto", "phase": "warm", "bereit_s": None, "dateien": 2, "quelle": "neu gerechnet"},
    {"art": "frage", "variante": "auto", "phase": "warm", "vorspann": "ohne", "http": 200, "dauer_s": 131.0, "sauber": False, "prefill_tok_s": 23.0, "erzeugung_tok_s": 8.8},
    {"art": "speicher", "variante": "auto", "phase": "kalt", "spitze_rss_gb": 4.1, "spitze_ohne_datei_gb": 1.9, "spitze_dienst_gb": 0.2, "spitze_slots_gb": 0.6, "spitze_zusammen_gb": 4.8, "kleinste_freie_menge_gb": 9.1,
     "swap": {"groesse_gb": 4.0, "belegt_start_gb": 0.0, "belegt_max_gb": 0.0, "seiten_ein": 0, "seiten_aus": 0},
     "gruppe": {"grenze_gb": 8.0, "spitze_gb": 5.5, "nicht_verdraengbar_gb": 2.7, "swap_grenze_gb": 0.0, "swap_belegt_max_gb": 0.0, "an_der_grenze": 0, "oom_kill": 0}},
]


def test_die_tabelle_nennt_cpu_begrenzung_slot_ordner_und_swap_und_verschweigt_keine_luecke():
    t = H.tabelle(SAETZE)
    for soll in ("AMD EPYC 7763", "2 von 4 vCPU (0, 2)", "21,4 s", "380,2 s", "25,1 / 26,3 s", "131,0 s", "0,06 GB", "ext4", "drop_caches", "2,50 von 2,55 GB gelesen", "8,0 GB", "kein Swap benutzt", "haswell"):
        assert soll in t, soll
    assert "nicht erreicht" in t, "der Vorspann nach dem Warmstart war nicht fertig"
    assert "Antwort falsch" in t and "2 von 2 richtig; 1 davon unterbrach das Vorrechnen" in t
    assert not re.search(r"\d\.\d+ (s|GB)\b", t), "Zahlen mit Komma"
    breiten = {z.count("|") for z in t.splitlines() if z.startswith("|")}
    assert len(breiten) == 1, "jede Zeile hat gleich viele Spalten"


def test_ein_benutzter_swap_faellt_in_der_tabelle_auf():
    s = json.loads(json.dumps(SAETZE))
    s[-1]["swap"].update(belegt_max_gb=0.4, seiten_aus=100000)
    t = H.tabelle(s)
    assert "kein Swap benutzt" not in t and "100000" in t


# ---- der ganze Ablauf mit einem Ersatz-Modellserver ----
ERSATZ = '''import json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
a = sys.argv
if "--version" in a:
    print("version: 1 (ersatz)")  # ohne Stand gäbe es keine Kopie auf der Platte
    raise SystemExit(0)
if "--help" in a:
    print("--reasoning")
    raise SystemExit
ordner, warm = a[a.index("--slot-save-path") + 1], set()
class H(BaseHTTPRequestHandler):
    def log_message(self, *x): pass
    def sende(self, doc, code=200):
        raw = json.dumps(doc).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        self.sende([{{"id": 0}}, {{"id": 1}}] if self.path == "/slots" else {{"status": "ok"}})
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.startswith("/slots/"):
            slot, was = int(self.path.split("/")[2].split("?")[0]), self.path.split("=")[1]
            if was == "erase": warm.discard(slot); return self.sende({{}})
            pfad = os.path.join(ordner, d["filename"])
            if was == "save": open(pfad, "wb").write(b"x" * 1000); warm.add(slot); return self.sende({{"n_saved": 5}})
            if os.path.exists(pfad): warm.add(slot); return self.sende({{"n_restored": 5}})
            return self.sende({{}}, 400)
        c = 2500 if d.get("id_slot") in warm else 0
        self.sende({{"choices": [{{"message": {{"content": "Hallo"}}, "finish_reason": "stop"}}], "usage": {{}}, "timings": {{"prompt_n": 2537 - c, "cache_n": c, "prompt_ms": 100.0, "predicted_n": 5, "predicted_ms": 50.0}}}})
ThreadingHTTPServer(("127.0.0.1", int(a[a.index("--port") + 1])), H).serve_forever()
'''


def _freier_port():
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


BENCH = '''import json, sys
print("load_backend: loaded CPU backend from /x/libggml-cpu-haswell.so", file=sys.stderr)
print(json.dumps([{{"n_prompt": 512, "avg_ts": 15.78, "stddev_ts": 0.04}}, {{"n_prompt": 0, "avg_ts": 3.62, "stddev_ts": 0.01}}]))
'''


def test_der_ganze_ablauf_kalt_warm_vergleich_mit_und_ohne_vorspann(tmp_path, monkeypatch):
    """Der echte Dienst über den Startweg des Produkts, davor ein Ersatz-Modellserver, auf einer nachgestellten CPU mit AVX-512."""
    import hashlib

    home = tmp_path / "live"
    (home / "modelle").mkdir(parents=True)
    cfg = json.loads(json.dumps(H.live.CFG))
    cfg["ports"] = {"modell": _freier_port(), "dienst": _freier_port()}
    cfg["modell"].update(bytes=6, sha256=hashlib.sha256(b"modell").hexdigest())
    (home / "modelle" / cfg["modell"]["datei"]).write_bytes(b"modell")
    monkeypatch.setattr(H.live, "HOME", home)
    monkeypatch.setattr(H.live, "CFG", cfg)
    for name, text in (("llama-server", ERSATZ), ("llama-bench", BENCH)):
        f = H.live.binaer_pfad().with_name(name)
        f.parent.mkdir(parents=True, exist_ok=True)
        ersatzprogramm(f, text.format())
    H.avx2_kopie()

    def warte(url, bis):  # wie live.warte, ohne die 2 s zwischen zwei Blicken
        while H.time.time() < bis:
            if H._gesund(url):
                return True
            H.time.sleep(0.1)
        return False

    for ziel, name, wert in ((H.live, "warte", warte), (H.live, "ocr_bereit", lambda: True), (H.live, "ram_gb", lambda: 15.6), (H.live, "slot_ordner", lambda: tmp_path / "slots"),
                             (H, "PORT_SERVER", cfg["ports"]["modell"]), (H, "PORT_MITSCHRIFT", _freier_port()), (H, "RUHE_S", 0.3), (H, "schalter_da", lambda name: False), (H, "nutzbare_vcpu", lambda: [0, 1, 2, 3]),
                             (H, "maschine", lambda: {"cpu": "Attrappe", "logisch": 4, "kerne": KERNE, "ram_gb": 15.6, "befehlssatz": ["avx2", *H.AVX512]}),
                             (H, "begrenzung", lambda *a: {"gruppe": None, "ram_gb": None, "swap_gb": None, "cpu_zeit": None}),
                             (H, "cache_leeren", lambda p: {"vorher": 1.0, "nachher": 0.0, "weg": "drop_caches", "kalt": True}),
                             (H, "geladener_kern", lambda log: "haswell" if "VYVY_SERVER_BIN" in os.environ else "sapphirerapids")):
        monkeypatch.setattr(ziel, name, wert)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    for k in ("VYVY_PROFIL", "VYVY_EXTERN", "VYVY_SLOT_ORDNER", "VYVY_VORSPANN_ORDNER", "VYVY_SERVER_BIN", "VYVY_KERN", "VYVY_REPACK", "VYVY_START_FRIST_S"):
        monkeypatch.setenv(k, "")
        monkeypatch.delenv(k)
    assert H.matrix("k2", "4b", fragen=2) == 0
    s = [json.loads(z) for z in (home / "cpu_levers.jsonl").read_text(encoding="utf-8").splitlines()]
    starts = {x["phase"]: x for x in s if x["art"] == "start"}
    assert list(starts) == ["kalt", "warm", "vergleich"] and all(x["dienst_bereit_s"] >= x["modell_bereit_s"] >= 0 for x in starts.values())
    assert starts["vergleich"]["kern"] == "haswell" and starts["vergleich"]["kern_weg"] == "gefilterte Ordnerkopie" and starts["kalt"]["kern"] == "sapphirerapids"
    assert starts["warm"]["beenden_s"] < 10, "beendete Prozesse werden eingesammelt, sonst wartet das Beenden je 30 s auf einen Zombie"
    assert [x["bereit_s"] is not None and x["dateien"] >= 4 for x in s if x["art"] == "vorspann"] == [True] * 3
    fragen = [x for x in s if x["art"] == "frage"]
    assert [(x["phase"], x["vorspann"]) for x in fragen] == [("kalt", "bereit")] * 2 + [("warm", "bereit"), ("warm", "ohne")] + [("vergleich", "bereit")] * 2 + [("vergleich", "ohne")]
    assert all(x["http"] == 200 and x["vorspann_genutzt"] == (x["vorspann"] == "bereit") for x in fragen)
    assert [x["variante"] for x in s if x["art"] == "bench"] == ["auto", "avx2"] and len([x for x in s if x["art"] == "speicher"]) == 3
    t = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "Attrappe; AVX-512: ja" in t and "AVX2 erzwungen" in t and "15,8 ± 0,04 / 3,6 ± 0,01" in t and "Fehler" not in t
    assert os.environ["VYVY_START_FRIST_S"] == "600", "ein abgestürzter Modellserver darf nicht 30 Minuten lang abgewartet werden"
    assert not H.live.lebt(home / "modell.pid") and not H.live.lebt(home / "dienst.pid") and not list(home.glob("matrix-vorspann-*"))


# ---- Arbeitsablauf ----
WF = ROOT / ".github" / "workflows" / "hardware-matrix.yml"


def test_der_ablauf_startet_nur_von_hand_liest_nur_und_nutzt_die_kostenlosen_laeufer():
    t = WF.read_text(encoding="utf-8")
    ausloeser = re.search(r"(?ms)^on:\n(.*?)(?=^\S)", t).group(1)
    assert re.findall(r"(?m)^  (\w+):", ausloeser) == ["workflow_dispatch"]
    assert re.search(r"(?m)^permissions:\n  contents: read\n\n", t) and "secrets." not in t and "actions/cache" not in t
    assert set(re.findall(r"runs-on: (\S+)", t)) == {"ubuntu-latest"}
    minuten = [int(x) for x in re.findall(r"timeout-minutes: (\d+)", t)]
    assert max(minuten) <= 90 and len(minuten) >= 2, "auch der Messschritt ist begrenzt, damit die Rohdaten danach noch hochgeladen werden"


def test_der_ablauf_nutzt_dieselben_festen_aktionen_wie_die_anderen():
    t = WF.read_text(encoding="utf-8")
    andere = "\n".join(p.read_text(encoding="utf-8") for p in WF.parent.glob("*.yml") if p != WF)
    aktionen = re.findall(r"uses: (\S+)", t)
    assert len(aktionen) >= 3 and all(re.search(r"@[0-9a-f]{40}$", a) and a in andere for a in aktionen)


def test_der_ablauf_deckt_klasse_1_und_2_ab_und_laedt_keine_gewichte_hoch():
    t = WF.read_text(encoding="utf-8")
    for auftrag in ("k1-4b", "k2-q6", "k2-q5", "k2-q4"):
        klasse, modell = auftrag.split("-")
        assert auftrag in t and modell in H.KLASSEN[klasse]["modelle"]
    assert "laufnummer" in t and "fail-fast: false" in t and "--begrenzen" in t and "if: always()" in t
    hochladen = t.split("upload-artifact@")[1]
    assert "cpu_levers.jsonl" in hochladen and not re.search(r"gguf|modelle|slots|vorspann", hochladen)
