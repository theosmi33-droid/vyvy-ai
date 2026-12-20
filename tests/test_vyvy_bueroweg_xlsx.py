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


# ---------------------------------------------------------------- AVERAGE, MIN, MAX, COUNT: eine leere Zelle ist dort kein Wert (anders als in SUM und im Produkt)
def test_der_mittelwert_uebergeht_leere_zellen_statt_sie_als_null_zu_zaehlen(tmp_path):
    t = rechne(tmp_path, {"S": {"A1": 10, "A3": 20, "B1": "=AVERAGE(A1:A3)", "B2": "=A1+A2", "B3": "=A1*A2", "B4": "=SUM(A1:A3)"}})
    assert "S!B1 = 15,00" in t and "S!B2 = 10,00" in t and "S!B3 = 0,00" in t and "S!B4 = 30,00" in t


def test_minimum_und_maximum_uebergehen_leere_zellen_auch_bei_negativen_zahlen(tmp_path):
    t = rechne(tmp_path, {"S": {"A1": 5, "A3": 9, "C1": -3, "C2": -5, "B1": "=MIN(A1:A3)", "B2": "=MAX(C1:C4)", "B3": "=MIN(C1:C4)"}})
    assert "S!B1 = 5,00" in t and "S!B2 = -3,00" in t and "S!B3 = -5,00" in t


def test_anzahl_zaehlt_nur_zahlen_und_feste_zahlen_im_aufruf_zaehlen_mit(tmp_path):
    t = rechne(tmp_path, {"S": {"A1": 1, "A2": 2, "A5": 3, "B1": "=COUNT(A1:A5)", "B2": "=COUNT(1,2,A1)", "B3": "=MAX(A1,50)", "B4": "=COUNT(D1:D3)"}})
    assert "S!B1 = 3,00" in t and "S!B2 = 3,00" in t and "S!B3 = 50,00" in t and "S!B4 = 0,00" in t


def test_der_mittelwert_ohne_einen_zahlenwert_ist_eine_meldung_und_min_max_ohne_werte_sind_null(tmp_path):
    mappe(tmp_path / "t.xlsx", {"S": {"B1": "=AVERAGE(A1:A3)"}})
    with pytest.raises(ValueError, match="Division durch null"):
        lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path)


def test_min_und_max_ohne_zahlenwerte_geben_null_wie_excel(tmp_path):
    t = rechne(tmp_path, {"S": {"B1": "=MIN(A1:A3)", "B2": "=MAX(A1:A3)"}})
    assert "S!B1 = 0,00" in t and "S!B2 = 0,00" in t


def test_mittelwert_ueber_ein_anderes_blatt_und_geschachtelt_mit_runden(tmp_path):
    t = rechne(tmp_path, {"Auswertung": {"A1": "=ROUND(AVERAGE(Preise!B2:B5),2)"}, "Preise": {"B2": 10, "B3": 20, "B5": 25}})
    assert "Auswertung!A1 = 18,33" in t  # (10 + 20 + 25) / 3, die leere B4 zählt nicht
