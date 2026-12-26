"""Die drei Schutzschichten (vyvy_core/schutz.py): Beleg-Sperre, Bedingungs-Check, Pflicht-Warnhinweis. Erfundene Unterlagen; das Modell ist eine Attrappe, ob es damit richtig antwortet, misst dieser Test nicht."""

import json

import pytest

from tests.test_vyvy_gespraechsdateien import dienst, frage, hoch, pdf  # noqa: F401 (dienst ist ein fixture)
from tests.test_vyvy_dienst import sitzung
from vyvy_core import schutz as S

POLICE = "[Seite 1] Versicherungsschein\nVersichert sind Glasbruch und Leitungswasser im Büro.\nElementarschäden sind nicht versichert.\nDie Auszahlung erfolgt erst nach Freigabe durch den Gutachter.\nJahresbeitrag 480,00 Euro."
TEXTE = {"police.pdf": POLICE}
POLICE_PDF = pdf("Versicherungsschein", "Versichert sind Glasbruch und Leitungswasser im Büro.", "Elementarschäden sind nicht versichert.", "Die Auszahlung erfolgt erst nach Freigabe durch den Gutachter.", "Jahresbeitrag 480,00 Euro.")


def test_neben_einer_verneinung_faellt_was_die_datei_nicht_traegt():
    antwort = "Eine Selbstbeteiligung ist im Dokument nicht genannt. In der Regel beträgt sie 250,00 Euro. Der Jahresbeitrag beträgt 480,00 Euro."
    text, weg = S.sperre(antwort, POLICE)
    assert weg == 1 and "250" not in text and "nicht genannt" in text and "480,00" in text


def test_ohne_verneinung_wird_nichts_gestrichen():
    antwort = "Die Selbstbeteiligung beträgt 250,00 Euro."
    assert S.sperre(antwort, POLICE) == (antwort, 0)
    assert S.warnung("Wie hoch ist die Selbstbeteiligung?", antwort, TEXTE, POLICE).startswith(S.WARNUNG), "aber nie ohne Hinweis"


def test_eine_zusammenfassung_ohne_den_ausschluss_bekommt_ihn_woertlich_darunter():
    fehlt = S.fehlende_bedingungen("Fass mir den Versicherungsschein zusammen.", "Versichert sind Glasbruch und Leitungswasser, der Jahresbeitrag beträgt 480,00 Euro.", TEXTE)
    assert fehlt == ["Elementarschäden sind nicht versichert.", "Die Auszahlung erfolgt erst nach Freigabe durch den Gutachter."]


def test_das_thema_ohne_die_einschraenkung_gilt_als_ausgelassen():
    fehlt = S.fehlende_bedingungen("Fass das zusammen.", "Elementarschäden sind versichert. Die Auszahlung erfolgt erst nach Freigabe durch den Gutachter.", TEXTE)
    assert fehlt == ["Elementarschäden sind nicht versichert."]


def test_ein_umbrochener_satz_bleibt_ganz_und_die_genannte_auflage_fehlt_nicht():
    texte = {"bescheid.pdf": "[Seite 1] Die Anlage wird genehmigt.\nDer Gastgarten darf nur von 08:00 bis 22:00 Uhr betrieben werden. Musik im\nFreien ist nicht zulässig."}
    assert S.fehlende_bedingungen("Fass das zusammen.", "Betrieb des Gastgartens nur von 08:00 bis 22:00 Uhr.", texte) == ["Musik im Freien ist nicht zulässig."]


def test_der_bedingungs_check_gilt_nur_zusammenfassungen():
    assert S.fehlende_bedingungen("Wie hoch ist der Jahresbeitrag?", "480,00 Euro.", TEXTE) == []


@pytest.mark.parametrize("text, ueberblick", [("Fass mir das zusammen.", True), ("was müssen wir laut dem bescheid alles machen und bis wann?", True), ("Worauf muss ich achten?", True),
                                              ("Was müssen wir da überweisen, wenn wir das Skonto mitnehmen?", False), ("Und was kostet uns das alles?", False)])
def test_welche_fragen_als_ueberblick_gelten(text, ueberblick):
    assert bool(S._ZUSAMMENFASSUNG.search(text)) is ueberblick


def test_eine_getragene_auskunft_bleibt_ohne_hinweis():
    assert S.warnung("Wie hoch ist der Jahresbeitrag?", "Der Jahresbeitrag beträgt 480,00 Euro.", TEXTE, POLICE) == ""


def test_ohne_neu_gelesene_datei_und_bei_gekuerzter_datei_steht_der_hinweis():
    assert "keine Datei neu gelesen" in S.warnung("Wie hoch ist der Beitrag?", "480,00 Euro.", {}, "")
    assert "nur zum Teil" in S.warnung("Wie hoch ist der Beitrag?", "480,00 Euro.", {"a.pdf": POLICE + "\n[gekürzt]"}, POLICE)


def test_eine_verneinung_trotz_stellen_zum_thema_ist_nicht_sicher():
    assert "nicht sicher" in S.warnung("Ist die Auszahlung an eine Freigabe durch den Gutachter gebunden?", "Das steht nicht im Dokument.", TEXTE, POLICE)


def test_ein_datum_mit_ordnungszahl_wird_nie_zerteilt():
    antwort = "Der Urlaubsstand ist nicht vermerkt. Die Kündigung gilt zum 15. Jänner 2027."
    text, _ = S.sperre(antwort, POLICE)
    assert "15. Jänner 2027" in text or "15." not in text


def test_eine_verneinung_weiter_hinten_und_eine_zusammenfassung_werden_nie_gekuerzt():
    spaet = "Versichert ist Glasbruch. Der Beitrag ist fällig. Die Selbstbeteiligung ist nicht genannt. Der Gutachter kommt am Freitag."
    assert S.sperre(spaet, POLICE) == (spaet, 0)
    kurz = "Die Selbstbeteiligung ist nicht genannt. Der Gutachter kommt am Freitag."
    assert S.sperre(kurz, POLICE, "Fass das zusammen.") == (kurz, 0)


def test_hinweise_und_ablehnungen_des_programms_bleiben_stehen():
    antwort = "Dazu habe ich keine geprüfte Antwort. Bitte prüfen Sie es, bevor Sie den Text verwenden."
    assert S.sperre(antwort, POLICE) == (antwort, 0)


def test_wo_etwas_steht_ist_keine_unbelegte_aussage():
    antwort = "Der Jahresbeitrag beträgt 480,00 Euro. Diese Angaben stehen auf Seite 1 der Datei „police.pdf“."
    assert S.warnung("Wie hoch ist der Jahresbeitrag?", antwort, TEXTE, POLICE) == ""


def test_eine_ableitung_wird_nicht_gestrichen_aber_gemeldet():
    quelle = "Der Vorschlag zur Kernzeit wurde mit 4 zu 1 Stimmen angenommen."
    antwort = "Wer dagegen war, ist nicht genannt. Bei der Kernzeit stimmte eine Person dagegen, vier Personen dafür."
    assert S.sperre(antwort, quelle) == (antwort, 0)
    assert "nicht belegen" in S.warnung("Wer war dagegen?", antwort, {"protokoll.txt": quelle}, quelle)


# ---------------------------------------------------------------- im Dienst
def test_die_zusammenfassung_im_dienst_traegt_bedingungen_und_hinweis(dienst):  # noqa: F811
    _, m, url = dienst
    s = sitzung(url)
    hoch(url, s, "police.pdf", POLICE_PDF)
    m.skript = [{"content": "Versichert sind Glasbruch und Leitungswasser im Büro, der Jahresbeitrag beträgt 480,00 Euro."}]
    code, doc = frage(url, s, "Fass mir den Versicherungsschein zusammen.")
    assert code == 200, doc
    assert S.KOPF_BEDINGUNGEN in doc["text"] and "„Elementarschäden sind nicht versichert.“" in doc["text"] and S.WARNUNG in doc["text"], doc["text"]


def test_die_gestrichene_behauptung_liest_das_modell_auch_beim_nachfragen_nicht(dienst):  # noqa: F811
    _, m, url = dienst
    s = sitzung(url)
    hoch(url, s, "police.pdf", POLICE_PDF)
    m.skript = [{"content": "Eine Selbstbeteiligung ist im Dokument nicht genannt. Erfahrungsgemäß übernimmt der Vermieter den Rest."}]
    code, doc = frage(url, s, "Wie hoch ist die Selbstbeteiligung?")
    assert code == 200 and "Vermieter" not in doc["text"] and "entfernt" in doc["text"], doc
    m.skript = [{"content": "Der Jahresbeitrag beträgt 480,00 Euro."}]
    code, doc = frage(url, s, "Und der Jahresbeitrag?")
    assert code == 200 and "Vermieter" not in json.dumps(m.bodies[-1]["messages"], ensure_ascii=False)
    assert S.WARNUNG not in doc["text"], doc["text"]
