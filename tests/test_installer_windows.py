"""Installationspaket (tools/installer_windows.py, tools/installer/Setup.cs): Was ohne Windows prüfbar ist. Installieren und Deinstallieren prüft tools/installer_probe.py auf dem Windows-Läufer."""
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import installer_windows as IW  # noqa: E402

from vyvy_core import paketstart as PS  # noqa: E402


def test_die_nutzlast_ist_das_paket_mit_entferner_und_merkmal_und_jedes_mal_gleich(tmp_path):
    paket = tmp_path / "paket"
    for name in ("MANIFEST.json", "python/python.exe", "anwendung/a.py", "anwendung/__pycache__/a.pyc"):
        (paket / name).parent.mkdir(parents=True, exist_ok=True)
        (paket / name).write_text(name, encoding="utf-8")
    entferner = tmp_path / "Deinstallieren.exe"
    entferner.write_bytes(b"MZ")
    assert IW.nutzlast(paket, tmp_path / "a.zip", entferner, "Testfassung x") == 5
    IW.nutzlast(paket, tmp_path / "b.zip", entferner, "Testfassung x")
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()
    with zipfile.ZipFile(tmp_path / "a.zip") as z:
        assert z.namelist() == ["MANIFEST.json", "anwendung/a.py", "python/python.exe", "Deinstallieren.exe", IW.MERKMAL]
        assert z.read(IW.MERKMAL) == b"Testfassung x"


def test_zu_lange_pfade_brechen_den_bau_ab(tmp_path):
    (tmp_path / "paket" / ("o" * 100)).mkdir(parents=True)
    (tmp_path / "paket" / ("o" * 100) / ("d" * 100)).write_text("x", encoding="utf-8")
    (tmp_path / "e").write_bytes(b"MZ")
    with pytest.raises(SystemExit, match="länger"):
        IW.nutzlast(tmp_path / "paket", tmp_path / "a.zip", tmp_path / "e", "v")


def test_der_bau_braucht_keine_rechte_und_nichts_fremdes():
    b = IW.befehl(Path("csc.exe"), Path("Vyvy-Setup.exe"), Path("app.manifest"), Path("paket.zip"))
    assert 'level="asInvoker"' in IW.ANWEISUNG and "/warnaserror+" in b and "/resource:paket.zip,vyvy.paket" in b and b[-1] == str(IW.QUELLE)
    assert "/resource" not in " ".join(IW.befehl(Path("csc.exe"), Path("Deinstallieren.exe"), Path("app.manifest")))
    quelle = IW.QUELLE.read_text(encoding="utf-8")
    assert all(name in quelle for name in ('"App"', '"Daten"', "CurrentVersion\\Uninstall\\Vyvy", IW.MERKMAL, "/DATEN-LOESCHEN"))
    assert '$"' not in quelle and "?." not in quelle  # der mitgelieferte Compiler kann nur C# 5


def test_programm_und_daten_sind_getrennt_und_alte_modelle_ziehen_einmal_um(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    neu = PS.datenordner()
    assert neu == tmp_path / "Vyvy" / "Daten"
    alt = neu.parent
    (alt / "modell").mkdir(parents=True)
    (alt / "modell" / "m.gguf").write_bytes(b"x")
    (alt / "ordner.txt").write_text("C:/Büro", encoding="utf-8")
    zeilen: list[str] = []
    PS.umziehen(alt, neu, sage=zeilen.append)
    PS.umziehen(alt, neu, sage=zeilen.append)
    assert (neu / "modell" / "m.gguf").read_bytes() == b"x" and (neu / "ordner.txt").is_file() and not (alt / "modell").exists()
    assert len(zeilen) == 2
