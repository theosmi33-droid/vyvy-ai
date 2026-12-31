"""Ein Werkzeug bestätigt, was das Modell hineingibt: jeden Tag und jede Formel. Die Antwort sagt deshalb, was das Programm nicht geprüft hat. Ohne Modell, mit festen Schritten."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_vyvy_dienst import dienst_url, modell, rufe, sitzung  # noqa: E402,F401

from vyvy_core import entwurf  # noqa: E402
from vyvy_core import kern as K  # noqa: E402
from vyvy_core import rechenfragen as RF  # noqa: E402

HEUTE = "2026-12-30"
FRIST = "Unser Lagerraum ist mit drei Monaten Frist zum Quartalsende kündbar, wir wollen Ende September 2027 ausziehen. Bis wann kündigen?"
SKONTO = "Rechnung über 4.860 Euro, 3 % Skonto. Was ist zu überweisen?"


def _schritte(*schritte):
    rest = list(schritte)
    return lambda *a, **k: json.dumps({"args": [], "text": "", **(rest.pop(0) if len(rest) > 1 else rest[0])})


def _datum(frage, tag, text):
    return K.loese(_schritte({"aktion": "datum", "args": [tag]}, {"aktion": "antwort", "art": "rechnung", "text": text}), frage, HEUTE)


def test_ein_tag_den_nur_das_modell_nennt_steht_in_der_klammer():
    r = _datum(FRIST, "31.08.2027", "Die Kündigung muss spätestens am 31.08.2027 vorliegen.")
    assert r["status"] == "answered"  # der Kern hält ihn für belegt: Das Datumswerkzeug hat ihn bestätigt
    markiert = entwurf.markiere_modell_tage(r["text"], r)
    assert markiert.startswith("Die Kündigung muss spätestens am [nicht geprüft: 31.08.2027] vorliegen.") and markiert.endswith(entwurf.SCHLUSS)


def test_auch_ohne_jahreszahl_in_der_antwort():
    kern = {"zeiten": {"entwurf": {"modell_tage": ["2027-06-18"], "heute": HEUTE}}}
    assert entwurf.markiere_modell_tage("Die Feier ist am 18.06. im Hof.", kern).startswith("Die Feier ist am [nicht geprüft: 18.06.] im Hof.")
    assert entwurf.markiere_modell_tage("Die Feier ist am 18.06.2028 im Hof.", kern) is None


def test_ein_tag_aus_der_frage_bleibt_ohne_klammer():
    r = _datum("Welcher Wochentag ist der 3.5.2027?", "3.5.2027", "Der 03.05.2027 ist ein Montag.")
    assert r["status"] == "answered" and entwurf.markiere_modell_tage(r["text"], r) is None


def test_ein_tag_den_das_programm_aus_den_worten_der_person_liest_bleibt_ohne_klammer():
    r = _datum("Welches Datum ist nächsten Dienstag?", "nächsten Dienstag", "Das ist der 05.01.2027.")
    assert r["status"] == "answered" and entwurf.markiere_modell_tage(r["text"], r) is None


def _rechne(name, ausdruck, text):
    return K.loese(_schritte({"aktion": "rechne", "args": [name, ausdruck]}, {"aktion": "antwort", "art": "rechnung", "text": text}), SKONTO, HEUTE)


def test_eine_selbst_geschriebene_formel_steht_beim_ergebnis():
    r = _rechne("zahl", "4860-4860*3/100*3/100", "Zu überweisen sind 4.855,63 Euro.")
    assert r["status"] == "answered"
    assert entwurf.formel_hinweis(r["text"], r["rechenlog"]) == f"So gerechnet: 4860 − 4860 × 3/100 × 3/100 = 4.855,63. {entwurf.FORMEL_OFFEN}"


def test_die_vorstufe_steht_mit_dabei():
    log = [["rechne", ["skonto", "4860*3/100"], "skonto = 4860*3/100 = 145,80"], ["rechne", ["zahl", "4860-skonto"], "zahl = 4860-skonto = 4.714,20"]]
    assert entwurf.formel_hinweis("Zu überweisen sind 4.714,20 Euro.", log).startswith("So gerechnet: skonto = 4860 × 3/100 = 145,80; zahl = 4860 − skonto = 4.714,20. ")


def test_feste_prozentarten_und_ungenannte_ergebnisse_brauchen_keinen_hinweis():
    r = K.loese(_schritte({"aktion": "prozent", "args": ["abzug", "4860", "3", "zahl"]}, {"aktion": "antwort", "art": "rechnung", "text": "Zu überweisen sind 4.714,20 Euro."}), SKONTO, HEUTE)
    assert r["status"] == "answered" and entwurf.formel_hinweis(r["text"], r["rechenlog"]) is None
    assert entwurf.formel_hinweis("Das kann ich nicht sagen.", [["rechne", ["x", "2+3"], "x = 2+3 = 5"]]) is None


def _frage(url, modell, frage, *schritte):
    modell.skript[:] = [{"content": json.dumps({"args": [], "text": "", **s})} for s in schritte]
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": frage}, {"X-Vyvy-Sitzung": sitzung(url)})
    assert code == 200, doc
    return doc


def test_im_dienst_kommen_klammer_und_rechnung_bei_der_person_an(dienst_url, modell):  # noqa: F811
    _, url = dienst_url
    doc = _frage(url, modell, "Rechne aus: Rechnung über 4.860 Euro, 3 % Skonto, was ist zu überweisen?", {"aktion": "rechne", "args": ["zahl", "4860-4860*3/100*3/100"]}, {"aktion": "antwort", "art": "rechnung", "text": "Zu überweisen sind 4.855,63 Euro."})
    assert any(h.startswith("So gerechnet: 4860 − 4860 × 3/100 × 3/100 = 4.855,63.") for h in doc["hinweise"]), doc
    doc = _frage(url, modell, "Welcher Tag passt für unsere Jahresfeier im Sommer?", {"aktion": "datum", "args": ["18.06.2027"]}, {"aktion": "antwort", "art": "rechnung", "text": "Passend ist der 18.06.2027."})
    assert "[nicht geprüft: 18.06.2027]" in doc["text"] and doc["ungeprueft"] == ["18.06.2027"] and doc["status"] == "partial", doc


def test_im_dienst_widersprechen_sich_die_beiden_rechenhinweise_nicht(dienst_url, modell):  # noqa: F811
    _, url = dienst_url
    frage = "312 Kilometer zu je 0,50 Euro: Wie hoch ist das Kilometergeld?"
    assert RF.freie_textrechnung(frage)
    doc = _frage(url, modell, frage, {"aktion": "rechne", "args": ["zahl", "312*0.50"]}, {"aktion": "antwort", "art": "rechnung", "text": "Das Kilometergeld beträgt 156 Euro."})
    assert RF.NICHT_NACHGERECHNET not in doc["hinweise"], doc
    assert [h for h in doc["hinweise"] if h.startswith("So gerechnet: 312 × 0.50 = 156.") and h.endswith("Bitte nachrechnen.")], doc

