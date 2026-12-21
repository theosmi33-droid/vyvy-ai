"""Lizenzfilter (LI-03): jede festgelegte Bibliothek hat eine erlaubte Lizenz (MIT, Apache-2.0, BSD, PSF-2.0 seit der Freigabe des Eigentümers vom 20.12.2026), keine (A/L)GPL, keine MPL, und NOTICE nennt jede mit Lizenz."""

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


def test_die_eigene_lizenz_ist_noncommercial_und_nennt_den_weg_zur_kommerziellen_nutzung():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "PolyForm Noncommercial License 1.0.0" in text and "Commercial use needs a separate written agreement" in text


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
