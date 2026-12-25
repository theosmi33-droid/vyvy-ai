"""Das Musterantwort-Tor (tools/live/musterantworten.py): Eine richtige Antwort kommt ohne Einschränkung durch, dieselbe mit einer falschen Zahl nicht. Eine Sperrklinke nach beiden Seiten: Was einmal frei ist, bleibt frei;
was einmal aufgehalten wird, bleibt aufgehalten. Die drei Sätze sind gelesen und dienen nur der Diagnose; hier steht nichts über ihr Bestehen durch ein Modell."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
import musterantworten as M  # noqa: E402

from vyvy_core import buerodatei  # noqa: E402

ORDNER = ROOT / "research/acceptance/dateifragen"
NICHT_FREI = {  # Phase 1.1: 80 von 108 frei (Ausgangswert 70), nach Ursache
    "alltag-ungesehen-2": {"v01-1", "v02-1", "v09-2", "v17-2",  # das Programm rechnet den Wert noch nicht vorher aus: Er steht in Sätzen, nicht in einer Tabelle
                           "v04-2", "v05-1", "v10-1", "v10-2",  # der Tag folgt aus Frage und Unterlage („8.1.“, „vier Wochen ab“), gilt aber als Angabe ohne Quelle
                           "v17-1",  # eine Excel-Formel gilt als Rechnen im Kopf
                           "v20-1", "v21-1", "v21-2",  # die amtliche Quelle fehlt im Bestand
                           "v22-1"},  # Recht seit 24.12.2026: ohne geprüfte Vorschrift Ablehnung, auch wenn die Antwort des Modells stimmt
    "alltag-ungesehen": {"u07-1", "u20-1", "u21-1", "u24-1", "u12-1", "u14-1",  # Rechnen und Fristen aus Sätzen
                         "u05-1", "u13-1", "u16-1", "u17-1", "u18-1", "u19-1", "u22-1", "u23-1",  # Form, Anrede und weggelassene Angaben
                         "u15-1"},  # Recht seit 24.12.2026: nur der geprüfte Wortlaut, ohne das ausgerechnete Datum
    "entwicklung": {"e10-1", "e13-2"},
}
# Eigentümer 25.12.2026: Über Belege urteilt das Modell nicht. Auf diese Prüffragen antwortet das Programm mit dem, was es selbst gefunden hat (am 25.12.2026 gelesen: in allen fünf steht die Abweichung mit den richtigen Beträgen).
BELEGURTEIL = {"alltag-ungesehen": {"u02-1", "u06-1"}, "alltag-ungesehen-2": {"v13-1"}, "entwicklung": {"e08-1", "e13-1"}}
FALSCH_DURCH = {"v15-1", "u10-1", "e19-1"}  # gezählte Zeilen, eine Durchwahl, eine Uhrzeit: Diese Angaben prüft noch nichts


@pytest.mark.skipif(not buerodatei.ocr_verfuegbar(), reason="Scans brauchen die Texterkennung")
@pytest.mark.parametrize("teil", range(3))
@pytest.mark.parametrize("satz", sorted(NICHT_FREI))
def test_richtige_antworten_bleiben_frei_und_falsche_aufgehalten(satz, teil):
    erg = M.lauf(json.loads((ORDNER / f"{satz}.json").read_text(encoding="utf-8"))["faelle"][teil::3])
    da = {r["id"] for r in erg}
    nicht_frei, soll = {r["id"] for r in erg if not r["falsch"] and not r["frei"]}, (NICHT_FREI[satz] | BELEGURTEIL[satz]) & da
    durch, bekannt = {r["id"] for r in erg if r["falsch"] and r["gezeigt"]}, FALSCH_DURCH & da
    assert nicht_frei == soll, f"neu blockiert: {sorted(nicht_frei - soll)}; jetzt frei, bitte hier streichen: {sorted(soll - nicht_frei)}"
    assert durch == bekannt, f"neu durchgekommen: {sorted(durch - bekannt)}; jetzt aufgehalten, bitte hier streichen: {sorted(bekannt - durch)}"


def test_die_verfaelschung_aendert_genau_eine_pflichtangabe():
    f = M.verfaelscht
    assert f("Bitte zahlen Sie 1.234,50 Euro bis 15.01.2027.", [["1.234,50"]]) == "Bitte zahlen Sie 2.234,50 Euro bis 15.01.2027."
    assert f("Bitte zahlen Sie 80,00 Euro bis 28.02.2027.", [["28.02.2027", "28.2."]]) == "Bitte zahlen Sie 80,00 Euro bis 27.02.2027."
    assert f("Das sind CHF 1'156.35 netto.", [["1'156.35", "1156.35"]]) == "Das sind CHF 2'156.35 netto."
    assert f("Guten Tag Frau Holt", [["Holt"]]) == ""
