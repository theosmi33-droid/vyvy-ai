"""Prototyp der Schwärzung (tools/live/pii_*.py), ohne Modell: Wahrheit der erfundenen Unterlagen, Schwärzen, Werten, Arbeitsprozess."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "live"))

import pii_arbeiter as A  # noqa: E402
import pii_bench as P  # noqa: E402
import pii_daten as D  # noqa: E402


def _wahr(docs, liste="geheim"):
    return [[[s["zeile"], s["start"], s["ende"], "person", 1.0] for s in d[liste]] for d in docs]


def test_die_wahrheit_passt_zum_text_und_ist_wiederholbar():
    docs = D.satz(6)
    assert docs == D.satz(6) and len(docs) == 6 * len(D.BAUARTEN)
    assert {d["land"] for d in docs} == {"DE", "AT", "CH"}
    assert {s["art"] for d in docs for s in d["geheim"]} == {"person", "adresse", "email", "telefon", "konto", "geburtsdatum", "betrag_person", "gesundheit", "kennnummer"}
    for d in docs:
        for s in d["geheim"] + d["bleibt"]:
            stueck = d["zeilen"][s["zeile"]][s["start"]:s["ende"]]
            assert stueck and stueck == stueck.strip()


def test_alles_geschwaerzt_nichts_geschwaerzt_und_dateisperre():
    docs = D.satz(3)
    ganz = P.kennzahlen(P.zaehle(docs, [P.masken(d, s) for d, s in zip(docs, _wahr(docs))]))
    assert (ganz["offen"], ganz["dok_quote"], ganz["verlust"], ganz["posten_rechnung"]) == (0, 0.0, 0.0, 0.0)
    nichts = P.kennzahlen(P.zaehle(docs, [P.masken(d, []) for d in docs]))
    assert nichts["offen"] == nichts["angaben"] == nichts["ganz_offen"] > 0 and nichts["verlust"] == 0.0
    sperre = P.kennzahlen(P.zaehle(docs, [P.masken(d, [], True) for d in docs]))
    assert (sperre["offen"], sperre["verlust"], sperre["posten_rechnung"]) == (0, 1.0, 1.0)
    liste = P.kennzahlen(P.freigabeliste(docs))
    assert liste["offen"] == 0 and 0 < liste["verlust"] < 1


def test_obere_grenze():
    assert 0.029 < P.obere_grenze(0, 100) < 0.031
    assert P.obere_grenze(5, 5) == 1.0 and 0.5 < P.obere_grenze(1500, 3000) < 0.52


def test_bloecke_und_zurueck_auf_die_zeilen():
    zeilen = ["Frau Ada Beispiel wohnt hier.", "", "eins zwei drei vier fünf sechs sieben"]
    teile = A.bloecke(zeilen, 5)
    for text, lage in teile:
        assert len(A.WORTE.findall(text)) <= 5
        for anfang, nr, ab in lage:
            assert zeilen[nr][ab:].startswith(text[anfang:].split("\n")[0])
    text, lage = A.bloecke(["Herr Ada", "Beispiel kommt"], 20)[0]
    a = text.index("da")  # mitten im Wort und über den Zeilenumbruch
    assert A.auf_zeilen([(a, text.index("spiel"), "person", 1.0)], text, lage) == [[0, 5, 8, "person", 1.0], [1, 0, 8, "person", 1.0]]


def test_platzhalter_und_namen_im_ganzen_dokument():
    zeilen = ["Frau Beispiel zahlt 40,00 EUR.", "Die Akte Beispiels liegt vor."]
    funde = [[0, 5, 13, "person", 0.9], [0, 20, 25, "betrag", 0.9], [0, 9, 13, "person", 0.5]]
    assert A.schwaerze(zeilen, funde) == ["Frau [PERSON] zahlt [BETRAG] EUR.", "Die Akte Beispiels liegt vor."]
    assert A.schwaerze(zeilen, funde + A.wiederholungen(zeilen, funde))[1] == "Die Akte [PERSON] liegt vor."
    klassen = ["O", "B-private_person", "E-private_person", "S-private_person", "S-private_url"]
    assert A.spannen_aus_klassen(klassen, [(0, 2), (3, 5), (5, 9), (10, 12), (13, 20)]) == [(3, 9, "person", 1.0), (10, 12, "person", 1.0)]


def test_arbeitsprozess_liefert_funde_endet_und_laesst_sich_abbrechen():
    auftrag = {"art": "attrappe", "ordner": ".", "dokumente": [["Das ist Geheim."], ["nichts"]]}
    erg = P.arbeite(auftrag)
    assert erg["spannen"] == [[[0, 8, 14, "person", 1.0]], []] and erg["freigabe_ms"] >= 0
    assert len(P.arbeite({**auftrag, "dokumente": [["Geheim"]] * 500}, abbrechen=True)["spannen"]) == 1


def test_die_modelle_sind_fest_und_ihre_lizenz_ist_erlaubt():
    for name, m in json.loads(P.MODELLE.read_text(encoding="utf-8")).items():
        assert m["lizenz"] in ("Apache-2.0", "MIT"), name
        assert m["art"] == "spacy" or len(m["revision"]) == 40, name
        summen = [m["sha256"]] if m["art"] == "spacy" else [s for n, s in m["dateien"].items() if n.startswith("onnx/")]
        assert summen and all(len(s) == 64 for s in summen), name


def test_gliner_eingaben_und_auswertung_ohne_modell():
    """Vorspann aus den Klassen, Wortmaske auf dem ersten Teilstück, Ausgabe zurück auf Zeichenlagen. Tokenizer und Sitzung sind Attrappen."""
    np = pytest.importorskip("numpy")

    class Tok:
        def encode(self, worte, is_pretokenized):  # je Wort zwei Teilstücke, davor und danach ein Sonderzeichen
            ids = [None] + [i for i, _ in enumerate(worte) for _ in range(2)] + [None]
            return type("E", (), {"word_ids": ids, "ids": [1] * len(ids), "attention_mask": [1] * len(ids)})()

    class Sitzung:
        def run(self, _, e):
            n = int(e["text_lengths"][0][0])
            assert [x for x in e["words_mask"][0] if x] == list(range(1, n + 1)) and e["span_idx"].max() < n and e["span_mask"].shape == (1, n * 3)
            logits = np.full((1, n, 3, len(A.GLINER_KLASSEN)), -9.0)
            logits[0, 1, 1, 0] = 4.0  # die Wörter 1 und 2: Person
            logits[0, 2, 0, 0] = 1.0  # überlappt und ist unsicherer
            logits[0, n - 1, 2, 0] = 4.0  # ginge über das Ende hinaus
            return [logits]

    g = A.Gliner.__new__(A.Gliner)
    g.ent, g.sep, g.breite, g.klassen, g.tok, g.sitzung = "<<ENT>>", "<<SEP>>", 3, list(A.GLINER_KLASSEN), Tok(), Sitzung()
    g.eingaben = {"input_ids", "attention_mask", "words_mask", "text_lengths", "span_idx", "span_mask"}
    text = "Frau Ada Beispiel kommt."
    ((a, e, art, wert),) = g.finde(text)
    assert (text[a:e], art) == ("Ada Beispiel", "person") and wert > 0.9
