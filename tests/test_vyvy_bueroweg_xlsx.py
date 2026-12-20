"""Excel im Büro-Weg: Formeln mit Bezügen auf andere Blätter (Preise!B2, 'Preis Liste'!B2:B4), wie sie in Büro-Tabellen üblich sind. Das Programm rechnet sie mit Decimal; ein Blatt, das es nicht gibt, ein
Zirkelbezug über Blätter und ein Text in einer Zelle sind eine Meldung mit der Adresse, nie ein geratener Wert. Nachweisstand: selbst gebaute Arbeitsmappen mit openpyxl; Excel selbst hat die Werte nicht gegengerechnet."""

from pathlib import Path

import pytest
from openpyxl import Workbook

from vyvy_core import bueroweg as BW


def lauf(doc: dict, ordner: Path):
    return BW.fuehre_aus_dict(doc, ordner)


def mappe(pfad: Path, blaetter: dict[str, dict[str, object]]) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    for name, zellen in blaetter.items():
        ws = wb.create_sheet(name)
        for adr, v in zellen.items():
            ws[adr] = v
    wb.save(pfad)


def rechne(tmp_path: Path, blaetter: dict) -> str:
    mappe(tmp_path / "t.xlsx", blaetter)
    return lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path).text


def test_ein_bezug_auf_ein_anderes_blatt_wird_gerechnet(tmp_path):
    t = rechne(tmp_path, {"Rechnung": {"A2": 6, "B2": "=A2*Preise!B2"}, "Preise": {"B2": 85.5}})
    assert "Rechnung!B2 = 513,00" in t  # 6 * 85,5


def test_ein_blattname_mit_leerzeichen_in_hochkommas_und_ein_bereich_ueber_blattgrenzen(tmp_path):
    t = rechne(tmp_path, {"Summe": {"A1": "=SUM('Preis Liste 2'!B2:B4)", "A2": "=ROUND('Preis Liste 2'!B2/3,2)+1"}, "Preis Liste 2": {"B2": 10, "B3": 20.5, "B4": 30}})
    assert "Summe!A1 = 60,50" in t and "Summe!A2 = 4,33" in t


def test_ein_hochkomma_im_blattnamen_wird_verdoppelt_gelesen(tmp_path):
    t = rechne(tmp_path, {"Kunde's": {"A1": 7}, "Rechnung": {"A1": "='Kunde''s'!A1*2"}})
    assert "Rechnung!A1 = 14,00" in t


def test_ein_bezug_ueber_zwei_blaetter_hintereinander_und_leere_zellen_gelten_als_null(tmp_path):
    t = rechne(tmp_path, {"A": {"A1": "=B!A1+B!A2"}, "B": {"A1": "=C!A1*2", "A2": None}, "C": {"A1": 4}})
    assert "A!A1 = 8,00" in t and "B!A1 = 8,00" in t


def test_ein_blatt_das_es_nicht_gibt_wird_mit_adresse_genannt_und_nichts_gerechnet(tmp_path):
    mappe(tmp_path / "t.xlsx", {"Rechnung": {"B2": "=Fehlt!A1+1"}})
    with pytest.raises(ValueError, match=r"Rechnung!B2: das Blatt „Fehlt“ gibt es nicht"):
        lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path)


def test_ein_zirkelbezug_ueber_blaetter_wird_erkannt(tmp_path):
    mappe(tmp_path / "t.xlsx", {"Eins": {"A1": "=Zwei!A1"}, "Zwei": {"A1": "=Eins!A1"}})
    with pytest.raises(ValueError, match="Zirkelbezug"):
        lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path)


def test_ein_text_in_der_fremden_zelle_ist_eine_meldung_mit_adresse(tmp_path):
    mappe(tmp_path / "t.xlsx", {"Rechnung": {"A1": "=Preise!B2*2"}, "Preise": {"B2": "zehn"}})
    with pytest.raises(ValueError, match="Preise!B2: kein Zahlenwert"):
        lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path)


def test_eine_nicht_gerechnete_funktion_mit_blattbezug_wird_weiter_genannt_nicht_geraten(tmp_path):
    mappe(tmp_path / "t.xlsx", {"Rechnung": {"A1": "=VLOOKUP(2,Preise!A1:B3,2,0)"}, "Preise": {"A1": 1, "B1": 5}})
    with pytest.raises(ValueError, match="Funktion oder Name"):
        lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path)


def test_ein_riesiger_bereich_ueber_ein_anderes_blatt_wird_abgelehnt(tmp_path):
    mappe(tmp_path / "t.xlsx", {"Rechnung": {"A1": "=SUM(Preise!A1:Z9999)"}, "Preise": {"A1": 1}})
    with pytest.raises(ValueError, match="Bereich zu groß"):
        lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path)
