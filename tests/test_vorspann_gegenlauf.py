"""Gegenlauf mit und ohne vorgerechneten Vorspann (Messweg NVP, Kaggle Version 10): derselbe Weg wie im Dienst (Slot je Sitzung, Vorspann geladen statt gerechnet), am selben Server neben dem Weg NV.
Nachweisstand: Attrappe; ob ein echtes Modell gleich antwortet, zeigt erst der Lauf."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_vyvy_vorspann import Server

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "kaggle"))
import gpu_benchmark  # noqa: E402
import gpu_messtag as gm  # noqa: E402
import lab_suite  # noqa: E402
import messung_qualitaet as mq  # noqa: E402

PLAN = json.loads((ROOT / "research" / "gpu_messtag_plan.json").read_text(encoding="utf-8"))


def test_der_weg_nvp_ist_weg_nv_mit_vorspann_und_kein_anderer_weg_hat_ihn():
    nv, nvp = lab_suite.WEGE["NV"], lab_suite.WEGE["NVP"]
    assert nvp[0] == nv[0] and {k for k in nvp[1] if nvp[1][k] != nv[1].get(k)} == {"vorspann"}
    assert all(f["vorspann"] is False for w, (_, f) in lab_suite.WEGE.items() if w != "NVP")
    assert "NVP" in gpu_benchmark.WEGE_EXTERN and "NVP" in lab_suite.WEB_WEGE


def test_q4_k_m_ist_ein_zusatzmodell_mit_der_pruefsumme_der_herkunftsdatei_und_nicht_das_standardmodell():
    m = mq.modell(PLAN, "qwen35-9b-q4")
    prov = json.loads((ROOT / "research" / "provenance" / "qwen3.5-9b-gguf-unsloth.json").read_text(encoding="utf-8"))
    d = next(f for f in prov["files"] if f["path"] == "Qwen3.5-9B-Q4_K_M.gguf")
    assert (m["repo"], m["revision"], m["datei"], m["bytes"], m["sha256"]) == (prov["repo"], prov["revision"], d["path"], d["bytes"], d["sha256"])
    assert "qwen35-9b-q4" not in [e["key"] for e in PLAN["reihenfolge"]]
    live = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
    assert live["profile"]["alltag"]["datei"] == "Qwen3.5-9B-Q6_K.gguf"  # Q6_K bleibt Standard, bis der Eigentümer entscheidet


def suite(url: str, tmp_path: Path, weg: str, **env):
    import os

    aus = tmp_path / f"{weg}.json"
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "cloud_lab.py"), "suite", "--extern", url, "--class", "professional", "--weg", weg, "--satz", "auswahl", "--out", str(aus)],
                       capture_output=True, text=True, cwd=tmp_path, timeout=300, env={**os.environ, **env})
    return p, aus


def test_nvp_rechnet_den_vorspann_einmal_laedt_ihn_dann_und_laesst_keine_datei_liegen(tmp_path):
    slots = tmp_path / "slots"
    slots.mkdir()
    server = Server(slots, slots=4)
    try:
        p, aus = suite(server.url, tmp_path, "NVP", VYVY_SLOT_ORDNER=str(slots))
        assert p.returncode == 0 and aus.exists(), p.stderr[-800:]
        doc = json.loads(aus.read_text(encoding="utf-8"))
        assert doc["vorspann"]["geladen"] > doc["vorspann"]["gerechnet"] >= 1, doc["vorspann"]
        geladen = [a[2] for a in server.ablauf if a[0] == "restore"]
        assert len(geladen) == doc["vorspann"]["geladen"] and all(re.fullmatch(r"vorspann-[0-9a-f]{16}-[0-9a-f]{16}\.bin", n) for n in geladen)
        assert list(slots.iterdir()) == []
    finally:
        server.ende()


def test_nvp_ohne_den_slot_ordner_des_servers_bricht_mit_einer_meldung_ab(tmp_path):
    server = Server(tmp_path, slots=4)
    try:
        p, _ = suite(server.url, tmp_path, "NVP", VYVY_SLOT_ORDNER="")
        assert p.returncode != 0 and "VYVY_SLOT_ORDNER" in p.stderr
    finally:
        server.ende()


def ergebnis(pfad: Path, antworten: dict[str, tuple[str, bool]]) -> Path:
    pfad.write_text(json.dumps({"ergebnisse": [{"id": k, "antwort": a, "bestanden": ok, "klasse": "" if ok else "unvollstaendig"} for k, (a, ok) in antworten.items()]}), encoding="utf-8")
    return pfad


def test_der_vergleich_zaehlt_gleiche_antworten_und_gleiche_urteile_getrennt(tmp_path):
    a = ergebnis(tmp_path / "a.json", {"1": ("ja", True), "2": ("nein", True), "3": ("x", False), "4": ("nur hier", True)})
    b = ergebnis(tmp_path / "b.json", {"1": ("ja", True), "2": ("anders", True), "3": ("y", True)})
    assert gm.antworten_vergleich(a, b) == {"verglichen": 3, "gleiche_antwort": 1, "gleiches_urteil": 2, "andere_antwort": ["2", "3"], "anderes_urteil": ["3"], "fehlt": ["4"]}


def test_der_gegenlauf_misst_wiederholung_und_vorspann_und_nennt_dem_werkzeug_den_slot_ordner(tmp_path, monkeypatch):
    import os

    aufrufe = []

    def qualitaet(url, saetze, klasse, meta, out, ids=None, weg="S", wiederholung=1):
        aufrufe.append((saetze, weg, wiederholung, os.environ.get("VYVY_SLOT_ORDNER")))
        name = f"qualitaet-{saetze[0]}-{weg}" + (f"-w{wiederholung}" if wiederholung > 1 else "")
        ergebnis(out / f"{name}.json", {"1": ("ja", True), "2": ("nein" if weg == "NV" else "anders", True)})
        return {s: {"bestanden": 2, "von": 2} for s in saetze}

    monkeypatch.setattr(gpu_benchmark, "qualitaet", qualitaet)
    monkeypatch.chdir(tmp_path)
    qualitaet("u", ["auswahl"], "professional", "{}", tmp_path, None, "NV")
    aufrufe.clear()
    r = gm.gegenlauf("u", ["auswahl"], "{}", tmp_path, None)
    assert [(s, w, n) for s, w, n, _ in aufrufe] == [(["auswahl"], "NV", 2), (["auswahl"], "NVP", 1)]
    assert aufrufe[1][3] == str(tmp_path / "slots")
    assert r["auswahl"]["ohne_gegen_ohne"]["gleiche_antwort"] == 2 and r["auswahl"]["ohne_gegen_mit"]["andere_antwort"] == ["2"]


def test_der_bericht_nennt_gegenlauf_und_je_satz_die_roten_faelle_mit_klasse(tmp_path):
    v = {"verglichen": 23, "gleiche_antwort": 22, "gleiches_urteil": 23, "andere_antwort": ["z7"], "anderes_urteil": [], "fehlt": []}
    doc = {"modell": "qwen35-9b-q4", "gpu": "Tesla T4", "weg": "NV", "saetze": {"auswahl": {"bestanden": 18, "von": 23, "median_s": 1.4, "p95_s": 3.0}}, "gesamt": {"bestanden": 18, "von": 23},
           "gegenlauf": {"auswahl": {"ohne_gegen_ohne": {**v, "gleiche_antwort": 23, "andere_antwort": []}, "ohne_gegen_mit": v, "mit_vorspann": {"bestanden": 18, "von": 23}, "vorspann": {"geladen": 20, "gerechnet": 3}}}}
    text = mq.bericht(doc, "a" * 40)
    assert "mit Vorspann" in text and "22 von 23" in text and "23 von 23" in text and "z7" in text and "20-mal geladen" in text
    (tmp_path / "qualitaet-auswahl-NV.json").write_text(json.dumps({"ergebnisse": [{"id": "z1", "bestanden": True, "klasse": ""}, {"id": "z2", "bestanden": False, "klasse": "halluzination"}], "zusammenfassung": {"klassen": {"halluzination": 1}}}), encoding="utf-8")
    zeilen = mq.auswertung(tmp_path, doc)
    assert "auswahl: 18 von 23, Median 1.4 s, p95 3.0 s" in zeilen and "z2 (halluzination)" in zeilen and "z1" not in zeilen


def test_ein_gegenlauf_ohne_den_weg_nv_wird_nicht_gestartet():
    with pytest.raises(SystemExit, match="NV"):
        gm.gegenlauf_pruefen("auswahl", ["S"], ["auswahl"])
    with pytest.raises(SystemExit, match="kontrast"):
        gm.gegenlauf_pruefen("kontrast", ["NV"], ["auswahl"])
    assert gm.gegenlauf_pruefen("", ["S"], ["auswahl"]) == [] and gm.gegenlauf_pruefen("auswahl", ["NV"], ["auswahl"]) == ["auswahl"]


def test_nvp_als_eigener_weg_kennt_den_slot_ordner_und_steht_mit_seinen_roten_faellen_in_der_auswertung(tmp_path, monkeypatch):
    """Kaggle Version 11: beide Modelle auf beiden Wegen, der Vollbeleg mit Vorspann neben der Basis ohne."""
    import argparse
    import os

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VYVY_SLOT_ORDNER", raising=False)
    gesehen = []

    def qualitaet(url, saetze, klasse, meta, out, ids=None, weg="S", wiederholung=1):
        gesehen.append((weg, os.environ.get("VYVY_SLOT_ORDNER")))
        for s in saetze:
            (out / f"qualitaet-{s}-{weg}.json").write_text(json.dumps({"ergebnisse": [{"id": "z1", "bestanden": weg == "NV", "klasse": "halluzination"}], "zusammenfassung": {"klassen": {"halluzination": int(weg != "NV"), "n": 1}},
                                                                       **({"vorspann": {"geladen": 5, "gerechnet": 2}} if weg == "NVP" else {})}), encoding="utf-8")
        return {s: {"bestanden": int(weg == "NV"), "von": 1} for s in saetze}

    monkeypatch.setattr(gpu_benchmark, "qualitaet", qualitaet)
    monkeypatch.setattr(gm, "mit_server", lambda plan, m, a, tun: tun("u") or {})
    (tmp_path / "qwen35-9b-q5").mkdir()
    a = argparse.Namespace(schluessel="qwen35-9b-q5", ergebnis=tmp_path, gpu="T4", umgebung="kaggle", wege="NV,NVP", wiederholungen="", gegenlauf="", saetze="auswahl", ids="")
    assert gm.cmd_qualitaet(a, PLAN) == 0
    assert gesehen == [("NV", str(tmp_path / "slots")), ("NVP", str(tmp_path / "slots"))]
    text = mq.auswertung(tmp_path / "qwen35-9b-q5", json.loads((tmp_path / "qwen35-9b-q5" / "qualitaet.json").read_text(encoding="utf-8")))
    assert "Weg NV: 1 von 1" in text and "Weg NVP: 0 von 1" in text and text.count("z1 (halluzination)") == 1 and '"geladen": 5' in text


@pytest.mark.parametrize("key, datei", [("qwen35-9b-q4", "Qwen3.5-9B-Q4_K_M.gguf"), ("qwen35-9b-q5", "Qwen3.5-9B-Q5_K_M.gguf")])
def test_die_messkandidaten_stammen_aus_derselben_festgelegten_quelle_wie_q6_k(key, datei):
    m, q6 = mq.modell(PLAN, key), mq.modell(PLAN, "qwen35-9b")
    prov = json.loads((ROOT / "research" / "provenance" / "qwen3.5-9b-gguf-unsloth.json").read_text(encoding="utf-8"))
    d = next(f for f in prov["files"] if f["path"] == datei)
    assert (m["repo"], m["revision"]) == (q6["repo"], q6["revision"]) == (prov["repo"], prov["revision"]) and (m["datei"], m["bytes"], m["sha256"]) == (datei, d["bytes"], d["sha256"]) and prov["license"] == "apache-2.0"
