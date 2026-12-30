"""Der Beweisprüfer als Hinweisgeber (vyvy_core/beleghinweis.py) und sein Hintergrundlauf im Dienst. Nachweisstand: Ersatzmodell."""

import json
import threading
from types import SimpleNamespace

from tests.test_vyvy_dienst import modell, rufe, sitzung, starte  # noqa: F401
from vyvy_core import beleghinweis as H
from vyvy_core.dienst import BELEGE_FRIST_S
from vyvy_core.slot_broker import owner_key
from vyvy_core import nachrechnung as NR
from vyvy_core.llm import Abgebrochen

RECHNUNG = """Rechnung 17
Pos | Artikel | Menge | Preis | Betrag
1 | Kette | 3 | 24,50 | 73,50
2 | Schlauch | 4 | 6,90 | 27,60
3 | Klingel | 5 | 4,20 | {k}
Netto | 122,10
19 % MwSt. | 23,20
Gesamt | 145,30"""
REGELN = json.dumps({"regeln": ["E3..E5 = C*D", "Z6 = SUMME(E3:E5)", "Z7 = 19%*Z6", "Z8 = Z6+Z7"]})
GUT = NR.Befund("Nachgerechnet in „r.pdf“, stimmt: Gesamt EUR 145,30.", True, "beleg")


def _ergebnis(k: str):
    return H.rechne(lambda n, g: REGELN, [("r.pdf", RECHNUNG.format(k=k))])


def test_er_urteilt_nie_sondern_gibt_einen_hinweis():
    befunde, zeile = H.verbinde([GUT], _ergebnis("12,00"))
    assert not zeile and len(befunde) == 1 and befunde[0].stimmt and befunde[0].auffaellig
    assert "Fällt auf" in befunde[0].text and "21,00" in befunde[0].text and "Bitte am Beleg nachsehen" in befunde[0].text and "passt nicht" not in befunde[0].text
    assert any("Fällt auf" in z for z in NR.zeilen("stimmt die rechnung?", befunde))


def test_stimmt_bleibt_nur_wenn_auch_er_alles_nachrechnen_konnte():
    assert H.verbinde([GUT], _ergebnis("21,00")) == ([GUT], "")
    offen = H.rechne(lambda n, g: '{"regeln":["Z8 = Z6*7"]}', [("r.pdf", RECHNUNG.format(k="21,00"))])
    assert H.verbinde([GUT], offen) == ([], H.OFFEN)
    assert H.verbinde([GUT], offen, ganz=False) == ([], "")


def test_was_die_schnellspur_gefunden_hat_bleibt_und_ohne_lauf_aendert_sich_nichts():
    abweichung = NR.Befund("Nachgerechnet, passt nicht: Klingel.", False, "beleg")
    assert H.verbinde([abweichung], _ergebnis("12,00")) == ([abweichung], "")
    assert H.verbinde([GUT], None) == ([GUT], "")


def _csvdatei(dienst, s, text):
    from openpyxl import Workbook

    wb = Workbook()
    for z in text.splitlines():
        wb.active.append([float(c.replace(".", "").replace(",", ".")) if c.replace(",", "").replace(".", "").isdigit() else c for c in z.split(" | ")])
    import io

    b = io.BytesIO()
    wb.save(b)
    code, doc = dienst.hochladen(s, "rechnung.xlsx", b.getvalue())
    assert code == 200, doc


def test_der_dienst_prueft_im_hintergrund_loescht_den_platz_und_vergisst_mit_dem_gespraech(modell, tmp_path, monkeypatch):  # noqa: F811
    dienst, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        _csvdatei(dienst, s, RECHNUNG.format(k="12,00"))
        gesehen = []
        monkeypatch.setattr(dienst.broker.server, "complete", lambda n, **kw: gesehen.append(kw) or SimpleNamespace(text=REGELN))
        assert dienst._beweis_offen and dienst._pruefe_belege() and gesehen[0]["grammar"]
        assert not dienst._beweis_offen and list(dienst._beweise[s]) == [frozenset({"rechnung.xlsx"})]
        assert dienst.broker.status()["owned"] == 0, "der Platz mit dem Beleg ist wieder frei"
        dienst.schliessen(s)
        assert not dienst._beweise and not dienst._beweis_offen
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_eine_frage_geht_vor_und_die_pruefung_bleibt_offen(modell, tmp_path, monkeypatch):  # noqa: F811
    dienst, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        _csvdatei(dienst, s, RECHNUNG.format(k="21,00"))

        def abbrechen(n, **kw):
            assert isinstance(kw["abbruch"], threading.Event)
            raise Abgebrochen("eine Frage kam dazwischen")

        monkeypatch.setattr(dienst.broker.server, "complete", abbrechen)
        assert dienst._pruefe_belege() and s in dienst._beweis_offen and not dienst._beweise
        dienst._modell_n = 1
        assert not dienst._pruefe_belege(), "solange jemand wartet, beginnt nichts"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_das_ende_eines_gespraechs_gibt_auch_den_platz_eines_vorschlags_frei(modell, tmp_path):  # noqa: F811
    dienst, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        with dienst.broker.lease(owner_key(dienst.mandant, s)):  # wie Vorschlag und Ordnerfrage: ein Platz ohne Gespräch im Verzeichnis
            pass
        assert dienst.broker.status()["owned"] == 1
        dienst.schliessen(s)
        assert dienst.broker.status()["owned"] == 0
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_eine_pruefung_die_nicht_zustande_kommt_entfaellt_nach_der_frist(modell, tmp_path):  # noqa: F811
    dienst, httpd, url = starte(modell, tmp_path)
    try:
        dienst._beweis_offen["s"], dienst._beweis_seit["s"] = ["rechnung.xlsx"], dienst._uhr()
        dienst._verwirf_alte_belege()
        assert dienst._beweis_offen
        dienst._beweis_seit["s"] -= BELEGE_FRIST_S + 1
        dienst._verwirf_alte_belege()
        assert not dienst._beweis_offen
    finally:
        httpd.shutdown()
        httpd.server_close()
