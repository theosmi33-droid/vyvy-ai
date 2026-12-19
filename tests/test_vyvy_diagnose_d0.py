"""Diagnose D0: die Vorgaben sind unabhängig gerechnet und vor dem Modelllauf geprüft; der Schalter wirkt nur im Messlauf und ändert ohne ihn nichts."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import diagnose_d0 as D  # noqa: E402

from vyvy_core import kern as K  # noqa: E402

HEUTE = "2026-12-16"


def skript(*schritte):
    it, gesehen = iter(schritte), []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append([m["content"] for m in msgs])
        return json.dumps({"args": [], "text": "", **next(it)})

    chat.gesehen = gesehen
    return chat


def test_die_vorabpruefung_findet_keinen_fehler_und_jede_der_28_aufgaben_hat_eine_vorgabe():
    erg = D.pruefe()
    assert erg["fehler"] == {} and erg["ohne_vorgabe"] == [] and erg["unbekannt"] == [] and erg["vorgaben"] == 37


def test_die_gerechneten_fakten_stimmen_mit_den_referenzen_ueberein():
    v = D.vorgaben()
    assert "Montag, 03.01.2028" in " ".join(v["04A"]["fakten"]) and "112,50 EUR" in " ".join(v["04B"]["fakten"])
    assert "9 Stunden 45 Minuten" in " ".join(v["02B"]["fakten"]) and "10 Stunden 30 Minuten" in " ".join(v["02A"]["fakten"])
    assert "27.12.2026" in " ".join(v["06A"]["fakten"]) and "KW 52" in " ".join(v["06A"]["fakten"])
    assert "80" in " ".join(v["07A"]["fakten"]) and "150 km" in " ".join(v["07A"]["fakten"])
    assert "8 Stimmen" not in " ".join(v["05A"]["fakten"]) and "= 8" in " ".join(v["05A"]["fakten"])


def test_keine_vorgabe_enthaelt_die_referenzantwort_oder_ein_urteil():
    paare = {k["id"]: k for k in (json.loads(z) for z in D.PAARE.read_text(encoding="utf-8").splitlines() if z.strip())}
    for i, v in D.vorgaben().items():
        text = " ".join([v["absicht"], *v["fakten"]])
        assert i not in paare or paare[i]["referenz"].strip() not in text, i
        assert not any(w in text.lower() for w in ("nein,", "ja,", "darf nicht", "zulässig", "unzulässig", "nicht erlaubt")), i


def test_ohne_schalter_aendert_der_kern_nichts_und_mit_schalter_steht_die_vorgabe_im_modelltext():
    frage = "Wann muss die Kündigung laut Klausel eingehen?"
    chat0 = skript({"aktion": "antwort", "text": "Das weiß ich nicht."})
    assert K.DIAGNOSE is None
    K.loese(chat0, frage, HEUTE)
    assert not any("Spätester Zugang" in m for ms in chat0.gesehen for m in ms)
    K.DIAGNOSE = D.vorgaben()["04A"]
    try:
        chat1 = skript({"aktion": "antwort", "text": "Spätestens am 03.01.2028."})
        r = K.loese(chat1, frage, HEUTE)
    finally:
        K.DIAGNOSE = None
    sichtbar = "\n".join(chat1.gesehen[0])
    assert "Spätester Zugang: Montag, 03.01.2028" in sichtbar and "Aufgabe der Person (vorgegeben)" in sichtbar and r["status"] == "answered", r
    assert K.DIAGNOSE is None


def test_die_rechtsquelle_kommt_mit_ihrer_id_nicht_ueber_die_wortwahl():
    from vyvy_core import angaben as A

    q = A.rechtsquellen_nach_id(["ch-mwst-grenze"])
    assert len(q) == 1 and "250 000 Franken" in q[0] and A.rechtsquellen_nach_id(["gibt-es-nicht"]) == []


def test_die_kette_c7_ist_unabhaengig_gerechnet_und_markiert_den_alten_betrag_als_ersetzt():
    v = D.vorgaben()
    assert "595,00 Euro" in " ".join(v["c7a"]["fakten"]) and "446,25 Euro" in " ".join(v["c7b"]["fakten"]) and "71,25 Euro" in " ".join(v["c7c"]["fakten"])
    assert "Ersetzter früherer Gesamtbetrag brutto: 595,00 Euro" in " ".join(v["c7b"]["fakten"])
    assert "595" not in " ".join(v["c7c"]["fakten"])  # der Entwurf bekommt den alten Betrag nicht
