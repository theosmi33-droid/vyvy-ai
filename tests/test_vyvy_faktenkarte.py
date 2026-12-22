"""Faktenkarte beim Hochladen (vyvy_core/faktenkarte.py, vyvy_core/dienst.py): was in der Datei steht, liest und prüft das Programm ohne Sprachmodell, sofort nach dem Hochladen; nichts wird geraten, und mit
dem Gespräch ist alles weg. Nachweisstand: echte Dateien, Texterkennung wo tesseract mit deu da ist, Modellserver als Attrappe."""

import datetime as dt
import io
import time
from decimal import Decimal

import pytest

from tests.test_vyvy_dienst import Modell, rufe, sitzung, starte
from vyvy_core import buerodatei as B
from vyvy_core import dienst as D
from vyvy_core import faktenkarte as F


def pdf(*zeilen: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    for i, z in enumerate(zeilen):
        c.drawString(72, 780 - 20 * i, z)
    c.save()
    return b.getvalue()


RECHNUNG = ("Muster Bau GmbH", "Rechnungsnummer: 4711", "Rechnungsdatum: 05.12.2026", "Nettobetrag 1.000,00 Euro", "Umsatzsteuer 19 % 190,00 Euro", "Gesamtbetrag 1.190,00 Euro", "IBAN DE89 3704 0044 0532 0130 00")


def erechnung() -> bytes:
    p = B.Partei("Muster GmbH", "Hauptstraße 1", "10115", "Berlin", "DE")
    k = B.Partei("Käufer AG", "Nebenstraße 2", "20095", "Hamburg", "DE")
    return B.baue_rechnung(B.Rechnung("RE-7", dt.date(2026, 12, 5), "EUR", p, k, [B.Position("Fliesen", Decimal(6), Decimal("85.00"), Decimal(19))]))


def felder(karte: dict) -> dict:
    return {f["bezeichnung"]: f["wert"] for f in karte["felder"]}


def lege(tmp_path, name: str, inhalt: bytes):
    p = tmp_path / name
    p.write_bytes(inhalt)
    return p


def test_eine_pdf_rechnung_ergibt_nummer_datum_betraege_und_die_rechenprobe(tmp_path):
    k = F.karte(lege(tmp_path, "r.pdf", pdf(*RECHNUNG)))
    f = felder(k)
    assert (f["Rechnungsnummer"], f["Rechnungsdatum"], f["Netto"], f["Umsatzsteuer"], f["Brutto"]) == ("4711", "05.12.2026", "1.000,00", "190,00", "1.190,00")
    assert {"ok": True, "text": "Netto und Umsatzsteuer ergeben Brutto"} in k["pruefungen"] and any(p["ok"] and "IBAN" in p["text"] for p in k["pruefungen"])


def test_ein_angebot_zeigt_nummer_datum_und_betraege_statt_der_zahl_der_woerter(tmp_path):
    """Live-Vergleich 22.12.2026: Die Karte eines Angebots nannte nur „Seiten 1, Wörter 42“."""
    zeilen = ("Malerbetrieb Muster", "Angebot", "Angebotsnummer: AN-9", "Angebotsdatum: 20.11.2026", "Nettobetrag 1.100,00 Euro", "Umsatzsteuer 19 % 209,00 Euro", "Gesamtbetrag 1.309,00 Euro")
    k = F.karte(lege(tmp_path, "a.pdf", pdf(*zeilen)))
    f = felder(k)
    assert (f["Belegart"], f["Angebotsnummer"], f["Angebotsdatum"], f["Brutto"]) == ("Angebot", "AN-9", "20.11.2026", "1.309,00 EUR") and "Wörter" not in f
    assert {"ok": True, "text": "Netto und Umsatzsteuer ergeben Brutto"} in k["pruefungen"]
    k = F.karte(lege(tmp_path, "b.pdf", pdf(*zeilen[:-1], "Gesamtbetrag 1.390,00 Euro")))
    assert not any("ergeben Brutto" in p["text"] for p in k["pruefungen"])
    assert "Wörter" in felder(F.karte(lege(tmp_path, "c.pdf", pdf("Guten Tag,", "unser Angebot vom Herbst gilt weiter."))))


def test_die_faelligkeit_steht_auf_der_karte_einer_pdf_rechnung_aber_keine_skontofrist(tmp_path):
    assert felder(F.karte(lege(tmp_path, "r.pdf", pdf(*RECHNUNG, "Zahlbar bis 19.12.2026 ohne Abzug"))))["Fällig am"] == "19.12.2026"
    assert "Fällig am" not in felder(F.karte(lege(tmp_path, "s.pdf", pdf(*RECHNUNG, "Zahlbar bis 12.12.2026 mit 2 % Skonto"))))


def test_ein_word_angebot_zeigt_seine_angaben_und_mit_verborgenem_text_nur_den_umfang(tmp_path):
    import docx

    def wort(verborgen: bool) -> bytes:
        d, b = docx.Document(), io.BytesIO()
        for z in ("Angebot", "Angebotsnummer: AN-9", "Angebotsdatum: 20.11.2026", "Gesamtbetrag 1.309,00 Euro"):
            d.add_paragraph(z)
        if verborgen:
            d.add_paragraph().add_run("Gesamtbetrag 999,00 Euro").font.hidden = True
        d.save(b)
        return b.getvalue()

    assert felder(F.karte(lege(tmp_path, "a.docx", wort(False))))["Angebotsnummer"] == "AN-9"
    assert "Brutto" not in felder(F.karte(lege(tmp_path, "b.docx", wort(True))))


def test_zwei_verschiedene_nummern_ergeben_keine():
    assert F._nummer("Rechnung Nr. 4711", None) == "4711" and F._nummer("Rechnungsnummer 12", None) == "12"
    assert F._nummer("Rechnung Nr. 4711, Storno zu Rechnung Nr. 4700", None) is None and F._nummer("Rechnungsnummer: 47 11", None) is None
    assert F._nummer("Rechnungsnummer: 05.12.2026", None) is None and F._nummer("Rechnungsnummer: 2026-15", None) is None


def test_eine_kundennummer_neben_einer_kurzen_rechnungsnummer_wird_nie_zur_rechnungsnummer(tmp_path):
    """Befund 22.12.2026 (Belegabgleich): invoice_fields sucht im Fenster hinter der Beschriftung weiter und findet dort die Kundennummer."""
    from vyvy_core import invoice_fields as I

    def nummer(text: str):
        return F._nummer(text, I.read_number(text))

    assert I.read_number("Rechnungsnummer: RE-7  Kunde 10023") == "10023", "der Grund für diesen Test"
    assert nummer("Rechnungsnummer: RE-7  Kunde 10023") == "RE-7" and nummer("Rechnungsnummer: 47  Kunde 10023") == "47"
    for unklar in ("Rechnungsnummer: RE-7 10023", "Rechnungsnummer: siehe oben  Kunde 10023", "Rechnungsnummer Kunde\nRE-7 10023", "Rechnungsnummer: RE 7  Kunde 10023", "Rechnungsnummer: 2026-117\nStorno zu Rechnung Nr. 4700"):
        assert nummer(unklar) is None, unklar
    for klar in ("Rechnungsnummer: 2026-117  Kunde 10023", "Rechnungsnummer\n2026-117", "Rechnung Nr. 2026-117 vom 05.12.2026", "Rechnungs-Nr.: 2026-117"):
        assert nummer(klar) == "2026-117", klar
    f = felder(F.karte(lege(tmp_path, "r.pdf", pdf("Muster Bau GmbH", "Rechnungsnummer: RE-7  Kunde 10023", *RECHNUNG[2:]))))
    assert f["Rechnungsnummer"] == "RE-7"


def test_betraege_die_nicht_aufgehen_werden_nicht_als_geprueft_gezeigt(tmp_path):
    k = F.karte(lege(tmp_path, "r.pdf", pdf(*RECHNUNG[:5], "Gesamtbetrag 1.309,00 Euro", "IBAN DE89 3704 0044 0532 0130 01")))
    assert not any(p["ok"] for p in k["pruefungen"]) and len(k["pruefungen"]) == 2
    assert "Netto" in " ".join(p["text"] for p in k["pruefungen"]) and "Prüfziffer" in " ".join(p["text"] for p in k["pruefungen"])


def test_ein_brief_ist_keine_rechnung_und_bekommt_keine_erfundenen_felder(tmp_path):
    k = F.karte(lege(tmp_path, "b.pdf", pdf("Sehr geehrte Damen und Herren,", "wir laden Sie am 12.01.2027 zu einem Treffen mit 25 Personen ein.")))
    assert set(felder(k)) <= {"Seiten", "Wörter"} and k["pruefungen"] == []


def test_eine_e_rechnung_wird_aus_ihren_daten_gelesen(tmp_path):
    k = F.karte(lege(tmp_path, "r.xml", erechnung()))
    f = felder(k)
    assert (f["Rechnungsnummer"], f["Rechnungsdatum"], f["Netto"], f["Umsatzsteuer"], f["Brutto"]) == ("RE-7", "05.12.2026", "510,00 EUR", "96,90 EUR", "606,90 EUR")
    assert f["Verkäufer"] == "Muster GmbH" and f["Käufer"] == "Käufer AG" and k["art"] == "E-Rechnung"


def test_excel_zeigt_blaetter_mit_umfang_und_word_seinen_aufbau(tmp_path):
    from docx import Document
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.title = "Umsatz"
    for i in range(1, 4):
        wb.active.append([i, f"=A{i}*2"])
    wb.create_sheet("Leer")
    wb.save(tmp_path / "z.xlsx")
    f = felder(F.karte(tmp_path / "z.xlsx"))
    assert f["Blatt „Umsatz“"] == "3 Zeilen, 2 Spalten, 3 Formeln" and f["Blatt „Leer“"] == "leer"
    d = Document()
    d.add_heading("Angebot", 1)
    d.add_paragraph("Ein kurzer Text.")
    d.add_table(rows=1, cols=2)
    d.save(str(tmp_path / "d.docx"))
    f = felder(F.karte(tmp_path / "d.docx"))
    assert f["Absätze"] == "2" and f["Tabellen"] == "1"


def test_der_kurztext_nennt_angaben_und_offene_pruefungen_zum_kopieren(tmp_path):
    k = F.karte(lege(tmp_path, "r.pdf", pdf(*RECHNUNG)))
    assert k["kurztext"].splitlines()[0] == "PDF „r.pdf“" and "Brutto: 1.190,00" in k["kurztext"] and "Offene Prüfungen: keine" in k["kurztext"]
    k = F.karte(lege(tmp_path, "s.pdf", pdf(*RECHNUNG[:5], "Gesamtbetrag 1.309,00 Euro", "IBAN DE89 3704 0044 0532 0130 01")))
    assert "Bitte prüfen:\n– Netto, Umsatzsteuer und Brutto" in k["kurztext"] and "Prüfziffer stimmt nicht" in k["kurztext"] and "keine" not in k["kurztext"].splitlines()[-1]
    k = F.karte(lege(tmp_path, "b.pdf", pdf("Sehr geehrte Damen und Herren,", "wir laden Sie am 12.01.2027 zu einem Treffen mit 25 Personen ein.")))
    assert "Prüfungen" not in k["kurztext"] and "prüfen" not in k["kurztext"], "ohne Prüfung keine Aussage dazu"


UST_ZEILE = "USt-IdNr. DE136695976"


def test_der_steuersatz_im_text_einer_pdf_rechnung_wird_am_datum_gemessen(tmp_path):
    k = F.karte(lege(tmp_path, "r.pdf", pdf(*RECHNUNG, UST_ZEILE)))
    texte = [p["text"] for p in k["pruefungen"] if p["ok"]]
    assert "Steuersatz 19 % gilt in Deutschland am 05.12.2026" in texte and "19 % von 1.000,00 ergeben 190,00 Umsatzsteuer" in texte
    alt = [z.replace("19 % 190,00", "16 % 160,00").replace("1.190,00", "1.160,00") for z in RECHNUNG]
    offen = [p["text"] for p in F.karte(lege(tmp_path, "a.pdf", pdf(*alt, UST_ZEILE)))["pruefungen"] if not p["ok"]]
    assert len(offen) == 1 and "16 %" in offen[0] and "31.12.2020" in offen[0]


def test_ohne_eindeutiges_land_oder_mit_steuerfreien_teilen_kein_urteil_ueber_den_satz(tmp_path):
    alt = [z.replace("19 % 190,00", "16 % 160,00").replace("1.190,00", "1.160,00") for z in RECHNUNG]
    assert all(p["ok"] for p in F.karte(lege(tmp_path, "a.pdf", pdf(*alt)))["pruefungen"]), "ohne Umsatzsteuer-Nummer ist das Land offen"
    assert all(p["ok"] for p in F.karte(lege(tmp_path, "b.pdf", pdf(*alt, UST_ZEILE, "Kunde: ATU13585627")))["pruefungen"]), "zwei Länder im Text"
    frei = ("Rechnungsnummer: 4712", "Rechnungsdatum: 05.12.2026", "Porto steuerfrei 100,00 Euro", "Nettobetrag 1.100,00 Euro", "Umsatzsteuer 19 % 190,00 Euro", "Gesamtbetrag 1.290,00 Euro", UST_ZEILE)
    assert all(p["ok"] for p in F.karte(lege(tmp_path, "c.pdf", pdf(*frei)))["pruefungen"])
    zwei = ("Rechnungsnummer: 4713", "Rechnungsdatum: 05.12.2026", "Nettobetrag 150,00 Euro", "Umsatzsteuer 19 % von 100,00 und 7 % von 50,00: 22,50 Euro", "Gesamtbetrag 172,50 Euro", UST_ZEILE)
    assert all(p["ok"] for p in F.karte(lege(tmp_path, "z.pdf", pdf(*zwei)))["pruefungen"]), "zwei Sätze in einer Zeile"
    falsch = [z.replace("190,00", "180,00").replace("1.190,00", "1.180,00") for z in RECHNUNG]
    offen = [p["text"] for p in F.karte(lege(tmp_path, "d.pdf", pdf(*falsch)))["pruefungen"] if not p["ok"]]
    assert len(offen) == 1 and "190,00" in offen[0] and "180,00" in offen[0]


@pytest.fixture()
def dienst(tmp_path):
    m = Modell()
    d, httpd, url = starte(m, tmp_path)
    yield d, url, m
    d.beenden()
    httpd.shutdown()
    httpd.server_close()
    m.schliessen()


def hoch(url, s, name, inhalt):
    return rufe(url, "/v1/hochladen", "POST", kopf={D.SITZUNG_KOPF: s, "X-Vyvy-Dateiname": name}, roh=inhalt)


def karte_abwarten(url, s, name, sekunden=30):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        code, doc, _ = rufe(url, "/v1/karte/" + name, kopf={D.SITZUNG_KOPF: s})
        if code != 200 or doc["status"] != "liest":
            return code, doc
        time.sleep(0.05)
    raise AssertionError("die Karte wurde nicht fertig")


def test_die_karte_kommt_mit_dem_hochladen_ohne_eine_anfrage_an_das_modell(dienst):
    _, url, m = dienst
    s = sitzung(url)
    t0 = time.monotonic()
    code, doc, _ = hoch(url, s, "r.pdf", pdf(*RECHNUNG))
    assert code == 200 and doc["karte"]["status"] == "fertig" and felder(doc["karte"]["karte"])["Brutto"] == "1.190,00"
    assert time.monotonic() - t0 < 2.0 and m.anfragen == [], "kein Aufruf des Sprachmodells"


def test_eine_langsame_datei_haelt_das_hochladen_nicht_auf(dienst, monkeypatch):
    _, url, _ = dienst
    s = sitzung(url)
    echt = F.karte
    monkeypatch.setattr(D.faktenkarte, "karte", lambda p: (time.sleep(1.5), echt(p))[1])
    t0 = time.monotonic()
    code, doc, _ = hoch(url, s, "r.pdf", pdf(*RECHNUNG))
    assert code == 200 and doc["karte"]["status"] == "liest" and time.monotonic() - t0 < 1.4
    assert karte_abwarten(url, s, "r.pdf")[1]["status"] == "fertig"


def test_ein_fehler_beim_lesen_kostet_nur_die_karte(dienst, monkeypatch):
    _, url, _ = dienst
    s = sitzung(url)
    monkeypatch.setattr(D.faktenkarte, "karte", lambda p: 1 / 0)
    code, doc, _ = hoch(url, s, "r.pdf", pdf(*RECHNUNG))
    assert code == 200 and doc["name"] == "r.pdf" and doc["karte"] == {"status": "keine"}


def test_die_karte_gehoert_der_sitzung_und_endet_mit_ihr(dienst):
    d, url, _ = dienst
    s1, s2 = sitzung(url), sitzung(url)
    hoch(url, s1, "r.pdf", pdf(*RECHNUNG))
    assert karte_abwarten(url, s1, "r.pdf")[0] == 200 and B.gemerkt(d.daten / "dateien" / s1) == 1
    assert rufe(url, "/v1/karte/r.pdf", kopf={D.SITZUNG_KOPF: s2})[0] == 404 and rufe(url, "/v1/karte/r.pdf")[0] == 404
    assert rufe(url, "/v1/sitzung", "DELETE", kopf={D.SITZUNG_KOPF: s1})[0] == 200
    assert rufe(url, "/v1/karte/r.pdf", kopf={D.SITZUNG_KOPF: s1})[0] == 404 and d._karten == {} and B.gemerkt(d.daten / "dateien" / s1) == 0


def test_der_erkannte_text_wird_fuer_die_frage_wiederverwendet_und_mit_dem_ordner_vergessen(tmp_path, monkeypatch):
    laeufe = []
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: True)
    monkeypatch.setattr(B, "_seite_als_bild", lambda *a: None)
    monkeypatch.setattr(B, "_erkenne_text", lambda bild: laeufe.append(1) or "Rechnungsnummer: 4711 per Bild gelesen")
    p = lege(tmp_path, "scan.pdf", pdf(" "))
    B.lies_pdf(p), B.lies_pdf(p)
    assert len(laeufe) == 2 and B.gemerkt(tmp_path) == 0, "ohne Anmeldung des Ordners wird nichts gemerkt"
    B.merke_ordner(tmp_path)
    try:
        a, b = B.lies_pdf(p), B.lies_pdf(p)
        assert len(laeufe) == 3 and a == b and a is not b and B.gemerkt(tmp_path) == 1
        p.write_bytes(pdf(" ", " "))
        B.lies_pdf(p)
        assert len(laeufe) == 4, "eine geänderte Datei wird neu gelesen"
    finally:
        B.vergiss_ordner(tmp_path)
    assert B.gemerkt(tmp_path) == 0


def test_eine_untaetige_sitzung_endet_nach_der_frist_mit_dateien_und_slot(tmp_path):
    """Lücke aus der Prüfung vom 22.12.2026: nach 30 Minuten fielen Verlauf und Slot weg, die Dateien blieben bis zur Verdrängung liegen."""
    m = Modell()
    jetzt = [1000.0]
    d, httpd, url = starte(m, tmp_path, uhr=lambda: jetzt[0])
    try:
        alt, neu = sitzung(url), sitzung(url)
        hoch(url, alt, "r.pdf", pdf(*RECHNUNG))
        ordner = d.daten / "dateien" / alt
        assert ordner.is_dir()
        jetzt[0] += D.LEERLAUF_S - 10
        assert rufe(url, "/v1/dateien", kopf={D.SITZUNG_KOPF: neu})[0] == 200
        jetzt[0] += 20
        d._wache_einmal()
        assert not ordner.exists() and rufe(url, "/v1/dateien", kopf={D.SITZUNG_KOPF: alt})[0] == 404
        assert rufe(url, "/v1/dateien", kopf={D.SITZUNG_KOPF: neu})[0] == 200, "wer aktiv war, bleibt"
    finally:
        d.beenden()
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


@pytest.mark.parametrize("zeilen, offen", [
    (("Rechnung Nr. 4711", "Umsatzsteuer nach § 12 UStG enthalten"), False),  # kein Betrag gelesen: nichts, was sich vergleichen ließe
    (("Rechnung Nr. 4711", "Gesamtbetrag 1.190,00 EUR inkl. Umsatzsteuer"), False),  # nur der Endbetrag
    (("Rechnung Nr. 4711", "Nettobetrag 1.000,00 EUR", "Umsatzsteuer 19 % 190,00 EUR", "Gesamtbetrag 1.200,00 EUR"), True),  # drei Beträge, die nicht aufgehen
])
def test_die_offene_rechenprobe_steht_nur_da_wenn_mindestens_zwei_betraege_gelesen_wurden(tmp_path, zeilen, offen):
    (tmp_path / "r.pdf").write_bytes(pdf(*zeilen))
    k = F.karte(tmp_path / "r.pdf")
    assert any("gegeneinander bestätigen" in p["text"] for p in k["pruefungen"]) is offen, k
