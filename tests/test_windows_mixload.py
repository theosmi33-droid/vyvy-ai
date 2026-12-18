"""Die Mischlastmessung unter Windows (tools/windows_mixload.py): die Teile, die auf jedem System laufen – Zähler lesen, Ampel, Zusammenfassung, Ereignisstrom – und der Windows-Speicherstatus."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import windows_mixload as W  # noqa: E402
from vyvy_core import hardware  # noqa: E402

MB = W.MB


def test_typeperf_csv_wird_gelesen_leere_erste_rate_uebersprungen():
    text = ('"(PDH-CSV 4.0)","\\\\RUNNER\\Memory\\Pages Output/sec","\\\\RUNNER\\Memory\\Page Reads/sec","\\\\RUNNER\\Memory\\Pages Input/sec","\\\\RUNNER\\Memory\\Page Writes/sec"\n'
            '"12/18/2026 10:00:00.123"," "," "," "," "\n'
            '"12/18/2026 10:00:01.120","0.000000","12.5","40","0"\n'
            '"12/18/2026 10:00:02.118","8","3","3","1"\n')
    rows = W.parse_typeperf(text)
    assert len(rows) == 2
    assert rows[0][W.COUNTERS[1]] == 12.5 and W.COUNTERS[0] not in {k for k, v in rows[0].items() if v}
    assert rows[1][W.COUNTERS[0]] == 8.0 and rows[1]["t"] - rows[0]["t"] == 1


def test_laengste_folge():
    assert W.longest_run([0, 1, 2, 0, 3, 4, 5, 0]) == 3
    assert W.longest_run([]) == 0


def test_ereignisstrom():
    ev = W.sse_events([b'data: {"choices":[{"delta":{"content":"Hal"}}]}\n', b"\n", b"data: [DONE]\n", b": ping\n"])
    assert ev == [{"choices": [{"delta": {"content": "Hal"}}]}]


def _proben(avail_mb: list[float], t0: float = 100.0) -> list[dict]:
    return [{"t": t0 + i, "total": 8000 * MB, "available": a * MB, "commit_limit": 12000 * MB, "commit_available": 6000 * MB, "cpu": 20.0, "vyvy_private": 3000 * MB, "vyvy_ws": 3500 * MB,
             "server_private": 2500 * MB, "server_ws": 3200 * MB} for i, a in enumerate(avail_mb)]


def test_gruen_bei_reserve_und_ohne_auslagerung():
    s = W.zusammenfassen("E", 100, 110, _proben([900] * 11), [{"t": 100 + i, W.COUNTERS[0]: 0.0, W.COUNTERS[1]: 5.0} for i in range(11)], [{"t": 105, "ms": 30}], [], 25.0)
    assert s["ampel"] == "grün" and s["reserve_min_mb"] == 900 and s["commit_max_prozent"] == 50.0 and s["vyvy_private_max_mb"] == 3000


def test_gelb_bei_wenig_reserve_oder_kurzer_auslagerungsfolge():
    s = W.zusammenfassen("E", 100, 110, _proben([900, 500] + [900] * 9), [], [], [], None)
    assert s["ampel"] == "gelb" and "niedrigste Reserve 500 MB" in s["gruende"][0]
    s = W.zusammenfassen("E", 100, 130, _proben([900] * 31), [{"t": 100 + i, W.COUNTERS[0]: 4.0 if i < 12 else 0.0} for i in range(31)], [], [], None)
    assert s["ampel"] == "gelb" and s["pages_output_longest_s"] == 12


def test_rot_bei_dauerhaft_wenig_reserve_anhaltender_auslagerung_langsamer_buerolast_oder_fehlender_antwort():
    assert W.zusammenfassen("H", 100, 110, _proben([250] * 11), [], [], [], None)["ampel"] == "rot"
    assert W.zusammenfassen("H", 100, 140, _proben([900] * 41), [{"t": 100 + i, W.COUNTERS[0]: 2.0} for i in range(41)], [], [], None)["ampel"] == "rot"
    assert W.zusammenfassen("H", 100, 110, _proben([900] * 11), [], [{"t": 105, "ms": 200}], [], 25.0)["ampel"] == "gelb"  # langsamer ohne Nachweis, dass sein Speicher fehlte: CPU oder Bandbreite
    s = W.zusammenfassen("H", 100, 110, _proben([900] * 11), [], [], [{"t": 105, "ok": False}, {"t": 106, "ok": True, "ttft_s": 1.5, "decode_tps": 9.0, "seconds": 8.0}], None)
    assert s["ampel"] == "rot" and s["requests_failed"] == 1 and s["ttft_median_s"] == 1.5 and s["decode_tps_median"] == 9.0


def test_proben_ausserhalb_des_szenarios_zaehlen_nicht():
    s = W.zusammenfassen("A", 105, 110, _proben([100] * 5 + [900] * 6), [], [], [], None)
    assert s["reserve_min_mb"] == 900 and s["proben"] == 6


def test_windows_speicherstatus_liest_alle_felder():
    def fake(ref):
        st = ref._obj
        st.total, st.avail, st.tpf, st.apf, st.load = 8 << 30, 3 << 30, 12 << 30, 5 << 30, 61
        return 1

    s = hardware.windows_memory_status(call=fake)
    assert s == {"total": 8 << 30, "available": 3 << 30, "commit_limit": 12 << 30, "commit_available": 5 << 30, "load": 61}
    assert hardware.windows_memory_status(call=lambda ref: 0) is None


def test_freier_speicher_aendert_die_moduswahl_nicht():
    """Erst messen (Auftrag 18.12.2026): der Windows-Wert fließt nicht in available_bytes und damit nicht in die Wahl des Betriebsmodus."""
    import inspect

    assert "windows_memory_status" not in inspect.getsource(hardware.available_bytes)
    assert isinstance(ctypes.sizeof(ctypes.c_ulonglong), int)


def test_menge_der_auslagerung_zaehlt_nicht_nur_die_dauer():
    viel_kurz = [{"t": 100 + i, W.COUNTERS[0]: 20000.0 if i < 4 else 0.0} for i in range(11)]  # 4 s, zusammen etwa 328 MB
    s = W.zusammenfassen("E", 100, 110, _proben([900] * 11), viel_kurz, [], [], None)
    assert s["pages_output_longest_s"] == 4 and s["ausgelagert_5s_max_mb"] >= 256 and s["ampel"] == "rot"
    wenig_lang = [{"t": 100 + i, W.COUNTERS[0]: 1.0 if i < 12 else 0.0} for i in range(31)]  # 12 s, wenige Seiten
    s = W.zusammenfassen("E", 100, 130, _proben([900] * 31), wenig_lang, [], [], None)
    assert s["ampel"] == "gelb" and s["ausgelagert_mb"] == 0
    mittel = [{"t": 100 + i, W.COUNTERS[0]: 3000.0 if i == 3 else 0.0} for i in range(11)]  # einmalig etwa 12 MB
    assert W.zusammenfassen("E", 100, 110, _proben([900] * 11), mittel, [], [], None)["ampel"] == "grün"


def test_langsamer_bueroersatz_ist_nur_mit_ausgelagertem_speicher_rot():
    voll = [dict(x, buero_ws=500 * MB, buero_soll=500 * MB) for x in _proben([900] * 11)]
    s = W.zusammenfassen("E", 100, 110, voll, [], [{"t": 105, "ms": 200}], [], 25.0)
    assert s["ampel"] == "gelb" and "ohne Auslagerung" in s["gruende"][0]
    halb = [dict(x, buero_ws=250 * MB, buero_soll=500 * MB) for x in _proben([900] * 11)]
    s = W.zusammenfassen("E", 100, 110, halb, [], [{"t": 105, "ms": 200}], [], 25.0)
    assert s["ampel"] == "rot" and s["buero_ws_anteil_min"] == 0.5


def _bericht(ballast_ws_mb: float, h_s: float, ctx: str = "4096", datei: str = "eingefroren") -> tuple[dict, list[dict], list]:
    rep = {"maschine": {"emuliert": True, "ballast": {"angefordert_mb": 8000, "gesperrt_mb": 8000}}, "startbefehl": ["llama-server", "-m", "x.gguf", "-c", ctx],
           "modell": {"datei": datei, "kontext_profil": 4096}}
    werte = [{"t": 100 + i, "ballast_ws": ballast_ws_mb * W.MIB} for i in range(5)]
    marken = [(f"{c} x", 0, 10) for c in "ABCDEFG"] + [("H x", 100, 100 + h_s)]
    return rep, werte, marken


def test_aussagekraft_verlangt_gehaltene_sperre_vollstaendige_szenarien_und_unveraendertes_modell():
    assert W.aussagekraft(*_bericht(8000, 1800), 30)["gueltig_fuer_8gb"] is True
    g = W.aussagekraft(*_bericht(7000, 1800), 30)
    assert g["begrenzung_gehalten"] is False and g["gueltig_fuer_8gb"] is False
    assert W.aussagekraft(*_bericht(8000, 900), 30)["dauerbetrieb_vollstaendig"] is False
    assert W.aussagekraft(*_bericht(8000, 1800, ctx="2048"), 30)["modell_speichergleich"] is False
    v = W.aussagekraft(*_bericht(8000, 1800, datei="plattformvariante"), 30)  # Windows rounds the quantisation otherwise: same memory, not the same bits
    assert v["gueltig_fuer_8gb"] is True and v["modell_bitgleich"] is False
    assert W.aussagekraft(*_bericht(8000, 1800, datei="unbekannt"), 30)["gueltig_fuer_8gb"] is False


def test_verlauf_und_anstieg_im_dauerbetrieb():
    werte = [{"t": float(i), "available": 1000 * MB, "vyvy_private": (3000 + i / 60) * MB, "server_private": 2500 * MB} for i in range(1200)]  # 1 MB je Minute
    assert W.anstieg_mb_je_10min(werte, "vyvy_private") == 10.0
    f = W.verlauf_fenster(werte, [{"t": 30.0, "ok": True, "ttft_s": 1.2, "decode_tps": 8.0}], 0.0, 1200.0)
    assert [x["ab_min"] for x in f] == [0, 5, 10, 15] and f[0]["ttft_median_s"] == 1.2 and f[1]["ttft_median_s"] is None


def test_tabelle_je_szenario():
    s = W.zusammenfassen("A Leerlauf", 100, 110, _proben([900] * 11), [], [], [], None)
    md = W.markdown({"szenarien": [s], "aussagekraft": {"gueltig_fuer_8gb": False}, "maschine": {}})
    assert "| Messwert | A |" in md and "| RAM verfügbar, Minimum (MB) | 900 |" in md and "gueltig_fuer_8gb False" in md


def test_modelldatei_eingefroren_variante_oder_unbekannt(tmp_path):
    import hashlib

    from rebuild_frozen import PLATTFORMVARIANTEN

    f = tmp_path / "m.gguf"
    f.write_bytes(b"modell")
    sha = hashlib.sha256(b"modell").hexdigest()
    prof = {"id": "edge-4gb/main/gemma-4-e2b-q40-ple-q3", "model": {"sha256": sha}}
    assert W.datei_art(prof, str(f), False)["art"] == "eingefroren"
    anders = {"id": prof["id"], "model": {"sha256": "0" * 64}}
    assert W.datei_art(anders, str(f), True)["art"] == "unbekannt"  # only the RECORDED variant is accepted, never any other file
    PLATTFORMVARIANTEN_alt = dict(PLATTFORMVARIANTEN)
    try:
        PLATTFORMVARIANTEN[prof["id"]] = sha
        assert W.datei_art(anders, str(f), True)["art"] == "plattformvariante" and W.datei_art(anders, str(f), False)["art"] == "unbekannt"
    finally:
        PLATTFORMVARIANTEN.clear()
        PLATTFORMVARIANTEN.update(PLATTFORMVARIANTEN_alt)


def test_der_modellserver_wird_genau_einmal_gestartet():
    """Kontrolllauf 50257256881: rt.start() stand in einer Dict-Comprehension und lief viermal; der zweite Start wird abgelehnt."""
    import ast
    import inspect

    baum = ast.parse(inspect.getsource(W.messen))
    starts = [n for n in ast.walk(baum) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "start" and isinstance(n.func.value, ast.Name) and n.func.value.id == "rt"]
    assert len(starts) == 1
    assert not any(isinstance(c, (ast.DictComp, ast.ListComp, ast.SetComp, ast.GeneratorExp)) and any(s in list(ast.walk(c)) for s in starts) for c in ast.walk(baum))
