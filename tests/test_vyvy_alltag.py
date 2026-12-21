"""Alltagsstart mit Qwen3.5-9B Q6_K (Profil `alltag`): feste Stände wie im Messplan, klare Fehlermeldungen statt stillem Scheitern, Slot-Ordner auch ohne /dev/shm (macOS), geprüfte Modelldatei nur einmal
gehasht, Tesseract-Prüfung vor dem Start. Nachweisstand: Attrappen und Prozessebene; ein Start mit dem echten 9B auf dem Mac ist damit nicht belegt."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT))
import live  # noqa: E402

CFG = live.CFG


def test_das_profil_alltag_ist_das_9b_q6k_mit_den_staenden_des_messplans():
    p = CFG["profile"]["alltag"]
    plan = json.loads((ROOT / "research" / "gpu_messtag_plan.json").read_text(encoding="utf-8"))
    m = next(x for x in plan["reihenfolge"] if x["key"] == "qwen35-9b")
    assert (p["repo"], p["revision"], p["datei"], p["bytes"], p["sha256"]) == (m["repo"], m["revision"], m["datei"], m["bytes"], m["sha256"])
    prov = json.loads((ROOT / "research" / "provenance" / "qwen3.5-9b-gguf-unsloth.json").read_text(encoding="utf-8"))
    datei = next(f for f in prov["files"] if f["path"] == p["datei"])
    assert (datei["bytes"], datei["sha256"]) == (p["bytes"], p["sha256"]) and prov["revision"] == p["revision"]
    packs = json.loads((ROOT / "core" / "model_packs.json").read_text(encoding="utf-8"))["packs"]
    assert p["paket"] in packs and p["lizenz"] == "Apache-2.0" and len(p["revision"]) == 40


def test_ohne_profil_bleibt_das_referenzmodell_und_mit_profil_gilt_das_profil(monkeypatch):
    monkeypatch.delenv("VYVY_PROFIL", raising=False)
    assert live.modell_cfg() is CFG["modell"]
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    assert live.modell_cfg()["datei"] == "Qwen3.5-9B-Q6_K.gguf"
    assert live.modell_pfad().name == "Qwen3.5-9B-Q6_K.gguf"


def test_ein_unbekanntes_profil_nennt_die_gueltigen_namen(monkeypatch):
    monkeypatch.setenv("VYVY_PROFIL", "gross")
    with pytest.raises(SystemExit) as e:
        live.modell_cfg()
    assert "gross" in str(e.value) and "alltag" in str(e.value)


def test_die_geprueften_modelldatei_wird_nur_einmal_gehasht(tmp_path, monkeypatch):
    p = tmp_path / "x.gguf"
    p.write_bytes(b"modell")
    monkeypatch.setitem(live.CFG["modell"], "bytes", p.stat().st_size)
    monkeypatch.setitem(live.CFG["modell"], "sha256", live.sha256(p))
    monkeypatch.delenv("VYVY_PROFIL", raising=False)
    zaehler = []
    echt = live.sha256
    monkeypatch.setattr(live, "sha256", lambda x: zaehler.append(1) or echt(x))
    assert live.modell_ok(p) is True and live.modell_ok(p) is True
    assert len(zaehler) == 1, "zweiter Start liest die 7,5 GB nicht noch einmal"
    p.write_bytes(b"modelX")  # gleiche Größe, anderer Inhalt: der Vermerk gilt nicht mehr, sobald sich die Änderungszeit ändert
    os.utime(p, ns=(p.stat().st_atime_ns, p.stat().st_mtime_ns + 5_000_000_000))
    assert live.modell_ok(p) is False


def test_der_slot_ordner_liegt_ohne_dev_shm_in_einem_privaten_ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "_hat_dev_shm", lambda: False)
    monkeypatch.setattr(live.tempfile, "gettempdir", lambda: str(tmp_path))
    ordner = live.slot_ordner()
    assert str(ordner).startswith(str(tmp_path)) and "vyvy-slots" in ordner.name and not str(ordner).startswith("/dev/shm")
    monkeypatch.setattr(live, "_hat_dev_shm", lambda: True)
    assert live.slot_ordner() == Path(CFG["slot_ordner"])
    argv = live.server_befehl("llama-server", "m.gguf", True, 4)
    assert argv[argv.index("--slot-save-path") + 1] == str(Path(CFG["slot_ordner"]))


def test_start_ohne_modelldatei_nennt_datei_ort_und_befehl(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "ram_gb", lambda: 64.0)  # hier geht es um Datei und Prüfsumme, nicht um den Arbeitsspeicher des Testrechners
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    monkeypatch.setenv("VYVY_SERVER_BIN", str(tmp_path / "llama-server"))
    (tmp_path / "llama-server").write_text("#!/bin/sh\n")
    assert live.start() == 2
    err = capsys.readouterr().err
    assert "Qwen3.5-9B-Q6_K.gguf" in err and "fehlt" in err and "einrichten" in err


def test_start_mit_falscher_pruefsumme_sagt_es_und_startet_nichts(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "ram_gb", lambda: 64.0)  # hier geht es um Datei und Prüfsumme, nicht um den Arbeitsspeicher des Testrechners
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    monkeypatch.setenv("VYVY_MODELL_ORDNER", str(tmp_path / "m"))
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "Qwen3.5-9B-Q6_K.gguf").write_bytes(b"zu klein")
    monkeypatch.setenv("VYVY_SERVER_BIN", str(tmp_path / "llama-server"))
    (tmp_path / "llama-server").write_text("#!/bin/sh\n")
    gestartet = []
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.setattr(live.subprocess, "Popen", lambda *a, **k: gestartet.append(a))
    assert live.start() == 2
    err = capsys.readouterr().err
    assert "Größe" in err or "Prüfsumme" in err
    assert gestartet == []


def test_start_ohne_modellserver_nennt_den_fehlenden_server(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    monkeypatch.setenv("VYVY_SERVER_BIN", str(tmp_path / "gibt-es-nicht"))
    assert live.start() == 2
    assert "Modellserver" in capsys.readouterr().err


def test_tesseract_fehlt_ist_ein_hinweis_im_alltag_und_ein_abbruch_im_container(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    monkeypatch.setattr(live, "ocr_bereit", lambda: False)
    monkeypatch.setenv("VYVY_SERVER_BIN", str(tmp_path / "gibt-es-nicht"))
    monkeypatch.delenv("VYVY_OCR_PFLICHT", raising=False)
    assert live.start() == 2  # ohne Pflicht: nur der Hinweis, der Server fehlt aber
    assert "tesseract" in capsys.readouterr().err
    monkeypatch.setenv("VYVY_OCR_PFLICHT", "1")
    assert live.start() == 6
    err = capsys.readouterr().err
    assert "tesseract" in err and "deu" in err and "tesseract-ocr-deu" in err


def test_unter_macos_kommt_tesseract_aus_homebrew_und_nicht_aus_apt(monkeypatch):
    befehle = []
    monkeypatch.setattr(live.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(live.shutil, "which", lambda n: "/opt/homebrew/bin/" + n if n == "brew" else None)
    monkeypatch.setattr(live, "ocr_bereit", lambda: False)

    class R:
        returncode = 0

    monkeypatch.setattr(live.subprocess, "run", lambda argv, **k: befehle.append(argv) or R())
    live.ocr_einrichten()
    assert befehle and befehle[0][:2] == ["brew", "install"] and "tesseract-lang" in befehle[0]
    assert not any("apt-get" in " ".join(b) for b in befehle)


def test_das_dienstabbild_verlangt_tesseract_beim_start():
    assert "VYVY_OCR_PFLICHT=1" in (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8")


def test_der_startbefehl_kennt_das_profil_und_macos():
    sh = (ROOT / "tools" / "live" / "start.sh").read_text(encoding="utf-8")
    assert "--profil" in sh and "VYVY_PROFIL" in sh
    assert "Darwin" in sh and "brew install" in sh and "cmake" in sh and "ninja" in sh


def test_die_readme_nennt_den_startbefehl_den_containerstart_und_die_rollen():
    r = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "bash tools/live/start.sh --profil alltag" in r
    assert "docker run" in r and "VYVY_PROFIL=alltag" in r and "VYVY_DIENST_TOKEN" in r and "--read-only" in r and ":/modelle:ro" in r
    assert "| MAIN | Qwen3.5-9B Q6_K auf Weg N" in r and "| FALLBACK | Qwen3.5-4B" in r and "Halluzination 2" in r
    assert CFG["profile"]["alltag"]["datei"] in r
    assert "mindestens 16 GB Arbeitsspeicher" in r and "VYVY_START_FRIST_S" in r


def test_das_erste_laden_des_9b_darf_laenger_dauern_als_zehn_minuten(tmp_path, monkeypatch):
    """Messung 21.12.2026 auf dem Mac: das erste Laden der 7,5 GB dauerte fast elf Minuten (Platte fast voll, Dateicache kalt); die alte Frist von 600 s meldete „nicht gesund“, obwohl der Server danach lief."""
    fristen = []
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.setenv("VYVY_EXTERN", "http://127.0.0.1:1")
    monkeypatch.delenv("VYVY_START_FRIST_S", raising=False)
    import time as _t

    jetzt = _t.time()
    monkeypatch.setattr(live, "warte", lambda url, bis: fristen.append(bis - jetzt) or False)
    live.start()
    assert fristen and fristen[0] >= 1700
    fristen.clear()
    monkeypatch.setenv("VYVY_START_FRIST_S", "90")
    live.start()
    assert 60 <= fristen[0] <= 120


def test_die_meldung_bei_ueberschrittener_frist_sagt_dass_der_server_noch_laden_kann(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.setenv("VYVY_EXTERN", "http://127.0.0.1:1")
    monkeypatch.setattr(live, "warte", lambda *a: False)
    assert live.start() == 1
    err = capsys.readouterr().err
    assert "noch laden" in err and "start" in err and "VYVY_START_FRIST_S" in err


def test_die_gesundheitsfrist_des_containers_deckt_das_erste_laden_des_9b_ab():
    import re

    m = re.search(r"--start-period=(\d+)s", (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8"))
    assert m and int(m.group(1)) >= live.start_frist_s()


def test_zu_wenig_arbeitsspeicher_ist_ein_klarer_abbruch_mit_ausweg(tmp_path, monkeypatch, capsys):
    """Messung 21.12.2026: auf einem Mac mit 8 GB lief das 9B Q6_K (7,5 GB) im Swap, rund 4 Token/s bei der Prompt-Verarbeitung, eine Antwort brauchte über fünf Minuten."""
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    monkeypatch.delenv("VYVY_RAM_PRUEFUNG", raising=False)
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    monkeypatch.setattr(live, "ram_gb", lambda: 8.0)
    gestartet = []
    monkeypatch.setattr(live.subprocess, "Popen", lambda *a, **k: gestartet.append(a))
    assert live.start() == 7
    err = capsys.readouterr().err
    assert "8.0 GB" in err and "16 GB" in err and "alltag" in err and "ohne --profil" in err and "VYVY_RAM_PRUEFUNG" in err
    assert gestartet == []
    monkeypatch.setenv("VYVY_RAM_PRUEFUNG", "aus")  # ausdrücklich gewollt: dann gilt der Rest der Prüfungen
    monkeypatch.setenv("VYVY_SERVER_BIN", str(tmp_path / "gibt-es-nicht"))
    assert live.start() == 2


def test_genug_arbeitsspeicher_und_das_referenzmodell_laufen_ohne_ramabbruch(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    monkeypatch.delenv("VYVY_RAM_PRUEFUNG", raising=False)
    monkeypatch.setenv("VYVY_SERVER_BIN", str(tmp_path / "gibt-es-nicht"))
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    monkeypatch.setattr(live, "ram_gb", lambda: 32.0)
    assert live.start() == 2  # weiter bis zum fehlenden Server
    monkeypatch.delenv("VYVY_PROFIL")
    monkeypatch.setattr(live, "ram_gb", lambda: 8.0)
    assert live.start() == 2  # das Referenzmodell (2,7 GB) darf auf 8 GB starten


@pytest.mark.parametrize("ram, erlaubt", [(15.62, True), (15.0, True), (14.5, True), (14.0, False), (8.0, False)])
def test_ein_16_gb_rechner_wird_nicht_abgewiesen_weil_er_15_komma_6_gib_meldet(monkeypatch, ram, erlaubt):
    """Messung Codespace 21.12.2026: 4 Kerne, 15.993 MB gesamt (15,6 GiB); der Schutz verlangte 16,0 und wies die Maschine ab, für die das Profil gedacht ist."""
    monkeypatch.delenv("VYVY_RAM_PRUEFUNG", raising=False)
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    monkeypatch.setattr(live, "ram_gb", lambda: ram)
    assert (live.ram_hinweis() == "") is erlaubt


def test_jedes_profil_nennt_seinen_mindest_arbeitsspeicher():
    assert CFG["profile"]["alltag"]["ram_min_gb"] >= 16 and CFG["modell"]["ram_min_gb"] >= 6


def test_die_einrichtung_bricht_bei_zu_wenig_arbeitsspeicher_ab_bevor_sie_7_gb_laedt(tmp_path, monkeypatch, capsys):
    aufrufe = []
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.setattr(live, "lauf", lambda argv, **k: aufrufe.append(argv))
    monkeypatch.setattr(live, "binaer_holen", lambda *a: aufrufe.append("binaer") or 0)
    monkeypatch.setattr(live, "server_bauen", lambda: aufrufe.append("bauen") or 0)
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    monkeypatch.delenv("VYVY_RAM_PRUEFUNG", raising=False)
    monkeypatch.setenv("VYVY_PROFIL", "alltag")
    monkeypatch.setattr(live, "ram_gb", lambda: 8.0)
    assert live.einrichten() == 7 and aufrufe == []
    assert "16 GB" in capsys.readouterr().err
