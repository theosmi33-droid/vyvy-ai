"""Der Runner für die EU-GPU-Instanz (tools/gpu_benchmark.py) und der externe Server für die Messsuite: gegen die Laufzeit-Attrappe, Nachweisstand Attrappe.

Die Zahlen der Attrappe sagen nichts über eine GPU; geprüft wird, dass der Runner Zeit bis zum ersten Inhalt, Token je Sekunde, Fehler, fremde Codewörter und die Kriterien richtig auswertet und nie schätzt.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import gpu_benchmark as gb  # noqa: E402
from slot_server import SlotServer  # noqa: E402


def test_tempo_misst_ttft_und_token_je_sekunde_je_parallelitaet():
    with SlotServer(4, token_s=0.02, stream_words=True) as srv:
        t = gb.tempo(srv.url, [1, 2], runden=1, max_tokens=20)
    assert set(t) == {"1", "2"} and t["1"]["fehler"] == 0 and t["2"]["fehler"] == 0
    assert t["2"]["anfragen"] == 2 and t["1"]["ttft_median_s"] is not None and 0 < t["1"]["token_je_s_median"] < 200  # 20 ms je Stück: etwa 50 je Sekunde, die Attrappe bremst nicht mehr


def test_ein_fehler_des_servers_wird_als_fehler_gezaehlt_nicht_verschluckt():
    a = gb.sse("http://127.0.0.1:9", [{"role": "user", "content": "x"}], 8)
    assert "error" in a
    with SlotServer(1) as srv:
        t = gb.tempo(srv.url.replace(str(srv.port), "9"), [1], 1, 8)
    assert t["1"]["fehler"] == 1 and t["1"]["ttft_median_s"] is None


def test_dauerlauf_zaehlt_fremde_codewoerter_und_fehler():
    with SlotServer(4, token_s=0.0, stream_words=True) as srv:
        d = gb.dauerlauf(srv.url, 0.03, 2, 8)  # about two seconds
    assert d["anfragen"] >= 2 and d["fehler"] == 0 and d["fremde_codewoerter"] == 0 and d["sitzungen"] == 2


def test_das_urteil_nennt_je_kriterium_erreicht_verfehlt_oder_nicht_gemessen():
    erg = {"tempo": {"4": {"ttft_median_s": 1.2, "token_je_s_median": 35.0}}, "dauerlauf": {"minuten": 120, "fehler": 0, "fremde_codewoerter": 0, "vram_anstieg_mb": 100},
           "qualitaet": {"paare": {"p95_s": 12.0}, "gespraech": {"p95_s": 28.0}}, "mandanten": [{"ok": True}, {"ok": True}]}
    u = gb.urteil(erg, 4)
    assert u == {"C06": True, "C07": False, "C08": True, "C09": True, "C10_C11": True}
    u2 = gb.urteil({"tempo": {"4": {"ttft_median_s": 2.0, "token_je_s_median": 50.0}}, "dauerlauf": {"minuten": 10, "fehler": 0, "fremde_codewoerter": 0, "vram_anstieg_mb": 0}}, 4)
    assert u2["C06"] is False and u2["C07"] is True and u2["C09"] is False and u2["C08"] is None and u2["C10_C11"] is None  # 10 Minuten sind kein 120-Minuten-Lauf; nicht Gemessenes bleibt None


def test_der_ganze_lauf_schreibt_eine_ergebnisdatei(tmp_path, capsys):
    with SlotServer(4, token_s=0.0, stream_words=True, leak=True) as srv:
        out = tmp_path / "gpu.json"
        assert gb.main(["--url", srv.url, "--out", str(out), "--streams", "1,2", "--parallel", "2", "--runden", "1", "--max-tokens", "10", "--mandanten", "--meta", '{"modell": "attrappe"}']) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["meta"]["modell"] == "attrappe" and doc["urteil"]["C06"] in (True, False) and doc["urteil"]["C09"] is None
    rot = [c["name"] for c in doc["mandanten"] if not c["ok"]]
    assert rot == ["laufende_antwort"] and doc["urteil"]["C10_C11"] is False  # the stand-in answers at once, so the running-answer check cannot be exercised: it says so and fails, never passes by accident
    assert "C09: nicht gemessen" in capsys.readouterr().out


def test_der_externe_server_startet_nichts_bleibt_auf_loopback_und_kennt_keinen_vergleich_mit_der_offiziellen_datei():
    import cloud_lab_backend as B

    with SlotServer(1) as srv:
        be = B.ExternalBackend(srv.url, "professional", {"gpu": "test"})
        assert be.ensure("frozen") == 0.0 and be.alive() is True
        assert be.meta["gpu"] == "test" and be.pids() == [] and be.budget_mb == 0
    with pytest.raises(PermissionError):
        B.ExternalBackend("http://203.0.113.5:8080")
    be2 = B.ExternalBackend("http://127.0.0.1:9")
    assert be2.alive() is False
    with pytest.raises(OSError):
        be2.ensure("frozen")
    with pytest.raises(ValueError):
        be2.ensure("official")


@pytest.mark.parametrize("satz", ["paare", "gespraech", "kontrast", "auswahl", "varianten", "varianten2", "kontrolle"])
@pytest.mark.parametrize("wiederholung", [1, 2])
def test_der_befehl_des_runners_wird_von_der_suite_angenommen_fuer_jeden_messsatz(satz, wiederholung, monkeypatch, tmp_path):
    """Version 5 (20.12.2026) lief 44 Minuten bis zu diesem Fehler: die Suite kannte den neuen Satz „kontrolle“ nicht und wies den Befehl ab. Hier läuft der echte Befehl des Runners durch den echten Argumentleser der Suite."""
    import cloud_lab
    import cloud_lab_backend
    import lab_suite

    befehle: list[list[str]] = []

    class Ersatz:
        returncode = 1
        stdout = stderr = ""

    monkeypatch.setattr(gb.subprocess, "run", lambda cmd, **kw: (befehle.append(cmd), Ersatz())[1])
    gb.qualitaet("http://127.0.0.1:9", [satz], "professional", "{}", tmp_path, None, "N", wiederholung)
    assert len(befehle) == 1

    class Rueck:
        def stop(self):
            pass

    angenommen = []
    monkeypatch.setattr(cloud_lab_backend, "ExternalBackend", lambda *a, **k: Rueck())
    monkeypatch.setattr(cloud_lab, "Lab", lambda **k: type("L", (), {"peak_mb": 0})())
    monkeypatch.setattr(lab_suite, "run", lambda lab, weg, out, ids, satz, angaben: angenommen.append((weg, satz)) or (_ for _ in ()).throw(RuntimeError("angenommen")))
    with pytest.raises(RuntimeError, match="angenommen"):
        cloud_lab.main(befehle[0][2:])
    assert angenommen == [("N", satz)]
