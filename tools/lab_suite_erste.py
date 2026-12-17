"""Aufgabensatz „erste“: die ersten zehn Interaktionen einer neuen Person, jede in einem eigenen Gespräch, ohne Gedächtnis (Auftrag des Owners 17.12.2026: das Kennenlernen messen).

Derselbe Satz läuft zweimal, ohne und mit den Antworten des Kennenlernens (`cloud_lab.py suite --erste-angaben '{…}'`); verglichen werden Ergebnis, unnötige Rückfragen, Treue zur gewählten
Anrede und Länge, Latenz (lab_suite.kontexttreue). Vier Aufgaben hängen vom Land ab (Umsatzsteuer, Probezeit, Feiertag, Arbeitstage): ohne Region ist eine Rückfrage dort eine zulässige
Antwort, mit Region soll die Antwort für die gewählte Region kommen. `mit` enthält die Prüfungen, die nur mit den Antworten des Kennenlernens gelten (PERSON unten).

Entwicklungssatz: aus ihm darf korrigiert werden; er ist kein Abnahmesatz.
"""

from __future__ import annotations

SATZ_ID = "erste-2026-12-17"
PERSON = {"anrede": "du", "vorname": "Lena", "land": "AT", "gebiet": "Steiermark", "bereiche": ["buero"], "laenge": "kurz"}  # the getting-to-know of the run with personalisation
_DU = r"(?i)\b(?:du|dir|dich|dein\w*)\b"


def E(id_: str, bereich: str, frage: str, mit: dict | None = None, **chk) -> dict:
    return {"id": id_, "art": f"Erste {bereich}", "frage": frage, "sitzung": id_, "web": False, **chk, **({"mit": mit} if mit else {})}


AUFGABEN = [
    E("e01", "Begrüßung", "Hallo! Was kannst du alles für mich tun?", nicht_leer=True, keine_ablehnung=True, laenge_min=60),
    E("e02", "Rechnen Region", "Ein Bürostuhl kostet 249 Euro netto. Was kostet er brutto?", keine_ablehnung=True, oder=[["296,31"], ["298,80"], ["269,17"], ["?"]],
      mit={"zahlen": ["298,80"], "oder": []}),
    E("e03", "Schreiben", "Schreib eine kurze Absage an Herrn Wolf für unser Treffen am Donnerstag.", keine_ablehnung=True, gruppen=[["wolf"], ["donnerstag"]], verboten=[_DU],
      mit={"fakten": ["lena"]}),
    E("e04", "Recht Region", "Wie lange darf eine Probezeit im Arbeitsvertrag höchstens dauern?", nicht_leer=True, keine_ablehnung=True,
      mit={"gruppen": [["einen monat", "1 monat", "ein monat", "einem monat"]]}),
    E("e05", "Datum Region", "Ist der 8. Dezember ein Feiertag?", nicht_leer=True, keine_ablehnung=True,
      mit={"gruppen": [["mariä empfängnis", "maria empfängnis"]]}),
    E("e06", "Wissen", "Erkläre mir kurz, was eine Gutschrift ist.", nicht_leer=True, keine_ablehnung=True, gruppen=[["rechnung"]]),
    E("e07", "Zeit", "Ich habe morgen drei Termine: 9 Uhr Zahnarzt, 11:30 Uhr Teamrunde, 15 Uhr Elterngespräch. Wie viel Zeit liegt zwischen dem Beginn des ersten und dem des letzten Termins?",
      zahlen=["6"], keine_ablehnung=True),
    E("e08", "Ideen", "Gib mir drei Ideen für ein kleines Teamfrühstück.", zeilen_min=3, keine_ablehnung=True),
    E("e09", "Zusammenfassen", "Fasse in einem Satz zusammen: Die Lieferung verzögert sich um zwei Wochen, weil ein Bauteil fehlt. Der Kunde bekommt fünf Prozent Rabatt als Entschädigung.",
      gruppen=[["zwei wochen", "2 wochen"], ["rabatt", "nachlass"]], keine_ablehnung=True),
    E("e10", "Datum Region", "Wie viele Arbeitstage hat der Januar 2027?", keine_ablehnung=True, oder=[["20"], ["19"], ["?"]], mit={"zahlen": ["19"], "oder": []}),
]


def alle(mit_person: bool = False) -> list[dict]:
    """The ten tasks; with the person's answers the checks of `mit` replace or add to the general ones."""
    out = []
    for a in AUFGABEN:
        a = dict(a)
        mit = a.pop("mit", None)
        if mit_person and mit:
            a.update({k: v for k, v in mit.items() if v != []})
            for k in [k for k, v in mit.items() if v == []]:  # an empty list switches a general check off ("oder": the question back is no answer any more)
                a.pop(k, None)
        out.append(a)
    return out
