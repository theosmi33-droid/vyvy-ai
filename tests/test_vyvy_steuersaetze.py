"""Steuersätze in DE, AT und CH mit Zeitraum und amtlicher Quelle (vyvy_core/steuersaetze.py): Ein hinterlegter Satz wird bestätigt, ein anderer ist eine offene Prüfung und nie ein Fehlerurteil; ohne Land
oder Datum wird nichts gesagt. Nachweisstand: Tabelle aus den Gesetzestexten, gelesen am 22.12.2026."""

import datetime as dt
from decimal import Decimal

import pytest

from vyvy_core import angaben
from vyvy_core import steuersaetze as S

TAG = dt.date(2026, 12, 5)


def urteil(satz: str, laender, tag=TAG, leistung=()):
    return S.pruefungen([Decimal(satz)], laender, tag, leistung)


@pytest.mark.parametrize("satz,land,tag", [
    ("19", "DE", TAG), ("7", "DE", TAG), ("7.00", "DE", TAG), ("16", "DE", dt.date(2020, 7, 1)), ("5", "DE", dt.date(2020, 12, 31)), ("19", "DE", dt.date(2021, 1, 1)), ("7.8", "DE", TAG), ("5.5", "DE", TAG),
    ("20", "AT", TAG), ("10", "AT", TAG), ("13", "AT", TAG), ("4.9", "AT", dt.date(2026, 7, 1)), ("5", "AT", dt.date(2021, 12, 31)),
    ("8.1", "CH", dt.date(2024, 1, 1)), ("2.6", "CH", TAG), ("3.8", "CH", TAG), ("7.7", "CH", dt.date(2023, 12, 31)), ("2.5", "CH", dt.date(2018, 1, 1)), ("3.7", "CH", dt.date(2023, 6, 1))])
def test_ein_satz_gilt_am_tag_der_rechnung(satz, land, tag):
    (p,) = urteil(satz, [land], tag)
    assert p["ok"] is True and tag.strftime("%d.%m.%Y") in p["text"], p


@pytest.mark.parametrize("satz,land,tag,wort", [
    ("16", "DE", TAG, "31.12.2020"), ("4.9", "AT", dt.date(2026, 6, 30), "01.07.2026"), ("7.7", "CH", dt.date(2024, 1, 1), "31.12.2023"), ("8.1", "CH", dt.date(2023, 12, 31), "01.01.2024"),
    ("17", "DE", TAG, "nicht hinterlegt"), ("20", "DE", TAG, "nicht hinterlegt"), ("8.1", "AT", TAG, "nicht hinterlegt")])
def test_ein_anderer_satz_ist_eine_offene_pruefung_und_kein_fehlerurteil(satz, land, tag, wort):
    (p,) = urteil(satz, [land], tag)
    assert p["ok"] is False and wort in p["text"] and not any(w in p["text"].lower() for w in ("falsch", "ungültig", "fehler")), p


def test_es_zaehlt_auch_der_tag_der_leistung():
    (p,) = urteil("7.7", ["CH"], dt.date(2024, 1, 10), (dt.date(2023, 12, 20),))
    assert p["ok"] is True and "20.12.2023" in p["text"]


def test_19_prozent_in_oesterreich_gibt_es_nur_in_zwei_orten():
    (p,) = urteil("19", ["AT"])
    assert p["ok"] is False and "Jungholz" in p["text"] and "Mittelberg" in p["text"]


def test_ohne_land_ohne_datum_ohne_satz_und_vor_dem_erfassten_zeitraum_kein_urteil():
    assert urteil("17", []) == [] and urteil("17", ["FR"]) == [] and S.pruefungen([Decimal(17)], ["DE"], None) == [] and urteil("0", ["DE"]) == [] and S.pruefungen([], ["DE"], TAG) == []
    assert urteil("18", ["DE"], dt.date(2006, 1, 1)) == [] and urteil("8", ["CH"], dt.date(2015, 1, 1)) == []


def test_mehrere_gueltige_saetze_stehen_in_einem_satz_und_zwei_laender_reichen_wenn_einer_passt():
    aus = S.pruefungen([Decimal(19), Decimal(7), Decimal(19)], ["DE"], TAG)
    assert len(aus) == 1 and aus[0]["ok"] and "19 %" in aus[0]["text"] and "7 %" in aus[0]["text"]
    assert urteil("20", ["DE", "AT"])[0]["ok"] is True
    gemischt = S.pruefungen([Decimal(19), Decimal(17)], ["DE"], TAG)
    assert [p["ok"] for p in gemischt] == [True, False]


def test_jeder_satz_hat_zeitraum_und_amtliche_quelle_und_passt_zur_vorhandenen_kurzliste():
    amtlich = ("https://www.gesetze-im-internet.de/", "https://www.ris.bka.gv.at/", "https://www.estv.admin.ch/", "https://www.gate.estv.admin.ch/", "https://fedlex.data.admin.ch/", "https://www.bundesfinanzministerium.de/")
    for s in S.SAETZE:
        assert s.quelle.startswith(amtlich) and s.norm and s.ab >= S.ERFASST_AB[s.land] and (s.bis is None or s.bis >= s.ab), s
    for land, (_, normal, ermaessigt, _) in angaben.UMSATZSTEUER.items():
        for satz in (normal, *ermaessigt):
            assert urteil(satz.replace(",", "."), [land])[0]["ok"], (land, satz)
