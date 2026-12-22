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
    monkeypatch.setattr(live.platform, "system", lambda: "Linux")  # der Weg über apt; unter macOS gilt Homebrew (tests/test_vyvy_alltag.py)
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
    assert "-DGGML_NATIVE=OFF" in bau and "-DGGML_BACKEND_DL=ON" in bau and "-DGGML_CPU_ALL_VARIANTS=ON" in bau and "-march=native" not in bau, "der Server wählt den Rechenkern beim Start"
    assert re.search(r"^COPY --from=bau /src/build/bin/ /opt/llama/$", DOCKERFILE, re.M), "die Rechenkerne müssen neben dem Server liegen, sonst findet er keinen"
    assert "--platform linux/amd64" in DOCKERFILE  # der Weg für Büro-Mini-PCs steht im Dockerfile


def test_die_nachweisstufe_hat_dieselben_systempakete_wie_der_dienst():
    paket = r"apt-get install[^\n]*\btesseract-ocr\b[^\n]*\btesseract-ocr-deu\b"
    assert re.search(paket, _stufe("dienst")) and re.search(paket, _stufe("ocr_nachweis"))


FLUSS = (ROOT / ".github" / "workflows" / "service-check.yml").read_text(encoding="utf-8")


def _schritt(name_teil: str) -> str:
    teile = re.split(r"^      - name: ", FLUSS, flags=re.M)
    treffer = [t for t in teile[1:] if name_teil in t.splitlines()[0]]
    assert len(treffer) == 1, f"genau ein Schritt mit {name_teil!r} erwartet, gefunden {len(treffer)}"
    return treffer[0]


def test_der_arbeitsablauf_belegt_die_architektur_auf_dem_runner_und_im_abbild():
    s = _schritt("Architektur")
    assert re.search(r"uname -m", s) and "x86_64" in s and "vyvy-dienst" in s
    assert "/opt/llama/llama-server" in s and "--version" in s and re.search(r'grep -q "x86_64" server\.txt', s), "der Modellserver im Abbild muss als x86_64-Programm ausgewiesen werden"
    assert "--entrypoint tesseract" in s and "--list-langs" in s and "grep -qx deu" in s


def test_der_arbeitsablauf_fuehrt_die_ocr_nachweisstufe_ohne_netz_und_mit_schreibschutz_aus():
    s = _schritt("Texterkennung im Container")
    assert "--target ocr_nachweis" in s
    assert "--network none" in s and "--read-only" in s and "--cap-drop ALL" in s
    assert "GITHUB_STEP_SUMMARY" in s


def test_beide_schritte_laufen_vor_dem_start_des_dienstes_und_ohne_modell():
    namen = re.findall(r"^      - name: (.+)$", FLUSS, flags=re.M)
    start = next(i for i, n in enumerate(namen) if n.startswith("Start ohne Netz"))
    bau = next(i for i, n in enumerate(namen) if n.startswith("Abbild bauen"))
    for teil in ("Architektur", "Texterkennung im Container"):
        i = next(i for i, n in enumerate(namen) if teil in n)
        assert bau < i < start, teil
