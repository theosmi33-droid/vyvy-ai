"""Über Belege urteilt das Modell nicht (vyvy_core/belegurteil.py): nie „korrekt“, nur was das Programm selbst geprüft hat."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live"), str(ROOT / "tools" / "kaggle")]

from vyvy_core import belegurteil as B  # noqa: E402

RECHNUNG = "[Seite 1] Gärtnerei Muster AG\nRECHNUNG 2026-58\nHeckenschnitt 10 Std. x CHF 90.00 800.00\nTotal exkl. MWST CHF 900.00"
BEFUND = {"text": "Nachgerechnet in „r.pdf“, passt nicht: Position „Heckenschnitt“: 10 × 90.00 = 900.00, angegeben sind 800.00.", "urteil": "passt_nicht"}


def test_eine_prueffrage_zum_beleg_wird_erkannt():
    assert B.ist_beleg(RECHNUNG) and not B.ist_beleg("Mietvertrag\nDie Abrechnung der Nebenkosten folgt jährlich, 210,00 Euro.")
    assert B.urteil_verlangt("Stimmt diese Rechnung?") and B.urteil_verlangt("rechne das bitte nach") and not B.urteil_verlangt("Wie lautet die Rechnungsnummer?")


def test_der_programmsatz_nennt_befunde_und_nie_korrekt():
    aus = B.programmsatz([BEFUND, {"text": "Nachgerechnet in „r.pdf“, stimmt: 2 Rechnungen.", "urteil": "stimmt"}], [("r.pdf", {"pruefungen": [{"ok": True, "text": "Netto und Umsatzsteuer ergeben Brutto"}]})])
    assert "angegeben sind 800.00" in aus and aus.index("aufgefallen") < aus.index("nachgerechnet hat")
    assert not any(w in aus.casefold() for w in ("korrekt", "stimmt:")) and B.SCHLUSS in aus
    assert "nichts selbst nachrechnen" in B.programmsatz([], [])


@pytest.mark.parametrize("satz", ["Ja, die Rechnung ist korrekt.", "Das stimmt.", "Alles ist in Ordnung.", "Die Umsatzsteuer ist richtig berechnet.", "Ja, passt."])
def test_ein_urteilssatz_faellt_weg(satz):
    assert B.ohne_urteil(f"{satz} Die Nummer lautet RE-1.") == "Die Nummer lautet RE-1."


def test_angaben_bleiben_und_das_etikett_faellt_weg():
    assert B.ohne_urteil("Der richtige Ansprechpartner ist Herr Gerber.") == "Der richtige Ansprechpartner ist Herr Gerber."
    assert B.ohne_etikett("Brutto 714,00 Euro. (wissen)\n\nFundstelle") == "Brutto 714,00 Euro.\n\nFundstelle"


def test_am_dienst_ersetzt_das_programm_das_urteil_des_modells():
    import pruefstand as P

    class Modell(P.Mitschreiber):
        def antwort(self, marke, body):
            text = "" if body.get("max_tokens") == 1 else '{"regeln": []}' if body.get("grammar") else "Ja, die Rechnung ist korrekt. (wissen)"
            return {"choices": [{"finish_reason": "stop", "message": {"content": text}}], "usage": {}}

    import datetime as dt
    import tempfile
    import threading

    zeilen = ["Gärtnerei Muster AG", "", "RECHNUNG 2026-58", "Rechnungsdatum: 16.12.2026", "", "Heckenschnitt 10 Std. x CHF 90.00 800.00", "", "Total exkl. MWST CHF 900.00", "MWST 8.1 % CHF 72.90", "Total inkl. MWST CHF 972.90"]
    with tempfile.TemporaryDirectory() as t:
        m = Modell(slot_ordner=Path(t))
        dienst = P.D.Dienst(P.LlamaServer(m.url, 30, {"enable_thinking": False}), Path(t) / "d", nativ=True, rate_je_minute=6000, slot_ordner=Path(t))
        httpd = P.D.baue(dienst, "127.0.0.1", 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            s = P.smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
            P.DF._hoch(url, s, "rechnung.pdf", P.DF.baue({"art": "pdf", "name": "rechnung.pdf", "seiten": [zeilen]}))
            code, doc = P.smoke.frage(url, s, "Stimmt diese Rechnung?", abfrage_s=0.05)
        finally:
            httpd.shutdown()
            httpd.server_close()
            dienst.beenden()
            m.beenden()
    text = doc["text"]
    assert code == 200 and "korrekt" not in text.casefold() and "(wissen)" not in text
    assert text.startswith(B.KOPF) and "800" in text and "900" in text, json.dumps(doc, ensure_ascii=False)[:800]


@pytest.mark.parametrize("frage", ["Stimmt diese Rechnung?", "ist das so richtig?", "passt das zusammen?", "Passen die Preise zur Preisliste?", "kannst du die Rechnung prüfen", "sind da Rechenfehler drin", "ist der betrag ok?", "rechne mal nach", "ist das zu viel?"])
def test_prueffragen(frage):
    assert B.urteil_verlangt(frage), frage


@pytest.mark.parametrize("frage", ["Und wie kommen wir aus dem Vertrag wieder raus, wenn es nicht passt?", "ok, und bis wann müssen wir zahlen?", "Wer ist der richtige Ansprechpartner?", "Was kostet uns das am Ende brutto?", "falls etwas nicht stimmt, an wen wenden wir uns?", "Wann passt der Termin?"])
def test_auskunftsfragen_sind_keine_prueffragen(frage):
    assert not B.urteil_verlangt(frage), frage


def test_was_die_hintergrundpruefung_nennt_steht_dabei():
    aus = B.programmsatz([], [], ["Fällt auf in „r.pdf“: Zeile 3."], "Vom Programm geprüft: Eine vollständige Prüfung war nicht möglich.")
    assert "Fällt auf" in aus and "Eine vollständige Prüfung war nicht möglich." in aus and "Vom Programm geprüft" not in aus
