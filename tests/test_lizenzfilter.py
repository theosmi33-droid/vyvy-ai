"""Lizenzfilter (LI-03): jede festgelegte Bibliothek hat eine erlaubte Lizenz (MIT, Apache-2.0, BSD, PSF-2.0 seit der Freigabe des Eigentümers vom 20.12.2026), keine (A/L)GPL, keine MPL, und NOTICE nennt jede mit Lizenz."""

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sbom  # noqa: E402

ERLAUBT = re.compile(r"^(MIT|MIT-CMU|BSD-[23]-Clause|Apache-2\.0|PSF-2\.0)( OR (MIT|MIT-CMU|BSD-[23]-Clause|Apache-2\.0|PSF-2\.0))*$")
VERBOTEN = re.compile(r"\b(A|L)?GPL\b|\bMPL\b|GNU|Mozilla|SSPL|BUSL|Commons Clause", re.I)
# Laufzeit und Ladewerkzeug sind nicht Teil des Dienstes im Abbild, stehen aber in der Stückliste
VERLANGT_IN_NOTICE = {"simpleeval": "MIT", "holidays": "MIT", "drafthorse": "Apache-2.0", "lxml": "BSD-3-Clause", "pydantic": "MIT", "python-dateutil": "Apache-2.0 or BSD-3-Clause", "pypdfium2": "Apache-2.0", "pytesseract": "Apache-2.0"}


def test_jede_festgelegte_bibliothek_hat_eine_erlaubte_lizenz():
    pins = sbom._requirements()
    assert len(pins) >= 15
    for name, _ in pins:
        lizenz = sbom.PACKAGE_LICENSES.get(name)
        assert lizenz, f"{name}: Lizenz fehlt in tools/sbom.py (PACKAGE_LICENSES)"
        assert ERLAUBT.match(lizenz) and not VERBOTEN.search(lizenz), f"{name}: {lizenz} steht nicht auf der Liste der erlaubten Lizenzen"


def test_der_filter_erkennt_eine_verbotene_lizenz():
    for schlecht in ("GPL-3.0-only", "AGPL-3.0", "LGPL-2.1", "MPL-2.0", "GNU General Public License", "SSPL-1.0"):
        assert VERBOTEN.search(schlecht) and not ERLAUBT.match(schlecht), schlecht
    for gut in ("MIT", "Apache-2.0", "BSD-3-Clause", "Apache-2.0 OR BSD-3-Clause", "MIT-CMU", "PSF-2.0"):
        assert ERLAUBT.match(gut) and not VERBOTEN.search(gut), gut


def test_notice_nennt_die_regelbibliotheken_mit_ihrer_lizenz():
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8").replace("\n  ", " ")
    for name, lizenz in VERLANGT_IN_NOTICE.items():
        m = re.search(re.escape(name) + r" [0-9][^ ]* \(([^)]*)\)", notice)
        assert m, f"{name} fehlt in NOTICE"
        assert lizenz.split(" ")[0] in m.group(1), (name, m.group(1))


AGPL_SHA256 = "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"  # https://www.gnu.org/licenses/agpl-3.0.txt, abgerufen am 21.12.2026


def test_die_eigene_lizenz_ist_der_unveraenderte_agpl_text():
    """Eigentümer 21.12.2026: AGPL-3.0-only für die eigenen Dateien, kommerzielle Lizenz auf Anfrage, fremde Beiträge erst mit CLA. Der Filter oben gilt weiter nur für Drittpakete."""
    assert hashlib.sha256((ROOT / "LICENSE").read_bytes()).hexdigest() == AGPL_SHA256
    notice, readme, beitraege = ((ROOT / n).read_text(encoding="utf-8") for n in ("NOTICE", "README.md", "CONTRIBUTING.md"))
    assert "SPDX-License-Identifier: AGPL-3.0-only" in notice and "version 3 only" in notice
    assert "`AGPL-3.0-only`" in readme and "Kommerzielle Lizenz auf Anfrage" in readme and "(CLA)" in readme
    assert "(CLA)" in beitraege and "AGPL-3.0-only" in beitraege
    assert sbom.build()["metadata"]["component"]["licenses"] == [{"license": {"id": "AGPL-3.0-only"}}]


def test_notice_nennt_jedes_festgelegte_paket_die_modelle_und_die_programme():
    notice = " ".join((ROOT / "NOTICE").read_text(encoding="utf-8").split())
    for name, version in sbom._requirements():
        assert f"{name} {version}" in notice, f"{name} {version} fehlt in NOTICE"
    for pflicht in ("Qwen3.5-9B and Qwen3.5-4B", "Copyright 2026 Alibaba Cloud, Apache License 2.0", "The ggml authors, MIT License", "The program tesseract (Apache-2.0)"):
        assert pflicht in notice, pflicht


def test_das_dienstabbild_traegt_die_lizenztexte():
    docker = (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8")
    dienst = docker.split(" AS dienst\n", 1)[1].split("\nFROM ", 1)[0]
    assert "COPY LICENSE NOTICE /app/" in dienst and "COPY --from=bau /src/LICENSE /opt/llama/LICENSE" in dienst


# Bestandteile, die ein festgelegtes Paket mitbringt und die selbst nicht in ERLAUBT stehen: Freigabe des Eigentümers, Namensnennung in NOTICE (Pflicht der Lizenz)
GEBUENDELT_FREIGEGEBEN = {"pypdfium2": ("FreeType Project License", "21.12.2026")}


def test_gebuendelte_freetype_lizenz_ist_freigegeben_und_in_notice_genannt():
    """pypdfium2 bringt FreeType unter der FreeType Project License (FTL: BSD-artig, kein Copyleft, Namensnennung). Eigentümer 21.12.2026: erlaubt, wenn NOTICE den Namen nennt."""
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8").replace("\n  ", " ")
    for paket, (lizenz, datum) in GEBUENDELT_FREIGEGEBEN.items():
        assert paket in dict(sbom._requirements()), paket
        assert lizenz in notice and datum in notice, (paket, lizenz)
        assert "Portions of this software are copyright" in notice and "The FreeType Project (www.freetype.org)" in notice  # die Namensnennung, die die Lizenz verlangt
        assert not VERBOTEN.search(lizenz) and not ERLAUBT.match(lizenz)  # sie steht bewusst nicht auf der allgemeinen Liste, sondern einzeln und mit Datum
