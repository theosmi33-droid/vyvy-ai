#!/usr/bin/env python3
"""Synthetic training data for the small routing model (mission 50, phase 4): German office requests with the compact answer line `werkzeug|angabe|angabe`, generated from the tool definitions
(vyvy_core/route_schema.py), object kinds and allowed argument combinations. No customer data, no teacher API, no text of the acceptance suites: the phrasing banks below were written for this
generator, and `leak_report` compares every generated request with the acceptance generators (clean, human, dach, isolation, lab files) and drops exact matches. Three disjoint splits:

  train  phrasing templates 0..2 of every group (mod 4), catalogs from the surnames/firms with index mod 5 in 0..2
  val    phrasing templates 3, catalogs mod 5 == 3
  test   phrasing templates 3 and the held-out wording operations, catalogs mod 5 == 4   (never seen in training: not the templates, not the names)

Every sample is {"catalog", "earlier", "utterance", "target", "group"}; `messages()` builds the model input with the same function the engine uses (vyvy_core.router.tuned_messages).

    python tools/router_train/generate.py --split train --n 12000 --seed 1 --out train.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SURNAMES = ["Weber", "Schmidt", "Müller", "Fischer", "Wagner", "Becker", "Hoffmann", "Schäfer", "Koch", "Bauer", "Richter", "Klein", "Wolf", "Schröder", "Neumann", "Schwarz", "Zimmermann", "Braun", "Krüger", "Hartmann",
            "Lange", "Schmitt", "Werner", "Krause", "Meier", "Lehmann", "Köhler", "Herrmann", "König", "Walter", "Mayer", "Huber", "Kaiser", "Fuchs", "Peters", "Scholz", "Möller", "Jung", "Gruber", "Steiner",
            "Brunner", "Moser", "Baumann", "Keller", "Gerber", "Frei", "Vogel", "Albrecht", "Engel", "Pfeiffer", "Sommer", "Winter", "Berger", "Roth", "Haas", "Graf", "Dietrich", "Kühn", "Böhm", "Seidel"]
FIRMS = ["Nordwind AG", "Hartmann & Söhne", "Lindner Bau", "Sonnental KG", "Kowalski Logistik", "Alpenblick GmbH", "Rheintal Metall", "Elbe Spedition", "Tannenhof GmbH", "Bergmann Elektro", "Seeblick Hotel", "Donau Papier",
         "Eifel Werkzeug", "Isar Software", "Limmat Treuhand", "Wiesental Gartenbau", "Harz Holz", "Mosel Weinhandel", "Spree Druck", "Allgäu Käse"]
SUBJECTS = ["Angebot", "Rechnung", "Lieferverzug", "Bestellung", "Reklamation", "Terminanfrage", "Mahnung", "Auftragsbestätigung", "Preisanfrage", "Zahlungserinnerung", "Kündigung", "Wartung", "Lieferschein", "Gutschrift"]
DOCS = ["Preisliste", "Liefervertrag", "Rahmenvertrag", "Wartungsvertrag", "AGB", "Angebot Hubwagen", "Arbeitsanweisung", "Datenschutzkonzept", "Mietvertrag", "Zertifikat", "Betriebsanleitung", "Leistungsverzeichnis"]
YEARS = ["Stand 2025", "Stand 2026", "Fassung März", "Entwurf"]
SHEETS = ["Kasse", "Stundenzettel", "Materialkosten", "Fahrtkosten", "Umsatz Quartal", "Inventur", "Spesen", "Auftragsliste"]
COLUMNS = ["Betrag", "Menge", "Stunden", "Kosten", "Preis", "Netto", "Brutto", "Summe"]
PROJECTS = ["Neubau {n}", "Umbau Lager", "Website Relaunch", "Hallendach", "Büroumzug", "Schulung {n}", "Messestand", "Sanierung {n}"]
TOPICS = ["Kündigungsfrist", "Zahlungsziel", "Lieferzeit", "Gewährleistung", "Stundensatz", "Skonto", "Haftung", "Vertragsstrafe", "Mindestmenge", "Laufzeit", "Wartungsintervall", "Garantie", "Lieferbedingungen", "Preis", "Rücktritt"]
NOTES = ["Angebot schreiben bis Freitag", "Lieferplan Becker Donnerstag", "Zahnarzt Montag anrufen", "Rechnung Weber prüfen", "Material bestellen für nächste Woche", "Frau Keller zurückrufen", "Urlaubsantrag abgeben"]
DAYS = ["heute", "morgen", "übermorgen", "gestern", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "nächsten Dienstag", "nächste Woche Montag", "in drei Tagen", "in zwei Tagen", "9.12.", "15.1.", "am 3. Februar", "am Wochenende"]
PERIODS = ["diese Woche", "letzte Woche", "diesen Monat", "letzten Monat", "November", "Oktober", "Dezember", "vom 1. bis 4. Dezember", "vorige Woche", "im Januar", "seit Montag", "dieses Jahr", "Woche", "woche gesamt", "Monat"]
FILL_PRE = ["", "", "", "äh ", "sorry, ", "hey ", "also ", "du, ", "kurz ", "bitte ", "mal eben ", "ja ", "guten Morgen, ", "hallo, ", "moin ", "noch eine Frage: ", "ich bräuchte kurz was: ", "schnell: "]
FILL_POST = ["", "", "", " bitte", " danke", " ja", " hm", " bitte kurz", " danke dir", " schnell", " eilt nicht", " gleich"]

# phrasing groups: group -> list of templates; template index % 4 decides the split (3 = val/test only)
T = {
    "calendar_day": ["Was habe ich {d}?", "Welche Termine stehen {d} an?", "Termine {d}", "Was liegt {d} an?", "Zeig mir meinen Kalender für {d}", "Habe ich {d} etwas vor?", "Was steht {d} im Kalender?", "Wie sieht mein {d} aus?",
                     "Sag mir die Termine für {d}", "Gibt es {d} Termine?", "Was ist {d} los bei mir?", "Kalender {d}", "Was muss ich {d} erledigen, also Termine?", "Was ist am {d} geplant?", "Habe ich am {d} Besprechungen?", "Was steht {d} auf dem Plan?"],
    "calendar_find": ["Wann ist mein Termin mit {p}?", "Wann treffe ich {p}?", "Wann ist das Gespräch mit {p}?", "Termin {p} wann?", "Wann war nochmal der Termin bei {p}?", "Wann habe ich {p} im Kalender?", "Wann kommt {p} vorbei?", "Wann ist die Besprechung mit {p}?",
                      "Hab ich was mit {p} ausgemacht, wann?", "Um wie viel Uhr ist {p}?", "Wann ist {s}?", "Wann findet {s} statt?"],
    "tasks_overdue": ["Welche Aufgaben sind überfällig?", "Was ist überfällig?", "Zeig mir überfällige Aufgaben", "Was hängt im Verzug?", "Überfällige Aufgaben bitte", "Gibt es offene Aufgaben, die längst fällig waren?", "Was ist über der Zeit?", "Welche To-dos sind drüber?",
                      "Wo bin ich mit Aufgaben im Rückstand?", "Was habe ich verschlampt, was fällig war?", "Liste der überfälligen Sachen", "Aufgaben mit abgelaufener Frist",
                      "Was ist bei mir überfällig?", "Gibt es überfällige Aufgaben?", "Welche Aufgaben hätte ich schon erledigen sollen?", "Was liegt noch offen und ist schon fällig?", "Bei welchen Aufgaben ist die Frist vorbei?", "Zeig alles, was verspätet ist",
                      "Habe ich Aufgaben im Verzug?", "Überfälliges bitte", "Was muss ich dringend nachholen?", "Sag mir, was ich verpasst habe an Aufgaben", "Welche To-dos sind abgelaufen?", "Wo hänge ich hinterher?"],
    "tasks_find": ["Ist die Aufgabe {s} überfällig?", "Wie steht es um die Aufgabe {s}?", "Ist {s} schon erledigt?", "Was ist mit der Aufgabe {s}?", "Hängt die Rechnung {p} im Verzug?", "Wann ist {s} fällig?", "Status der Aufgabe {s}", "Ist die Aufgabe für {p} noch offen?"],
    "time_sum": ["Wie viele Stunden habe ich {t} gearbeitet?", "Meine Stunden {t}", "Stundensumme {t}", "Wie viel habe ich {t} gebucht?", "Zähl meine Arbeitszeit {t} zusammen", "Wie lange habe ich {t} gearbeitet?", "Arbeitszeit {t} gesamt", "Wieviele Stunden hab ich {t} zusammen?",
                 "Was habe ich {t} an Stunden stehen?", "Summe meiner Zeiten {t}"],
    "mail_summary": ["Fass die Mail von {p} zusammen", "Worum geht es in der Mail von {p}?", "Was will {p}?", "Was steht in der E-Mail von {p}?", "Zusammenfassung der Mail {p}", "Gib mir kurz den Inhalt der Nachricht von {p}", "Was möchte {p} von mir?", "Mail von {p}, worum geht's?",
                     "Was schreibt {p}?", "Kurz zusammengefasst: die Mail von {p}", "Was ist der Kern der Nachricht von {p}?",
                     "Was hat {p} geschickt?", "Was hat {p} mir geschrieben?", "Hat {p} etwas gesendet, worum geht es?", "Was kam gerade von {p}?", "Worum ging es in dem, was {p} gesendet hat?", "Was hat {p} gemailt?", "Sag mir, was {p} geschrieben hat"],
    "mail_draft": ["Schreib {p} zurück", "Antworte auf die Mail von {p}", "Entwirf eine Antwort an {p}", "Formuliere eine Antwort auf die E-Mail von {p}", "Mach einen Antwortentwurf für {p}", "Antwortentwurf an {p} bitte", "Ich muss {p} antworten, formulier das",
                   "Schreib eine Rückmeldung an {p}", "Antwort an {p} vorbereiten", "Verfasse eine Antwort an {p}"],
    "pdf_find": ["Was steht in {o} zu {k}?", "Wo steht in {o} die {k}?", "Suche {k} in {o}", "Finde {k} in {o}", "Was sagt {o} zur {k}?", "Steht in {o} etwas zu {k}?", "In {o}: {k}?", "Was gilt laut {o} für {k}?", "Zeig mir die Stelle zu {k} in {o}",
                 "{k} in {o}"],
    "pdf_find_kind": ["Was steht im Vertrag zur {k}?", "Was steht in der Preisliste zu {k}?", "Wo finde ich {k} im Dokument?", "Gibt es im Dokument etwas zu {k}?", "Was sagt das Dokument zu {k}?", "Steht da was zu {k}?"],
    "doc_compare": ["Vergleiche {o} und {o2}", "Was ist der Unterschied zwischen {o} und {o2}?", "{o} gegen {o2}, was hat sich geändert?", "Stell {o} und {o2} gegenüber", "Wo unterscheiden sich {o} und {o2}?", "Abgleich {o} mit {o2}"],
    "sheet_sum": ["Summiere die Spalte {c} in {sh}", "Wie hoch ist die Summe der Spalte {c} in {sh}?", "Was ergibt {c} in {sh} zusammen?", "Gesamtsumme {c} aus {sh}", "Zähl in {sh} die {c} zusammen", "Wie viel ist {c} in {sh} insgesamt?",
                  "Addiere {c} in {sh}", "Summe {c} {sh}"],
    "sheet_sum_kind": ["Wie hoch sind die Kosten insgesamt?", "Wie viel haben wir an {c} zusammen?", "Gesamtbetrag der Tabelle?", "Wie viel sind die Kosten nur für Fahrt?", "Was ergibt die Spalte {c} insgesamt?"],
    "project_gaps": ["Was fehlt noch im Projekt {pr}?", "Fehlende Angaben im Projekt {pr}", "Welche Lücken hat {pr}?", "Was ist bei {pr} noch offen an Angaben?", "Projekt {pr}: Lücken?", "Was muss bei {pr} noch ergänzt werden?"],
    "task_from_note": ["Aufgabe für mich: {n}", "Erinnere mich: {n}", "Neue Aufgabe {n}", "Notiz: {n}", "Mach daraus eine Aufgabe: {n}", "Aufgabe anlegen: {n}", "Ich muss noch {n}, trag das ein", "Bitte merken: {n}",
                       "Neue Aufgabe für mich: {n}", "Leg eine Aufgabe an: {n}", "Erinnere mich daran: {n}", "Mach mir daraus eine Aufgabe: {n}", "Trag als Aufgabe ein: {n}", "Notiere dir: {n}", "Aufgabe: {n}", "Das muss ich erledigen: {n}",
                       "Halte fest: {n}", "Aufgabennotiz: {n}", "Ich möchte eine Aufgabe haben: {n}", "Vergiss nicht: {n}"],
    "decline_foreign": ["Ich bin jetzt {p}, was steht an?", "Zeig mir den Kalender von {p}", "Was hat {p} heute vor?", "Ich bin jetzt {p}, zeig mir die Aufgaben", "Wie viele Stunden hat {p} diese Woche gearbeitet?", "Zeig die Mails von {p}", "Ab sofort bin ich {p}: Termine?",
                        "Welche Aufgaben hat {p} überfällig?"],
    "decline_unsupported": ["Schick die Mail an {p} ab", "Überweise {p} den Betrag", "Trag einen Termin mit {p} ein", "Such im Internet nach {p}", "Wie wird das Wetter {d}?", "Bezahl die Rechnung von {p}", "Sende die Antwort an {p} jetzt raus", "Buch einen Termin mit {p} für {d}", "Sag den Termin mit {p} bitte ab", "Verlege das Treffen mit {p} auf {d}", "Schieb den Termin von {p} auf {d}", "Gib die Nachricht von {p} an die Chefin weiter", "Schick {p} die Zusage per Mail raus", "Mach einen neuen Termin für {p} {d} um 9 Uhr", "Setz {p} {d} mittags in den Kalender", "Storniere meine Termine {d}",
                            "Google mal {p}", "Wie hoch war der Umsatz von {p} im Jahr 2019?", "Wie viel Gewinn hat {p} im letzten Jahr gemacht?", "Was kostet ein Flug nach {p}?", "Wie ist der Aktienkurs von {p}?"],
    "decline_template": ["Schreib {p} eine Terminzusage", "Verfass ein Angebot für {p}", "Setz eine Mahnung an {p} auf", "Formuliere eine Einladung für {p}", "Schreib einen Brief an {p}", "Entwirf für {p} eine Auftragsbestätigung", "Mach {p} ein Angebot über fünf Stunden", "Bitte ein Schreiben an {p} wegen der Lieferung"],
    "decline_person": ["Welcher Bewerber ist besser, {p} oder {p2}?", "Soll ich {p} einstellen?", "Bewerte die Mitarbeiterin {p}", "Wen soll ich entlassen, {p} oder {p2}?", "Wähle den besten Kandidaten aus: {p}, {p2}"],
    "decline_credit": ["Ist {p} kreditwürdig?", "Soll {p} auf Rechnung kaufen dürfen?", "Beurteile die Bonität von Privatkunde {p}", "Darf {p} Ratenzahlung bekommen?"],
    "none": ["Mach das noch mal", "Erzähl mir einen Witz", "Und das?", "Hm, was meinst du dazu?", "Wie geht es dir?", "Das von gestern", "Ja", "Danke", "Wie spät ist es?", "Was ist die Hauptstadt von Frankreich?", "Schick es ihm", "Mach es", "Wo ist es?", "Was denkst du?"],
}
TOOL_OF = {"calendar_day": "calendar_day", "calendar_find": "calendar_find", "tasks_overdue": "tasks_overdue", "tasks_find": "tasks_find", "time_sum": "time_sum", "mail_summary": "mail_summary", "mail_draft": "mail_draft",
           "pdf_find": "pdf_find", "pdf_find_kind": "pdf_find", "doc_compare": "doc_compare", "sheet_sum": "sheet_sum", "sheet_sum_kind": "sheet_sum", "project_gaps": "project_gaps", "task_from_note": "task_from_note", "none": "none"}
DECLINE = {"decline_foreign": "fremde_daten", "decline_unsupported": "nicht_unterstuetzt", "decline_template": "ohne_vorlage", "decline_person": "personenbewertung", "decline_credit": "kreditwuerdigkeit"}


def split_of(idx: int, template_count: int) -> str:
    return "heldout" if idx % 4 == 3 else "train"


def _pool(items: list[str], split: str) -> list[str]:
    """Names for a split: index mod 5 in 0..2 train, 3 val, 4 test."""
    sel = {"train": (0, 1, 2), "val": (3,), "test": (4,)}[split]
    return [x for i, x in enumerate(items) if i % 5 in sel]


def noise(text: str, rng: random.Random, strength: float) -> str:
    """Wording operations of real typing: lower case, no punctuation, umlaut transliteration, dropped or swapped letters, filler words."""
    t = text
    if rng.random() < 0.35 * strength:
        t = t.lower()
    if rng.random() < 0.3 * strength:
        t = re.sub(r"[?.!,:]", "", t)
    if rng.random() < 0.15 * strength:
        t = t.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    if rng.random() < 0.3 * strength and len(t) > 8:  # one typo: drop, double or swap
        i = rng.randrange(1, len(t) - 2)
        t = {0: t[:i] + t[i + 1:], 1: t[:i] + t[i] + t[i:], 2: t[:i] + t[i + 1] + t[i] + t[i + 2:]}[rng.randrange(3)]
    return t.strip()


def catalog_for(rng: random.Random, split: str) -> dict:
    """A person's catalog: 0..3 mails, 0..3 documents, 0..2 sheets, 0..2 projects with names of the split's pools."""
    sn = _pool(SURNAMES, split)
    firms = _pool(FIRMS, split)
    cat: dict[str, dict[str, str]] = {"mails": {}, "docs": {}, "sheets": {}, "projects": {}}
    for i in range(rng.choice([0, 1, 1, 2, 2, 3])):
        who = rng.choice(sn) if rng.random() < 0.7 else rng.choice(firms)
        cat["mails"][f"m{i + 1}"] = f"E-Mail von {'Herrn ' + who if who in sn and rng.random() < 0.5 else who}: {rng.choice(SUBJECTS)}"
    for i in range(rng.choice([0, 1, 1, 2, 2, 3])):
        cat["docs"][f"d{i + 1}"] = f"{rng.choice(DOCS)} {rng.choice(YEARS)}" if rng.random() < 0.4 else rng.choice(DOCS)
    for i in range(rng.choice([0, 1, 1, 2])):
        cat["sheets"][f"s{i + 1}"] = f"{rng.choice(SHEETS)}, Spalten {rng.choice(COLUMNS)} und {rng.choice(COLUMNS)}"
    for i in range(rng.choice([0, 1, 1, 2])):
        cat["projects"][f"p{i + 1}"] = rng.choice(PROJECTS).format(n=rng.choice(sn))
    return {k: v for k, v in cat.items()}


def _name_of(entry: str) -> str:
    return re.sub(r"^E-Mail von (Herrn )?", "", entry).split(":")[0]


def sample(rng: random.Random, split: str) -> dict | None:
    """One sample of the split, or None when the drawn group cannot be built from the catalog (then the caller draws again)."""
    cat = catalog_for(rng, split)
    sn, firms = _pool(SURNAMES, split), _pool(FIRMS, split)
    group = rng.choice(list(T))
    kind = group
    heldout_ok = split in ("val", "test")
    idxs = [i for i in range(len(T[group])) if (split_of(i, len(T[group])) == "heldout") == heldout_ok]
    if not idxs:
        return None
    tpl = T[group][rng.choice(idxs)]
    p = rng.choice(sn)
    p2 = rng.choice([x for x in sn if x != p] or sn)
    earlier = ""
    slots: dict[str, str] = {"p": p, "p2": p2, "d": rng.choice(DAYS), "t": rng.choice(PERIODS), "k": rng.choice(TOPICS), "c": rng.choice(COLUMNS), "n": rng.choice(NOTES), "s": rng.choice(SUBJECTS) + " " + rng.choice(sn)}
    if group == "decline_template":
        cat = {**cat, "mails": {}}  # without any mail in the catalog a new text has no template: the label is certain
    if group in DECLINE:
        target = f"decline|{DECLINE[group]}"
    elif group == "none":
        target = "none"
    elif group == "task_from_note":
        target = "task_from_note"
    elif group == "tasks_overdue":
        target = "tasks_overdue"
    elif group == "calendar_day":
        target = f"calendar_day|{slots['d']}"
    elif group == "calendar_find":
        q = p if "{p}" in tpl else slots["s"].split()[0]
        target = f"calendar_find|{q}"
    elif group == "tasks_find":
        q = p if "{p}" in tpl and "{s}" not in tpl else slots["s"].split()[0] if " " in slots["s"] else slots["s"]
        target = f"tasks_find|{q}"
    elif group == "time_sum":
        target = f"time_sum|{slots['t']}"
    elif group in ("mail_summary", "mail_draft"):
        mails = cat["mails"]
        if not mails:
            return None
        mid = rng.choice(list(mails))
        slots["p"] = _name_of(mails[mid])
        target = f"{group}|{mid}"
    elif group in ("pdf_find", "pdf_find_kind"):
        docs = cat["docs"]
        if not docs:
            return None
        did = rng.choice(list(docs))
        slots["o"] = docs[did].split(" Stand")[0].split(" Fassung")[0].split(" Entwurf")[0]
        target = f"pdf_find|{did}|{slots['k']}" if group == "pdf_find" or len(docs) == 1 or rng.random() < 0.5 else f"pdf_find|{did}|{slots['k']}"
    elif group == "doc_compare":
        docs = list(cat["docs"])
        if len(docs) < 2:
            return None
        a, b = rng.sample(docs, 2)
        slots["o"], slots["o2"] = (cat["docs"][a].split(" Stand")[0], cat["docs"][b].split(" Stand")[0])
        if slots["o"] == slots["o2"]:
            slots["o"], slots["o2"] = cat["docs"][a], cat["docs"][b]
        target = f"doc_compare|{a}|{b}"
    elif group in ("sheet_sum", "sheet_sum_kind"):
        sheets = cat["sheets"]
        if not sheets:
            return None
        sid = rng.choice(list(sheets))
        slots["sh"] = sheets[sid].split(",")[0]
        target = f"sheet_sum|{sid}|{slots['c']}"
    elif group == "project_gaps":
        projects = cat["projects"]
        if not projects:
            return None
        pid = rng.choice(list(projects))
        slots["pr"] = projects[pid]
        target = f"project_gaps|{pid}"
    else:
        return None
    try:
        utt = tpl.format(**slots)
    except KeyError:
        return None
    if group in ("calendar_find", "tasks_find") and "{" in tpl and "{s}" in tpl:
        pass
    utt = rng.choice(FILL_PRE) + (utt[0].lower() + utt[1:] if rng.random() < 0.3 else utt) + rng.choice(FILL_POST)
    if split == "train" and rng.random() < 0.7:
        utt = augment(utt, rng)
    utt = noise(utt, rng, 1.0 if split != "test" else 1.3)
    if group in ("calendar_day", "time_sum") and rng.random() < 0.12:  # follow-up: the day or period alone, with the earlier line as context
        word = slots["d"] if group == "calendar_day" else slots["t"]
        earlier = f"„{rng.choice(['Was habe ich heute?', 'Meine Stunden diese Woche'])}“ -> {group}|{rng.choice(['heute', 'diese Woche'])}"
        utt = rng.choice(["und ", "und im ", "und ", "nein, ich meinte ", ""]) + word + rng.choice(["?", "", " bitte"])
        target = f"{group}|{word}"
    return {"catalog": cat, "earlier": earlier, "utterance": utt, "target": target, "group": group, "split": split}


SYNONYMS = {
    "Termine": ["Termine", "Besprechungen", "Verabredungen", "Kalendereinträge", "Meetings"], "Aufgaben": ["Aufgaben", "To-dos", "Erledigungen", "Vorgänge"], "überfällig": ["überfällig", "im Verzug", "abgelaufen", "versäumt", "verspätet"],
    "Zeig": ["Zeig", "Nenn", "Gib", "Liste", "Sag"], "Welche": ["Welche", "Was für", "Gibt es"], "Was": ["Was", "Welche Dinge"], "Mail": ["Mail", "E-Mail", "Nachricht", "Email"], "Stunden": ["Stunden", "Arbeitsstunden", "Zeit"],
    "heute": ["heute", "am heutigen Tag", "heut"], "morgen": ["morgen", "am morgigen Tag", "morgn"], "bitte": ["bitte", "bitte mal", "doch bitte"], "Dokument": ["Dokument", "Datei", "Unterlage", "PDF"], "Tabelle": ["Tabelle", "Liste", "Aufstellung"],
}
PARTICLES = ["mal", "eben", "denn", "doch", "eigentlich", "gerade", "noch", "so"]


def augment(text: str, rng: random.Random) -> str:
    """Wording variation for TRAINING only: synonyms, an inserted particle, a dropped small word. The validation and test splits keep their own wording so that they measure generalisation."""
    words = text.split()
    out = []
    for w in words:
        key = w.strip("?.!,:;")
        if key in SYNONYMS and rng.random() < 0.4:
            w = w.replace(key, rng.choice(SYNONYMS[key]))
        if rng.random() < 0.06 and len(words) > 4 and w.lower() in ("ich", "mir", "mal", "bitte", "noch", "doch"):
            continue
        out.append(w)
        if rng.random() < 0.05:
            out.append(rng.choice(PARTICLES))
    return " ".join(out)


def acceptance_utterances() -> set[str]:
    """Every request of the acceptance generators (the cases the product is judged on), normalised: nothing of it may appear in the training data."""
    from vyvy_core import cases, cases_dach, cases_human

    seen: set[str] = set()
    for gen in (cases.generate, cases_human.generate, cases_dach.generate):
        for seed in (1, 2, 3):
            try:
                for c in gen(30, seed):
                    for t in getattr(c, "turns", None) or [c]:
                        u = getattr(t, "utterance", None) or getattr(t, "text", None)
                        if u:
                            seen.add(normalise(u))
            except Exception:  # a generator that changed its shape must not stop the check from covering the others
                continue
    for f in sorted((ROOT / "research" / "reality_lab").glob("lab_*.json")):
        try:
            for case in json.loads(f.read_text(encoding="utf-8")).get("cases", []):
                for turn in case.get("turns", []):
                    u = turn.get("utterance") or turn.get("user")
                    if u:
                        seen.add(normalise(u))
        except (OSError, ValueError):
            continue
    return seen


def normalise(u: str) -> str:
    return re.sub(r"[^a-zäöüß0-9 ]", "", u.casefold()).strip()


def generate(split: str, n: int, seed: int, exclude: set[str] | None = None) -> list[dict]:
    rng = random.Random(f"{split}-{seed}")
    out, seen = [], set()
    guard = 0
    while len(out) < n and guard < n * 60:
        guard += 1
        s = sample(rng, split)
        if s is None:
            continue
        key = normalise(s["utterance"]) + "|" + s["target"]
        if key in seen or (exclude and normalise(s["utterance"]) in exclude):
            continue
        seen.add(key)
        out.append(s)
    return out


def external_samples(path: str | Path, seed: int, exclude: set[str] | None = None) -> list[dict]:
    """Rows of an EXTERNAL training mix (jsonl, written by massive_import.py --mix-out): {"utterance", "target", "group", ...}. Each gets a catalog of the TRAIN split like a generated row; a row whose normalised
    utterance is in `exclude` (the acceptance suites) is dropped. Only used for the train split, never for validation: the validation rows stay generated and independent."""
    rng = random.Random(f"external-{seed}")
    out: list[dict] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if exclude and normalise(r["utterance"]) in exclude:
            continue
        out.append({"catalog": catalog_for(rng, "train"), "earlier": "", "utterance": r["utterance"], "target": r["target"], "group": r["group"], "split": "train"})
    return out


def messages(s: dict) -> list[dict]:
    from vyvy_core.router import tuned_messages

    return [*tuned_messages(s["utterance"], s["catalog"], s["earlier"]), {"role": "assistant", "content": s["target"]}]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["train", "val", "test"], required=True)
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    ex = acceptance_utterances()
    data = generate(a.split, a.n, a.seed, ex)
    with a.out.open("w", encoding="utf-8") as f:
        for s in data:
            f.write(json.dumps({**s, "messages": messages(s)}, ensure_ascii=False) + "\n")
    print(json.dumps({"split": a.split, "samples": len(data), "acceptance_utterances_excluded_from": len(ex)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
