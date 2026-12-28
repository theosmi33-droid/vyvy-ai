"""tools/live/ordnersuche_gross.py ohne Modell: Test-Ordner mit Sperren, Index mit Nachindexieren und Löschen, ganzer Ablauf mit einem nachgestellten Einbetter."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import ordnersuche_gross as G  # noqa: E402

SATZ = {"dokumente": [{"datei": "hof_vertrag.pdf", "zeilen": ["Vertrag über den Hofaufzug in Quellenbrück", "Kündigung", "Jede Seite kann mit einer Frist von drei Monaten zum Jahresende aussteigen."]},
                      {"datei": "dach_brief.docx", "zeilen": ["Schreiben zum Dach in Moorfelde", "Die Abdichtung wird im Frühjahr erneuert und vorher angekündigt."]}],
        "fragen": [{"id": "s001", "datei": "hof_vertrag.pdf", "frage": "Wann komme ich aus der Sache in Quellenbrück wieder raus?", "noetig": ["Jede Seite kann mit einer Frist von drei Monaten zum Jahresende aussteigen."], "art": "umschrieben"},
                   {"id": "s002", "datei": "dach_brief.docx", "frage": "Wann wird die Abdichtung in Moorfelde erneuert?", "noetig": ["Die Abdichtung wird im Frühjahr erneuert und vorher angekündigt."], "art": "direkt"}]}


def vektor(text: str) -> list[float]:
    b = hashlib.sha256(text.encode()).digest()
    return G.H._einheit([x - 128 for x in b[:16]])


@pytest.fixture
def satz_datei(tmp_path):
    p = tmp_path / "satz.json"
    p.write_text(json.dumps(SATZ, ensure_ascii=False), encoding="utf-8")
    return p


def test_satz_und_frische_datei():
    d = G.lade_satz()
    assert len({f["id"] for f in d["fragen"]}) == len(d["fragen"]) >= 100 and {f["haelfte"] for f in d["fragen"]} == {"entwicklung", "messung"}
    zeilen = {x["datei"]: x["zeilen"] for x in d["dokumente"]}
    assert all(t in zeilen[f["datei"]] for f in d["fragen"] for t in f["noetig"])
    assert all(G.H.ohne_gemeinsames_stueck(f["frage"], f["noetig"]) for f in d["fragen"] if f["art"] == "umschrieben")


def test_index_haelt_gesperrtes_fern_und_ueberschreibt_geloeschtes(tmp_path):
    ordner, db = tmp_path / "ordner", tmp_path / "i.sqlite"
    inhalt = G.baue_ordner(ordner, SATZ, 20_000, 0.0, 1)
    erst = G.Index(db).aktualisiere(ordner, vektor)
    assert erst["neu"] == inhalt["dateien"] and erst["abschnitte_neu"] > 0 and erst["gesperrte_zeilen"] > 0
    s = G.Suche(db)
    for name, geheim in inhalt["geheim"].items():
        if "scan" not in name:  # ohne Texterkennung geprüft
            assert not G.G.lecks([x for x in s.teile.values() if x["datei"] == name], geheim), name
    assert G.Index(db).aktualisiere(ordner, vektor)["abschnitte_neu"] == 0
    G.veraendere(ordner, inhalt, SATZ)
    nach = G.Index(db).aktualisiere(ordner, vektor)
    assert nach["entfernt"] == len(inhalt["marken"][:10]) > 0 and nach["neu"] == 10
    roh = db.read_bytes()
    assert all(f"Quarzfink{n:03d}Zobel".encode() not in roh for n in range(len(inhalt["marken"])))
    assert any("Turmalinotter000Weide" in x["text"] for x in G.Suche(db).teile.values())


def test_ganzer_ablauf_mit_nachgestelltem_modell(tmp_path, satz_datei, monkeypatch):
    def im_selben_prozess(befehl, ziel):
        monkeypatch.setattr(G, "einbetten", vektor)
        assert G.main([*map(str, befehl), "--out", str(ziel)]) == 0
        return json.loads(Path(ziel).read_text(encoding="utf-8"))

    monkeypatch.setattr(G, "teil", im_selben_prozess)
    a = G.groesse(tmp_path / "g.json", satz_datei, 20_000, 0.0, 1, None)
    assert a["pruefung"]["geloeschte_marken_in_abschnitten"] == 0 and a["treffer"]["alle Fragen"][0][1] == 2
    assert "| alle Fragen |" in G.bericht_groesse(a)
    b = G.synonyme(tmp_path / "s.json", satz_datei, 20_000, 0.0, 1, vektor)
    assert b["gewertet"] == 2 and b["gewaehlt"] in b["ordner"]["gross"]["varianten"] and "| Variante (verfehlt) |" in G.bericht_synonyme(b)


def test_saetze_und_absaetze_behalten_den_kopf():
    d = [{"datei": "a.pdf", "zeilen": ["Probeblatt zum Aufzug", "Fristen", "Der erste Satz steht hier. Der zweite Satz folgt gleich danach.", "Ruhezeiten", "Ab zehn Uhr ist Ruhe im ganzen Haus und im Hof."]}]
    teile, eingaben = G.aufbau(d, "Satz+Kopf")
    assert len(eingaben) > len(teile) and all(x.startswith("Probeblatt") or "\n" not in x for _, x in eingaben)
    letzter = G.absaetze(d)[-1]  # die Überschrift eröffnet den Abschnitt und steht im Text, der Titel nur im Vektor
    assert letzter["inhalt"].startswith("Ruhezeiten\n") and letzter["kopf"] == "Probeblatt zum Aufzug"


def test_ein_umbrochener_satz_zaehlt_ueber_zwei_abschnitte(tmp_path):
    teile = [{"datei": "a.pdf", "text": "a\nDie Frist beträgt", "inhalt": "Die Frist beträgt"}, {"datei": "a.pdf", "text": "a\nsechs Wochen zum Ende.", "inhalt": "sechs Wochen zum Ende."}]
    assert G.gefunden([1, 0], teile, {"datei": "a.pdf", "noetig": ["Die Frist beträgt sechs Wochen zum Ende."]}, 7000)
    ordner, db = tmp_path / "o", tmp_path / "i.sqlite"
    ordner.mkdir()
    (ordner / "b.pdf").write_bytes(G.pdf(["Die Frist für den Aufzug in Quellenbrück beträgt nach dem Schreiben genau sechs Wochen zum Ende des Quartals."] ))
    G.Index(db).aktualisiere(ordner, vektor)
    assert all(not x["inhalt"].startswith("b\n") and x["text"].endswith(x["inhalt"]) for x in G.Suche(db).teile.values())
