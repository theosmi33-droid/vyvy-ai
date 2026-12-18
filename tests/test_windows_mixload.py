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
    assert W.zusammenfassen("H", 100, 110, _proben([900] * 11), [], [{"t": 105, "ms": 200}], [], 25.0)["ampel"] == "rot"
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
