"""Der Adapter-Vergleich zählt gepaart, bestimmt die Zielklasse nur aus dem Basislauf und sagt bei kleiner Stichprobe „nicht eindeutig“."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import adapter_ab as AB  # noqa: E402


def lauf(**ergebnisse):
    return {i: {"id": i, "bestanden": b, "sekunden": 10.0, "klasse": "", "kern": {"weg": w}} for i, (b, w) in ergebnisse.items()}


def test_wilson_und_exakter_test_stimmen_mit_bekannten_werten_ueberein():
    assert AB.wilson(0, 0) == (0.0, 0.0)
    unten, oben = AB.wilson(5, 10)
    assert 23 < unten < 24 and 76 < oben < 77
    assert AB.mcnemar_exakt(0, 0) == 1.0 and AB.mcnemar_exakt(5, 0) == 0.0625 and AB.mcnemar_exakt(3, 3) == 1.0 and AB.mcnemar_exakt(10, 1) < 0.02


def test_die_zielklasse_kommt_nur_aus_dem_basislauf():
    basis = lauf(a=(False, ["rechne"]), b=(True, []), c=(False, ["prozent"]), d=(True, []))
    assert AB.zielklasse(basis, {"d"}) == {"a", "c", "d"}


def test_ein_kleiner_gewinn_ist_nicht_eindeutig_und_ein_verlust_blockiert():
    basis = lauf(a=(False, ["rechne"]), b=(False, ["prozent"]), c=(True, []), d=(True, []))
    lora = lauf(a=(True, ["rechne"]), b=(False, ["prozent"]), c=(True, []), d=(True, []))
    erg = AB.vergleich(basis, lora)
    assert erg["zielklasse"]["differenz_pp"] == 50.0 and erg["urteil"] == "nicht eindeutig" and erg["gesamt"]["gewonnen"] == ["a"]  # ein Fall: innerhalb der Streuung
    schlecht = AB.vergleich(basis, lauf(a=(True, ["rechne"]), b=(False, ["prozent"]), c=(False, []), d=(True, [])))
    assert schlecht["gesamt"]["verloren"] == ["c"] and schlecht["urteil"] != "Hypothese bestätigt"


def test_bei_deutlichem_gewinn_ohne_verlust_ist_die_hypothese_bestaetigt():
    ids = {f"t{i}": (False, ["rechne"]) for i in range(10)}
    basis = lauf(**ids)
    lora = lauf(**{i: (True, ["rechne"]) for i in ids})
    erg = AB.vergleich(basis, lora)
    assert erg["urteil"] == "Hypothese bestätigt" and erg["zielklasse"]["p_exakt"] < 0.05 and erg["kritisch"] == {"basis": 0, "lora": 0}


def test_ein_kritischer_fehler_mit_adapter_verhindert_die_bestaetigung():
    ids = {f"t{i}": (False, ["rechne"]) for i in range(10)}
    basis = lauf(**ids)
    lora = lauf(**{i: (True, ["rechne"]) for i in ids})
    lora["t0"]["klasse"] = "kritisch: falscher Betrag"
    assert AB.vergleich(basis, lora)["urteil"] == "Hypothese nicht bestätigt"
