"""Excel-Check auf der Faktenkarte (vyvy_core/excelpruefung.py): Fehlerzellen, Bezüge auf leere Zellen und auf Text, Lücken, Zahlen als Text, ausgeblendete Blätter und Summen. Ein falscher Alarm ist schlimmer als
ein fehlender Befund: zu jeder Prüfung gehört ein guter, ein falscher und ein nicht eindeutiger Fall. Nachweisstand: im Test erzeugte Mappen; gespeicherte Ergebnisse werden so eingetragen, wie Excel sie ablegt."""

import datetime as dt
import io
import re
import time
import zipfile

import pytest
from openpyxl import Workbook

from tests.test_vyvy_faktenkarte import felder, lege
from tests.test_vyvy_rechnungsdetails import gut, offen
from vyvy_core import excelpruefung as X
from vyvy_core import faktenkarte as F


def mappe(blaetter: dict[str, list[list]], ergebnisse: dict[str, object] | None = None, versteckt: tuple[str, ...] = ()) -> bytes:
    """Eine Mappe; `ergebnisse` trägt zu Formelzellen des ersten Blatts das gespeicherte Ergebnis ein (openpyxl schreibt keines), ein Text mit # als Fehlerwert."""
    wb = Workbook()
    wb.remove(wb.active)
    for name, zeilen in blaetter.items():
        ws = wb.create_sheet(name)
        for i, z in enumerate(zeilen, 1):
            for j, v in enumerate(z, 1):
                if v is not None:
                    ws.cell(i, j).value = v
        ws.sheet_state = "hidden" if name in versteckt else "visible"
    b = io.BytesIO()
    wb.save(b)
    if not ergebnisse:
        return b.getvalue()
    aus = io.BytesIO()
    with zipfile.ZipFile(b) as alt, zipfile.ZipFile(aus, "w", zipfile.ZIP_DEFLATED) as neu:
        for n in alt.namelist():
            inhalt = alt.read(n)
            if n == "xl/worksheets/sheet1.xml":
                t = inhalt.decode()
                for zelle, v in ergebnisse.items():
                    art = ' t="e"' if str(v).startswith("#") else ' t="str"' if isinstance(v, str) else ""
                    t, n_ersetzt = re.subn(rf'<c r="{zelle}"([^>]*)><f>(.*?)</f><v\s*/?>(?:</v>)?</c>', lambda m: f'<c r="{zelle}"{art}><f>{m.group(2)}</f><v>{v}</v></c>', t)
                    assert n_ersetzt == 1, (zelle, t[:2000])
                inhalt = t.encode()
            neu.writestr(n, inhalt)
    return aus.getvalue()


def karte(tmp_path, *a, **k) -> dict:
    return F.karte(lege(tmp_path, "m.xlsx", mappe(*a, **k)))


KOPF = ["Artikel", "Menge", "Preis", "Betrag"]
WARE = [["Fliesen", 6, 85.0, 510.0], ["Kleber", 2, 12.5, 25.0], ["Fuge", 3, 8.0, 24.0], ["Silikon", 4, 5.25, 21.0]]


# ---------------------------------------------------------------- Umfang, Fehlerwerte
def test_umfang_und_formeln_bleiben_wie_bisher_und_eine_saubere_tabelle_hat_keinen_befund(tmp_path):
    k = karte(tmp_path, {"Lager": [KOPF, *WARE], "Leer": []})
    assert felder(k) == {"Blatt „Lager“": "5 Zeilen, 4 Spalten", "Blatt „Leer“": "leer"} and offen(k) == [] and k["hinweise"] == []


def test_fehlerwerte_stehen_mit_adresse_und_deutscher_schreibweise_da(tmp_path):
    zeilen = [KOPF, *[[a, b, c, f"=B{i}*C{i}"] for i, (a, b, c, _) in enumerate(WARE, 2)]]
    k = karte(tmp_path, {"Lager": zeilen}, {"D2": "#DIV/0!", "D3": "#VALUE!", "D4": "#REF!", "D5": "#NAME?"})
    t = " ".join(offen(k))
    assert all(x in t for x in ("D2", "#DIV/0!", "D3", "#WERT!", "D4", "#BEZUG!", "D5", "#NAME?")) and all(x.startswith("Blatt „Lager“") for x in offen(k))
    assert felder(k)["Blatt „Lager“"] == "5 Zeilen, 4 Spalten, 4 Formeln"


def test_ein_fehlerwert_als_getippter_text_zaehlt_ein_satz_mit_raute_nicht(tmp_path):
    assert any("B2" in t and "#WERT!" in t for t in offen(karte(tmp_path, {"A": [["x", "y"], ["a", "#WERT!"]]})))
    assert offen(karte(tmp_path, {"A": [["x", "y"], ["a", "#1 im Test"], ["b", "siehe #REF! im Handbuch"]]})) == []


# ---------------------------------------------------------------- Formeln auf leere Zellen und auf Text
def test_eine_formel_mit_leerem_faktor_wird_genannt_eine_vorbereitete_leerzeile_nicht(tmp_path):
    zeilen = [KOPF, ["Fliesen", 6, 85.0, "=B2*C2"], ["Kleber", 2, None, "=B3*C3"], ["Fuge", 3, 8.0, "=B4*C4"], [None, None, None, "=B5*C5"], [None, None, None, "=B6*C6"]]
    k = karte(tmp_path, {"Lager": zeilen}, {"D2": 510, "D3": 0, "D4": 24, "D5": 0, "D6": 0})
    assert [t for t in offen(k) if "leeren Zelle" in t] == ["Blatt „Lager“: Die Formel in D3 rechnet mit der leeren Zelle C3"]


def test_ein_kassenbuch_mit_leeren_einnahmen_oder_ausgaben_ist_kein_befund(tmp_path):
    zeilen = [["Text", "Einnahme", "Ausgabe", "Saldo"], ["Start", 100, None, "=B2-C2"], *[["x", i if i % 2 else None, None if i % 2 else i, f"=D{i - 1}+B{i}-C{i}"] for i in range(3, 12)]]
    assert offen(karte(tmp_path, {"Kasse": zeilen})) == []


def test_eine_formel_die_mit_text_rechnet_wird_genannt_eine_die_text_verkettet_nicht(tmp_path):
    zeilen = [KOPF, ["Fliesen", 6, "k. A.", "=B2*C2"], ["Kleber", 2, 12.5, '=A3&" "&B3'], ["Fuge", 3, 8.0, '=IF(A4="Fuge",B4*C4,0)']]
    t = offen(karte(tmp_path, {"Lager": zeilen}))
    assert t == ["Blatt „Lager“: Die Formel in D2 rechnet mit dem Text „k. A.“ in C2"]


def test_text_mit_dem_excel_rechnen_kann_ist_kein_befund(tmp_path):
    zeilen = [["Von", "Bis", "Tage", "x"], ["01.12.2026", "05.12.2026", "=B2-A2", None], [3, "drei", "=A3*B3", None]]
    assert offen(karte(tmp_path, {"Zeit": zeilen})) == ["Blatt „Zeit“: Die Formel in C3 rechnet mit dem Text „drei“ in B3"]
    assert offen(karte(tmp_path, {"Zeit": zeilen}, {"C2": 4, "C3": 9})) == [], "Excel hat ein Ergebnis gespeichert: es rechnet damit"
    (t,) = offen(karte(tmp_path, {"Zeit": zeilen}, {"C2": 4, "C3": "#VALUE!"}))
    assert t.endswith("rechnet mit dem Text „drei“ in B3 und zeigt #WERT!")


def test_ein_bezug_auf_ein_anderes_blatt_wird_dort_nachgesehen(tmp_path):
    k = karte(tmp_path, {"Rechnung": [["Summe Lager", "='Preis Liste'!B2"], ["Rabatt", "='Preis Liste'!B9*2"]], "Preis Liste": [["a", "b"], ["x", 5]]})
    assert offen(k) == ["Blatt „Rechnung“: Die Formel in B2 rechnet mit der leeren Zelle B9 im Blatt „Preis Liste“"]


# ---------------------------------------------------------------- Lücken in Spalten
def test_eine_luecke_in_einer_gefuellten_spalte_wird_genannt(tmp_path):
    zeilen = [["Nr", "Kunde", "Betrag"], *[[i, f"Kunde {i}", 10.0 * i] for i in range(1, 21)]]
    zeilen[7][2] = None
    erwartet = ["Blatt „Liste“: Leere Zelle C8 in der sonst gefüllten Spalte C („Betrag“)"]
    assert offen(karte(tmp_path, {"Liste": zeilen})) == erwartet and offen(karte(tmp_path, {"Liste": zeilen[:12]})) == erwartet


def test_eine_spalte_fuer_bemerkungen_leerzeilen_und_kurze_tabellen_sind_keine_luecke(tmp_path):
    zeilen = [["Nr", "Kunde", "Bemerkung"], *[[i, f"Kunde {i}", "ok" if i % 3 else None] for i in range(1, 21)]]
    zeilen.insert(10, [])
    assert offen(karte(tmp_path, {"Liste": zeilen, "Kurz": [["a", "b"], [1, 2], [2, None], [3, 4]]})) == []


# ---------------------------------------------------------------- Zahlen als Text
def test_eine_zahl_als_text_in_einer_zahlenspalte_wird_genannt(tmp_path):
    zeilen = [["Kunde", "Betrag"], *[[f"Kunde {i}", 10.5 * i] for i in range(1, 8)]]
    zeilen[4][1] = "1.234,56"
    assert offen(karte(tmp_path, {"Liste": zeilen})) == ["Blatt „Liste“: Zahl als Text gespeichert in B5; Summen übergehen sie"]


def test_jahreszahlen_als_ueberschrift_sind_keine_zahlen_als_text_und_keine_summanden(tmp_path):
    k = karte(tmp_path, {"Jahre": [["Ort", "2025", 2026], *[[f"Ort {i}", i * 10, i * 20] for i in range(1, 6)], ["Summe", 150, 300]]})
    assert offen(k) == [] and len(gut(k)) == 2
    assert offen(karte(tmp_path, {"Jahre": [["Umsatz", None], ["Ort", "2025"], *[[f"Ort {i}", i * 10] for i in range(1, 6)]]})) == []


def test_eine_ganze_spalte_betraege_als_text(tmp_path):
    zeilen = [["Kunde", "Betrag"], *[[f"Kunde {i}", f"{i}0,50"] for i in range(1, 8)]]
    (t,) = offen(karte(tmp_path, {"Liste": zeilen}))
    assert "Spalte B" in t and "7 Zahlen" in t and "Text" in t


def test_artikelnummern_postleitzahlen_und_telefonnummern_als_text_sind_kein_befund(tmp_path):
    zeilen = [["Artikel", "PLZ", "Telefon", "Nr"], *[[f"47{i}1", "01067" if i % 2 else 10115 + i, f"030 12345{i}", i] for i in range(1, 9)]]
    assert offen(karte(tmp_path, {"Liste": zeilen})) == []


# ---------------------------------------------------------------- Summen
@pytest.mark.parametrize("wort", ["Summe", "Gesamt", "Total", "Gesamtsumme:", "Summe EUR"])
def test_eine_summe_wird_nachgerechnet_und_bestaetigt(tmp_path, wort):
    k = karte(tmp_path, {"Lager": [KOPF, *WARE, [wort, None, None, 580.0]]})
    assert gut(k) == ["Blatt „Lager“: Summe in D6 stimmt (D2 bis D5 ergeben 580,00)"] and offen(k) == []


def test_zeilen_und_spaltensummen_in_einer_tabelle(tmp_path):
    k = karte(tmp_path, {"Budget": [["Posten", "Q1", "Q2", "Gesamt"], ["Miete", 300, 310, 610], ["Strom", 50, 40, 90], ["Telefon", 150, 155, 305], ["Summe", 500, 505, 1005]]})
    assert offen(k) == [] and len(gut(k)) == 4 and gut(k)[0].endswith("Summe in B5 stimmt (B2 bis B4 ergeben 500,00)")


def test_eine_falsche_summe_wird_mit_differenz_genannt(tmp_path):
    k = karte(tmp_path, {"Lager": [KOPF, *WARE, ["Summe", None, None, 559.0]]})
    assert offen(k) == ["Blatt „Lager“: Summe in D6 nennt 559,00, D2 bis D5 ergeben 580,00 (Differenz 21,00)"] and gut(k) == []


@pytest.mark.parametrize("ende", [
    [["Netto", None, None, 580.0], ["USt 19 %", None, None, 110.2], ["Gesamt", None, None, 690.2]],  # Aufbau einer Rechnung: Gesamt ist nicht die Summe der Spalte
    [["Rabatt", None, None, -58.0], ["Summe", None, None, 580.0]], [["Summe", None, 27.69, None]],  # ein Durchschnittspreis in der Summenzeile
    [["Summe", None, None, "siehe Blatt 2"]], [["Gesamtlänge", None, None, 12.0]]])
def test_eine_nicht_eindeutige_summe_bleibt_weg(tmp_path, ende):
    k = karte(tmp_path, {"Lager": [KOPF, *WARE, *ende]})
    assert offen(k) == [] and gut(k) == []


def test_menge_mal_preis_in_der_spalte_gesamt_ist_keine_quersumme(tmp_path):
    k = karte(tmp_path, {"Lager": [["Artikel", "Menge", "Preis", "Gesamt"], *WARE]})
    assert offen(k) == [] and gut(k) == []


def test_eine_spalte_summe_wird_je_zeile_nachgerechnet_wenn_das_muster_stimmt(tmp_path):
    zeilen = [["Ort", "Jan", "Feb", "Mrz", "Summe"], *[[f"Ort {i}", i, 2 * i, 3 * i, 6 * i] for i in range(1, 9)]]
    assert gut(karte(tmp_path, {"Quartal": zeilen})) == ["Blatt „Quartal“: Summen in Spalte E stimmen (8 Zeilen)"]
    zeilen[4][4] = 25
    k = karte(tmp_path, {"Quartal": zeilen})
    assert offen(k) == ["Blatt „Quartal“: Summe in E5 nennt 25,00, B5 bis D5 ergeben 24,00 (Differenz 1,00)"]


def test_eine_sum_formel_die_die_letzte_datenzeile_auslaesst_wird_genannt(tmp_path):
    zeilen = [KOPF, *WARE, ["Summe", None, None, "=SUM(D2:D4)"]]
    k = karte(tmp_path, {"Lager": zeilen}, {"D6": 559})
    assert offen(k) == ["Blatt „Lager“: Die Summe in D6 rechnet D2 bis D4 und lässt D5 (21,00) aus; D2 bis D5 ergeben 580,00"] and gut(k) == []
    assert offen(karte(tmp_path, {"Lager": zeilen})) == offen(k), "auch ohne gespeichertes Ergebnis"


def test_eine_vollstaendige_sum_formel_wird_bestaetigt_ein_veraltetes_ergebnis_genannt(tmp_path):
    zeilen = [KOPF, *WARE, ["Summe", None, None, "=SUM(D2:D5)"]]
    assert gut(karte(tmp_path, {"Lager": zeilen}, {"D6": 580})) == ["Blatt „Lager“: Summe in D6 stimmt (D2 bis D5 ergeben 580,00)"]
    k = karte(tmp_path, {"Lager": zeilen}, {"D6": 500})
    assert len(offen(k)) == 1 and "D6" in offen(k)[0] and "80,00" in offen(k)[0]


@pytest.mark.parametrize("ende", [[["Zwischensumme", None, None, "=SUM(D2:D5)"], ["USt", None, None, "=D6*0.19"], ["Gesamt", None, None, "=SUM(D6:D7)"]], [["Summe Bau", None, None, "=SUM(D2:D3)"], ["Summe Rest", None, None, "=SUM(D4:D5)"]],
                                  [["MwSt", None, None, 110.2], ["Netto", None, None, "=SUM(D2:D5)"]], [[], ["Summe", None, None, "=SUM(D2:D5)"]]])
def test_teilsummen_und_andere_zeilen_dazwischen_sind_keine_ausgelassene_zeile(tmp_path, ende):
    assert offen(karte(tmp_path, {"Lager": [KOPF, *WARE, *ende]})) == []


# ---------------------------------------------------------------- Blätter, Grenzen, Laufzeit
def test_viele_summenzeilen_kosten_keine_quadratische_zeit(tmp_path):
    p = lege(tmp_path, "s.xlsx", mappe({"A": [["x", "y"], *[["Summe", 1.0] for _ in range(8000)]], "B": [["x", "y"], *[[f"a{i}", 1.0] for i in range(3000)], *[["Summe", "=SUM(B2:B3001)"] for _ in range(3000)]]}))
    t0 = time.process_time()
    k = F.karte(p)
    assert time.process_time() - t0 < 5 and offen(k) == []


def test_ausgeblendete_blaetter_stehen_als_hinweis(tmp_path):
    k = karte(tmp_path, {"Liste": [["a"], [1]], "Kalkulation": [["b"], [2]]}, versteckt=("Kalkulation",))
    assert k["hinweise"] == ["Ausgeblendetes Blatt: „Kalkulation“"] and "Blatt „Kalkulation“" in felder(k)


def test_hoechstens_zehn_befunde_je_blatt_und_danach_die_zahl_der_uebrigen(tmp_path):
    zeilen = [KOPF, *[[f"A{i}", i, 2.0, None if i % 3 else "k. A."] for i in range(2, 60)]]
    for i, z in enumerate(zeilen[1:], 2):
        z[2], z[3] = "k. A.", f"=B{i}*C{i}"
    k = karte(tmp_path, {"Lager": zeilen})
    assert len(offen(k)) == X.MAX_BEFUNDE + 1 and re.fullmatch(r"Blatt „Lager“: und \d+ weitere", offen(k)[-1])


def test_die_obergrenze_fuer_gelesene_zellen_steht_als_hinweis(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "MAX_ZELLEN", 50)
    k = karte(tmp_path, {"Lager": [KOPF, *WARE * 10, ["Summe", None, None, 1.0]], "Zweites": [["a"], [1]]})
    assert any("50 Zellen" in h for h in k["hinweise"]) and offen(k) == [] and gut(k) == [] and "Blatt „Zweites“" in felder(k)


def test_entpackt_zu_grosse_mappen_werden_nicht_gelesen(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "MAX_ENTPACKT", 1000)
    with pytest.raises(ValueError):
        karte(tmp_path, {"Lager": [KOPF, *WARE]})


def test_datum_wahrheitswert_und_prozent_stoeren_nicht(tmp_path):
    zeilen = [["Tag", "Aktiv", "Anteil", "Betrag"], *[[dt.date(2026, 1, i), i % 2 == 0, 0.25, 10.0] for i in range(1, 5)], ["Summe", None, 1.0, 40.0]]
    k = karte(tmp_path, {"Lager": zeilen})
    assert offen(k) == [] and len(gut(k)) == 2


def test_eine_mappe_mit_fuenfzigtausend_zellen_in_unter_drei_sekunden(tmp_path):
    zeilen = [["Nr", "Artikel", "Menge", "Preis", "Betrag"], *[[i, f"Artikel {i}", i % 9 + 1, 2.5, f"=C{i + 1}*D{i + 1}"] for i in range(1, 10_001)], ["Summe", None, None, None, "=SUM(E2:E10001)"]]
    p = lege(tmp_path, "gross.xlsx", mappe({"Lager": zeilen}))
    t0 = time.process_time()  # Rechenzeit, nicht Wartezeit: auf einem ausgelasteten Rechner misst die Uhr die anderen Programme mit
    k = F.karte(p)
    dauer = time.process_time() - t0
    assert offen(k) == [] and "10002 Zeilen" in felder(k)["Blatt „Lager“"] and dauer < 3, dauer


def test_eine_division_durch_null_faellt_auch_ohne_gespeichertes_ergebnis_auf(tmp_path):
    """Eine Mappe, die ein Programm geschrieben und noch niemand in Excel geöffnet hat, trägt keinen Fehlerwert."""
    zeilen = [["Monat", "Umsatz", "Aufträge", "Je Auftrag"], ["Okt", 400, 4, "=B2/C2"], ["Nov", 900, 0, "=B3/C3"], ["Dez", 0, 5, "=B4/C4"]]
    assert [t for t in offen(karte(tmp_path, {"Umsatz": zeilen})) if "null" in t] == ["Blatt „Umsatz“: Die Formel in D3 teilt durch null (C3 ist 0)"]
    assert not any("teilt durch null" in t for t in offen(karte(tmp_path, {"Umsatz": zeilen}, {"D2": 100, "D3": "#DIV/0!", "D4": 0}))), "der gespeicherte Fehlerwert steht schon da"
