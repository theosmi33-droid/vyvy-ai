#!/usr/bin/env python3
"""Nachweis im Container: Texterkennung, Netzsperre, Schreibschutz und Rückstandsfreiheit zusammen.

Läuft in der Stufe `ocr_nachweis` von tools/service/Dockerfile (Befehle dort). Der Lauf baut selbst ein synthetisches Bild-PDF ohne Textschicht (keine echte Datei), liest es mit
vyvy_core.buerodatei.lies_pdf und prüft danach, was der Container nicht darf: ins Netz, in die Wurzel schreiben, Spuren im flüchtigen Speicher lassen. Ausgabe: ein JSON-Befund, Ende 0 nur wenn alles stimmt."""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from vyvy_core import buerodatei as B  # noqa: E402

FLUECHTIG = ("/tmp", "/var/tmp", "/dev/shm")


def _spuren() -> set[str]:
    out = set()
    for wurzel in FLUECHTIG:
        if os.path.isdir(wurzel):
            for ordner, _, dateien in os.walk(wurzel):
                out |= {os.path.join(ordner, d) for d in dateien}
    return out


def _bild_pdf(ziel: Path) -> None:
    import reportlab
    from PIL import Image, ImageDraw, ImageFont

    schrift = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
    bild = Image.new("L", (1700, 700), 255)
    zeichner = ImageDraw.Draw(bild)
    font = ImageFont.truetype(str(schrift), 70)
    zeichner.text((60, 80), "Angebot Nr. 4711", fill=0, font=font)
    zeichner.text((60, 250), "Gesamtbetrag 1.190,00 Euro", fill=0, font=font)
    zeichner.text((60, 420), "Gültig bis 31.01.2027", fill=0, font=font)
    bild.save(ziel, "PDF", resolution=200.0)


def _scheitert(f) -> bool:
    try:
        f()
    except OSError:
        return True
    return False


def main() -> int:
    befund: dict = {}
    with tempfile.TemporaryDirectory() as t:
        pdf = Path(t) / "scan.pdf"
        _bild_pdf(pdf)
        vorher = _spuren()
        d = B.lies_pdf(pdf)
        nachher = _spuren()
        text = d["seiten"][0] if d["seiten"] else ""
        befund["ocr_verfuegbar"] = B.ocr_verfuegbar()
        befund["text_erkannt"] = all(x in text for x in ("4711", "1.190,00", "31.01.2027")) and d["ocr_seiten"] == [1]
        befund["hinweis_pruefung_empfohlen"] = any("per OCR gelesen (Prüfung empfohlen)" in h for h in d["hinweise"])
        befund["rueckstaende_der_erkennung"] = sorted(nachher - vorher)  # die Erkennung selbst legt nichts bleibend ab
    befund["rueckstaende_nach_dem_lauf"] = sorted(_spuren())  # Rückstände: nach dem Aufräumen ist der flüchtige Speicher leer
    befund["netz_verbindung_scheitert"] = _scheitert(lambda: socket.create_connection(("1.1.1.1", 53), timeout=3))
    befund["namensaufloesung_scheitert"] = _scheitert(lambda: socket.getaddrinfo("example.org", 443))
    schnittstellen = sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else []
    befund["schnittstellen"] = schnittstellen
    befund["wurzel_schreibgeschuetzt"] = _scheitert(lambda: open("/app/nachweis.txt", "w").close())
    ok = (befund["ocr_verfuegbar"] and befund["text_erkannt"] and befund["hinweis_pruefung_empfohlen"] and not befund["rueckstaende_der_erkennung"] and not befund["rueckstaende_nach_dem_lauf"]
          and befund["netz_verbindung_scheitert"] and befund["namensaufloesung_scheitert"] and schnittstellen == ["lo"] and befund["wurzel_schreibgeschuetzt"])
    befund["ok"] = ok
    print(json.dumps(befund, ensure_ascii=False, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
