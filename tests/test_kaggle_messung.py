"""Die Qualitätsmessung auf einer kostenlosen Kaggle-GPU (tools/kaggle/messung_qualitaet.py, Eigentümer 19.12.2026): von Hand, ohne Geheimnisse, mit festem Stand und ehrlichem Nachweisstand.

Nachweisstand: Attrappe. Nicht geprüft werden Kaggle selbst, CUDA, der Bau des Servers und die Modelle; der erste Lauf auf Kaggle ist die erste Messung.
"""

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "kaggle"))
import messung_qualitaet as mq  # noqa: E402

PLAN = json.loads((ROOT / "research" / "gpu_messtag_plan.json").read_text(encoding="utf-8"))
T4 = {"name": "Tesla T4", "mib": 15360, "cap": "7.5"}


def test_die_architektur_kommt_aus_der_rechenfaehigkeit_oder_dem_namen_und_gemischte_karten_brechen_ab():
    assert mq.cuda_architektur([T4, T4]) == "75"
    assert mq.cuda_architektur([{"name": "Tesla P100-PCIE-16GB", "mib": 16384, "cap": ""}]) == "60"
    with pytest.raises(SystemExit, match="Gemischte"):
        mq.cuda_architektur([T4, {"name": "Tesla P100", "mib": 16384, "cap": "6.0"}])
    with pytest.raises(SystemExit, match="unbekannt"):
        mq.cuda_architektur([{"name": "Unbekannte Karte", "mib": 8000, "cap": ""}])


def test_der_bau_nennt_die_treiberbibliothek_oder_laeuft_ohne_virtuelle_speicherverwaltung(tmp_path, monkeypatch):
    assert mq.cmake_cuda_argumente("/usr/local/cuda/lib64/stubs/libcuda.so") == ["-DCUDA_cuda_driver_LIBRARY=/usr/local/cuda/lib64/stubs/libcuda.so"]
    assert mq.cmake_cuda_argumente("") == ["-DGGML_CUDA_NO_VMM=ON"]
    stub = tmp_path / "cuda" / "lib64" / "stubs" / "libcuda.so"
    stub.parent.mkdir(parents=True)
    stub.write_text("")
    monkeypatch.setenv("CUDA_HOME", str(tmp_path / "cuda"))
    assert mq.cuda_treiber_bibliothek() == str(stub)


def test_welche_modelle_in_ein_oder_zwei_karten_passen_ist_eine_ehrlich_gekennzeichnete_schaetzung():
    gross = {m["key"]: m["bytes"] for m in PLAN["reihenfolge"]}
    assert mq.passt_in_grafikspeicher(gross["qwen35-9b"], [T4])[0]
    assert not mq.passt_in_grafikspeicher(gross["mistral-24b"], [T4])[0]
    assert mq.passt_in_grafikspeicher(gross["mistral-24b"], [T4, T4])[0] and mq.passt_in_grafikspeicher(gross["qwen38-27b"], [T4, T4])[0]
    assert "Schätzung, nicht gemessen" in mq.passt_in_grafikspeicher(gross["qwen35-9b"], [T4])[1]


def test_der_modellordner_weicht_auf_tmp_aus_wenn_der_arbeitsordner_zu_klein_ist(tmp_path, monkeypatch):
    klein, gross = tmp_path / "klein", tmp_path / "gross"
    frei = {str(klein): 5e9, str(gross): 100e9}

    class Platz:
        def __init__(self, p):
            self.free = frei[str(p)]

    monkeypatch.setattr(mq.shutil, "disk_usage", lambda p: Platz(p))
    assert mq.waehle_ordner([klein, gross], 22_016_023_168) == gross
    with pytest.raises(SystemExit):
        mq.waehle_ordner([klein], 22_016_023_168)


def test_ohne_vierzig_zeichen_oder_auf_einem_anderen_stand_startet_nichts():
    with pytest.raises(SystemExit, match="40 Hex"):
        mq.pruefe_commit("abc")
    with pytest.raises(SystemExit, match="nicht auf"):
        mq.pruefe_commit("0" * 40)


def test_das_skript_liest_keine_geheimnisse_und_kein_arbeitsablauf_startet_es():
    text = (ROOT / "tools" / "kaggle" / "messung_qualitaet.py").read_text(encoding="utf-8")
    assert not re.search(r"HF_TOKEN|KAGGLE_(KEY|USERNAME|API_TOKEN)|API_KEY|secrets\.", text)
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        assert "messung_qualitaet" not in wf.read_text(encoding="utf-8"), wf.name  # nur von Hand (Eigentümer 19.12.2026)


def test_die_festen_bibliotheken_sind_dieselben_wie_im_messtag_abbild():
    docker = (ROOT / "tools" / "gpu" / "Dockerfile").read_text(encoding="utf-8")
    for pin in (*mq.BIBLIOTHEKEN, mq.UV):
        assert pin in docker, pin
    assert PLAN["server"]["commit"] in docker


def test_das_notebook_ist_gueltig_leer_privat_und_traegt_keinen_commit():
    nb = json.loads((ROOT / "tools" / "kaggle" / "messung_qualitaet.ipynb").read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    code = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert all(c["outputs"] == [] and c["execution_count"] is None for c in code)
    quelle = "".join("".join(c["source"]) for c in nb["cells"])
    assert 'COMMIT = ""' in quelle and "privat" in quelle and "Kaggle synthetisch" in quelle and "ersetzt C06 bis C09 nicht" in quelle
    assert not re.search(r"HF_TOKEN|KAGGLE_|secret", quelle, re.I)
    assert "messung_qualitaet.py --commit {COMMIT}" in quelle


def test_der_bericht_nennt_nachweisstand_basis_und_grenzen():
    doc = {"modell": "qwen35-9b", "gpu": "Tesla T4", "saetze": {"paare": {"bestanden": 24, "von": 28}, "auswahl": {"fehler": "x" * 100}}, "gesamt": {"bestanden": 24, "von": 28}, "vergleichsbasis_e2b": PLAN["vergleichsbasis_e2b"]}
    text = mq.bericht(doc, "a" * 40)
    assert "Echtes Modell, Kaggle synthetisch" in text and "kein EU-GPU-Test" in text and "| paare | 24/28 | 18/28 |" in text and "103/140 (73.6 %)" in text
    assert "wartet auf Ziel-Infrastruktur" in text and "buero-v1" in text and "Fehler:" in text


def test_der_bericht_stellt_die_wege_desselben_modells_nebeneinander():
    s = {"paare": {"bestanden": 24, "von": 28}}
    doc = {"modell": "qwen35-9b", "gpu": "Tesla T4", "weg": "S", "saetze": s, "gesamt": {"bestanden": 24, "von": 28},
           "weitere_wege": {"R": {"saetze": {"paare": {"bestanden": 10, "von": 28}}, "gesamt": {"bestanden": 10, "von": 28}}, "N": {"saetze": s, "gesamt": {"bestanden": 22, "von": 28}}}}
    text = mq.bericht(doc, "a" * 40)
    assert "| S | 24/28 | paare 24/28 |" in text and "| R | 10/28 | paare 10/28 |" in text and "| N | 22/28 |" in text
    assert text.index("| Weg | Ergebnis |") < text.index("Grenzen:")
    assert "Weg |" not in mq.bericht({**doc, "weitere_wege": {}}, "a" * 40)


def test_die_serie_liest_modelle_saetze_und_wiederholungen_oder_nimmt_das_eine_modell():
    assert mq.serie_lesen("", "paare,auswahl", "qwen35-9b") == [{"modell": "qwen35-9b", "saetze": "paare,auswahl", "wiederholungen": ""}]
    s = mq.serie_lesen("qwen35-9b=auswahl,kontrolle|auswahl=2; qwen35-35b-a3b=kontrolle;", "x", "y")
    assert s == [{"modell": "qwen35-9b", "saetze": "auswahl,kontrolle", "wiederholungen": "auswahl=2"}, {"modell": "qwen35-35b-a3b", "saetze": "kontrolle", "wiederholungen": ""}]
    with pytest.raises(SystemExit):
        mq.serie_lesen("qwen35-9b", "x", "y")


def test_der_fallback_4b_ist_ein_zusatzmodell_und_stimmt_mit_dem_live_start_ueberein():
    live = json.loads((Path(__file__).resolve().parents[1] / "core" / "live_start.json").read_text(encoding="utf-8"))["modell"]
    m = mq.modell(PLAN, "qwen35-4b")
    assert all(m[k] == live[k] for k in ("repo", "revision", "datei", "bytes", "sha256"))
    assert "qwen35-4b" not in [e["key"] for e in PLAN["reihenfolge"]]  # zählt nicht in die Messtag-Rechnung
    with pytest.raises(SystemExit):
        mq.modell(PLAN, "gibt-es-nicht")


def test_der_bericht_nennt_die_wiederholungen_getrennt_von_der_gezaehlten_fassung():
    s = {"auswahl": {"bestanden": 20, "von": 28}}
    doc = {"modell": "qwen35-9b", "gpu": "Tesla T4", "weg": "N", "saetze": s, "gesamt": {"bestanden": 20, "von": 28}, "wiederholungen": {"N": {"auswahl": [{"bestanden": 19, "von": 28}]}}}
    text = mq.bericht(doc, "a" * 40)
    assert "Wiederholungen am selben Server" in text and "Weg N, auswahl: erste Fassung 20/28; Wiederholungen 19/28" in text
    assert "Wiederholungen am selben Server" not in mq.bericht({k: v for k, v in doc.items() if k != "wiederholungen"}, "a" * 40)
