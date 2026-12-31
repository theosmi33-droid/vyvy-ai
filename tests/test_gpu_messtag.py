"""Der Ablauf des Messtags (tools/gpu_messtag.py) gegen ein Server-Programm-Ersatzstück und einen nachgebildeten Download: Tippfehler und Verdrahtungsfehler sollen hier auffallen, nicht auf der Instanz.

Nachweisstand: Attrappe. Nicht geprüft werden CUDA, die echte GPU, der Download von Hugging Face und die Modelle selbst.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gpu_messtag as gm  # noqa: E402
from tests.ersatzprogramm import bash, ersatzprogramm  # noqa: E402

PLAN = json.loads((ROOT / "research" / "gpu_messtag_plan.json").read_text(encoding="utf-8"))


@pytest.fixture()
def umgebung(tmp_path, monkeypatch):
    inhalt = b"GGUF-Attrappe" * 1000
    sha = hashlib.sha256(inhalt).hexdigest()
    plan = json.loads(json.dumps(PLAN))
    plan["reihenfolge"] = [{**m, "bytes": len(inhalt), "sha256": sha, "datei": f"{m['key']}.gguf"} for m in plan["reihenfolge"][:2]]
    plan["kontext_je_slot"] = 512
    plan["slots"] = 2
    plan["parallelitaet_fuer_c06_c07"] = 2
    plan["ports"]["server"] = 18941
    planpfad = tmp_path / "plan.json"
    planpfad.write_text(json.dumps(plan), encoding="utf-8")
    shim = tmp_path / "llama-server"
    ersatzprogramm(shim, f"import runpy\nrunpy.run_path({str(ROOT / 'tests' / 'fixtures' / 'slot_server_cli.py')!r}, run_name='__main__')\n")
    ordner = {"modelle": tmp_path / "modelle", "ergebnis": tmp_path / "ergebnis"}
    import hf_fetch_pinned

    aufrufe = []

    def falscher_download(argv):
        aufrufe.append(argv)
        ziel = Path(argv[argv.index("--out") + 1])
        ziel.mkdir(parents=True, exist_ok=True)
        (ziel / argv[argv.index("--pattern") + 1]).write_bytes(inhalt)
        return 0

    monkeypatch.setattr(hf_fetch_pinned, "main", falscher_download)
    monkeypatch.chdir(tmp_path)  # the server writes its slot directory into the working directory
    basis = ["--plan", str(planpfad), "--modelle", str(ordner["modelle"]), "--ergebnis", str(ordner["ergebnis"]), "--server", str(shim), "--start-timeout", "30"]
    return {"basis": basis, "ordner": ordner, "plan": plan, "aufrufe": aufrufe, "inhalt": inhalt}


def test_der_plan_haelt_die_zeit_die_lizenzen_und_die_pflicht_flags_ein():
    z = PLAN["zeitplan_minuten"]
    assert z["summe"] == 335 and 4 * 60 <= z["summe"] <= 6 * 60 and len(PLAN["reihenfolge"]) <= 4
    assert sum(m["minuten_geplant"] for m in PLAN["reihenfolge"]) == z["vier_modelle"]
    for m in PLAN["reihenfolge"]:
        assert m["lizenz_metadaten"] == "apache-2.0" and m["lizenz_gguf"] == "apache-2.0" and len(m["sha256"]) == 64 and len(m["revision"]) == 40 and m["datei"].endswith(".gguf")
    assert {"--cache-ram", "--no-cache-idle-slots", "--slot-save-path"} <= set(PLAN["pflicht_flags"])
    assert all("gemma" not in m["repo"].lower() for m in PLAN["reihenfolge"])  # licence not clear: out of the measuring day
    assert any("gemma-4-26B-A4B" in x["modell"] for x in PLAN["ausgeschlossen"])


def test_pruefen_nennt_fehlende_gpu_und_platz_und_gut_ist_nur_ein_vollstaendiger_plan(umgebung, capsys):
    rc = gm.main([*umgebung["basis"], "pruefen"])
    out = capsys.readouterr().out
    assert rc == 1 and "nvidia-smi nicht verfügbar" in out  # no GPU on this machine: the check says so instead of passing


def test_laden_prueft_die_summe_gegen_den_plan_und_loescht_eine_abweichende_datei(umgebung):
    assert gm.main([*umgebung["basis"], "laden", PLAN["reihenfolge"][0]["key"]]) == 0
    assert umgebung["aufrufe"] and "--verify-sha" in umgebung["aufrufe"][0] and (umgebung["ordner"]["ergebnis"] / f"geladen-{PLAN['reihenfolge'][0]['key']}").exists()
    assert gm.main([*umgebung["basis"], "laden", PLAN["reihenfolge"][0]["key"]]) == 0 and len(umgebung["aufrufe"]) == 1  # already there with the right checksum: not fetched again
    plan = umgebung["plan"]
    plan["reihenfolge"][1]["sha256"] = "0" * 64
    pfad = Path(umgebung["basis"][1])
    pfad.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(SystemExit):
        gm.main([*umgebung["basis"], "laden", plan["reihenfolge"][1]["key"]])
    assert not (umgebung["ordner"]["modelle"] / plan["reihenfolge"][1]["datei"]).exists()  # the wrong file is gone


def test_der_serverbefehl_enthaelt_die_pflicht_flags_und_ohne_sie_startet_nichts():
    argv = gm.server_befehl(PLAN, "llama-server", Path("/modelle/x.gguf"), 8080)
    assert argv[argv.index("-np") + 1] == "4" and argv[argv.index("-c") + 1] == str(4 * 8192) and "--cache-ram" in argv and argv[argv.index("--cache-ram") + 1] == "0" and "--no-cache-idle-slots" in argv
    assert argv[argv.index("--host") + 1] == "127.0.0.1"
    kaputt = {**PLAN, "pflicht_flags": ["--slot-save-path", "slots"]}
    with pytest.raises(SystemExit):
        gm.server_befehl(kaputt, "llama-server", Path("/modelle/x.gguf"), 8080)


def test_ein_lauf_startet_den_server_mit_den_flags_misst_alles_beendet_den_server_und_schreibt_ergebnisse(umgebung):
    key = PLAN["reihenfolge"][0]["key"]
    assert gm.main([*umgebung["basis"], "--streams", "1,2", "--runden", "1", "--saetze", "auswahl", "--ids", "a01", "laden", key]) == 0
    assert gm.main([*umgebung["basis"], "--streams", "1,2", "--runden", "1", "--saetze", "auswahl", "--ids", "a01", "lauf", key]) == 0
    out = umgebung["ordner"]["ergebnis"] / key
    doc = json.loads((out / "gpu-benchmark.json").read_text(encoding="utf-8"))
    lauf = json.loads((out / "lauf.json").read_text(encoding="utf-8"))
    assert doc["meta"]["sha256"] == umgebung["plan"]["reihenfolge"][0]["sha256"] and doc["meta"]["flags"] == PLAN["pflicht_flags"]
    assert set(doc["tempo"]) == {"1", "2"} and [c["name"] for c in doc["mandanten"]][0] == "parallel_kanarienwort" and "auswahl" in doc["qualitaet"]
    assert "--cache-ram 0" in " ".join(lauf["befehl"]) and lauf["gesamt_min"] >= 0
    assert lauf["slots_dateien"] == []  # C12: erase only, nothing is written to the slot directory
    import urllib.request

    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{umgebung['plan']['ports']['server']}/health", timeout=2)  # the server was ended


def test_waehle_und_zusammenfassung_nennen_wahl_und_kosten_ohne_zu_schaetzen(umgebung):
    erg = umgebung["ordner"]["ergebnis"]
    for key, (c06, c07, best, tps) in {"qwen35-9b": (True, True, 100, 70.0), "mistral-24b": (True, False, 120, 30.0)}.items():
        (erg / key).mkdir(parents=True)
        (erg / key / "gpu-benchmark.json").write_text(json.dumps({"tempo": {"2": {"token_je_s_median": tps, "ttft_median_s": 0.4}}, "urteil": {"C06": c06, "C07": c07, "C10_C11": True}, "qualitaet": {"paare": {"bestanden": best, "von": 140}}, "vram": {"spitze_mb": 30000}}), encoding="utf-8")
        (erg / key / "lauf.json").write_text(json.dumps({"gesamt_min": 41.0}), encoding="utf-8")
    assert gm.main([*umgebung["basis"], "waehle"]) == 0
    wahl = json.loads((erg / "soak_wahl.json").read_text(encoding="utf-8"))["wahl"]
    assert wahl["key"] == "qwen35-9b"  # the 24B model has more passed tasks but misses C07: only models that reach C06 and C07 are candidates
    assert gm.main([*umgebung["basis"], "zusammenfassung"]) == 0
    md = (erg / "ZUSAMMENFASSUNG.md").read_text(encoding="utf-8")
    assert "qwen35-9b" in md and "nicht gelaufen" not in md.split("mistral-24b")[0] and "sofort löschen" in md and "verfehlt" in md and "100/140" in md


def test_abbild_skript_und_plan_nennen_denselben_serverstand_und_dieselben_befehle():
    docker = (ROOT / "tools" / "gpu" / "Dockerfile").read_text(encoding="utf-8")
    skript = (ROOT / "tools" / "gpu" / "messtag.sh").read_text(encoding="utf-8")
    assert f"LLAMA_COMMIT={PLAN['server']['commit']}" in docker  # one server state in image and plan
    assert "-DGGML_CUDA=ON" in docker and "-DCMAKE_CUDA_ARCHITECTURES=${CUDA_ARCH}" in docker and "ARG CUDA_ARCH=89" in docker and "ENTRYPOINT" in docker
    assert PLAN["server"]["commit"] in (ROOT / ".github" / "workflows" / "mandanten-parallel.yml").read_text(encoding="utf-8")  # the same state the real-server run measured
    sealed = (ROOT / "tools" / "gpu" / "Dockerfile.dockerignore").read_text(encoding="utf-8")
    assert "data/sealed" in sealed and ".git" in sealed.splitlines()
    import subprocess

    assert subprocess.run([bash(), "-n", (ROOT / "tools" / "gpu" / "messtag.sh").as_posix()]).returncode == 0
    parser_befehle = {"plan", "pruefen", "schluessel", "wahl-schluessel", "laden", "lauf", "waehle", "dauerlauf", "zusammenfassung"}
    benutzt = {w for w in ("plan", "pruefen", "schluessel", "wahl-schluessel", "laden alle", "lauf", "waehle", "dauerlauf", "zusammenfassung") if f"werkzeug {w}" in skript or f'"$IMAGE" {w}' in skript}
    assert {"pruefen", "schluessel", "wahl-schluessel", "lauf", "waehle", "dauerlauf", "zusammenfassung"} <= benutzt and {w.split()[0] for w in benutzt} <= parser_befehle


def test_schluessel_und_wahlschluessel_fuer_das_skript(umgebung, capsys):
    assert gm.main([*umgebung["basis"], "schluessel"]) == 0
    assert capsys.readouterr().out.split() == [m["key"] for m in umgebung["plan"]["reihenfolge"]]
    with pytest.raises(SystemExit):
        gm.main([*umgebung["basis"], "wahl-schluessel"])


def test_der_vergleich_startet_keinen_dauerlauf_und_dieser_nur_am_klaren_sieger(umgebung):
    skript = (ROOT / "tools" / "gpu" / "messtag.sh").read_text(encoding="utf-8")
    vergleich = skript[skript.index("vergleich() {") : skript.index("dauerlauf() {")]
    assert "dauerlauf" not in vergleich.replace("KEINEN Dauerlauf", "")  # the 3.6 h comparison never starts the 120 minute run
    nach = skript[skript.index("dauerlauf() {") : skript.index("case ")]
    assert "== 3" in nach and "KEIN Dauerlauf gestartet" in nach  # no model reaches C06 and C07: nothing starts
    assert "--tmpfs /app/slots" in skript  # C12: the slot directory lives in memory
    assert "FEHLGESCHLAGEN.txt" in vergleich  # a failed model does not stop the others
    erg = umgebung["ordner"]["ergebnis"]
    (erg / "mistral-24b").mkdir(parents=True)
    (erg / "mistral-24b" / "gpu-benchmark.json").write_text(json.dumps({"tempo": {}, "urteil": {"C06": False, "C07": False}, "qualitaet": {"paare": {"bestanden": 100, "von": 140}}}), encoding="utf-8")
    assert gm.main([*umgebung["basis"], "waehle"]) == 3  # the script reads exit 3 as "no clear winner"


def test_das_abbild_nimmt_python_312_fuer_die_festen_bibliotheken():
    docker = (ROOT / "tools" / "gpu" / "Dockerfile").read_text(encoding="utf-8")
    assert "uv venv --python 3.12" in docker and "Pint==0.26.2" in docker and 'ENTRYPOINT ["/opt/venv/bin/python"' in docker  # Pint 0.26.2 does not exist for the 3.10 of the base image (build probe 50503314290)
    flow = (ROOT / ".github" / "workflows" / "messtag-abbild.yml").read_text(encoding="utf-8")
    assert "set -euo pipefail" in flow  # a failing build must not be hidden by the pipe into tail


def test_qualitaet_misst_nur_die_saetze_und_nennt_umgebung_und_nachweisstand(umgebung, capsys):
    key = PLAN["reihenfolge"][0]["key"]
    assert gm.main([*umgebung["basis"], "--saetze", "auswahl", "--ids", "a01", "laden", key]) == 0
    assert gm.main([*umgebung["basis"], "--saetze", "auswahl", "--ids", "a01", "--gpu", "Tesla T4 x2", "qualitaet", key, "--umgebung", "kaggle"]) == 0
    out = umgebung["ordner"]["ergebnis"] / key
    doc = json.loads((out / "qualitaet.json").read_text(encoding="utf-8"))
    assert doc["nachweisstand"].startswith("Echtes Modell, Kaggle synthetisch") and "ersetzt C06–C09 nicht" in doc["nachweisstand"] and doc["gpu"] == "Tesla T4 x2"
    assert set(doc["saetze"]) == {"auswahl"} and doc["gesamt"]["von"] >= 1 and doc["slots_dateien"] == []
    assert doc["vergleichsbasis_e2b"]["gesamt"] == [103, 140]
    assert not (out / "gpu-benchmark.json").exists() and not (out / "dauerlauf.json").exists()  # kein Tempo, keine Mandantenprobe, kein Dauerlauf
    assert "E2B-Basis 13/18" in capsys.readouterr().out


def test_qualitaet_misst_auf_einem_server_mehrere_wege_und_der_erste_bleibt_der_hauptweg(umgebung, capsys):
    key = PLAN["reihenfolge"][0]["key"]
    assert gm.main([*umgebung["basis"], "--saetze", "auswahl", "--ids", "a01", "laden", key]) == 0
    assert gm.main([*umgebung["basis"], "--saetze", "auswahl", "--ids", "a01", "qualitaet", key, "--umgebung", "kaggle", "--wege", "S,R,N"]) == 0
    out = umgebung["ordner"]["ergebnis"] / key
    doc = json.loads((out / "qualitaet.json").read_text(encoding="utf-8"))
    assert doc["weg"] == "S" and set(doc["weitere_wege"]) == {"R", "N"} and set(doc["saetze"]) == {"auswahl"}
    assert {w: d["gesamt"]["von"] for w, d in doc["weitere_wege"].items()} == {"R": 1, "N": 1}
    assert (out / "qualitaet-auswahl.json").exists() and (out / "qualitaet-auswahl-R.json").exists() and (out / "qualitaet-auswahl-N.json").exists()
    assert "Weg R" in capsys.readouterr().out


def test_ein_unbekannter_weg_wird_nicht_gestartet():
    import gpu_benchmark

    with pytest.raises(ValueError):
        gpu_benchmark.qualitaet("http://127.0.0.1:1", ["auswahl"], "professional", "{}", Path("."), None, "O")


def test_wiederholungen_werden_gelesen_und_falsche_formen_brechen_ab():
    assert gm.wiederholungen_lesen("") == {}
    assert gm.wiederholungen_lesen("auswahl=2, kontrolle=3") == {"auswahl": 2, "kontrolle": 3}
    for falsch in ("auswahl", "auswahl=0", "auswahl=x", "=2"):
        with pytest.raises(SystemExit):
            gm.wiederholungen_lesen(falsch)


def test_das_zusatzmodell_des_plans_ist_auffindbar_ohne_in_der_messtag_reihenfolge_zu_stehen():
    assert gm.modell(PLAN, "qwen35-4b")["key"] == "qwen35-4b"
    assert "qwen35-4b" not in [m["key"] for m in PLAN["reihenfolge"]]
