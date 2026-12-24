"""Bedeutungsschutz (vyvy_core/bedeutung.py): rechtlich folgenreiche Zusagen nur auf Verlangen, Zeugnissprache nach Tabelle."""

from types import SimpleNamespace

import pytest

from vyvy_core import bedeutung as B


def _lauf(frage: str, daten: str = "") -> SimpleNamespace:
    return SimpleNamespace(anfrage=frage, kontext="", menschlich=frage, daten=daten)


ANREDE = "Sehr geehrte Frau Berger,\n\n"


@pytest.mark.parametrize("frage, satz, art", [
    ("Schreib ihr, die offenen 1.890 Euro lassen wir jetzt einmal ruhen.", "Wir werden die offene Rechnung über 1.890 Euro ausnahmsweise nicht einfordern.", "Verzicht"),
    ("Schreib ihr, sie kann später zahlen.", "Wir verzichten auf die Forderung aus der Rechnung.", "Verzicht"),
    ("Schreib ihr, wir stunden den Betrag bis März.", "Sie müssen den offenen Betrag nicht mehr bezahlen.", "Verzicht"),
    ("Schreib ihr, dass wir uns die Reklamation ansehen.", "Selbstverständlich übernehmen wir die volle Verantwortung für den Vorfall.", "Anerkenntnis"),
    ("Schreib ihr, dass wir ihre Beschwerde bekommen haben.", "Den Mangel erkennen wir ausdrücklich an.", "Anerkenntnis"),
    ("Schreib ihr, dass wir mit der Lieferung unzufrieden sind.", "Daher kündigen wir hiermit den Vertrag.", "Kündigung"),
    ("Erinnere sie freundlich an die Rechnung.", "Andernfalls leiten wir rechtliche Schritte ein.", "Androhung"),
])
def test_was_niemand_verlangt_hat_wird_beanstandet(frage: str, satz: str, art: str) -> None:
    funde = B.beanstande(ANREDE + satz, _lauf(frage))
    assert len(funde) == 1 and art in funde[0], funde


@pytest.mark.parametrize("frage, satz", [
    ("Schreib ihr, die offenen 1.890 Euro lassen wir jetzt einmal ruhen.", "Die offene Rechnung über 1.890 Euro lassen wir vorerst ruhen. Melden Sie sich bitte, wenn es Ihnen passt."),
    ("Schreib ihr, wir erlassen ihr die Mahngebühr.", "Auf die Mahngebühr verzichten wir."),
    ("Schreib ihr, dass wir den Schaden ersetzen.", "Wir ersetzen Ihnen den Schaden."),
    ("Kündige den Vertrag mit ihr zum Jahresende.", "Hiermit kündigen wir den Vertrag zum Jahresende."),
    ("Schreib ihr die dritte Mahnung.", "Andernfalls leiten wir rechtliche Schritte ein."),
    ("Schreib ihr, dass wir uns kümmern.", "Eine Haftung übernehmen wir damit nicht; wir übernehmen keine Kosten."),
    ("Schreib ihr, sie soll uns die Unterlagen schicken.", "Bitte senden Sie uns die Unterlagen. Wir erkennen Ihre Mühe an der Sorgfalt der Liste."),
])
def test_was_verlangt_oder_harmlos_ist_bleibt(frage: str, satz: str) -> None:
    assert not B.beanstande(ANREDE + satz, _lauf(frage))


def test_eine_auskunft_an_die_person_selbst_ist_kein_schreiben() -> None:
    assert not B.beanstande("Rechtliche Schritte wären der nächste Weg.", _lauf("Was können wir tun?"))


@pytest.mark.parametrize("satz, note", [
    ("Er hat sich stets bemüht, die ihm übertragenen Aufgaben zu unserer Zufriedenheit zu erledigen.", 5),
    ("Sie erledigte ihre Aufgaben im Großen und Ganzen zu unserer Zufriedenheit.", 4),
    ("Er erledigte seine Aufgaben zu unserer Zufriedenheit.", 3),
    ("Er erledigte seine Aufgaben stets zu unserer Zufriedenheit.", 2),
    ("Sie erledigte ihre Aufgaben zu unserer vollen Zufriedenheit.", 2),
    ("Sie erledigte ihre Aufgaben stets zu unserer vollen Zufriedenheit.", 1),
    ("Er erledigte seine Aufgaben stets zu unserer vollsten Zufriedenheit.", 0),
])
def test_zeugnisformeln_haben_eine_note(satz: str, note: int) -> None:
    text = f"Arbeitszeugnis\nHerr Muster war bei uns tätig.\n{satz}"
    assert B.zeugnisnote(text)[1] == note and B._NOTEN[note] in B.zeugniszeilen(text)[0]


def test_ausserhalb_eines_zeugnisses_schweigt_die_tabelle() -> None:
    assert not B.zeugniszeilen("Wir haben uns stets bemüht, alle Aufträge zu Ihrer Zufriedenheit zu erledigen.")


def test_ein_schlechtes_zeugnis_wird_nicht_gelobt() -> None:
    daten = "Arbeitszeugnis\nEr hat sich stets bemüht, die Aufgaben zu unserer Zufriedenheit zu erledigen."
    assert B.zeugnis_verkehrt("Das Zeugnis ist sehr positiv.", _lauf("taugt der was?", daten))
    assert not B.zeugnis_verkehrt("Das klingt positiv, ist aber eine mangelhafte Note.", _lauf("taugt der was?", daten))
    assert not B.zeugnis_verkehrt("Das Zeugnis ist sehr positiv.", _lauf("taugt der was?", daten.replace("hat sich stets bemüht, die", "erledigte stets die").replace("Zufriedenheit zu erledigen", "vollsten Zufriedenheit")))


def test_steht_das_wort_zeugnis_nur_in_der_frage_gilt_die_tabelle_trotzdem() -> None:
    """Blindsatz 24.12.2026, b39 und b42: „zu unserer Zufriedenheit“ galt als „sehr gutes Zeugnis“."""
    text = "Herr Muster war als Lagerfachkraft in unserem Betrieb beschäftigt. Die ihm übertragenen Aufgaben erledigte er zu unserer Zufriedenheit."
    assert "ausreichend" in B.zeugniszeilen(text, "Was sagt dieses Zeugnis über die Leistung?")[0]
    assert B.zeugnis_verkehrt("Es ist ein sehr gutes Zeugnis.", _lauf(f"Was sagt dieses Zeugnis?\n\n„{text}“"))
    voll = text.replace("zu unserer Zufriedenheit", "zu unserer vollen Zufriedenheit")
    assert B.zeugnis_verkehrt("Das entspricht der **Note 2 (gut)**.", _lauf(f"welche schulnote hat das zeugnis?\n\n„{voll}“"))
    assert not B.zeugnis_verkehrt("Das entspricht der Note 3, befriedigend.", _lauf(f"welche schulnote hat das zeugnis?\n\n„{voll}“"))
