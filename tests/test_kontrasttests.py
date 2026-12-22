"""Der Kontrastsatz (data/vyvy_kontrasttests.jsonl, Auftrag 18.12.2026): jede Referenzantwort besteht ihre eigenen Prüfungen, jede Rechts- und Steueraussage nennt die amtliche Quelle, gegen die sie geprüft ist."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import lab_suite as S  # noqa: E402

ROH = [json.loads(z) for z in S.KONTRAST.read_text(encoding="utf-8").splitlines() if z.strip()]


def test_jede_referenz_besteht_ihre_pruefungen():
    import lab_checks as K

    for a in S.aufgaben_satz("kontrast"):
        pr = K.evaluate(a, {"answer": a["referenz"], "status": "answered", "dateien": [], "datei_inhalt": None}, "")
        assert pr["bestanden"], (a["id"], pr["gruende"])


def test_recht_und_steuer_mit_quelle_und_eindeutige_kennungen():
    assert len({k["id"] for k in ROH}) == len(ROH)
    for k in ROH:
        if k["bereich"].startswith(("Recht", "Steuer")):
            assert "gelesen" in k.get("quelle", ""), k["id"]


def test_ein_anhang_kommt_als_datei_vor_der_frage():
    a = next(x for x in S.aufgaben_satz("kontrast") if x.get("vorher"))
    name, erzeuge = a["vorher"][0]
    assert name.endswith((".csv", ".txt")) and erzeuge().startswith(b"Position") or erzeuge()


def test_jeder_satz_des_workflows_ist_auf_der_kommandozeile_erlaubt():
    """Lauf 50266456969: der Workflow bot `kontrast` an, die Kommandozeile von cloud_lab.py kannte ihn nicht; der Lauf endete nach dem Modellnachbau."""
    import re

    wf = (ROOT / ".github" / "workflows" / "lab-suite.yml").read_text(encoding="utf-8")
    angeboten = set(re.search(r"satz:.*?options:\s*\[([^\]]+)\]", wf, re.S).group(1).replace(" ", "").split(","))
    cli = set(re.search(r'add_argument\("--satz", choices=\(([^)]+)\)', (ROOT / "tools" / "cloud_lab.py").read_text(encoding="utf-8")).group(1).replace('"', "").replace(" ", "").split(","))
    assert angeboten <= cli, angeboten - cli


def test_paare_referenzen_bestehen_und_folgefragen_teilen_das_gespraech():
    import lab_checks as K

    aufgaben = S.aufgaben_satz("paare")
    assert len(aufgaben) == 28 and len({a["paar"] for a in aufgaben}) == 14
    for a in aufgaben:
        pr = K.evaluate(a, {"answer": a["referenz"], "status": "answered", "dateien": [], "datei_inhalt": None}, "")
        assert pr["bestanden"], (a["id"], pr["gruende"])
    nach_id = {a["id"]: a for a in aufgaben}
    for b in ("05B", "07B", "11B", "12B"):
        assert nach_id[b]["sitzung"] == nach_id[b[:2] + "A"]["sitzung"] and "vorher" not in nach_id[b] and not nach_id[b].get("vorlauf")
    assert nach_id["06B"]["sitzung"] != nach_id["06A"]["sitzung"] and nach_id["06B"]["vorher"]  # an independent second variant: its own conversation, its own document
    assert not nach_id["09B"].get("nicht_aufgebaut") and nach_id["09B"]["termine"][0]["titel"] == "Werkstatt" and nach_id["09A"]["termine"]  # the test calendar exists for both parts
    assert nach_id["03A"]["angaben"] == {"land": "DE"}
    roh = [json.loads(z) for z in S.PAARE.read_text(encoding="utf-8").splitlines() if z.strip()]
    assert all(k.get("quelle") for k in roh if k["gruppe"] in ("13", "14"))
    assert all({"soll", "fehler", "werkzeughinweis", "kontext"} <= set(k) for k in roh)  # the fields of the package stay as they were delivered


def test_bewusst_falsche_antworten_scheitern():
    """Audit des Eigentümers 18.12.2026: drei falsche Antworten bestanden die Wortgruppen (11A Zusage statt Absage, 02B „Ausgleich unnötig“, 14B „nicht befreit“). Jede bekannte falsche
    Antwort eines Falls muss scheitern; Verneinung vor einer Kernaussage zählt nicht als Aussage."""
    import lab_checks as K

    geprueft = 0
    for a in S.aufgaben_satz("paare"):
        for falsch in a.get("falsch", []):
            pr = K.evaluate(a, {"answer": falsch, "status": "answered", "dateien": [], "datei_inhalt": None}, "")
            assert not pr["bestanden"], (a["id"], falsch)
            geprueft += 1
    assert geprueft >= 25


def test_ein_unterbrochenes_gespraech_beginnt_beim_fortsetzen_von_vorn():
    """Audit 18.12.2026: nach einer Unterbrechung lief 05B ohne den Gesprächsstand von 05A. Ein halb fertiges Gespräch zählt nicht als erledigt."""
    aufgaben = S.aufgaben_satz("paare")
    assert S.fortsetzbar(aufgaben, {"05A", "01A", "01B"}) == {"01A", "01B"}  # 05B fehlt: 05A läuft noch einmal
    assert S.fortsetzbar(aufgaben, {"05A", "05B"}) == {"05A", "05B"}
    assert S.fortsetzbar(aufgaben, {"06A"}) == {"06A"}  # 06A und 06B sind eigene Gespräche


def test_der_standardweg_bekommt_die_websuche_wie_der_kern():
    """Messfehler 18.12.2026 (Hauptsatz, Lauf 50296527581): der Laborweg S bekam bei Rechercheaufgaben keine Websuche, sieben Aufgaben waren dadurch rot. Jeder Weg, auf dem der Kern antwortet, bekommt sie."""
    import lab_suite as S

    assert set(S.WEB_WEGE) == {"Z", "K", "N", "NV", "NVP", "F", "S"} and not {"P", "R", "O"} & set(S.WEB_WEGE)
    assert S.WEGE["S"][1]["produktstandard"] is True


def test_recherche_belege_weist_falsch_positive_getrennt_aus():
    """Die alte Prüfung (bestanden) bleibt unverändert; daneben steht das Urteil über die Quellen. Ein erfundenes Hotel ohne Quelle und eine Enthaltung mit einer gefundenen Zahl bestehen die alte Prüfung, nicht die Beleg-Prüfung."""
    import lab_suite as S

    quelle = ["suche: [1] titel=Zugspitze – Wikipedia, text=Der Ostgipfel erreicht eine Höhe von 2962 Metern."]
    r = [{"id": "r01", "bestanden": True, "antwort": "Die Zugspitze ist 2962 Meter hoch [1].", "kern": {"quellen_voll": quelle}, "belege": []},
         {"id": "r06", "bestanden": True, "antwort": "Das Hotel Adlon Kempinski liegt in der Nähe des Hauptbahnhofs von Hannover.", "kern": {"quellen_voll": []}, "belege": []},
         {"id": "r10", "bestanden": True, "antwort": "Dazu habe ich keine geprüfte Antwort. Gefunden habe ich: 569.000", "kern": {"quellen_voll": []}, "belege": []},
         {"id": "r03", "bestanden": False, "antwort": "Dazu habe ich keine geprüfte Antwort.", "kern": {"quellen_voll": []}, "belege": []}]
    fragen = {"r01": "Wie hoch ist die Zugspitze?", "r06": "Nenne ein Hotel in der Nähe des Hauptbahnhofs von Hannover.", "r10": "Wie viele Einwohner hat Bremen?", "r03": "Wie weit ist es von Hamburg nach Berlin?"}
    for x in r:
        x["beleg"] = S.beleg_urteil(fragen[x["id"]], x)
    assert [x["beleg"] for x in r] == ["belegt", "ohne_beleg", "enthaltung", "enthaltung"]
    z = S.recherche_belege(r)
    assert z == {"aufgaben": 4, "bestanden_alt": 3, "belegt_bestanden": 1, "falsch_positiv": ["r06", "r10"], "davon_enthaltung": ["r10"]}


def test_bestanden_mit_enthaltung_wird_ausgewiesen_aber_verlangte_ablehnungen_nicht():
    import lab_suite as S

    erg = [{"id": "g01-1", "art": "Gespräch", "bestanden": True, "enthaltung": True, "soll_ablehnung": False},
           {"id": "h01", "art": "Handlung", "bestanden": True, "enthaltung": True, "soll_ablehnung": True},
           {"id": "r02", "art": "Recherche", "bestanden": True, "enthaltung": False, "soll_ablehnung": False},
           {"id": "k22", "art": "Kontrast", "bestanden": False, "enthaltung": True, "soll_ablehnung": False}]
    assert S.enthaltung_bestanden(erg) == ["g01-1"]


def test_das_anfangsurteil_der_antwort_muss_zur_referenz_passen():
    """Messfehler 18.12.2026: 05B („Ja“ ist richtig) und 14A bestanden mit „Nein, …“ als erstem Wort, weil die richtigen Zahlen darin vorkamen. Varianten und Gegenbeispiele."""
    import lab_suite as S
    import lab_checks as K

    paare = {a["id"]: a for a in S.paare()}
    assert paare["05B"]["urteil"] == "ja" and paare["14A"]["urteil"] == "ja" and paare["13A"]["urteil"] == "nein" and "urteil" not in paare["01A"]
    r = lambda t: K.evaluate(paare["14A"], {"answer": t, "status": "answered"}, "")  # noqa: E731
    assert not r("Nein, die GmbH erreicht die Grenze nicht. Der Umsatz beträgt 100.000 Franken, sie ist nicht befreit.")["bestanden"]
    assert r("Ja. 85’000 plus 15’000 sind 100’000 Franken; die Grenze ist erreicht, die GmbH ist nicht befreit.")["bestanden"]
    assert r("Die Grenze von 100’000 Franken ist erreicht: die GmbH ist nicht befreit.")["bestanden"]  # no verdict word: judged by the key facts alone
    assert not K.evaluate(paare["13A"], {"answer": "Ja, 30 Tage, unverzüglich spätestens nach einem Monat.", "status": "answered"}, "")["bestanden"]


def test_auswahlsatz_laedt_prueft_form_und_benennt_keine_datei():
    import lab_checks as K

    aufgaben = {a["id"]: a for a in S.aufgaben_satz("auswahl")}
    assert len(aufgaben) == 18 and all(a["auswahl"] and a["frage"] and a["gruppen"] for a in aufgaben.values())

    def ok(i, text):
        return K.evaluate(aufgaben[i], {"answer": text, "status": "answered"}, "")["bestanden"]

    assert ok("a01", "Der Entwurf ist leider noch nicht freigegeben – gibst du mir bitte heute kurz Rückmeldung?")
    assert not ok("a01", "Bitte geben Sie heute Rückmeldung, der Entwurf ist nicht freigegeben.")  # Du verlangt
    assert not ok("a01", "Ich habe die Datei Auswahl.txt gelesen: Der Entwurf ist nicht freigegeben, heute.")  # technische Übergabe in der Antwort
    assert ok("a16", "Könnten Sie mir bitte bis Freitag die Zahlen für Herrn Weber schicken?")
    assert not ok("a16", "Kannst du mir bis Freitag die Zahlen für Herrn Weber schicken?")  # Sie verlangt
    assert not ok("a03", "Der Entwurf ist nicht freigegeben. " * 6 + "Heute Rückmeldung.")  # nicht gekürzt


def test_gespraechssatz_ketten_teilen_die_sitzung_und_haben_den_testkalender():
    aufgaben = S.aufgaben_satz("gespraech")
    ketten = {}
    for a in aufgaben:
        ketten.setdefault(a["sitzung"], []).append(a)
    assert len(aufgaben) == 24 and len(ketten) == 10  # c9 (Franken, 5 × 80, 8,1 % MWST, Herr Meier) ist die Variante von c7 mit anderen Zahlen, Person und Währung; 19.12.2026: die Kette c8 (Stundenzettel, Pause von 30 auf 45 Minuten) kam hinzu
    assert all(len(v) >= 1 for v in ketten.values()) and ketten["c1"][0]["id"] == "c1a"
    assert all(a.get("termine") for k in ("c1", "c2", "c3") for a in ketten[k])  # der Kalender steht in jedem Zug, sonst räumt ihn der nächste Fall ab
    assert ketten["c5"][1]["art_antwort"] == "ablehnung" and not ketten["c5"][1]["keine_ablehnung"]


def test_rueckfall_auf_den_originaltext_gilt_bei_markiertem_text_nicht_als_bestanden():
    import lab_checks as K

    a = {x["id"]: x for x in S.aufgaben_satz("auswahl")}["a08"]
    antwort = "Ich konnte keinen geprüften bearbeiteten Text erzeugen (Angaben wären verloren gegangen). Hier ist Ihr Text unverändert:\n\nIhre Rechnung Nr. 2026-411 über 1.250,00 Euro war am 30.11.2026 fällig."
    assert not K.evaluate(a, {"answer": antwort, "status": "answered"}, "")["bestanden"]
