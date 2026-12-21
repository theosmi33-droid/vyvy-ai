"""Texterkennung im Abbild des Dienstes: Systempakete, Pins, die Nachweisstufe ohne Netz und die Einrichtung im Codespace. Nachweisstand: statisch und auf Prozessebene; den Lauf im echten Container
mit `--network none` zeigt `tools/ocr_nachweis/lauf.py` (Befehle stehen im Dockerfile)."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
import live  # noqa: E402

DOCKERFILE = (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8")
LAUF = (ROOT / "tools" / "ocr_nachweis" / "lauf.py").read_text(encoding="utf-8")


def _stufe(name: str) -> str:
    rest = DOCKERFILE.split(f"AS {name}\n", 1)[1]
    return re.split(r"^FROM ", rest, maxsplit=1, flags=re.M)[0]


def test_das_dienstabbild_bringt_tesseract_mit_deutschen_sprachdaten_mit():
    dienst = _stufe("dienst")
    assert re.search(r"apt-get install[^\n]*\btesseract-ocr\b[^\n]*\btesseract-ocr-deu\b", dienst), "Systemvoraussetzung der Texterkennung im Abbild"
    assert "grep '==' /tmp/requirements.txt" in dienst  # pypdfium2 und pytesseract kommen aus den gepinnten Anforderungen
    pins = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "pypdfium2==" in pins and "pytesseract==" in pins


def test_die_nachweisstufe_hat_dieselben_pakete_ohne_modellserver_und_ohne_root():
    stufe = _stufe("ocr_nachweis")
    assert re.search(r"apt-get install[^\n]*\btesseract-ocr\b[^\n]*\btesseract-ocr-deu\b", stufe)
    assert "grep '==' /tmp/requirements.txt" in stufe and "llama" not in stufe.replace("llama-cpp-python", "") and ".gguf" not in stufe
    assert re.search(r"^USER vyvy$", stufe, re.M) and "ocr_nachweis/lauf.py" in stufe and "COPY tests" not in stufe


def test_der_nachweis_prueft_netzsperre_schreibschutz_und_rueckstandsfreiheit_und_beendet_sich_mit_dem_ergebnis():
    for muss in ("create_connection", "getaddrinfo", "/sys/class/net", "ocr_seiten", "per OCR gelesen", "sys.exit", "Rückstände"):
        assert muss in LAUF, muss
    assert "requests" not in LAUF and "urlopen" not in LAUF  # der Nachweis selbst holt nichts
    for befehl in ("--network none", "--read-only", "--tmpfs /tmp", "--target ocr_nachweis"):
        assert befehl in DOCKERFILE, befehl


def test_die_einrichtung_im_codespace_holt_tesseract_nur_wenn_es_fehlt_und_scheitert_nie_laut(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(live.shutil, "which", lambda n: None)
    monkeypatch.setattr(live.subprocess, "run", lambda argv, **kw: aufrufe.append(argv) or type("R", (), {"returncode": 100})())
    assert live.ocr_einrichten() is False  # apt scheitert: kein Absturz, nur der Rückgabewert
    assert aufrufe and "tesseract-ocr" in aufrufe[-1] and "tesseract-ocr-deu" in aufrufe[-1]
    aufrufe.clear()
    monkeypatch.setattr(live.shutil, "which", lambda n: "/usr/bin/tesseract")
    monkeypatch.setattr(live, "_hat_sprachdaten", lambda: True)
    assert live.ocr_einrichten() is True and not aufrufe


def test_ein_bau_ohne_target_liefert_den_dienst_und_nicht_die_pruef_oder_nachweisstufe():
    """Die letzte Stufe zählt: `docker build -t vyvy-dienst .` (Kopf des Dockerfiles, Arbeitsablauf service-check) baut sonst die Nachweisstufe als „Dienst“."""
    stufen = re.findall(r"^FROM\s+(\S+)(?:\s+AS\s+(\S+))?", DOCKERFILE, flags=re.M)
    assert stufen[-1][0] == "dienst", stufen


def test_der_serverbau_ist_fuer_intel_und_amd_gesetzt_ohne_rechnerspezifische_flags():
    bau = _stufe("bau")
    assert "-DGGML_NATIVE=OFF" in bau and "-DGGML_AVX2=ON" in bau and "-DGGML_FMA=ON" in bau and "-march=native" not in bau
    assert "--platform linux/amd64" in DOCKERFILE  # der Weg für Büro-Mini-PCs steht im Dockerfile


def test_die_nachweisstufe_hat_dieselben_systempakete_wie_der_dienst():
    paket = r"apt-get install[^\n]*\btesseract-ocr\b[^\n]*\btesseract-ocr-deu\b"
    assert re.search(paket, _stufe("dienst")) and re.search(paket, _stufe("ocr_nachweis"))
