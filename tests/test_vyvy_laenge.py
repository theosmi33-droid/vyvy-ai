"""Zu lang, in beide Richtungen (vyvy_core/llm.py, router.kern, dienst.py): Endet die Antwort des Modells an der Längengrenze, gilt sie nie als fertig. Passt die Eingabe nicht in das Fenster des Modells, sagt der Dienst
das und einen Ausweg, statt zum Wiederholen aufzufordern. Nachweisstand: Attrappe für das Modell; die Fehlermeldung ist die von llama-server."""

import json
import re
import threading
import urllib.error

import pytest

from tests.test_vyvy_auftrag import auftrag, warte_auf
from tests.test_vyvy_dienst import Modell, rufe, sitzung, starte
from vyvy_core import dienst as D
from vyvy_core import llm

KOPF = D.SITZUNG_KOPF
BRIEF = "Schreibe einen Brief an das Team über gute Ablage."
HALB = "Sehr geehrte Damen und Herren,\n\neine gute Ablage spart Zeit, weil jede Unterlage ihren festen"
GANZ = "Sehr geehrte Damen und Herren,\n\neine gute Ablage spart Zeit, weil jede Unterlage ihren festen Platz hat.\n\nMit freundlichen Grüßen\n[Ihr Name]"
ZU_LANG = {"error": {"code": 400, "message": "request (9000 tokens) exceeds the available context size (8192 tokens), try increasing it", "type": "exceed_context_size_error", "n_prompt_tokens": 9000, "n_ctx": 8192}}
ANDERER_400 = {"error": {"code": 400, "message": "Failed to parse messages", "type": "invalid_request_error"}}
AUSFALL = {"error": {"code": 500, "message": "internal", "type": "server_error"}}
FACHWORT = re.compile(r"(?i)token|kontext|context|\bapi\b|http|fenster|finish")
WEGE = pytest.mark.parametrize("weg", ["antwort", "auftrag"])


def halb(text=HALB):
    return {"role": "assistant", "content": text, "finish_reason": "length"}


def ganz(text=GANZ):
    return {"role": "assistant", "content": text}


def ruft(name, args):
    return {"role": "assistant", "content": None, "finish_reason": "tool_calls", "tool_calls": [{"id": "x", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


@pytest.fixture()
def modell():
    m = Modell()
    yield m
    m.schliessen()


@pytest.fixture()
def dienst(modell, tmp_path):
    d, httpd, url = starte(modell, tmp_path, nativ=True, rate_je_minute=6000, stoss=100)
    yield d, url
    d.beenden()
    httpd.shutdown()
    httpd.server_close()


def frage(url, s, weg, text, auswahl=""):
    """Beide Wege in einer Form: (HTTP-Code, Antwort oder Fehler)."""
    if weg == "antwort":
        return rufe(url, "/v1/antwort", "POST", {"frage": text, "auswahl": auswahl}, {KOPF: s})[:2]
    _, doc, _ = rufe(url, "/v1/auftrag", "POST", {"frage": text, "auswahl": auswahl}, {KOPF: s})
    erg = warte_auf(url, s, doc["auftrag"])
    return (200, {**erg["ergebnis"], "meldung": erg["text"]}) if erg["status"] == "fertig" else (erg["code"], erg)


def dateien(d, s):
    ordner = d.daten / "dateien" / s
    return sorted(p.name for p in ordner.iterdir()) if ordner.is_dir() else []


def unvollstaendig(code, doc):
    assert code == 200 and doc["status"] != "answered" and doc["abgeschnitten"] is True, (code, doc)
    [hinweis] = doc["hinweise"]
    assert "unvollständig" in hinweis and "kürzere" in hinweis and "Teile" in hinweis and "\n" not in hinweis and not FACHWORT.search(hinweis), hinweis


# ---- Die Antwort endet an der Längengrenze ----
@WEGE
def test_eine_abgeschnittene_antwort_gilt_nie_als_fertig(dienst, modell, weg):
    _, url = dienst
    modell.skript = [halb()] * 3
    code, doc = frage(url, sitzung(url), weg, BRIEF)
    unvollstaendig(code, doc)
    assert doc["text"].startswith("Sehr geehrte Damen und Herren") and "Fertig" not in doc.get("meldung", ""), "der Text bleibt sichtbar, aber nicht als fertig"


@WEGE
def test_eine_vollstaendige_antwort_traegt_keinen_hinweis(dienst, modell, weg):
    _, url = dienst
    modell.skript = [ganz()] * 3
    code, doc = frage(url, sitzung(url), weg, BRIEF)
    assert code == 200 and doc["status"] == "answered" and doc["abgeschnitten"] is False and doc["hinweise"] == [] and doc.get("meldung", "Fertig.") == "Fertig."


def test_nur_der_aufruf_der_gezeigten_antwort_zaehlt(dienst, modell):
    _, url = dienst
    modell.skript = [halb(""), ganz("Die Hauptstadt von Frankreich ist Paris.")]
    code, doc = frage(url, sitzung(url), "antwort", "Wie heißt die Hauptstadt von Frankreich?")
    assert code == 200 and doc["status"] == "answered" and doc["abgeschnitten"] is False and doc["hinweise"] == [] and modell.skript == [], doc
    modell.skript = [ruft("rechne", {"name": "r", "ausdruck": "12*35"}), halb("12 mal 35 sind 420, denn")]
    code, doc = frage(url, sitzung(url), "antwort", "Was ist 12 mal 35?")
    unvollstaendig(code, doc)
    assert modell.skript == [] and len(modell.bodies) == 4, "kein zusätzlicher Modellaufruf"


def test_auch_ein_abgeschnittener_schritt_ohne_brauchbaren_text_nennt_den_grund(modell, tmp_path):
    """Weg S: Der halbe JSON-Schritt ist unlesbar, es bleibt „keine geprüfte Antwort“; ohne den Hinweis fehlte die Ursache."""
    d, httpd, url = starte(modell, tmp_path)
    try:
        modell.skript = [halb('{"aktion": "antwort", "args": [], "art": "wissen", "text": "Eine gute Ablage')]
        code, doc = frage(url, sitzung(url), "antwort", BRIEF)
        unvollstaendig(code, doc)
        assert "{" not in doc["text"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_eine_zu_lange_bearbeitung_des_markierten_textes_nennt_den_grund(dienst, modell):
    """Der Weg für markierte Texte verwirft die halbe Fassung und zeigt das Original; vorher nannte er dafür nur verlorene Zahlen und Namen als Grund."""
    _, url = dienst
    text = "Die Ablage im Büro ist nach Jahren geordnet. " * 20
    modell.skript = [halb("Die Ablage ist nach")] * 2
    code, doc = frage(url, sitzung(url), "antwort", "Formuliere den Text höflicher.", text)
    assert code == 200 and doc["status"] == "fallback" and text.strip() in doc["text"] and modell.skript == [], doc
    assert doc["abgeschnitten"] is False and len(doc["hinweise"]) == 1 and "Abschnitt" in doc["hinweise"][0] and not FACHWORT.search(doc["hinweise"][0])


# ---- Keine Datei aus einer halben Antwort ----
def test_aus_einer_abgeschnittenen_antwort_entsteht_keine_datei(dienst, modell):
    d, url = dienst
    s = sitzung(url)
    modell.skript = [halb()] * 3
    code, doc = frage(url, s, "antwort", BRIEF[:-1] + " als Word-Datei.")
    unvollstaendig(code, doc)
    assert doc["dateien"] == [] and dateien(d, s) == [] and "Datei konnte ich nicht anlegen" in doc["text"] and "unvollständig" in doc["text"], doc
    modell.skript = [halb()] * 3
    unvollstaendig(*frage(url, s, "antwort", BRIEF))
    aufrufe = len(modell.bodies)
    code, doc = frage(url, s, "antwort", "Mach daraus bitte eine Word-Datei.")
    unvollstaendig(code, doc)
    assert doc["dateien"] == [] and dateien(d, s) == [] and len(modell.bodies) == aufrufe, "auch die spätere Umwandlung, ohne Modell, schreibt den halben Brief nicht"
    modell.skript = [ganz()] * 3
    code, doc = frage(url, s, "antwort", BRIEF[:-1] + " als Word-Datei.")
    assert code == 200 and doc["status"] == "answered" and doc["hinweise"] == [] and [x["name"] for x in doc["dateien"]] == dateien(d, s) != [], doc


def test_ein_langer_brief_kommt_auch_nachtraeglich_ganz_in_die_word_datei(dienst, modell):
    """Das Gespräch merkte sich je Antwort nur 800 Zeichen; die Umwandlung schrieb diesen Anfang ohne ein Wort als ganzen Brief in die Datei. Das Modell liest von einer früheren Antwort weiter nur 800 Zeichen."""
    d, url = dienst
    s = sitzung(url)
    lang = GANZ.replace("\n\nMit", "".join(f"\n\nJeder Ordner trägt außen ein Schild, das den Inhalt nennt, und innen ein Blatt mit dem Stand {w}." for w in ("der Rechnungen", "der Verträge", "der Briefe", "der Angebote", "der Lieferscheine", "der Mahnungen", "der Belege", "der Quittungen")) + "\n\nMit")
    modell.skript = [ganz(lang)] * 3
    code, doc = frage(url, s, "antwort", BRIEF)
    assert code == 200 and doc["status"] == "answered" and "Mit freundlichen Grüßen" in doc["text"] and len(doc["text"]) > 800, doc
    code, doc = frage(url, s, "antwort", "Mach daraus bitte eine Word-Datei.")
    assert code == 200 and doc["status"] == "answered" and not doc["abgeschnitten"] and len(doc["dateien"]) == 1, doc
    import docx

    geschrieben = "\n".join(p.text for p in docx.Document(str(next(p for p in (d.daten / "dateien").rglob("*.docx")))).paragraphs)
    assert "Stand der Mahnungen" in geschrieben and "Mit freundlichen Grüßen" in geschrieben, geschrieben[-200:]
    modell.skript = [ganz("Gern, das geht auch am Freitag.")] * 3
    frage(url, s, "antwort", "Passt der Termin auch am Freitag?")
    assert max(len(m["content"]) for m in modell.bodies[-1]["messages"] if m["role"] == "assistant") <= 800


# ---- Die Eingabe passt nicht in das Fenster des Modells ----
@pytest.mark.parametrize("abbrechbar", [False, True])
def test_der_client_erkennt_die_zu_lange_eingabe_auf_beiden_wegen(modell, abbrechbar):
    server, kw = llm.LlamaServer(modell.url, timeout=10), {"abbruch": threading.Event()} if abbrechbar else {}
    modell.skript = [ZU_LANG, ANDERER_400, ganz("gut")]
    with pytest.raises(llm.EingabeZuLang):
        server.complete([{"role": "user", "content": "x"}], **kw)
    with pytest.raises(urllib.error.HTTPError) as e:
        server.complete([{"role": "user", "content": "x"}], **kw)
    assert e.value.code == 400 and not isinstance(e.value, llm.EingabeZuLang)
    assert server.complete([{"role": "user", "content": "x"}], **kw).text == "gut"
    assert issubclass(llm.EingabeZuLang, OSError) and not issubclass(llm.EingabeZuLang, ValueError), "der Kern fängt OSError als Ausfall; ein ValueError hielte er für einen unlesbaren Schritt"


def zu_lang(code, doc, *worte):
    assert code == 413 and doc["grund"] == "zu_lang" and "wiederholen_in_s" not in doc, (code, doc)
    satz = doc["fehler"]
    assert "zu lang" in satz and all(w in satz for w in worte) and "\n" not in satz and satz.endswith(".") and not FACHWORT.search(satz), satz
    assert not re.search(r"(?i)noch einmal|erneut|später|antwortet gerade nicht", satz), "Wiederholen hilft nie"


@WEGE
def test_ein_zu_langer_text_bekommt_ursache_und_ausweg(dienst, modell, weg):
    _, url = dienst
    s = sitzung(url)
    modell.skript = [ZU_LANG]
    zu_lang(*frage(url, s, weg, "Was steht hier über Fristen? " + "Die Ablage ist nach Jahren geordnet. " * 90), "Ihr Text", "kürzen", "Teile")
    modell.skript = [ZU_LANG]
    zu_lang(*frage(url, s, weg, "Welche Regel gilt hier für Verträge?", "Die Ablage ist nach Jahren geordnet. " * 500), "Ihr Text", "kürzen", "Teile")
    modell.skript = [ZU_LANG]
    zu_lang(*frage(url, s, weg, "Formuliere den Text höflicher.", "Die Ablage ist nach Jahren geordnet. " * 500), "Ihr Text", "kürzen", "Teile")
    assert modell.skript == [] and frage(url, s, weg, "Hallo")[0] == 200, "das Gespräch geht danach weiter"


@WEGE
def test_eine_zu_lange_datei_wird_als_ursache_genannt(dienst, modell, weg):
    from docx import Document

    d, url = dienst
    s = sitzung(url)
    ordner = d.daten / "dateien" / s
    ordner.mkdir(parents=True)
    doc = Document()
    for _ in range(120):
        doc.add_paragraph("Die Ablage im Büro ist nach Jahren geordnet.")
    doc.save(ordner / "handbuch.docx")
    modell.skript = [ruft("buerodatei", {"auftrag": json.dumps({"aktion": "docx_lesen", "datei": "handbuch.docx"})}), ZU_LANG]
    zu_lang(*frage(url, s, weg, "Was steht in der Datei handbuch.docx?"), "Datei", "teilen", "gezielter")
    assert modell.skript == []


@WEGE
def test_ein_zu_langes_gespraech_verweist_auf_ein_neues(dienst, modell, weg):
    _, url = dienst
    s = sitzung(url)
    for i in range(3):
        modell.skript = [ganz("Die Ablage ist nach Jahren geordnet. " * 30)] * 3
        assert frage(url, s, weg, "Wie ordnen wir die Ablage im Büro am besten?")[0] == 200
    modell.skript = [ZU_LANG]
    zu_lang(*frage(url, s, weg, "Und die Verträge?"), "Gespräch", "„Neues Gespräch“")


@WEGE
@pytest.mark.parametrize("fehler", [ANDERER_400, AUSFALL], ids=["anderer_400", "ausfall"])
def test_andere_fehler_des_modellservers_behalten_ihre_meldung(dienst, modell, weg, fehler):
    _, url = dienst
    modell.skript = [fehler]
    code, doc = frage(url, sitzung(url), weg, "Wie heißt die Hauptstadt von Frankreich?")
    assert code == 503 and "antwortet gerade nicht" in doc["fehler"] and "noch einmal versuchen" in doc["fehler"] and "grund" not in doc, doc


@pytest.mark.parametrize("fehler", [ZU_LANG, AUSFALL, ganz('{"aktion": "buerodatei", "args": {}} und weiter')], ids=["zu_lang", "ausfall", "werkzeugtext"])
def test_ein_gescheiterter_zug_verlaengert_das_gemerkte_gespraech_nicht(dienst, modell, fehler):
    _, url = dienst
    s = sitzung(url)
    modell.skript = [ganz("Die Hauptstadt von Frankreich ist Paris.")]
    assert frage(url, s, "antwort", "Wie heißt die Hauptstadt von Frankreich?")[0] == 200
    modell.skript = [fehler] * 3
    assert frage(url, s, "antwort", "KANARI: Wie ordnen wir die Ablage?")[0] in (413, 502, 503)
    modell.skript = [ganz("Die Hauptstadt von Italien ist Rom.")]
    assert frage(url, s, "antwort", "Und die von Italien?")[0] == 200
    verlauf = [m["content"] for m in modell.bodies[-1]["messages"][1:]]
    assert len(verlauf) == 3 and "Frankreich" in verlauf[0] and "Paris" in verlauf[1] and "Italien" in verlauf[2] and "KANARI" not in json.dumps(verlauf), verlauf


# ---- Oberfläche (statisch) ----
def test_die_seite_zeigt_jeden_hinweis_unter_der_antwort_und_den_fehlertext_wie_andere_fehler():
    seite = D.SEITE.read_text(encoding="utf-8")
    antwort = seite.split('d.status === "fehler")', 1)[1].split("await dateiliste()", 2)
    assert 'eintrag("fehler", d.fehler' in antwort[0], "die Meldung steht dort, wo andere Fehler stehen"
    assert "for (const h of e.hinweise || [])" in antwort[1] and '"Hinweis: " + h' in antwort[1], "das Wort steht davor, nicht nur eine Farbe"
    assert re.search(r"#verlauf p\.beachten \{[^}]*var\(--", seite)


# ---- Hinweise zu den Dateien, die für die Frage gelesen wurden ----
def test_was_in_einer_gelesenen_datei_verborgen_ist_steht_als_hinweis_unter_der_antwort(dienst, modell):
    from docx import Document

    d, url = dienst
    s = sitzung(url)
    ordner = d.daten / "dateien" / s
    ordner.mkdir(parents=True)
    doc = Document()
    doc.add_paragraph("Die Lieferung kommt am Freitag.")
    doc.add_paragraph().add_run("Interne Marge 12 Prozent.").font.hidden = True
    doc.save(ordner / "lieferung.docx")
    lesen = ruft("buerodatei", {"auftrag": json.dumps({"aktion": "docx_lesen", "datei": "lieferung.docx"})})
    modell.skript = [lesen, ganz("Die Lieferung kommt laut Datei am Freitag.")]
    code, doc = frage(url, s, "antwort", "Was steht in der Datei lieferung.docx zur Lieferung?")
    assert code == 200 and len(doc["hinweise"]) == 1 and "lieferung.docx" in doc["hinweise"][0] and "nicht zu sehen" in doc["hinweise"][0] and "Marge" not in doc["hinweise"][0], doc
    modell.skript = [ganz("Gern.")] * 3
    assert frage(url, s, "antwort", "Danke, das reicht mir so.")[1]["hinweise"] == [], "der Hinweis gehört zu der Frage, für die gelesen wurde"
    code, erg, _ = rufe(url, "/v1/buero", "POST", {"aktion": "docx_lesen", "datei": "lieferung.docx"}, {KOPF: s})
    assert code == 200 and len(erg["hinweise"]) == 1, erg
