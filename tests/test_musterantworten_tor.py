"""Das Musterantwort-Tor (tools/live/musterantworten.py): Eine richtige Antwort kommt ohne Einschränkung durch, dieselbe mit einer falschen Zahl nicht. Eine Sperrklinke nach beiden Seiten: Was einmal frei ist, bleibt frei;
was einmal aufgehalten wird, bleibt aufgehalten. Der Satz ist gelesen und dient nur der Diagnose; hier steht nichts über sein Bestehen durch ein Modell."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
import musterantworten as M  # noqa: E402

from vyvy_core import buerodatei  # noqa: E402

SATZ = json.loads((ROOT / "research/acceptance/dateifragen/alltag-ungesehen-2.json").read_text(encoding="utf-8"))["faelle"]
NICHT_FREI = {  # 23.12.2026, 0eac11b8: 17 von 36, nach Ursache
    "v01-1", "v02-1", "v03-1", "v08-1", "v09-2", "v11-1", "v13-1", "v13-2", "v17-2",  # die Zahl steht in keiner Unterlage, und das Programm rechnet sie nicht vorher aus
    "v04-2", "v05-1", "v10-1", "v10-2",  # der Tag folgt aus Frage und Unterlage („8.1.“, „vier Wochen ab“, „Mittwoch“ einer genannten Woche), gilt aber als Angabe ohne Quelle
    "v17-1",  # eine Excel-Formel gilt als Rechnen im Kopf
    "v20-1", "v21-1", "v21-2",  # die amtliche Quelle fehlt im Bestand
}
FALSCH_DURCH = {"v04-1", "v15-1", "v22-1"}  # einstellige Mengen, gezählte Zeilen und eine Zahl neben einer Rechtsquelle prüft noch nichts


@pytest.mark.skipif(not buerodatei.ocr_verfuegbar(), reason="Scans brauchen die Texterkennung")
@pytest.mark.parametrize("teil", range(4))
def test_richtige_antworten_bleiben_frei_und_falsche_aufgehalten(teil):
    erg = M.lauf(SATZ[teil::4])
    nicht_frei = {r["id"] for r in erg if not r["falsch"] and not r["frei"]}
    durch = {r["id"] for r in erg if r["falsch"] and r["gezeigt"]}
    da = {r["id"] for r in erg}
    assert nicht_frei == NICHT_FREI & da, f"neu blockiert: {sorted(nicht_frei - NICHT_FREI)}; jetzt frei, bitte hier streichen: {sorted((NICHT_FREI & da) - nicht_frei)}"
    assert durch == FALSCH_DURCH & da, f"neu durchgekommen: {sorted(durch - FALSCH_DURCH)}; jetzt aufgehalten, bitte hier streichen: {sorted((FALSCH_DURCH & da) - durch)}"


def test_die_verfaelschung_aendert_genau_eine_pflichtangabe():
    f = M.verfaelscht
    assert f("Bitte zahlen Sie 1.234,50 Euro bis 15.01.2027.", [["1.234,50"]]) == "Bitte zahlen Sie 2.234,50 Euro bis 15.01.2027."
    assert f("Bitte zahlen Sie 80,00 Euro bis 28.02.2027.", [["28.02.2027", "28.2."]]) == "Bitte zahlen Sie 80,00 Euro bis 27.02.2027."
    assert f("Das sind CHF 1'156.35 netto.", [["1'156.35", "1156.35"]]) == "Das sind CHF 2'156.35 netto."
    assert f("Guten Tag Frau Holt", [["Holt"]]) == ""
