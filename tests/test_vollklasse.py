"""tools/live/vollklasse.py: Kandidaten sind gepinnt und frei lizenziert, die Übernahme aus dem Messstand ist fest. Ohne Modell."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "live"))

import vollklasse as V  # noqa: E402


def test_kandidaten_sind_gepinnt_und_frei_lizenziert():
    modelle = json.loads(V.MODELLE.read_text(encoding="utf-8"))["modelle"]
    assert 2 <= len(modelle) <= 3 and len({m["id"] for m in modelle}) == len(modelle)
    assert any(m["art"].startswith("MoE") for m in modelle) and any(m["art"].startswith("dicht") for m in modelle)
    for m in modelle:
        assert m["lizenz"] in ("Apache-2.0", "MIT")
        for geraet in ("cpu", "gpu"):
            d = m[geraet]
            assert re.fullmatch(r"[0-9a-f]{40}", d["revision"]) and re.fullmatch(r"[0-9a-f]{64}", d["sha256"]) and d["datei"].endswith(".gguf") and d["bytes"] > 0


def test_der_messstand_ist_fest():
    assert re.fullmatch(r"[0-9a-f]{40}", V.STAND) and "research/acceptance/pruefstand/sparring_20.json" in V.UEBERNOMMEN


def test_tempo_zaehlt_nur_genannte_werte():
    e = [{"s": 10.0, "roh": [{"tempo": {"prompt_per_second": 20.0, "predicted_per_second": None}}]}, {"s": 30.0, "roh": []}]
    assert V.tempo(e) == {"aufrufe": 1, "prompt_token_s": 20.0, "erzeugt_token_s": None, "s_je_aufgabe_median": 20.0, "s_je_aufgabe_max": 30.0}


def test_umwandel_umgebung_entsteht_ohne_ensurepip(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("vollklasse_gpu", Path(__file__).resolve().parents[1] / "tools" / "kaggle" / "vollklasse_gpu.py")
    gpu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gpu)
    befehle = []
    monkeypatch.setattr(gpu, "lauf", befehle.append)
    gpu.einrichten(tmp_path)
    venv = next(b for b in befehle if "venv" in b)
    assert "--without-pip" in venv
    assert any("--python" in b and b[-1] == "pip" for b in befehle)


def test_einbetter_wird_nur_in_der_cloud_gebaut(tmp_path, monkeypatch):
    import ordner_einbetter as E

    gebaut = []
    monkeypatch.setattr(E, "bauen", lambda ziel: gebaut.append(ziel) or 0)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("KAGGLE_KERNEL_RUN_TYPE", raising=False)
    with pytest.raises(SystemExit):
        E.main(["bauen", "--out", str(tmp_path)])
    monkeypatch.setenv("KAGGLE_KERNEL_RUN_TYPE", "Batch")
    assert E.main(["bauen", "--out", str(tmp_path)]) == 0 and gebaut
    with pytest.raises(SystemExit):
        E.main(["pruefen", "--modell", str(tmp_path / "x.gguf")])
