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
import pii_einordnung as E  # noqa: E402
import pii_faelle as F  # noqa: E402
import pii_kennungen as K  # noqa: E402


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
        if name.startswith("gliner-eigen-"):
            assert m["modell"].startswith("onnx/")  # entsteht im Lauf aus den festen Quellen
            continue
        assert m.get("art") == "spacy" or len(m["revision"]) == 40, name
        summen = [m["sha256"]] if m.get("art") == "spacy" else [s for n, s in m["dateien"].items() if n.startswith("onnx/") or n in ("pytorch_model.bin", "spm.model")]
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


def test_pruefziffern_an_veroeffentlichten_beispielen():
    for zeile, art in (("IBAN DE89 3704 0044 0532 0130 00 bitte", "konto"), ("AT61 1904 3002 3457 3201", "konto"), ("CH93 0076 2011 6238 5295 7.", "konto"), ("756.9217.0769.85", "kennnummer"),
                       ("SVNR 1237 010180", "kennnummer"), ("ID 86 095 742 719", "kennnummer"), ("15 070649 C 103", "kennnummer")):
        ((a, e, gefunden),) = K.finde(zeile)
        assert gefunden == art and zeile[a:e][0].isalnum() and zeile[a:e][-1].isalnum()
    for falsch in ("DE89 3704 0044 0532 0130 01", "756.9217.0769.84", "SVNR 1238 010180", "86 095 742 718", "15 070649 C 104", "Rechnung 4711 vom 01.01.2026"):
        assert not K.finde(falsch), falsch


def test_erfundene_kennungen_bestehen_die_pruefziffer():
    docs = D.satz(12) + F.satz("abstimmung", 6) + F.satz("pruefung", 6)
    stellen = [(d["zeilen"][s["zeile"]], s) for d in docs for s in d["geheim"] if s["art"] in ("kennnummer", "konto")]
    assert len(stellen) > 30
    for zeile, s in stellen:
        assert any(a <= s["start"] and e >= s["ende"] for a, e, _ in K.finde(zeile))


def test_abstimmungs_und_pruefteil_sind_getrennt_und_die_wahrheit_passt():
    ab, pr = F.satz("abstimmung", 6), F.satz("pruefung", 6)
    assert len(ab) == len(pr) == 6 * (len(F.GESCHUETZT) + len(F.FREI)) and not {"\n".join(d["zeilen"]) for d in ab} & {"\n".join(d["zeilen"]) for d in pr}
    for d in ab + pr:
        assert d["geschuetzt"] == (d["bauart"] in F.GESCHUETZT)
        for s in d["geheim"] + d["bleibt"]:
            stueck = d["zeilen"][s["zeile"]][s["start"]:s["ende"]]
            assert stueck and stueck == stueck.strip()


def test_einordnung_lernt_nur_am_abstimmungsteil_und_wertet_die_sperre():
    np = pytest.importorskip("numpy")
    r = np.random.default_rng(1)
    y = [i % 2 == 0 for i in range(80)]
    x = [[float(r.normal(2.0 if g else -2.0)), 1.0] for g in y]
    ab, pr = E.gelernt(x[:40], y[:40], x[40:])
    t = E.schwelle(ab, y[:40], 0.0)
    assert all(v >= t for v, g in zip(ab, y[:40]) if g) and sum((v >= t) != g for v, g in zip(pr, y[40:])) <= 4
    assert E.schwelle([1.0, 2.0, 3.0] * 40, [True] * 120, 0.02) == 1.0
    docs = F.satz("pruefung", 3)
    perfekt = E.werte_sperre(docs, [d["geschuetzt"] for d in docs], [[] for _ in docs])
    assert perfekt["uebersehen"] == [0, 21] and perfekt["rechnung_gesperrt"] == [0, 9] and perfekt["text_gesperrt"] == [0, 21]
    assert E.werte_sperre(docs, [False] * len(docs), [[] for _ in docs])["uebersehen"] == [21, 21]


def test_einordnung_bewertet_alle_wege_mit_vektoren_aus_dem_einbetter():
    np = pytest.importorskip("numpy")
    r = np.random.default_rng(2)
    ab, pr = F.satz("abstimmung", 4), F.satz("pruefung", 4)

    def vek(docs):
        aus = []
        for d in docs:
            v = r.normal(size=(len(E.bloecke(d)), 8))
            aus.append(v / np.linalg.norm(v, axis=1, keepdims=True))
        return aus

    funde = lambda docs: [[[s["zeile"], s["start"], s["ende"], "betrag", 0.9] for s in d["geheim"] if s["art"] == "betrag_person"] for d in docs]  # noqa: E731
    wege = E.bewerte(ab, pr, funde(ab), funde(pr), vek(ab), vek(pr), vek(ab[:1])[0], vek(ab[1:2])[0])
    assert len(wege) == 4 and all(len(a) == len(ab) and len(p) == len(pr) for a, p in wege.values())


def test_gesamttabelle_nimmt_messung_allein_und_daneben(tmp_path):
    neben = {"kandidat": "x", "antwort_vorher_s": [1.0, None], "lagen": {"Server + Dienst + Arbeitsprozess": {"gescheitert": "SystemExit", "oom_kill": 1, "antwort_danach_s": None}}}
    (tmp_path / "neben-x.json").write_text(json.dumps(neben), encoding="utf-8")
    (tmp_path / "einordnung.json").write_text(json.dumps({"werte": {}}), encoding="utf-8")
    assert "| x | Server + Dienst + Arbeitsprozess |" in P.gesamt(tmp_path) and "gescheitert" in P.gesamt(tmp_path)


def test_blinder_satz_zaehlt_uebersehene_und_falsch_gesperrte():
    import pii_einordnung as E

    docs = [{"geschuetzt": True, "art": "brief"}, {"geschuetzt": False, "art": "rechnung"}, {"geschuetzt": False, "art": "brief"}]
    assert E.werte_blind(docs, [False, True, False]) == {"uebersehen": [1, 1], "rechnung_gesperrt": [1, 1], "anderes_gesperrt": [0, 1]}


def test_blinder_satz_liest_auszeichnungen_und_fuellt_nummern(tmp_path):
    import json

    import pii_bench as P

    datei = tmp_path / "b.json"
    datei.write_text(json.dumps([{"art": "brief", "land": "DE", "geschuetzt": True, "zeilen": ["Herr {{person|Muster}}, Konto {{konto|*}}.", "Ohne Angabe"]}]), encoding="utf-8")
    d = P.blind_laden(datei)[0]
    person, konto = d["geheim"]
    assert d["zeilen"][0][person["start"]:person["ende"]] == "Muster" and d["klasse"] == "lohn"
    assert d["zeilen"][0][konto["start"]:konto["ende"]].startswith("DE") and "{" not in d["zeilen"][0] and d["zeilen"][1] == "Ohne Angabe"
    assert P.kennzahlen(P.zaehle([d], [P.masken(d, [])]))["offen"] == 2
