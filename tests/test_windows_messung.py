"""Das Messskript der persönlichen Windows-Beta: gleicher Produktstartweg, feste erfundene Aufgaben, Ergebnis nur als Datei auf dem Rechner."""

import sys
from pathlib import Path

import pytest

from vyvy_core import windows_messung as wm
from vyvy_core import windows_start as ws

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_windows_start import _stub_umgebung  # noqa: E402


@pytest.mark.skipif(sys.platform == "win32", reason="der Attrappenserver ist ein sh-Skript")
def test_die_messung_laeuft_ueber_den_produktstartweg_und_beendet_den_server(tmp_path, monkeypatch):
    p, server, modell, kw = _stub_umgebung(tmp_path, monkeypatch, "ok")
    b = wm.messen(p, server, modell, tmp_path / "daten", wiederholungen=2, schreibe=lambda *_: None, warte_s=30, runtime_kwargs=kw)
    assert b["ok"] is True and b["server_beendet"] is True
    m = b["messung"]
    assert set(m) == {"kurz", "lang", "erzeugen"} and all(len(x["durchgaenge"]) == 2 for x in m.values())
    assert m["erzeugen"]["erzeugen_token_je_s_median"] == 14.2 and m["lang"]["prompt_token_je_s_median"] == 120.5
    t = b["bewertung"]["tempo"]
    assert t["ziel_token_je_s"] == 30.0 and t["erreicht"] is False  # 14,2 < 30: kein Schönreden
    assert b["bewertung"]["speicher"]["erreicht"] is None or isinstance(b["bewertung"]["speicher"]["erreicht"], bool)  # auf Linux ohne Job-Objekt: „nicht gemessen“ statt erfundener Wert
    text = wm.lesbar(b)
    assert "NICHT erreicht" in text and "14.2 Token/s" in text


def test_die_bewertung_sagt_nicht_gemessen_statt_zu_raten():
    leer = {"erzeugen": {"erzeugen_token_je_s_median": None}}
    b = wm.bewertung(leer, None, None)
    assert b["tempo"]["erreicht"] is None and b["speicher"]["erreicht"] is None
    gut = wm.bewertung({"erzeugen": {"erzeugen_token_je_s_median": 31.0}}, 3500.0, 12.0)
    assert gut["tempo"]["erreicht"] is True and gut["speicher"]["erreicht"] is True
    assert wm.bewertung({"erzeugen": {"erzeugen_token_je_s_median": 29.9}}, 4001.0, 1.0)["speicher"]["erreicht"] is False


def test_die_messaufgaben_enthalten_keine_persoenlichen_daten_und_der_lange_prompt_ist_lang():
    assert "Muster" in wm.ABSATZ and len(wm.ABSATZ * 24) > 5000
    for t in (wm.KURZ, wm.LANG_FRAGE, wm.ERZEUGEN):
        assert "@" not in t and "http" not in t


def test_das_paket_enthaelt_die_messdatei_und_die_anleitung():
    import importlib.util

    spec = importlib.util.spec_from_file_location("bbb", ROOT / "tools" / "build_beta_bundle.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert "windows_messung" in mod.MESSDATEI and "Vyvy messen.bat" in mod.LIES_MICH and "Nichts wird gesendet" in mod.LIES_MICH
    assert ws.BETA_VERSION.endswith("beta.3")
