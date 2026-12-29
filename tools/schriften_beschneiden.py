"""Nach dem Installieren der Bibliotheken ausführen: reportlab bringt Schriften mit, die das Produkt nicht nutzt, darunter DarkGarden unter GPL-2. Von den mitgelieferten Schriften bleibt nur Bitstream Vera
(wird in erzeugte PDF eingebettet) samt Lizenztext.

    <python der Auslieferung> tools/schriften_beschneiden.py            entfernt alles andere aus reportlab/fonts
"""

from __future__ import annotations

import fnmatch
import importlib.util
from pathlib import Path

BLEIBT = ("Vera*.ttf", "bitstream-vera-license.txt")


def beschneide(schriften: Path) -> list[str]:
    weg = sorted(p for p in schriften.iterdir() if p.is_file() and not any(fnmatch.fnmatchcase(p.name, m) for m in BLEIBT))
    for p in weg:
        p.unlink()
    return [p.name for p in weg]


def main() -> int:
    paket = importlib.util.find_spec("reportlab")
    if paket is None or not paket.submodule_search_locations:
        raise SystemExit("reportlab ist nicht installiert")
    schriften = Path(paket.submodule_search_locations[0]) / "fonts"
    weg = beschneide(schriften)
    uebrig = sorted(p.name for p in schriften.iterdir() if p.is_file())
    if "Vera.ttf" not in uebrig:
        raise SystemExit(f"Vera fehlt in {schriften}")
    print(f"{len(weg)} Schriftdateien entfernt, übrig: {', '.join(uebrig)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
