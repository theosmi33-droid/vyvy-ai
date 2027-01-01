"""Auswertung des Netznachweises (tools/netznachweis_windows.py): Was aus dem Paket nach außen geht, muss gezählt werden; was fehlt, darf nie als bestanden gelten. Ohne Windows prüfbar."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import netznachweis_windows as NN  # noqa: E402

MARKE = "\\a\\repo\\paket\\"
APP = "\\device\\harddiskvolume4\\a\\repo\\paket\\python\\python.exe"


def ereignis(kennung: int, pid: int = 4, **daten) -> str:
    felder = "".join(f"<Data Name='{k}'>{v}</Data>" for k, v in daten.items())
    return f"<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><EventID>{kennung}</EventID><Execution ProcessID='{pid}' ThreadID='8'/></System><EventData>{felder}</EventData></Event>"


def verbindung(pid: int, ziel: str, programm: str = APP, kennung: int = 5156, quelle: str = "127.0.0.1") -> str:
    return ereignis(kennung, ProcessID=pid, Application=programm, SourceAddress=quelle, SourcePort=50000, DestAddress=ziel, DestPort=443)


def test_ereignisse_werden_gelesen_auch_leer():
    assert NN.ereignisse("") == [] and NN.ereignisse("﻿  ") == []
    [e] = NN.ereignisse(ereignis(3006, pid=77, QueryName="example.invalid"))
    assert e == {"id": 3006, "pid": 77, "daten": {"queryname": "example.invalid"}}


def test_der_prozessbaum_folgt_den_kindern_und_den_enkeln():
    neu = NN.ereignisse(ereignis(4688, NewProcessId="0x64", ProcessId="0x1", NewProcessName="C:\\p\\python.exe")
                        + ereignis(4688, NewProcessId="0x65", ProcessId="0x64", NewProcessName="C:\\p\\llama-server.exe")
                        + ereignis(4688, NewProcessId="0x66", ProcessId="0x65", NewProcessName="C:\\p\\tesseract.exe")
                        + ereignis(4688, NewProcessId="0x99", ProcessId="0x2", NewProcessName="C:\\Windows\\svchost.exe"))
    pids, programme = NN.nachkommen(neu, 100)
    assert pids == {100, 101, 102} and programme == {"python.exe", "llama-server.exe", "tesseract.exe"}


def test_gezaehlt_wird_was_im_baum_oder_im_paketordner_liegt():
    netz = NN.ereignisse(verbindung(100, "127.0.0.1")
                         + verbindung(100, "93.184.216.34", quelle="10.0.0.5")
                         + verbindung(101, "198.51.100.7", programm="\\device\\harddiskvolume4\\windows\\system32\\curl.exe", kennung=5157, quelle="10.0.0.5")  # Kind aus Windows selbst
                         + verbindung(999, "198.51.100.8", quelle="10.0.0.5")  # fremde Kennung, aber Programm aus dem Paket
                         + verbindung(555, "198.51.100.9", programm="\\device\\harddiskvolume4\\windows\\system32\\svchost.exe", quelle="10.0.0.5")  # gehört nicht zu Vyvy
                         + ereignis(5154, ProcessId=100, Application=APP, SourceAddress="127.0.0.1", SourcePort=8000)
                         + ereignis(5154, ProcessId=100, Application=APP, SourceAddress="0.0.0.0", SourcePort=8001))
    r = NN.auswerten(netz, [], {100, 101}, MARKE, "BAU-PC")
    assert r["oertlich"] == 1 and r["lauscht_oertlich"] == 1 and r["lauscht_offen"] == ["python.exe 0.0.0.0:8001"]
    assert [z.split(" -> ")[1] for z in r["nach_aussen"]] == ["93.184.216.34:443", "198.51.100.7:443 (gesperrt)", "198.51.100.8:443"]


def test_namensabfragen_zaehlen_nur_fuer_den_baum_und_oertliche_namen_getrennt():
    dns = NN.ereignisse("".join(ereignis(3006, pid=p, QueryName=n) for p, n in ((100, "localhost"), (100, "bau-pc"), (100, "huggingface.co"), (7, "fremd.example"))))
    r = NN.auswerten([], dns, {100}, MARKE, "BAU-PC")
    assert r["namen_nach_aussen"] == ["huggingface.co"] and r["namen_oertlich"] == 2


def test_die_gegenprobe_muss_verbindung_und_namensabfrage_zeigen():
    netz = NN.ereignisse(verbindung(5, NN.PROBE_TCP, quelle="10.0.0.5") + verbindung(5, NN.PROBE_UDP, quelle="10.0.0.5"))
    dns = NN.ereignisse(ereignis(3006, pid=5, QueryName=NN.PROBE_NAME))
    assert NN.gegenprobe_fehlt(NN.auswerten(netz, dns, {5}, MARKE, "x")) == []
    assert len(NN.gegenprobe_fehlt(NN.auswerten([], [], {5}, MARKE, "x"))) == 3


def test_bestanden_nur_wenn_nichts_nach_aussen_geht_und_alles_gelaufen_ist():
    gut = NN.auswerten(NN.ereignisse(verbindung(100, "127.0.0.1")), [], {100}, MARKE, "x")
    schritte, programme = [{"name": "Frage", "ok": True, "stand": "fertig", "sekunden": 1}], {"llama-server.exe", "tesseract.exe"}
    assert NN.bestanden(gut, schritte, programme) == []
    assert "tesseract.exe ist nicht gelaufen" in NN.bestanden(gut, schritte, {"llama-server.exe"})
    assert NN.bestanden(gut, [{"name": "Frage", "ok": False, "stand": "fehler", "sekunden": 1}], programme) == ["Schritt nicht ausgeführt: Frage (fehler)"]
    assert NN.bestanden(NN.auswerten([], [], {100}, MARKE, "x"), schritte, programme) == ["keine einzige örtliche Verbindung protokolliert: Das Protokoll ist unvollständig"]
    schlecht = NN.auswerten(NN.ereignisse(verbindung(100, "127.0.0.1") + verbindung(100, "203.0.113.4", quelle="10.0.0.5")), [], {100}, MARKE, "x")
    assert NN.bestanden(schlecht, schritte, programme) == ["1 Verbindungen nach außen"]


def test_der_bericht_nennt_das_ergebnis_und_die_grenzen():
    r = NN.auswerten(NN.ereignisse(verbindung(100, "127.0.0.1")), [], {100}, MARKE, "x")
    doc = {"datum": "01.01.2027 10:00", "paket": "abc", "windows": "Windows 10", "dauer_s": 200, "nachlauf_s": 120, "prozesse": 3, "programme": ["python.exe"], "gegenprobe_fehlt": [], "betrieb": r,
           "schritte": [{"name": "Seite laden", "ok": True, "stand": "ok", "sekunden": 1.0}], "gruende": []}
    text = NN.bericht(doc)
    assert "BESTANDEN – 0 Verbindungen und 0 Namensabfragen nach außen" in text and "Browser" in text and "keine Freigabe" in text
    assert "NICHT BESTANDEN – 1 Verbindungen nach außen" in NN.bericht({**doc, "gruende": ["1 Verbindungen nach außen"]})


def test_die_modelle_werden_uebernommen_ohne_die_quelle_zu_aendern(tmp_path):
    quelle = tmp_path / "q"
    quelle.mkdir()
    for name in ("a.gguf", "a.gguf.geprueft", "fremd.txt"):
        (quelle / name).write_text(name, encoding="utf-8")
    assert NN.uebernimm_modelle(quelle, tmp_path / "z") == ["a.gguf", "a.gguf.geprueft"]
    assert sorted(p.name for p in quelle.iterdir()) == ["a.gguf", "a.gguf.geprueft", "fremd.txt"]
    assert (tmp_path / "z" / "a.gguf").stat().st_mtime_ns == (quelle / "a.gguf").stat().st_mtime_ns  # sonst gälte der Prüfvermerk nicht mehr
