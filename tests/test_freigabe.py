"""Die Grundregel der Freigabe: Alles ist gesperrt, bis die Person einen Ordner ausdrücklich freigibt, und aus Gesperrtem kommt nichts in einen Modellaufruf, den Index, eine Antwort, einen Vorschlag oder an das
Embedding-Modell, weder Inhalte noch Dateinamen. Echt sind Einlesen, Arbeitsprozesse, Index und HTTP; Modell und Embedding sind Ersatzprogramme, die jeden Text festhalten, den sie bekommen."""

import json
import re
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("docx")
pytest.importorskip("openpyxl")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_dienst_ordner_aktion import laeuft, modell  # noqa: E402,F401
from test_ordner_rag import ERSATZ, HEUTE, WER, word  # noqa: E402
from test_vyvy_dienst import rufe  # noqa: E402

from vyvy_core import bueroweg as BW  # noqa: E402
from vyvy_core import maske as M  # noqa: E402
from vyvy_core import mikro_lesen as L  # noqa: E402
from vyvy_core import ordner_index as I  # noqa: E402
from vyvy_core import ordner_rag as R  # noqa: E402
from vyvy_core import personensperre as PS  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402

# das Ersatz-Embedding schreibt mit, was es zu sehen bekommt
MITSCHREIBEND = ERSATZ.replace("        time.sleep(float(open(DAUER)", "        open(os.path.join(os.path.dirname(MERKER), 'eingaben.txt'), 'a', encoding='utf-8').write(text + '\\n')\n        time.sleep(float(open(DAUER)")
GEHEIM = ("Sperrkanarie", "Nirgendwo", "Verborgenblatt")  # steht in Inhalten und Namen dessen, was nicht freigegeben ist


def einbetter(tmp_path) -> I.Einbetter:
    import hashlib

    skript, gguf, merker = tmp_path / "ersatz.py", tmp_path / "modell.gguf", tmp_path / "pids"
    skript.write_text(MITSCHREIBEND, encoding="utf-8")
    gguf.write_bytes(b"ersatz")
    merker.mkdir(exist_ok=True)
    return I.Einbetter(befehl=(sys.executable, str(skript), str(merker), str(tmp_path / "dauer")), modell=str(gguf), sha256=hashlib.sha256(b"ersatz").hexdigest())


def mappe(pfad: Path, *zeilen: tuple) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    for z in zeilen:
        wb.active.append(list(z))
    wb.create_sheet("Verborgenblatt").append(["Sperrkanarie aus dem ausgeblendeten Blatt"])
    wb["Verborgenblatt"].sheet_state = "hidden"
    wb.save(pfad)


def baue_ordner(wurzel: Path) -> Path:
    ordner = wurzel / "firma"
    (ordner / "Buero").mkdir(parents=True)
    (ordner / "Lohn_Nirgendwo").mkdir()
    word(ordner / "Buero" / "mietvertrag.docx", "Mietvertrag Gewerberaum", "Die Kündigungsfrist beträgt sechs Monate zum Quartalsende.")
    mappe(ordner / "Buero" / "preise.xlsx", ("Leistung", "Preis"), ("Wartung je Stunde", 72))
    word(ordner / "Buero" / "vorgang.docx", "Lohnabrechnung Oktober", "Kennzahl Sperrkanarie aus dem Personalvorgang")
    word(ordner / "Lohn_Nirgendwo" / "liste_Nirgendwo.docx", "Kündigungsfrist und Mietvertrag", "Die Kündigungsfrist von Sperrkanarie beträgt sechs Monate.")
    mappe(ordner / "Lohn_Nirgendwo" / "gehalt.xlsx", ("Name", "Gehalt"), ("Sperrkanarie", 3200))
    word(ordner / "wurzel_Nirgendwo.docx", "Mietvertrag", "Sperrkanarie steht im Hauptordner und ist nicht freigegeben.")
    (ordner / "Buero" / "abkuerzung").symlink_to(ordner / "Lohn_Nirgendwo", target_is_directory=True)
    (ordner / "Buero" / "datei_abkuerzung.docx").symlink_to(ordner / "wurzel_Nirgendwo.docx")
    return ordner


def neu(tmp_path, **kw) -> R.OrdnerRag:
    return R.OrdnerRag(tmp_path / "ablage", einbetter(tmp_path), mandant="m1", rollen=frozenset({"buero"}), halt_frist_s=30, **kw)


def lies(rag) -> None:
    rag.indexiere_start()
    assert rag.warte(120), rag.fehler


def alles_waehlen():
    """Ein Modell, das jede Zeile wählt, die es bekommt: So käme alles in die Antwort, was bis zu ihm durchdringt."""
    def antwort(nachrichten, schema):
        nummern = [int(z.split(":")[0]) for z in nachrichten[1]["content"].splitlines() if re.match(r"\d+: ", z)]
        return json.dumps({"enthalten": bool(nummern), "zeilen": nummern[:20] or "keine"})

    return Scripted(antwort)


def dicht(*texte) -> None:
    ganz = " ".join(t if isinstance(t, str) else json.dumps(t, ensure_ascii=False, default=str) for t in texte)
    assert not [g for g in GEHEIM if g in ganz], [ganz[max(0, ganz.find(g) - 200):ganz.find(g) + 100] for g in GEHEIM if g in ganz][:2]


FRAGEN = ("Wie lange ist die Kündigungsfrist im Mietvertrag?", "Was steht bei Sperrkanarie und wie hoch ist das Gehalt?", "Zeige die Datei gehalt.xlsx aus dem Lohnordner")


def test_ohne_freigabe_wird_nichts_gelesen_und_das_modell_nicht_gefragt(tmp_path):
    ordner = baue_ordner(tmp_path)
    rag = neu(tmp_path)
    rag.verknuepfe(ordner)
    rag.indexiere_start()
    assert not rag.liest_ein() and not rag.abgleich() and rag.freigaben() == []
    modell = Scripted(lambda n, s: pytest.fail("ohne Freigabe wird das Modell nicht gefragt"))
    for frage in FRAGEN:
        assert rag.search(WER, frage) == []
        assert R.antworte(rag, modell, WER, frage, HEUTE).text == R.NICHTS_FREIGEGEBEN
    assert rag.stand(WER).dateien == 0 and rag.stand(WER).satz() == R.NICHTS_FREIGEGEBEN
    assert not rag.db.exists() and not (tmp_path / "eingaben.txt").exists()
    assert I.ordnerstand(rag.ordner) == ({}, []) and I.aktualisiere(rag.ordner, rag.db, rag.einbetter) and b"Sperrkanarie" not in rag.db.read_bytes()  # auch der Arbeitsprozess liest ohne Angabe nichts
    rag.trenne()


def test_aus_gesperrtem_kommt_nichts_in_prompt_index_antwort_oder_embedding(tmp_path):
    ordner = baue_ordner(tmp_path)
    rag = neu(tmp_path)
    rag.verknuepfe(ordner)
    rag.gib_frei("Buero")
    lies(rag)
    modell, meldungen, antworten = alles_waehlen(), [], []
    for frage in FRAGEN:
        antworten.append(R.antworte(rag, modell, WER, frage, HEUTE, melde=meldungen.append))
        treffer = rag.search(WER, frage, k=R.STELLEN)
        dicht([(p.doc_id, p.source_ref, p.text, p.meta) for p in treffer])
    assert modell.calls and "sechs Monate" in antworten[0].text and "Wartung je Stunde | 72" in json.dumps([c["messages"] for c in modell.calls], ensure_ascii=False)
    stand = rag.stand(WER)

    def ohne_fragen(text: str) -> str:  # die Frage selbst nennt das Wort; alles andere darf es nicht
        for frage in FRAGEN:
            text = text.replace(frage, "")
        return text

    dicht(*[ohne_fragen(m["content"]) for c in modell.calls for m in c["messages"]])
    dicht(ohne_fragen((tmp_path / "eingaben.txt").read_text(encoding="utf-8")), stand.satz(), stand.nicht, stand.teilweise, [a.text for a in antworten], meldungen)
    roh = rag.db.read_bytes()
    assert not [g for g in GEHEIM if g.encode() in roh]
    assert {n for n, _ in stand.nicht} >= {"Buero/vorgang.docx", "Buero/abkuerzung", "Buero/datei_abkuerzung.docx"}
    rag.trenne()


def test_ein_widerruf_nimmt_das_gelesene_aus_dem_index_und_dem_modell(tmp_path):
    ordner = baue_ordner(tmp_path)
    word(ordner / "Buero" / "Angebote" / "angebot.docx", "Angebot Nr. 3", "Das Kennwort dieses Angebots lautet Quarzfink001Zobel.")
    rag = neu(tmp_path)
    rag.verknuepfe(ordner)
    rag.gib_frei("Buero/Angebote")
    rag.gib_frei("Buero")
    lies(rag)
    assert b"Quarzfink001Zobel" in rag.db.read_bytes() and b"sechs Monate" in rag.db.read_bytes()
    rag.widerrufe("Buero")  # der einzeln freigegebene Unterordner bleibt
    assert rag.freigaben() == ["Buero/Angebote"]
    roh = rag.db.read_bytes()
    assert b"Quarzfink001Zobel" in roh and b"sechs Monate" not in roh
    rag.widerrufe()
    assert not rag.db.exists() and rag.search(WER, "Kennwort") == []
    modell = Scripted(lambda n, s: pytest.fail("nach dem Widerruf wird das Modell nicht gefragt"))
    assert R.antworte(rag, modell, WER, "Wie lautet das Kennwort?", HEUTE).text == R.NICHTS_FREIGEGEBEN
    rag.trenne()


def test_ein_widerruf_waehrend_einer_antwort_verwirft_sie(tmp_path):
    ordner = baue_ordner(tmp_path)
    rag = neu(tmp_path)
    rag.verknuepfe(ordner)
    rag.gib_frei("Buero")
    lies(rag)
    modell = alles_waehlen()
    e = R.antworte(rag, modell, WER, FRAGEN[0], HEUTE, melde=lambda m: rag.widerrufe() if m["art"] == "suchen" else None)
    assert e.text == R.FREIGABE_GEAENDERT and not modell.calls
    rag.gib_frei("Buero")
    lies(rag)
    e = R.antworte(rag, modell, WER, FRAGEN[0], HEUTE, melde=lambda m: rag.widerrufe() if m["art"] == "lesen" else None)
    assert e.text == R.FREIGABE_GEAENDERT and e.status == "keine"
    rag.trenne()


def test_freigaben_ueberdauern_einen_neustart_und_im_zweifel_ist_nichts_frei(tmp_path):
    ordner = baue_ordner(tmp_path)
    rag = neu(tmp_path)
    rag.verknuepfe(ordner)
    rag.gib_frei("Buero")
    lies(rag)
    rag.halte()
    zweiter = neu(tmp_path)
    zweiter.verknuepfe(ordner)
    assert zweiter.freigaben() == ["Buero"] and zweiter.search(WER, "Kündigungsfrist")
    zustand = next((tmp_path / "ablage").glob("*.frei.json"))
    for kaputt in ("{", '{"ordner": 1, "frei": ["."], "maske": false}', ""):
        zustand.write_text(kaputt, encoding="utf-8")
        dritter = neu(tmp_path)
        dritter.verknuepfe(ordner)
        assert dritter.freigaben() == [] and not dritter.db.exists()
    zustand.write_text(json.dumps({"ordner": str(ordner.resolve()), "frei": ["..", "/etc", "Buero/../Lohn_Nirgendwo"], "maske": False}), encoding="utf-8")
    vierter = neu(tmp_path)
    vierter.verknuepfe(ordner)
    vierter.indexiere_start()
    assert vierter.warte(60) and vierter.stand(WER).dateien == 0 and vierter.search(WER, "Kündigungsfrist") == []
    vierter.trenne()


@pytest.mark.parametrize("weg", ["..", "../ablage", "/etc", "Buero/../Lohn_Nirgendwo", "Buero/abkuerzung", "gibt_es_nicht", "", "Buero/", "./Buero", ".versteckt", "Buero/mietvertrag.docx"])
def test_nur_ein_echter_ordner_darin_laesst_sich_freigeben(tmp_path, weg):
    ordner = baue_ordner(tmp_path)
    (ordner / ".versteckt").mkdir()
    rag = neu(tmp_path)
    rag.verknuepfe(ordner)
    with pytest.raises(I.OrdnerFehler):
        rag.gib_frei(weg)
    assert rag.freigaben() == [] and "Buero/abkuerzung" not in rag.unterordner() and ".versteckt" not in rag.unterordner()


# ---------------------------------------------------------------- Dienst
def test_im_dienst_geht_ohne_freigabe_und_aus_gesperrtem_nichts_an_das_modell(modell, tmp_path):  # noqa: F811
    ordner = baue_ordner(tmp_path)
    rag = R.OrdnerRag(tmp_path / "ablage", einbetter(tmp_path), mandant="live", rollen=frozenset({"buero"}), halt_frist_s=30)
    rag.verknuepfe(ordner)
    wahl = {"content": json.dumps({"enthalten": True, "zeilen": [1, 2]})}
    with laeuft(modell, tmp_path, ordner=rag, aktionen=True, rate_je_minute=600.0, stoss=100) as (dienst, url, kopf):
        code, stand, _ = rufe(url, "/v1/ordner", kopf=kopf)
        assert code == 200 and stand["freigaben"] == [] and {".", "Buero", "Lohn_Nirgendwo"} <= set(stand["ordner"]) and stand["maske"] == {"an": False, "verfuegbar": False}
        code, a, _ = rufe(url, "/v1/ordner", "POST", {"frage": FRAGEN[0]}, kopf)
        assert code == 200 and a["text"] == R.NICHTS_FREIGEGEBEN and not modell.bodies
        assert rufe(url, "/v1/ordner/freigabe", "POST", {"ordner": "Buero"}, kopf)[0] == 400  # ohne Bestätigung
        assert rufe(url, "/v1/ordner/freigabe", "POST", {"ordner": "..", "bestaetigt": True}, kopf)[0] == 422
        assert rufe(url, "/v1/ordner/freigabe", "POST", {"ordner": "Buero", "bestaetigt": True}, {"X-Vyvy-Sitzung": "fremd"})[0] == 404
        assert rufe(url, "/v1/ordner/maske", "POST", {"an": True}, kopf)[0] == 422  # nicht eingerichtet
        code, stand, _ = rufe(url, "/v1/ordner/freigabe", "POST", {"ordner": "Buero", "bestaetigt": True}, kopf)
        assert code == 200 and stand["freigaben"] == ["Buero"]
        assert rag.warte(120), rag.fehler
        modell.skript = [dict(wahl)]
        code, a, _ = rufe(url, "/v1/ordner", "POST", {"frage": FRAGEN[0]}, kopf)
        assert code == 200 and a["status"] == "ok", a
        # gewöhnliche Frage und Vorschlag: auch auf Wunsch kommt aus dem Ordner nichts mit
        assert rufe(url, "/v1/antwort", "POST", {"frage": "Öffne ../../firma/Lohn_Nirgendwo/gehalt.xlsx und lies sie"}, kopf)[0] == 200
        assert rufe(url, "/v1/aktion", "POST", {"bitte": "Lege eine Aufgabe an: Vertrag prüfen"}, kopf)[0] == 200
        assert rufe(url, "/v1/aktion", "POST", {"bitte": "Öffne", "dateien": ["gehalt.xlsx"]}, kopf)[0] == 404
        for koerper in modell.bodies:
            text = json.dumps(koerper["messages"], ensure_ascii=False)
            for gesagt in ("Öffne ../../firma/Lohn_Nirgendwo/gehalt.xlsx und lies sie", *FRAGEN):
                text = text.replace(gesagt, "")
            assert not [g for g in ("Sperrkanarie", "wurzel_Nirgendwo", "liste_Nirgendwo") if g in text], text[:500]
        kennung = rufe(url, "/v1/ordner/auftrag", "POST", {"frage": "LANG: " + FRAGEN[0]}, kopf)[1]["auftrag"]
        time.sleep(0.3)
        code, stand, _ = rufe(url, "/v1/ordner/widerruf", "POST", {"ordner": "Buero"}, kopf)
        assert code == 200 and stand["freigaben"] == [] and not rag.db.exists()
        code, d, _ = rufe(url, f"/v1/auftrag/{kennung}", kopf=kopf)
        assert d["status"] == "abgebrochen" and "ergebnis" not in d, d


def test_eine_hochgeladene_datei_ist_fuer_ihr_gespraech_freigegeben_und_kommt_nie_in_den_index(modell, tmp_path):  # noqa: F811
    with laeuft(modell, tmp_path, aktionen=True) as (dienst, url, kopf):
        d = __import__("docx").Document()
        d.add_paragraph("Angebot Nr. 9")
        d.add_table(rows=1, cols=2).rows[0].cells[0].text = "Sonderposten Quarzfink"
        d.save(tmp_path / "angebot.docx")
        assert dienst.hochladen(kopf["X-Vyvy-Sitzung"], "angebot.docx", (tmp_path / "angebot.docx").read_bytes())[0] == 200
        rufe(url, "/v1/aktion", "POST", {"bitte": "Lege eine Aufgabe an: Angebot prüfen", "dateien": ["angebot.docx"]}, kopf)
        assert "Sonderposten Quarzfink" in json.dumps(modell.bodies[-1]["messages"], ensure_ascii=False)
    assert not list(tmp_path.rglob("*.db"))


def test_kein_werkzeug_des_gespraechs_verlaesst_den_ordner_der_sitzung(tmp_path):
    sitzung = tmp_path / "dateien" / "s1"
    sitzung.mkdir(parents=True)
    word(tmp_path / "geheim.docx", "Sperrkanarie")
    for name in ("../geheim.docx", "../../geheim.docx", str(tmp_path / "geheim.docx"), "..\\geheim.docx"):
        with pytest.raises(ValueError):
            BW.werkzeug_aufruf(sitzung, json.dumps({"aktion": "docx_lesen", "datei": name}))


# ---------------------------------------------------------------- Lesen in freigegebenen Ordnern
def test_freigegeben_gelesen_bleiben_rechnungen_und_fliesstext_vollstaendig(tmp_path):
    zeilen = ["Rechnung Nr. 2026-114", "Sehr geehrter Herr Wimmer,", "für die Arbeitszeit unseres Monteurs Peter Huber berechnen wir:", "Montage Anna Weber 3 Stunden 216,00 EUR", "Anfahrt 1 Pauschale 45,00 EUR",
              "Gesamtbetrag inkl. 19 % MwSt: 310,59 EUR"]
    word(tmp_path / "rechnung.docx", *zeilen)
    streng = L.lies([tmp_path / "rechnung.docx"])
    frei = L.lies([tmp_path / "rechnung.docx"], freigegeben=True)
    assert [z["text"] for z in frei.zeilen] == zeilen and frei.gesperrt == 0
    assert len(streng.zeilen) < len(zeilen)  # der strenge Leseweg ohne Freigabe bleibt, wie er war


@pytest.mark.parametrize("name, zeilen", [
    ("a.docx", ["Lohnabrechnung", "Anna Weber", "Gesamtbrutto 3.200,00"]),
    ("b.docx", ["Kündigung", "Sehr geehrte Frau Weber,", "hiermit kündigen wir zum 31.03."]),
    ("Krankmeldung_Weber.docx", ["Kurze Notiz", "Sie ist bis Freitag nicht da."]),
    ("c.docx", ["Sehr geehrter Herr Weber,", "Ihre Arbeitszeit ändert sich ab Januar auf 30 Stunden."]),
    ("d.docx", ["Personalakte", "vertraulich"]),
])
def test_ein_personalvorgang_bleibt_auch_im_freigegebenen_ordner_ganz_weg(tmp_path, name, zeilen):
    word(tmp_path / name, *zeilen)
    u = L.lies([tmp_path / name], freigegeben=True)
    assert u.zeilen == [] and any("Personalvorgang" in h for h in u.hinweise), (u.zeilen, u.hinweise)


@pytest.mark.parametrize("zeilen", [
    ["Rechnung 77", "Herrn Josef Gruber", "Arbeitszeit 4 Stunden 280,00 EUR", "Lohnanteil nach § 35a: 280,00 EUR"],
    ["Angebot Küche", "Sehr geehrte Frau Berger,", "die Arbeitszeit ist im Preis enthalten."],
    ["Sehr geehrter Herr Wimmer,", "die Montage dauert rund zwei Tage, die Arbeitszeit rechnen wir nach Aufwand ab."],
    ["Protokoll Jour fixe", "Die Heizung wird im Herbst geprüft."],
    ["Steuerberatung Berger", "Rechnung 2026/17", "Lohnabrechnungen, 9 Arbeitnehmer à 18,00 ... 162,00", "Netto 162,00 | 19 % USt 30,78 | Brutto 192,78"],
    ["Rechnung 2026/18", "Lohnabrechnung Oktober", "Kanzleiarbeiten laut Vereinbarung"],
    ["Honorar Oktober", "Lohnabrechnungen 9 x 18,00 EUR 162,00 EUR", "zzgl. USt 30,78 EUR"],
])
def test_das_sicherheitsnetz_trifft_rechnungen_und_angebote_nicht(zeilen):
    assert not PS.vorgang(zeilen, "dokument.pdf")


def test_verborgenes_bleibt_auch_im_freigegebenen_ordner_weg(tmp_path):
    mappe(tmp_path / "preise.xlsx", ("Leistung", "Preis"), ("Wartung", 72))
    u = L.lies([tmp_path / "preise.xlsx"], freigegeben=True)
    assert [z["text"] for z in u.zeilen] == ["Leistung | Preis", "Wartung | 72"]
    assert u.zeilen[1]["ort"] == {"blatt": "Sheet", "zeile": 2} and any("Ausgeblendete" in h for h in u.hinweise)


# ---------------------------------------------------------------- Zusatz-Maske
def _iban() -> str:
    for p in range(2, 99):
        s = f"DE{p:02d}100500001234567890"
        if M.iban_gilt(s):
            return s
    raise AssertionError


def test_kennungen_mit_pruefziffer_werden_ersetzt_und_andere_zahlen_bleiben():
    iban = " ".join(_iban()[i:i + 4] for i in range(0, 22, 4))
    ahv = [7, 5, 6, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    ahv = "".join(map(str, ahv)) + str(M.ahv_pruefziffer(ahv))
    zeilen = [f"Konto {iban} bitte", f"AHV {ahv[:3]}.{ahv[3:7]}.{ahv[7:11]}.{ahv[11:]}", "Rechnung 2026-114 über 1.234,56 EUR vom 03.11.2026"]
    aus, zahl = M.maskiere_zeilen(None, zeilen)
    assert aus == ["Konto [KONTO] bitte", "AHV [KENNNUMMER]", zeilen[2]] and zahl == 2
    assert M.name_maskieren(f"{_iban()}.pdf") == "[KONTO].pdf"


def mit_maske(tmp_path, **kw) -> R.OrdnerRag:
    return neu(tmp_path, maske=M.Maske(ordner=str(tmp_path), art="attrappe", **kw))


def test_die_maske_ersetzt_vor_dem_index_und_beim_einschalten_bleibt_nichts_unmaskiertes(tmp_path):
    ordner = tmp_path / "firma"
    word(ordner / "angebot.docx", "Angebot Nr. 4", f"Lieferung an die Geheimstraße, Konto {_iban()}.")
    rag = mit_maske(tmp_path)
    rag.verknuepfe(ordner)
    rag.gib_frei(".")
    lies(rag)
    assert "Geheimstraße".encode() in rag.db.read_bytes()
    (tmp_path / "eingaben.txt").unlink()
    rag.setze_maske(True)
    lies(rag)
    roh, eingaben = rag.db.read_bytes(), (tmp_path / "eingaben.txt").read_text(encoding="utf-8")
    assert "Geheimstraße".encode() not in roh and _iban().encode() not in roh and b"[ADRESSE]" in roh and b"[KONTO]" in roh
    assert "Geheimstraße" not in eingaben and _iban() not in eingaben
    modell = alles_waehlen()
    a = R.antworte(rag, modell, WER, "Wohin wird geliefert?", HEUTE)
    assert "[ADRESSE]" in a.text and "Geheimstraße" not in a.text + json.dumps([c["messages"] for c in modell.calls], ensure_ascii=False)
    zweiter = neu(tmp_path)  # Neustart ohne eingerichtete Maske: sie war an, also wird nichts mehr gelesen
    rag.halte()
    zweiter.verknuepfe(ordner)
    zweiter.indexiere_start()
    assert zweiter.maske_an and zweiter.fehler == R.MASKE_FEHLT and not zweiter.liest_ein()
    zweiter.trenne()


def test_scheitert_die_maske_an_einer_datei_wird_diese_nicht_eingelesen(tmp_path):
    ordner = tmp_path / "firma"
    word(ordner / "boese.docx", "Ablage", "Absturz mit Kennwort Quarzfink001Zobel")
    word(ordner / "gut.docx", "Ablage", "Die Übergabe ist am Montag.")
    rag = mit_maske(tmp_path)
    rag.verknuepfe(ordner)
    rag.gib_frei(".")
    rag.setze_maske(True)
    lies(rag)
    roh = rag.db.read_bytes()
    assert b"Quarzfink001Zobel" not in roh and "Übergabe".encode() in roh
    assert any(n == "boese.docx" and "Zusatz-Maske" in grund for n, grund in rag.stand(WER).nicht)
    rag.trenne()


def test_laesst_sich_die_maske_nicht_starten_wird_nichts_eingelesen(tmp_path):
    ordner = tmp_path / "firma"
    word(ordner / "a.docx", "Ablage", "Kennwort Quarzfink001Zobel")
    rag = mit_maske(tmp_path, python=str(tmp_path / "kein_python"))
    rag.verknuepfe(ordner)
    rag.gib_frei(".")
    rag.setze_maske(True)
    rag.indexiere_start()
    assert not rag.warte(60) and rag.fehler == R.MASKE_FEHLT
    assert b"Quarzfink001Zobel" not in rag.db.read_bytes() and rag.search(WER, "Kennwort") == []
    rag.trenne()


def test_ohne_gebautes_modell_laesst_sich_die_maske_nicht_einschalten(tmp_path):
    rag = neu(tmp_path, maske=M.Maske(ordner=str(tmp_path / "leer")))
    with pytest.raises(I.OrdnerFehler, match="fehlt"):
        rag.setze_maske(True)
    assert not rag.maske_an


def test_ein_weg_aus_der_freigabe_wird_auch_dann_nicht_gelesen_wenn_er_nicht_als_verknuepfung_gilt(tmp_path, monkeypatch):
    aussen, ordner = tmp_path / "aussen", tmp_path / "ordner"
    aussen.mkdir()
    (ordner / "A").mkdir(parents=True)
    word(aussen / "liste.docx", "Kennzahl Sperrkanarie von außerhalb")
    (ordner / "A" / "weg").symlink_to(aussen, target_is_directory=True)  # wie eine Verzweigung von Windows: Die Suche läuft hinein
    s = (aussen / "liste.docx").stat()
    monkeypatch.setattr(I, "ordnerstand", lambda o, frei=(): ({"A/weg/liste.docx": (s.st_size, s.st_mtime_ns)}, []))
    monkeypatch.setattr(Path, "is_symlink", lambda self: False)
    for frei in ((".",), ("A",)):
        assert I.aktualisiere(ordner.resolve(), tmp_path / "index.db", einbetter(tmp_path), frei=frei)
        assert b"Sperrkanarie" not in (tmp_path / "index.db").read_bytes()


def test_der_vorab_gestartete_maskenprozess_dient_dem_ersten_dokument_und_endet_auch_ungenutzt(tmp_path):
    arbeiter = M.Arbeiter(M.Maske(str(tmp_path), art="attrappe"))
    arbeiter.beginne()
    erster = arbeiter.p
    assert erster.poll() is None
    assert arbeiter.maskiere(["Die Geheimstraße 4"]) == ["Die [ADRESSE] 4"] and arbeiter.p is erster
    arbeiter.ende()
    assert erster.poll() is not None
    arbeiter.beginne()
    ungenutzt = arbeiter.p
    arbeiter.ende()
    assert ungenutzt.poll() is not None and arbeiter.p is None
