"""Der Dienst gibt dem Modell mit, was das Programm schon weiß, und zeigt Rechtstexte im geprüften Wortlaut. Eigene Dateien; der Modellserver ist der Ersatz aus test_vyvy_dienst."""

import io
import json
import time

import docx
import openpyxl
from test_vyvy_dienst import modell, rufe, sitzung, starte  # noqa: F401

from vyvy_core import quellenpflicht as QP

VERTRAG = ("Servicevertrag Personenlift", "Der Vertrag läuft bis zum 30. September 2028.", "Er verlängert sich um ein Jahr, wenn er nicht mit einer Frist von sechs Monaten zum Ende der Laufzeit gekündigt wird.")


def _lade(url, s, name, inhalt):
    code, d, _ = rufe(url, "/v1/hochladen", "POST", kopf={"X-Vyvy-Sitzung": s, "X-Vyvy-Dateiname": name}, roh=inhalt)
    assert code == 200, d


def _frage(url, s, text, **mehr):
    code, d, _ = rufe(url, "/v1/auftrag", "POST", {"frage": text, **mehr}, {"X-Vyvy-Sitzung": s})
    assert code == 202, d
    for _ in range(200):
        st = rufe(url, "/v1/auftrag/" + d["auftrag"], kopf={"X-Vyvy-Sitzung": s})[1]
        if st["status"] in ("fertig", "fehler"):
            return st["ergebnis"]
        time.sleep(0.05)
    raise AssertionError("nicht fertig")


def _mit_dienst(modell, tmp_path, f, **kw):  # noqa: F811
    _, httpd, url = starte(modell, tmp_path, **kw)
    try:
        return f(url, sitzung(url))
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_das_modell_bekommt_die_gerechnete_kuendigungsfrist(modell, tmp_path):  # noqa: F811
    d, b = docx.Document(), io.BytesIO()
    for z in VERTRAG:
        d.add_paragraph(z)
    d.save(b)

    def ablauf(url, s):
        _lade(url, s, "lift.docx", b.getvalue())
        _frage(url, s, "Bis wann müssen wir spätestens kündigen?")

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    gelesen = json.dumps(modell.bodies, ensure_ascii=False)
    assert "Vom Programm geprüft: Vertragsfristen" in gelesen and "31.03.2028" in gelesen


def test_das_modell_bekommt_die_richtige_summe_einer_luecke_in_excel(modell, tmp_path):  # noqa: F811
    w, b = openpyxl.Workbook(), io.BytesIO()
    for z in (["Woche", "Stunden"], ["KW 1", 31], ["KW 2", 28], ["KW 3", 35], ["Summe", "=SUM(B2:B3)"]):
        w.active.append(z)
    w.save(b)

    def ablauf(url, s):
        _lade(url, s, "stunden.xlsx", b.getvalue())
        _frage(url, s, "Stimmt die Summe?")

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    assert "ergeben 94" in json.dumps([m for x in modell.bodies for m in x["messages"] if "Vom Programm geprüft" in str(m.get("content"))], ensure_ascii=False)


def test_eine_rechtsfrage_beginnt_mit_dem_geprueften_wortlaut(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "In der Probezeit geht das mit kurzer Frist."
    r = _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "Mit welcher Frist darf ich einem Mitarbeiter in Deutschland in der Probezeit kündigen?"))
    assert r["text"].startswith("Geprüfter Wortlaut, nicht von der KI formuliert:") and "zwei Wochen (Abs. 3)" in r["text"] and "Einordnung der KI" in r["text"] and "§ 622 BGB" in r["text"], r["text"]
    assert "Österreich" not in r["text"] and "OR, Fedlex" not in r["text"]


def test_unter_der_auswertung_eines_stundenzettels_steht_keine_rechtsquelle(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Anna liegt mit 41 Stunden darüber."
    w, b = openpyxl.Workbook(), io.BytesIO()
    for z in (["Name", "Stunden"], ["Anna", 41], ["Ben", 38]):
        w.active.append(z)
    w.save(b)

    def ablauf(url, s):
        _lade(url, s, "zettel.xlsx", b.getvalue())
        return _frage(url, s, "Wie viele Stunden Arbeitszeit hat jeder, und wer liegt über 40 Stunden?")

    assert "Quelle:" not in _mit_dienst(modell, tmp_path, ablauf)["text"]


def test_was_eine_rechtsfrage_ist():
    q = [{"id": "x"}]
    assert QP.rechtsfrage("Wie viel Pause steht mir bei 7 Stunden Arbeit zu?", q) and QP.rechtsfrage("Wie lange muss ich Rechnungen aufbewahren?", q)
    assert not QP.rechtsfrage("Wie viele Stunden hat jeder gearbeitet, und wer liegt über 40 Stunden?", q) and not QP.rechtsfrage("Bis wann muss ich kündigen?", q, mit_unterlagen=True) and not QP.rechtsfrage("Darf ich laut unserem Mietvertrag kündigen?", q)
    assert not QP.rechtsfrage("Wie lange muss ich Rechnungen aufbewahren?", [])


def test_der_wortlaut_nennt_auch_die_speziellere_quelle_und_hoechstens_drei():
    t = QP.wortlaut(QP.fuer_antwort(QP.pruefe("Wie lange muss ich Rechnungen in Deutschland aufbewahren?", "DE")))
    assert t.count("\n- ") == 2 and "acht Jahre" in t
    assert QP.wortlaut(QP.fuer_antwort(QP.pruefe("Wie viel Pause muss ich bei 7 Stunden Arbeitszeit machen?"))).count("\n- ") == 3


def test_unter_dem_schreiben_steht_ihr_name_statt_des_abwesenden(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Hallo Team,\n\nHerr Lohse fällt diese Woche aus.\n\nMit freundlichen Grüßen\nJan Lohse"
    r = _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "Schreib eine Mail ans Team, dass Herr Lohse diese Woche ausfällt.", auswahl="Ich bin leider krank. Viele Grüße, Jan Lohse"))
    assert r["text"].rstrip().endswith("[Ihr Name]") and "Jan Lohse" not in r["text"], r["text"]
