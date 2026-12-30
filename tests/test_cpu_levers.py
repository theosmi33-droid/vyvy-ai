"""CPU-Hebel (tools/benchmark/cpu_levers.py): die Läufe unterscheiden sich nur in dem, was ihr Name sagt, behalten die Pflicht-Flags der Isolation und lesen die Zeiten des Servers richtig. Nachweisstand: Attrappe;
die Messwerte stehen in research/DECISIONS.md."""

import json
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "benchmark"))
import cpu_levers as H  # noqa: E402

from vyvy_core.slot_broker import flags_missing  # noqa: E402

KERNE = [[0, 1], [2, 3]]


@pytest.mark.parametrize("name", sorted(H.LAEUFE))
def test_jeder_lauf_behaelt_die_pflicht_flags_und_den_kleinen_stapel(name):
    argv = H.server_argv(name, Path("m.gguf"), KERNE, 4)
    w = " ".join(argv)
    assert not flags_missing(argv) and "--host 127.0.0.1" in w and "-b 128 -ub 128" in w and argv.count("-t") == 1
    assert ("-t 2 -C 0x5 --cpu-strict 1" in w) == (H.LAEUFE[name]["threads"] == "physisch")
    assert ("-avx2/llama-server" in Path(argv[0]).as_posix()) == (H.LAEUFE[name]["kern"] == "avx2")


def test_lauf_a_ist_die_zeile_des_produkts_und_c_unterscheidet_sich_von_b_nur_im_modell():
    assert H.server_argv("A2", Path("m"), KERNE, 4) == H.live.server_befehl(str(H.kern_ordner("alle") / "llama-server"), "m", True, 4)
    assert H.server_argv("A", Path("m"), KERNE, 4)[1:] == H.server_argv("A2", Path("m"), KERNE, 4)[1:]
    assert H.server_argv("B", Path("m"), KERNE, 4) == H.server_argv("C", Path("m"), KERNE, 4) and H.LAEUFE["B"]["modell"] != H.LAEUFE["C"]["modell"]
    assert "--spec-type" not in " ".join(H.bench_argv("D", Path("m"), KERNE, 4, 3)) and "-p 512 -n 128" in " ".join(H.bench_argv("A", Path("m"), KERNE, 4, 3))


def test_die_modelldateien_sind_gepinnt_und_apache():
    for kurz in H.MODELLE:
        m = H.modell_angabe(kurz)
        assert m["lizenz"] == "apache-2.0" and len(m["sha256"]) == 64 and len(m["revision"]) == 40 and m["bytes"] > 2.5e9
    q6 = H.modell_angabe("q6")
    assert (q6["sha256"], q6["revision"]) == (H.live.CFG["profile"]["alltag"]["sha256"], H.live.CFG["profile"]["alltag"]["revision"])


def test_echte_kerne_kommen_aus_der_topologie(tmp_path):
    for i, g in enumerate(("0-1", "0-1", "2,3", "2,3")):
        d = tmp_path / f"cpu{i}" / "topology"
        d.mkdir(parents=True)
        (d / "thread_siblings_list").write_text(g + "\n")
    assert H.geschwister(tmp_path) == KERNE
    assert H.thread_schalter("physisch", [], 4) == ["-t", "4"], "ohne Topologie gilt der heutige Start"


def test_die_antwort_ist_nur_mit_beiden_angaben_und_ohne_fremden_betrag_sauber():
    assert H.sauber("Rechnungsnummer 4711, Gesamtbetrag 1.190,00 Euro") and H.sauber("4711: 1.000,00 + 190,00 = 1.190,00")
    assert not H.sauber("Rechnungsnummer 4711") and not H.sauber("4711, 1.190,00 und 1.309,00 Euro") and not H.sauber("Nummer 4712, 1.190,00")


def test_das_scan_pdf_hat_keine_textschicht(tmp_path):
    from pypdf import PdfReader

    H.scan_pdf(tmp_path / "s.pdf")
    seiten = PdfReader(tmp_path / "s.pdf").pages
    assert len(seiten) == 1 and not (seiten[0].extract_text() or "").strip()


def test_die_mitschrift_reicht_durch_und_merkt_sich_nur_zeiten(monkeypatch):
    zeiten = {"prompt_n": 100, "prompt_ms": 5000.0, "cache_n": 40, "predicted_n": 20, "predicted_ms": 4000.0}

    class S(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            assert json.loads(self.rfile.read(int(self.headers["Content-Length"]))) == {"x": 1}
            raw = json.dumps({"choices": [{"message": {"content": "geheim"}}], "timings": zeiten}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    ziel = ThreadingHTTPServer(("127.0.0.1", 0), S)
    threading.Thread(target=ziel.serve_forever, daemon=True).start()
    monkeypatch.setattr(H, "PORT_SERVER", ziel.server_address[1])
    monkeypatch.setattr(H, "PORT_MITSCHRIFT", 0)
    mit = H.Mitschrift()
    try:
        for _ in range(2):
            req = urllib.request.Request(f"http://127.0.0.1:{mit.httpd.server_address[1]}/v1/chat/completions", data=b'{"x": 1}')
            assert json.loads(urllib.request.urlopen(req, timeout=10).read())["choices"][0]["message"]["content"] == "geheim"
    finally:
        mit.ende()
        ziel.shutdown()
        ziel.server_close()
    assert mit.aufrufe == [zeiten, zeiten]
    s = H.summe(mit.aufrufe)
    assert (s["prefill_tok_s"], s["erzeugung_tok_s"], s["prompt_token_aus_cache"], s["entwurf_token"]) == (20.0, 5.0, 80, 0)
    assert H.summe([])["prefill_tok_s"] is None and H.geladener_kern("x /a/libggml-cpu-icelake.so y") == "icelake"
