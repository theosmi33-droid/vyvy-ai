"""Erzeugte Büro-Unterlagen aus DE, AT und CH mit Fragen und Soll-Zeilen: Übungsstoff für die Zeilenauswahl (vyvy_core/mikro_fundstelle.py).

Alles ist erfunden und aus Bausteinen gewürfelt: keine Personen, keine echten Firmen, nichts aus Prüfsätzen. Jede Unterlage lässt einige Bausteine weg; die Fragen danach sind die Fälle „steht nicht drin“,
oft neben einer verwandten Angabe, die stehen bleibt. Sätze werden wie in einem PDF umgebrochen, die Soll-Zeilen umfassen dann alle Teile samt Ausnahme.

Zwei getrennte Teile: „uebung“ nimmt je Baustein alle Formulierungen und Fragen bis auf die letzte, „pruefung“ nur die letzte. Die Prüfung sieht damit andere Wortlaute, stammt aber aus derselben Feder:
Sie ersetzt keinen fremden, ungesehenen Satz.

    python training/buero_daten.py --teil uebung --anzahl 4000 --aus /tmp/uebung.jsonl
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import random
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vyvy_core import mikro_fundstelle as MF  # noqa: E402
from vyvy_core import mikro_lesen as ML  # noqa: E402

LAENDER = ("DE", "AT", "CH")
TEILE = ("uebung", "pruefung")
MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")


@dataclass(frozen=True)
class Baustein:
    """Eine Angabe: Formulierungen und Fragen; die letzte Formulierung und die letzte Frage sind der Prüfung vorbehalten."""

    name: str
    saetze: tuple[str, ...]
    fragen: tuple[str, ...]


def _b(name: str, saetze: list[str], fragen: list[str]) -> Baustein:
    return Baustein(name, tuple(saetze), tuple(fragen))


DOKUMENTE: dict[str, tuple[tuple[str, ...], tuple[Baustein, ...]]] = {
    "vertrag": (
        ("Wartungsvertrag", "Mietvertrag für Bürogeräte", "Liefervereinbarung", "Dienstleistungsvertrag", "Rahmenvertrag Reinigung"),
        (
            _b("laufzeit", ["Der Vertrag beginnt am {datum1} und läuft {monate} Monate.", "Vertragsbeginn ist der {datum1}, die Laufzeit beträgt {monate} Monate.", "Die Vereinbarung gilt ab {datum1} für die Dauer von {monate} Monaten."],
               ["Wie lange läuft der Vertrag?", "Wann beginnt der Vertrag und wie lange gilt er?", "Für welchen Zeitraum ist das vereinbart?"]),
            _b("kuendigung", ["Die Kündigung ist mit einer Frist von {wochen} Wochen zum Ende der Laufzeit möglich. Sie bedarf der Schriftform.", "Gekündigt werden kann {wochen} Wochen vor Ablauf, und zwar nur schriftlich.",
                              "Wer nicht verlängern will, teilt dies spätestens {wochen} Wochen vor Ende der Laufzeit schriftlich mit."],
               ["Welche Kündigungsfrist gilt?", "Bis wann muss man kündigen?", "Wie kommen wir wieder aus dem Vertrag heraus?"]),
            _b("verlaengerung", ["Ohne Kündigung verlängert sich der Vertrag jeweils um {jahr} Monate.", "Wird nicht gekündigt, läuft er weitere {jahr} Monate.", "Unterbleibt eine Erklärung, gilt die Vereinbarung für weitere {jahr} Monate."],
               ["Verlängert sich der Vertrag von selbst?", "Was passiert, wenn niemand kündigt?", "Gibt es eine automatische Verlängerung?"]),
            _b("preis", ["Die monatliche Pauschale beträgt {betrag1} zuzüglich {steuer}.", "Als Entgelt werden {betrag1} je Monat zuzüglich {steuer} verrechnet.", "Pro Monat sind {betrag1} zu entrichten, die {steuer} kommt hinzu."],
               ["Was kostet der Vertrag im Monat?", "Wie hoch ist die Pauschale?", "Welchen Betrag zahlen wir monatlich?"]),
            _b("anpassung", ["Der Preis darf einmal jährlich um höchstens {prozent} Prozent angehoben werden. Die Erhöhung ist drei Monate vorher anzukündigen.", "Eine Preisanpassung von maximal {prozent} Prozent im Jahr ist mit drei Monaten Vorlauf zulässig.",
                             "Erhöhungen sind auf {prozent} Prozent je Kalenderjahr begrenzt und müssen ein Quartal im Voraus mitgeteilt werden."],
               ["Darf der Preis erhöht werden?", "Um wie viel kann die Pauschale steigen?", "Unter welchen Bedingungen wird es teurer?"]),
            _b("zahlung", ["Jede Rechnung ist ab Eingang {tage} Tage lang ohne Abzug offen.", "Das Zahlungsziel beträgt {tage} Tage netto.", "Der Ausgleich hat binnen {tage} Tagen nach Zugang der Rechnung zu erfolgen."],
               ["Welches Zahlungsziel ist vereinbart?", "Bis wann muss eine Rechnung bezahlt werden?", "Wie viel Zeit haben wir zum Bezahlen?"]),
            _b("haftung", ["Die Haftung ist auf {betrag2} je Schadensfall begrenzt. Das gilt nicht bei Vorsatz oder grober Fahrlässigkeit.", "Für Schäden wird bis höchstens {betrag2} je Ereignis gehaftet, ausgenommen Vorsatz und grobe Fahrlässigkeit.",
                           "Ersatz wird je Vorfall nur bis {betrag2} geleistet; bei vorsätzlichem oder grob fahrlässigem Verhalten entfällt diese Grenze."],
               ["Wie hoch ist die Haftung begrenzt?", "Bis zu welchem Betrag haftet der Anbieter?", "Was bekommen wir höchstens, wenn etwas kaputtgeht?"]),
            _b("reaktion", ["Störungen werden innerhalb von {stunden} Stunden an Werktagen bearbeitet.", "Nach einer Störungsmeldung kommt ein Techniker binnen {stunden} Arbeitsstunden.", "Die Reaktionszeit bei Ausfällen liegt bei {stunden} Stunden, Wochenenden zählen nicht."],
               ["Wie schnell wird bei einer Störung reagiert?", "Welche Reaktionszeit gilt?", "Wann kommt jemand, wenn das Gerät ausfällt?"]),
            _b("gericht", ["Gerichtsstand ist {ort}.", "Für Streitigkeiten ist das Gericht in {ort} zuständig.", "Klagen sind in {ort} einzubringen."],
               ["Wo ist der Gerichtsstand?", "Welches Gericht ist zuständig?", "Wo würde ein Streit verhandelt?"]),
        ),
    ),
    "rechnung": (
        ("Rechnung", "Schlussrechnung", "Teilrechnung"),
        (
            _b("nummer", ["Rechnungsnummer {nummer} vom {datum1}", "Beleg {nummer}, ausgestellt am {datum1}", "Unsere Rechnung {nummer} mit Datum {datum1}"],
               ["Wie lautet die Rechnungsnummer?", "Von wann ist die Rechnung?", "Unter welcher Nummer ist der Beleg geführt?"]),
            _b("zeitraum", ["Leistungszeitraum: {datum2} bis {datum3}", "Abgerechnet wird die Zeit vom {datum2} bis {datum3}.", "Die Leistungen wurden zwischen dem {datum2} und dem {datum3} erbracht."],
               ["Welcher Zeitraum wird abgerechnet?", "Wann wurde die Leistung erbracht?", "Aus welchen Tagen stammen die verrechneten Leistungen?"]),
            _b("netto", ["Nettobetrag {betrag1}", "Summe ohne Steuer: {betrag1}", "Zwischensumme netto {betrag1}"],
               ["Wie hoch ist der Nettobetrag?", "Was kostet es ohne Steuer?", "Welche Summe steht vor der Steuer?"]),
            _b("steuer", ["{steuer} {satz} Prozent: {betrag3}", "zuzüglich {satz} % {steuer} {betrag3}", "Darauf entfallen {betrag3} {steuer} bei einem Satz von {satz} %."],
               ["Wie viel Steuer ist enthalten?", "Welcher Steuersatz wird verrechnet?", "Wie hoch ist der Steueranteil?"]),
            _b("gesamt", ["Gesamtbetrag {betrag2}", "Zu zahlen sind {betrag2}.", "Offener Endbetrag: {betrag2}"],
               ["Wie viel müssen wir zahlen?", "Wie hoch ist der Gesamtbetrag?", "Welche Summe ist offen?"]),
            _b("faellig", ["Zahlbar bis {datum4} ohne Abzug.", "Fällig am {datum4}.", "Bitte begleichen Sie den Betrag spätestens am {datum4}."],
               ["Wann ist die Rechnung fällig?", "Bis wann muss gezahlt werden?", "Welches ist der letzte Tag zum Überweisen?"]),
            _b("skonto", ["Bei Zahlung innerhalb von {tage} Tagen gewähren wir {prozent} Prozent Skonto.", "{prozent} % Skonto bei Eingang binnen {tage} Tagen.", "Wer in den ersten {tage} Tagen zahlt, darf {prozent} Prozent abziehen."],
               ["Gibt es Skonto?", "Bis wann können wir Skonto ziehen?", "Bekommen wir einen Nachlass für schnelles Zahlen?"]),
            _b("zweck", ["Verwendungszweck: {nummer2}", "Bitte bei der Überweisung {nummer2} angeben.", "Als Zahlungsreferenz ist {nummer2} zu verwenden."],
               ["Welcher Verwendungszweck ist anzugeben?", "Was muss bei der Überweisung stehen?", "Welche Zahlungsreferenz ist vorgegeben?"]),
        ),
    ),
    "lieferschein": (
        ("Lieferschein", "Lieferschein zur Teillieferung", "Warenbegleitschein"),
        (
            _b("nummer", ["Lieferschein {nummer} vom {datum1}", "Beleg-Nr. {nummer}, Versand am {datum1}", "Sendung {nummer}, abgegangen am {datum1}"],
               ["Welche Nummer hat der Lieferschein?", "Wann wurde versendet?", "Unter welcher Kennung läuft die Sendung?"]),
            _b("positionen", ["{menge1} Kartons {ware1}|{menge2} Stück {ware2}|{menge3} Packungen {ware3}", "{ware1}, {menge1} Kartons|{ware2}, {menge2} Stück|{ware3}, {menge3} Packungen",
                              "Position 1: {menge1} Kartons {ware1}|Position 2: {menge2} Stück {ware2}|Position 3: {menge3} Packungen {ware3}"],
               ["Was wurde geliefert?", "Welche Artikel sind in der Sendung?", "Liste alle gelieferten Waren auf."]),
            _b("rueckstand", ["{menge4} Stück {ware4} folgen voraussichtlich am {datum4}.", "Noch offen: {menge4} Stück {ware4}, Nachlieferung bis {datum4}.", "Im Rückstand sind {menge4} Stück {ware4}; wir liefern sie um den {datum4} nach."],
               ["Fehlt noch etwas?", "Was wird nachgeliefert und wann?", "Ist die Lieferung vollständig?"]),
            _b("reklamation", ["Beanstandungen sind innerhalb von {tage} Tagen schriftlich zu melden. Später gemeldete Schäden werden nicht anerkannt.", "Mängel bitte binnen {tage} Tagen schriftlich anzeigen, sonst gilt die Ware als angenommen.",
                               "Reklamationen nehmen wir nur schriftlich und nur bis {tage} Tage nach Erhalt an."],
               ["Bis wann müssen Schäden gemeldet werden?", "Welche Frist gilt für Reklamationen?", "Wie lange können wir etwas beanstanden?"]),
            _b("anlieferung", ["Anlieferung an {stelle}, Anfahrt zwischen {uhr1} und {uhr2} Uhr.", "Abzugeben bei {stelle} von {uhr1} bis {uhr2} Uhr.", "Die Zustellung erfolgt an {stelle}, nur von {uhr1} bis {uhr2} Uhr."],
               ["Wohin wird geliefert?", "In welchem Zeitfenster kommt die Ware?", "Wann und wo kann angeliefert werden?"]),
        ),
    ),
    "protokoll": (
        ("Besprechungsprotokoll", "Protokoll der Teamsitzung", "Ergebnisvermerk Jour fixe"),
        (
            _b("termin", ["Sitzung vom {datum1}, Beginn {uhr1} Uhr, {raum}", "Besprochen am {datum1} um {uhr1} Uhr im {raum}", "Zusammenkunft: {datum1}, ab {uhr1} Uhr, Ort {raum}"],
               ["Wann fand die Besprechung statt?", "Wo wurde getagt?", "An welchem Tag war die Sitzung?"]),
            _b("beschluss", ["Beschlossen wurde, {vorhaben} bis {datum4} umzusetzen. Vorher ist ein Angebot einzuholen.", "Die Runde entscheidet, {vorhaben} bis {datum4} abzuschließen, vorbehaltlich eines Angebots.",
                             "Es wird festgelegt: {vorhaben} erfolgt bis {datum4}, sofern vorab ein Angebot vorliegt."],
               ["Was wurde beschlossen?", "Bis wann soll das Vorhaben erledigt sein?", "Welches Vorhaben soll umgesetzt werden?"]),
            _b("aufgabe", ["{abteilung} holt bis {datum5} drei Angebote ein.", "Offen für {abteilung}: drei Vergleichsangebote bis {datum5}.", "{abteilung} kümmert sich bis spätestens {datum5} um drei Angebote."],
               ["Wer holt die Angebote ein?", "Welche Aufgabe ist offen und bis wann?", "Welche Abteilung muss etwas erledigen?"]),
            _b("budget", ["Dafür stehen höchstens {betrag2} zur Verfügung.", "Der Rahmen liegt bei maximal {betrag2}.", "Mehr als {betrag2} darf das nicht kosten."],
               ["Wie hoch ist das Budget?", "Was darf es höchstens kosten?", "Welcher Betrag steht zur Verfügung?"]),
            _b("naechster", ["Nächstes Treffen am {datum6} um {uhr2} Uhr.", "Folgetermin: {datum6}, {uhr2} Uhr", "Wir sehen uns wieder am {datum6} ab {uhr2} Uhr."],
               ["Wann ist der nächste Termin?", "Wann trifft man sich wieder?", "Welches Datum hat die Folgesitzung?"]),
        ),
    ),
    "mail": (
        ("Betreff: Liefertermin", "Betreff: Ihre Anfrage", "Betreff: Änderung zur Bestellung"),
        (
            _b("liefertermin", ["Die Ware trifft erst am {datum4} ein, nicht wie zugesagt am {datum3}.", "Leider verschiebt sich die Lieferung vom {datum3} auf den {datum4}.", "Statt am {datum3} können wir erst am {datum4} zustellen."],
               ["Wann kommt die Ware jetzt?", "Was ist der neue Liefertermin?", "Hat sich beim Datum etwas geändert?"]),
            _b("grund", ["Grund ist ein Engpass beim Vorlieferanten.", "Unser Zulieferer kann derzeit nicht liefern.", "Die Verzögerung entsteht, weil Material fehlt."],
               ["Warum verzögert sich die Lieferung?", "Was ist der Grund?", "Woran liegt es?"]),
            _b("angebot", ["Das Angebot über {betrag2} gilt bis {datum5}.", "Wir halten den Preis von {betrag2} bis zum {datum5}.", "Bis einschließlich {datum5} bleibt es bei {betrag2}."],
               ["Wie lange gilt das Angebot?", "Welcher Preis wurde angeboten?", "Bis wann können wir zum genannten Preis bestellen?"]),
            _b("rueckfrage", ["Bitte bestätigen Sie bis {datum2}, ob der neue Termin passt.", "Geben Sie uns bis {datum2} Bescheid, ob das für Sie in Ordnung ist.", "Wir erwarten Ihre Rückmeldung zum Termin spätestens am {datum2}."],
               ["Was sollen wir bis wann tun?", "Wird eine Antwort erwartet?", "Bis wann müssen wir zurückschreiben?"]),
            _b("besuch", ["Der Außendienst kommt am {datum6} zwischen {uhr1} und {uhr2} Uhr.", "Zur Abnahme erscheint unser Team am {datum6} von {uhr1} bis {uhr2} Uhr.", "Vor Ort sind wir am {datum6}, Zeitfenster {uhr1} bis {uhr2} Uhr."],
               ["Wann kommt jemand vorbei?", "Zu welcher Uhrzeit ist der Besuch?", "An welchem Tag ist jemand bei uns vor Ort?"]),
        ),
    ),
    "bescheid": (
        ("Gebührenbescheid", "Bescheid über die Abfallgebühr", "Vorschreibung Kommunalabgabe"),
        (
            _b("zeichen", ["Aktenzeichen {nummer}, Bescheid vom {datum1}", "Geschäftszahl {nummer}, erlassen am {datum1}", "Unser Zeichen {nummer}, Datum der Ausfertigung {datum1}"],
               ["Wie lautet das Aktenzeichen?", "Von wann ist der Bescheid?", "Unter welcher Zahl wird der Vorgang geführt?"]),
            _b("betrag", ["Die Gebühr wird mit {betrag2} festgesetzt.", "Festgesetzt wird eine Abgabe von {betrag2}.", "Für das laufende Jahr sind {betrag2} zu entrichten."],
               ["Wie hoch ist die Gebühr?", "Was wird verlangt?", "Welchen Betrag setzt die Behörde fest?"]),
            _b("frist", ["Der Betrag ist bis {datum4} zu überweisen.", "Zahlung bis spätestens {datum4}.", "Die Abgabe wird am {datum4} fällig."],
               ["Bis wann ist zu zahlen?", "Wann wird die Gebühr fällig?", "Welches Datum gilt für die Zahlung?"]),
            _b("rechtsmittel", ["Gegen diesen Bescheid kann innerhalb eines Monats {rechtsmittel} erhoben werden. Er ist schriftlich bei {behoerde} einzureichen.", "Binnen eines Monats ist {rechtsmittel} möglich, und zwar schriftlich bei {behoerde}.",
                                "Wer nicht einverstanden ist, hat einen Monat Zeit für {rechtsmittel}, schriftlich an {behoerde}."],
               ["Wie kann man sich gegen den Bescheid wehren?", "Welche Frist gilt für das Rechtsmittel und wo ist es einzureichen?", "Was tun, wenn wir nicht einverstanden sind?"]),
            _b("saeumnis", ["Bei verspäteter Zahlung fällt ein Zuschlag von {prozent} Prozent an.", "Wird nicht rechtzeitig gezahlt, erhöht sich die Schuld um {prozent} %.", "Säumige Beträge werden mit {prozent} Prozent Aufschlag nachgefordert."],
               ["Was passiert bei verspäteter Zahlung?", "Gibt es einen Säumniszuschlag?", "Wird es teurer, wenn wir zu spät zahlen?"]),
        ),
    ),
}

_SILBEN = ("tar", "vel", "mon", "bri", "kal", "dor", "fen", "lum", "sar", "wen", "pol", "gri", "nau", "zel", "hor", "mir")
_ENDUNG = {"DE": ("GmbH", "KG", "AG"), "AT": ("GmbH", "KG", "OG"), "CH": ("AG", "GmbH", "Sàrl")}
_ORTE = {"DE": ("Kassel", "Ulm", "Bremen", "Erfurt", "Trier"), "AT": ("Linz", "Graz", "Wels", "Klagenfurt", "Dornbirn"), "CH": ("Chur", "Olten", "Thun", "Winterthur", "Zug")}
_WAREN = ("Kopierpapier A4", "Toner schwarz", "Ordner breit", "Versandtaschen C4", "Klebeband", "Trennblätter", "Haftnotizen", "Kugelschreiber blau", "Etikettenrollen", "Batterien AA", "Handtuchpapier", "Spülmittel")
_VORHABEN = ("der Austausch der Drucker", "die Umstellung der Telefonanlage", "die Neuordnung des Archivs", "der Anstrich im Empfang", "die Anschaffung neuer Stühle")


def _betrag(r: random.Random, land: str, klein: float, gross: float) -> str:
    wert = round(r.uniform(klein, gross), 2)
    ganz, rest = f"{wert:,.2f}".split(".")
    if land == "CH":
        return f"CHF {ganz.replace(',', chr(39))}.{rest}"
    return f"{ganz.replace(',', '.')},{rest} " + r.choice(("€", "EUR"))


def _datum(tag: dt.date, land: str, r: random.Random) -> str:
    if r.random() < 0.25:
        monat = "Jänner" if land == "AT" and tag.month == 1 else MONATE[tag.month - 1]
        return f"{tag.day}. {monat} {tag.year}"
    return f"{tag:%d.%m.%Y}"


def _werte(r: random.Random, land: str) -> dict[str, str]:
    start = dt.date(2026, 1, 5) + dt.timedelta(days=r.randrange(500))
    w = {f"datum{i}": _datum(start + dt.timedelta(days=sum(r.randrange(3, 25) for _ in range(i))), land, r) for i in range(1, 7)}
    waren = r.sample(_WAREN, 4)
    w |= {f"ware{i + 1}": x for i, x in enumerate(waren)}
    w |= {f"menge{i}": str(r.randrange(2, 60)) for i in range(1, 5)}
    w |= {f"betrag{i}": _betrag(r, land, *g) for i, g in ((1, (80, 900)), (2, (900, 25_000)), (3, (15, 200)))}
    uhr = r.randrange(7, 13)
    w |= {"uhr1": f"{uhr}:{r.choice(('00', '15', '30'))}", "uhr2": f"{uhr + r.randrange(2, 6)}:00", "monate": str(r.choice((12, 24, 36, 48))), "jahr": str(r.choice((6, 12))),
          "wochen": str(r.choice((4, 6, 8, 12))), "tage": str(r.choice((7, 8, 10, 14, 21, 30))), "prozent": str(r.choice((2, 3, 4, 5))), "stunden": str(r.choice((4, 8, 12, 24, 48))),
          "satz": {"DE": "19", "AT": "20", "CH": "8,1"}[land], "steuer": {"DE": "Umsatzsteuer", "AT": "Umsatzsteuer", "CH": "Mehrwertsteuer"}[land],
          "ort": r.choice(_ORTE[land]), "nummer": f"{r.choice('ABKRV')}{r.choice('BEGNR')}-{r.randrange(2026, 2028)}-{r.randrange(100, 9999)}", "nummer2": f"KD{r.randrange(10_000, 99_999)}",
          "stelle": r.choice(("die Warenannahme", "das Tor 2", "den Empfang im Erdgeschoss", "die Rampe im Hof")), "raum": r.choice(("Besprechungsraum 1", "Raum 204", "Sitzungszimmer", "Besprechungsraum Nord")),
          "vorhaben": r.choice(_VORHABEN), "abteilung": r.choice(("Der Einkauf", "Die Buchhaltung", "Die Haustechnik", "Das Sekretariat")),
          "rechtsmittel": {"DE": "Widerspruch", "AT": "Beschwerde", "CH": "Einsprache"}[land],
          "behoerde": {"DE": "der Stadtverwaltung", "AT": "dem Magistrat", "CH": "der Gemeindekanzlei"}[land]}
    w["firma"] = "".join(r.sample(_SILBEN, 2)).capitalize() + " " + r.choice(("Bürotechnik", "Handel", "Service", "Versorgung", "Systeme")) + " " + r.choice(_ENDUNG[land])
    return w


def _formen(alle: tuple[str, ...], teil: str, r: random.Random) -> str:
    return alle[-1] if teil == "pruefung" else r.choice(alle[:-1])


def unterlage(startwert: int, teil: str) -> dict:
    """Eine Unterlage: Zeilen, je vorhandenem Baustein seine Zeilennummern (ab 0) und die weggelassenen Bausteine."""
    if teil not in TEILE:
        raise ValueError(teil)
    r = random.Random(f"{teil}:{startwert}")
    art = r.choice(sorted(DOKUMENTE))
    titel, bausteine = DOKUMENTE[art]
    land = r.choice(LAENDER)
    w = _werte(r, land)
    da = r.sample(range(len(bausteine)), r.randrange(max(2, len(bausteine) // 2), len(bausteine)))  # mindestens ein Baustein fehlt
    zeilen = [w["firma"], r.choice(titel)]
    stellen: dict[str, list[int]] = {}
    fortsetzung: set[int] = set()  # Zeilen, die nur der Umbruch vom Satzanfang trennt: In einer PDF zeigt das Produkt sie zu einer gewählten Zeile selbst an
    breite = r.choice((52, 64, 78, 200))  # 200: kein Umbruch
    for i in sorted(da):
        satz = _formen(bausteine[i].saetze, teil, r).format(**w)
        neu = []
        for stueck in satz.split("|"):
            teile = textwrap.wrap(stueck[:1].upper() + stueck[1:], breite)
            fortsetzung |= {len(zeilen) + len(neu) + k for k in range(1, min(len(teile), 3)) if not any(t.endswith((".", ":", ";", "!", "?")) for t in teile[:k])}
            neu += teile
        stellen[bausteine[i].name] = list(range(len(zeilen), len(zeilen) + len(neu)))
        zeilen += neu
    if r.random() < 0.6:
        zeilen.append(r.choice(("Mit freundlichen Grüßen", "Vielen Dank für die Zusammenarbeit.", "Änderungen bedürfen der Schriftform.", "Seite 1 von 1")))
    return {"art": art, "land": land, "zeilen": zeilen, "stellen": stellen, "fortsetzung": fortsetzung, "fehlt": [bausteine[i].name for i in range(len(bausteine)) if i not in da], "heute": "2026-12-01", "r": r}


def schreibe(datei: Path, zeilen: list[str]) -> None:
    import docx

    blatt = docx.Document()
    for z in zeilen:
        blatt.add_paragraph(z)
    blatt.save(datei)


def beispiele(startwert: int, teil: str, ordner: Path) -> tuple[list[dict], str]:
    """Beispiele zu einer Unterlage, gelesen wie im Produkt. Nimmt der gesperrte Leser eine Zeile weg, entfällt die ganze Unterlage, mit dem Grund („person“ oder „tabelle“): Geübt wird nur, was das Modell
    wirklich zu sehen bekäme."""
    d = unterlage(startwert, teil)
    r = d["r"]
    datei = ordner / f"unterlage-{startwert}.docx"
    schreibe(datei, d["zeilen"])
    u = ML.lies([datei])
    datei.unlink()
    if [z["text"] for z in u.zeilen] != [z.strip() for z in d["zeilen"]]:
        return [], "person" if any("einzelnen Personen" in h for h in u.hinweise) else "tabelle"
    bausteine = {b.name: b for b in DOKUMENTE[d["art"]][1]}
    wahl = [(n, True) for n in r.sample(sorted(d["stellen"]), min(2, len(d["stellen"])))] + [(n, False) for n in r.sample(d["fehlt"], 1)]
    aus = []
    for name, da in wahl:
        nummern = [i + 1 for i in d["stellen"][name]] if da else []
        if len(nummern) > MF.HOECHSTENS:
            continue
        frage = _formen(bausteine[name].fragen, teil, r)
        nachrichten = MF.nachrichten(u.zeilen, frage, [], d["heute"])
        if sum(len(m["content"]) for m in nachrichten) > MF.MAX_ZEICHEN:
            continue
        soll = json.dumps({"enthalten": bool(nummern), "zeilen": nummern or "keine"}, ensure_ascii=False)
        aufgabe = {"id": f"{d['art']}-{startwert}-{name}", "zeilen": u.zeilen, "frage": frage, "davor": [], "heute": d["heute"]}
        aus.append({"messages": [*nachrichten, {"role": "assistant", "content": soll}], "art": d["art"], "land": d["land"], "baustein": name, "startwert": startwert, "teil": teil, "aufgabe": aufgabe, "soll": nummern,
                    "fortsetzung": [n for n in nummern if n - 1 in d["fortsetzung"]]})
    return aus, ""


def erzeuge(teil: str, anzahl: int, ab: int = 0) -> tuple[list[dict], collections.Counter]:
    """`anzahl` Beispiele und, je Grund, die Zahl der Unterlagen, die der gesperrte Leser beschnitten hat (Fehlsperrungen an harmlosem Bürotext)."""
    aus: list[dict] = []
    beschnitten: collections.Counter = collections.Counter()
    with tempfile.TemporaryDirectory() as tmp:
        startwert = ab
        while len(aus) < anzahl:
            neu, grund = beispiele(startwert, teil, Path(tmp))
            if grund:
                beschnitten[grund] += 1
            aus += neu
            startwert += 1
            if startwert - ab > 4 * anzahl:
                raise RuntimeError("Der gesperrte Leser nimmt fast alles weg.")
    return aus[:anzahl], beschnitten


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--teil", choices=TEILE, required=True)
    ap.add_argument("--anzahl", type=int, required=True)
    ap.add_argument("--aus", type=Path, required=True)
    a = ap.parse_args(argv)
    daten, beschnitten = erzeuge(a.teil, a.anzahl)
    a.aus.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in daten), encoding="utf-8")
    fehlt = sum('"enthalten": false' in x["messages"][-1]["content"] for x in daten)
    print(f"{len(daten)} Beispiele, davon {fehlt} ohne Treffer; vom gesperrten Leser beschnitten und verworfen: {beschnitten["person"]} Unterlagen wegen der Personensperre, {beschnitten["tabelle"]} wegen der Tabellensperre")
    return 0


if __name__ == "__main__":
    sys.exit(main())
