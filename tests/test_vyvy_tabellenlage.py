"""Eine PDF, deren Tabelle in einzelne Zellen zerfällt, wird nach der Lage auf der Seite gelesen (vyvy_core/tabellenlage.py)."""

import io

from vyvy_core import buerodatei
from vyvy_core import tabellenlage as L

ZELLEN = "Bedachungen Kruse\nRechnung 873\nPos.\nBezeichnung\nMenge\nEinzelpreis\nGesamt\n1\nZiegel erneuern\nmit Lattung\n38\n6,80 €\n258,40 €\n2\nAnfahrt\n2\n28,00 €\n56,00 €\nNettobetrag\n314,40 €\nDanke"
LAGE = """Bedachungen Kruse
                       Rechnung 873

Pos.   Bezeichnung          Menge     Einzelpreis        Gesamt
1      Ziegel erneuern      38             6,80 €      258,40 €
       mit Lattung
2      Anfahrt              2             28,00 €       56,00 €

                                      Nettobetrag      314,40 €

Danke"""


class _Seite:
    def __init__(self, lage):
        self.lage = lage

    def extract_text(self, extraction_mode=""):
        if isinstance(self.lage, Exception):
            raise self.lage
        return self.lage


def test_zellen_werden_wieder_zeilen():
    assert L.seite(ZELLEN, _Seite(LAGE)).splitlines() == ["Bedachungen Kruse", "Rechnung 873", "Pos. | Bezeichnung | Menge | Einzelpreis | Gesamt", "1 | Ziegel erneuern mit Lattung | 38 | 6,80 € | 258,40 €",
                                                          "2 | Anfahrt | 2 | 28,00 € | 56,00 €", "Nettobetrag | 314,40 €", "Danke"]


def test_sonst_bleibt_die_seite_wie_sie_ist():
    zeilen = "Rechnung 873\nPos. Bezeichnung Menge Einzelpreis Gesamt\n1 Ziegel erneuern 38 6,80 € 258,40 €\n2 Anfahrt 2 28,00 € 56,00 €\nNettobetrag 314,40 €\n12\n13\n14"
    assert L.seite(zeilen, _Seite(LAGE)) == zeilen  # die Zeilen standen schon zusammen
    assert L.seite(ZELLEN, _Seite(LAGE.replace("Danke", ""))) == ZELLEN  # ein Wort ginge verloren
    assert L.seite(ZELLEN, _Seite(ValueError("beschädigt"))) == ZELLEN
    assert L.seite("Sehr geehrte Damen und Herren,\nwir danken für Ihr Schreiben.", _Seite(LAGE)) == "Sehr geehrte Damen und Herren,\nwir danken für Ihr Schreiben."


def test_eine_leere_zelle_verschiebt_nichts():
    lage = """Artikel        Bestellt     Geliefert     Rest
Dübel          10           8             2
Schrauben      12           12
Leim                        3             0"""
    assert L.lies(lage).splitlines() == ["Artikel | Bestellt | Geliefert | Rest", "Dübel | 10 | 8 | 2", "Schrauben | 12 | 12 | ", "Leim |  | 3 | 0"]


def test_eine_echte_pdf_mit_tabelle(tmp_path):
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table

    b = io.BytesIO()
    SimpleDocTemplate(b, pagesize=A4).build([Table([["Artikel-Nr.", "Beschreibung", "Geliefert", "ME"], ["SP-1", "Scheibenklar 5 l", "20", "Kan."], ["SP-2", "Wischblatt", "16", "Stk"], ["SP-3", "AdBlue", "15", "Kan."]], colWidths=[80, 200, 70, 50])])
    (tmp_path / "l.pdf").write_bytes(b.getvalue())
    assert "SP-1 | Scheibenklar 5 l | 20 | Kan." in buerodatei.lies_pdf(tmp_path / "l.pdf")["seiten"][0]
