#!/usr/bin/env python3
"""Deterministic German training lines for the contract 2 intents the teacher synthesis has not yet covered.

Why this exists. On 04.12.2026 the coverage gate (tools/train_coverage.py) saw 9 of 24 intents with at least 30 distinct lines;
15 intents had 0 to 24. The teacher synthesis (training/synthesize.py, Kaggle) writes them, slowly, and its labels are a second
model's reading of a sentence. This generator is a second, independent source: every sentence is composed from a frame and from
slot values, so the label (intent, timeframe, entity, content) is known from the construction and not guessed by any model.

What the three label sources mean (kept apart on purpose, see the sidecar file):
  gold          written by a person for a holdout or a benchmark (never used here, never trained on)
  deterministic composed by this file; the label follows from the frame and the slot values
  teacher       a model's label, kept only where a second blind pass agrees (training/synthesize.py)

Rules of the construction.
  * Slot values appear in the sentence as written (entity: the name with its title, "Herrn Odenthal"; content: the words of the
    request). A typo or a lower-casing is applied only if the slot is still found afterwards; otherwise the plain sentence stays.
  * timeframe is set only when the sentence says it: today, tomorrow or "diese/nächste Woche"; a weekday or a month is null.
  * Sending, paying, deleting goals, prioritising, checking conflicts and other people's affairs are `unknown`; they are built
    here as contrast to the same frames (the boundary the DETAILED prompt names), not as noise.
  * Corrections ("Löschen – nee, doch abhaken") and negations ("nicht löschen, sondern abhaken") carry the label of what the
    speaker ends up asking for; both parts use the same task title, so the answer is decided by the sentence.
  * No sentence of a holdout, a development set or a sealed set was read to write the frames. Every sentence goes through the filter
    of tools/build_unknown_hard.py (lexical lock against every holdout at 0.8, the existing training data, the unknown boundary at
    0.85); the semantic check runs in the Data check workflow.
  * Persons and companies are invented.

    python tools/build_c2_deterministic.py            # write data/train/vyvy_c2_det_v1.jsonl and its sidecar
    python tools/build_c2_deterministic.py --check    # the committed files match the generator
    python tools/build_c2_deterministic.py --sample 60 --seed 3   # unlabeled sample for an independent reading (stdout)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "runner"))

import bench  # noqa: E402
import build_unknown_hard as hard  # noqa: E402
import check_c2_sets_leak as check_c2  # noqa: E402
from check_c2_sets_leak import split_where  # noqa: E402
from build_train_data import typo  # noqa: E402
from check_holdout_leak import find_leaks as lock_find  # noqa: E402

OUT = ROOT / "data" / "train" / "vyvy_c2_det_v1.jsonl"
SIDECAR = ROOT / "data" / "train" / "vyvy_c2_det_v1.json"
GENERATOR_VERSION = 2
SEED = 2026_12_04

QUOTAS = {
    "appointments_search": 90, "tasks_search": 90, "emails_search": 90, "email_thread_summary": 90, "reschedule_task": 90,
    "delete_task": 80, "complete_task": 80, "write_email": 90, "draft_reply": 90, "start_timer": 80, "stop_timer": 80,
    "create_project": 80, "create_goal": 80, "complete_goal": 80, "help_lookup": 90, "unknown": 160,
}

# ── Invented names and topics ──────────────────────────────────────────────────

SURNAMES_M = ["Odenthal", "Brandtner", "Kappler", "Zehetmair", "Lindqvist", "Hartinger", "Dolezal", "Moosleitner", "Reinke", "Wirnsperger",
              "Tschudi", "Baumgartl", "Eichhorn", "Vukovic", "Pfaffinger", "Steinbacher", "Kellerhals", "Obermaier", "Rademacher", "Gnadl"]
SURNAMES_F = ["Hasselmann", "Ruppert", "Zimmerli", "Aschauer", "Nowotny", "Fehrenbach", "Kirchgessner", "Stoiber-Lang", "Marquardt", "Tiefenthaler",
              "Wallner", "Sperling", "Osterkamp", "Brunner-Keller", "Haidinger", "Lehmkuhl", "Pichler", "Schwarzenbach", "Dreyer", "Ostermann"]
COMPANIES = ["Firma Dolezal", "Elektro Hartinger", "Bäckerei Moosleitner", "Steuerbüro Brandtner", "Tischlerei Wirnsperger", "Autohaus Reinke",
             "Heizungsbau Zehetmair", "Gärtnerei Kellerhals", "Metzgerei Steinbacher", "Malerbetrieb Ostermann", "Spedition Obermaier",
             "Kanzlei Rademacher", "Druckerei Tiefenthaler", "Getränkehandel Pichler", "Fliesen Schwarzenbach", "Immobilien Lehmkuhl",
             "Reisebüro Sperling", "Optik Haidinger", "Zimmerei Gnadl", "Verlag Marquardt"]

TASKS = ["Angebot für Familie Aydin schreiben", "Rechnung 2043 prüfen", "Fenster bestellen", "Wartungsvertrag kündigen", "Steuerunterlagen sortieren",
         "Lieferschein abheften", "Gerüst für die Fassade anfragen", "Urlaubsplan abstimmen", "Kasse zählen", "Dienstwagen zum TÜV bringen",
         "Mahnung an Bäckerei Moosleitner vorbereiten", "Praktikumsplatz ausschreiben", "Kundenliste aktualisieren", "Schlüssel nachmachen lassen",
         "Preisliste drucken", "Versicherung anrufen", "Messestand planen", "Rauchmelder prüfen lassen", "Inventur vorbereiten", "Webseite Öffnungszeiten ändern",
         "Reisekosten abrechnen", "Protokoll der Sitzung tippen", "Bestellung bei Elektro Hartinger kontrollieren", "Zählerstand ablesen", "Visitenkarten nachbestellen",
         "Stellenanzeige korrigieren", "Büromaterial auffüllen", "Nachlieferung reklamieren", "Aushang für die Werkstatt machen", "Gutschrift buchen",
         "Heizungswartung vereinbaren", "Foto für die Webseite aussuchen", "Lagerliste vergleichen", "Kundenbefragung auswerten", "Müllabfuhr ummelden",
         "Schulung für die Azubis planen", "Dachrinne reinigen lassen", "Hausverwaltung zurückrufen", "Probearbeitstag organisieren", "Jahresabschluss vorbereiten"]
TOPICS = ["Lieferverzögerung", "Urlaubsantrag", "Angebot Gerüstbau", "Zahlungsrückstand", "Wartungstermin", "Preiserhöhung", "Reklamation vom Mai", "Mietvertrag",
          "Jahresabrechnung", "Bewerbung als Schreiner", "Umzug ins neue Lager", "Schulungsunterlagen", "Messeangebot", "Garantiefrage", "Terminverschiebung",
          "Kassensystem", "Zahlungsplan", "Betriebsfeier", "Versicherungspolice", "Kostenvoranschlag"]
KEYWORDS = ["Kostenvoranschlag", "Garantie", "Mahnung", "Rahmenvertrag", "Lieferschein", "Reklamation", "Inventur", "Zahlungsziel", "Abnahme",
            "Wartungsvertrag", "Spendenquittung", "Betriebsprüfung", "Rückruf", "Gutschrift", "Bestellnummer 5512", "Skonto", "Probezeit", "Ausschreibung"]
GOALS = ["zwanzig neue Kunden gewinnen", "den Umsatz im Quartal um zehn Prozent steigern", "die Lagerbestände halbieren", "alle Altlasten in der Buchhaltung bereinigen",
         "fünf Azubis einstellen", "die Reklamationsquote unter drei Prozent drücken", "den Webshop bis Juni online bringen", "die Außenstände auf null senken",
         "dreißig Überstunden abbauen", "das Qualitätssiegel bekommen", "zehn Stammkunden pro Monat halten", "die neue Werkstatt beziehen",
         "den Fuhrpark komplett umstellen", "alle Mitarbeiter schulen", "die Liefertreue auf neunzig Prozent bringen", "zwei neue Standorte eröffnen"]
PROJECTS = ["Hallenbau", "Webshop-Relaunch", "Kassenumstellung", "Messeauftritt 2027", "Lagerumzug", "Fuhrparkerneuerung", "Mitarbeiterhandbuch", "Dachsanierung Nord",
            "Kundenportal", "Jahresinventur", "Fassadenprojekt Kaufmann", "Schulungsreihe Frühjahr", "Heizungsmodernisierung", "Archivdigitalisierung", "Betriebsjubiläum"]
ACTIVITIES = ["Angebote schreiben", "Buchhaltung", "Kundenberatung", "Lagerarbeit", "Telefondienst", "Reklamationen bearbeiten", "Reparatur in der Werkstatt",
              "Dokumentation", "Einkauf", "Schulung", "Montage vor Ort", "Planung"]
FEATURES = ["eine neue Vorlage anlegen", "Termine verschieben", "eine Serienmail erstellen", "Aufgaben nach Person filtern", "ein Projekt archivieren",
            "Erinnerungen einstellen", "den Kalender mit dem Handy abgleichen", "Rechnungen exportieren", "Zeiten nachtragen", "Dokumente anhängen",
            "die Schriftgröße ändern", "ein Ziel mit Teilzielen anlegen", "Benutzer hinzufügen", "die Mailsignatur ändern", "Filter für E-Mails speichern",
            "Daten sichern", "Wiederholungen bei Terminen einstellen", "den Dunkelmodus einschalten", "Aufgaben an Termine koppeln", "Berichte drucken"]
SUBJECTS = ["Rechnung 2043", "Auftragsbestätigung", "Lieferverzug", "Angebot Gerüstbau", "Urlaubsantrag", "Terminbestätigung", "Mahnung", "Preisanfrage",
            "Wartungsvertrag", "Rückfrage zur Lieferung", "Kündigung", "Reklamation", "Bewerbung", "Zahlungserinnerung", "Einladung zur Betriebsfeier"]
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]


def person(rng: random.Random, case: str = "dat") -> str:
    """'Herrn Odenthal' / 'Frau Wallner' (accusative and dative), 'Herr Odenthal' (nominative)."""
    if rng.random() < 0.5:
        return ("Herr " if case == "nom" else "Herrn ") + rng.choice(SURNAMES_M)
    return "Frau " + rng.choice(SURNAMES_F)


def other_person(rng: random.Random, first: str) -> str:
    for _ in range(20):
        p = person(rng, "nom")
        if p.split()[-1] != first.split()[-1]:
            return p
    return p


Row = dict  # {"text", "intent", "timeframe", "entity", "content"}
Frame = Callable[[random.Random], Row]


def row(text: str, intent: str, timeframe: str | None = None, entity: str | None = None, content: str | None = None) -> Row:
    return {"text": text, "intent": intent, "timeframe": timeframe, "entity": entity, "content": content}


def week_phrase(rng: random.Random) -> str:
    return rng.choice(["diese Woche", "nächste Woche", "kommende Woche", "in dieser Woche", "in der nächsten Woche"])


def day_phrase(rng: random.Random) -> tuple[str, str | None]:
    """(words, timeframe) for a target day."""
    return rng.choice([("morgen", "tomorrow"), ("auf morgen", "tomorrow"), ("heute", "today"), ("auf heute Abend", "today"),
                       ("nächste Woche", "week"), ("auf nächste Woche", "week"), ("auf Montag", None), ("auf Freitag", None),
                       ("in zwei Tagen", None), ("auf den Ersten", None)])


# ── Frames per intent ──────────────────────────────────────────────────────────

def appointments_search() -> list[Frame]:
    def f1(r):
        p = person(r)
        return row(f"Wann habe ich den Termin mit {p}?", "appointments_search", entity=p)
    def f2(r):
        c = r.choice(COMPANIES)
        return row(f"Wann war noch mal der Termin bei {c}?", "appointments_search", entity=c)
    def f3(r):
        p = person(r)
        return row(f"Such mir alle Termine mit {p} raus", "appointments_search", entity=p)
    def f4(r): return row(f"Welche Termine habe ich {week_phrase(r)}?", "appointments_search", timeframe="week")
    def f5(r):
        t = r.choice(TOPICS)
        return row(f"Zeig mir alle Termine zu {t}", "appointments_search", content=t)
    def f6(r):
        p = person(r)
        return row(f"Hab ich {week_phrase(r)} was mit {p}?", "appointments_search", timeframe="week", entity=p)
    def f7(r):
        p = person(r)
        return row(f"Wann treffe ich {p} das nächste Mal?", "appointments_search", entity=p)
    def f8(r):
        t = r.choice(KEYWORDS)
        return row(f"Ich finde den Termin wegen {t} nicht, such ihn mal", "appointments_search", content=t)
    def f9(r):
        t = r.choice(TOPICS)
        return row(f"Gibt es im Kalender einen Termin zu {t}?", "appointments_search", content=t)
    def f10(r): return row(f"Welche Termine habe ich am {r.choice(WEEKDAYS)}?", "appointments_search")
    def f11(r): return row(f"Was für Termine stehen im {r.choice(MONTHS)} bei mir drin?", "appointments_search")
    def f12(r):
        c = r.choice(COMPANIES)
        return row(f"Hast du die Besuche bei {c} im Kalender? Zeig sie", "appointments_search", entity=c)
    def f13(r):
        p = person(r)
        return row(f"Han ich nächschti Wuche en Termin mit {p}?", "appointments_search", timeframe="week", entity=p)
    def f14(r):
        p = person(r)
        return row(f"Wann hob i den nexten Termin mit {p}?", "appointments_search", entity=p)
    def f15(r): return row(f"Termine {week_phrase(r)} bitte komplett", "appointments_search", timeframe="week")
    def f16(r):
        p = person(r)
        return row(f"Wie oft treffe ich {p} noch im {r.choice(MONTHS)}?", "appointments_search", entity=p)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13, f14, f15, f16]


def tasks_search() -> list[Frame]:
    def f1(r):
        t = r.choice(TASKS)
        return row(f"Wo ist meine Aufgabe {t}?", "tasks_search", content=t)
    def f2(r):
        t = r.choice(KEYWORDS)
        return row(f"Such meine Aufgabe zu {t}", "tasks_search", content=t)
    def f3(r):
        p = person(r)
        return row(f"Welche Aufgaben habe ich für {p}?", "tasks_search", entity=p)
    def f4(r):
        c = r.choice(COMPANIES)
        return row(f"Welche Aufgaben habe ich zu {c}?", "tasks_search", entity=c)
    def f5(r):
        t = r.choice(KEYWORDS)
        return row(f"Finde die To-do mit dem Stichwort {t}", "tasks_search", content=t)
    def f6(r):
        t = r.choice(TOPICS)
        return row(f"Gibt es bei mir noch eine Aufgabe wegen {t}?", "tasks_search", content=t)
    def f7(r):
        t = r.choice(TOPICS)
        return row(f"Ich suche die Aufgabe, in der es um {t} geht", "tasks_search", content=t)
    def f8(r):
        p = person(r)
        return row(f"Hab ich eine Aufgabe, die {p} betrifft?", "tasks_search", entity=p)
    def f9(r):
        t = r.choice(KEYWORDS)
        return row(f"Zeig mir alle meine Aufgaben, die {t} enthalten", "tasks_search", content=t)
    def f10(r):
        t = r.choice(TASKS)
        return row(f"Hatte ich nicht mal die Aufgabe {t} angelegt? Find sie", "tasks_search", content=t)
    def f11(r):
        p = person(r)
        return row(f"Was liegt bei mir an Aufgaben mit {p} an?", "tasks_search", entity=p)
    def f12(r):
        c = r.choice(COMPANIES)
        return row(f"Such alle To-dos, die mit {c} zu tun haben", "tasks_search", entity=c)
    def f13(r):
        t = r.choice(KEYWORDS)
        return row(f"Wo hab i die Aufgab wegen {t} hingschrieben?", "tasks_search", content=t)
    def f14(r):
        t = r.choice(KEYWORDS)
        return row(f"Such mir bitte die Aufgabe mit {t} raus", "tasks_search", content=t)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13, f14]


def emails_search() -> list[Frame]:
    def f1(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"Such die Mails von {p} zu {t}", "emails_search", entity=p, content=t)
    def f2(r):
        c, t = r.choice(COMPANIES), r.choice(TOPICS)
        return row(f"Finde die E-Mail von {c} wegen {t}", "emails_search", entity=c, content=t)
    def f3(r):
        s = r.choice(SUBJECTS)
        return row(f"Wo ist die Mail mit dem Betreff {s}?", "emails_search", content=s)
    def f4(r):
        p = person(r, "nom")
        return row(f"Zeig mir alles, was {p} mir geschrieben hat", "emails_search", entity=p)
    def f5(r):
        k = r.choice(KEYWORDS)
        return row(f"Such in meinen Mails nach {k}", "emails_search", content=k)
    def f6(r):
        c = r.choice(COMPANIES)
        return row(f"Ich brauche die Rechnungsmail von {c}", "emails_search", entity=c, content="Rechnungsmail")
    def f7(r):
        c, k = r.choice(COMPANIES), r.choice(KEYWORDS)
        return row(f"Such die Mail, in der {c} {k} erwähnt hat", "emails_search", entity=c, content=k)
    def f8(r):
        p, s = person(r, "nom"), r.choice(SUBJECTS)
        return row(f"Hat {p} mir was zu {s} gemailt? Such das raus", "emails_search", entity=p, content=s)
    def f9(r):
        k = r.choice(KEYWORDS)
        return row(f"Find die Mail mit dem Anhang zu {k}", "emails_search", content=k)
    def f10(r):
        p = person(r)
        return row(f"Such alle Mails an und von {p}", "emails_search", entity=p)
    def f11(r):
        s = r.choice(SUBJECTS)
        return row(f"Ich such eine alte Mail, Betreff {s}", "emails_search", content=s)
    def f12(r):
        c = r.choice(COMPANIES)
        return row(f"Wo hab i die Mail vo {c} higspeichert? Such sie", "emails_search", entity=c)
    def f13(r):
        p, k = person(r), r.choice(KEYWORDS)
        return row(f"Such mir die Nachricht von {p} mit {k} heraus", "emails_search", entity=p, content=k)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12, f13]


def email_thread_summary() -> list[Frame]:
    def f1(r):
        p = person(r)
        return row(f"Fass den Mailverlauf mit {p} zusammen", "email_thread_summary", entity=p)
    def f2(r):
        c, t = r.choice(COMPANIES), r.choice(TOPICS)
        return row(f"Worum ging es im Schriftverkehr mit {c} zu {t}?", "email_thread_summary", entity=c, content=t)
    def f3(r):
        p = person(r)
        return row(f"Gib mir eine Zusammenfassung der Mails mit {p}", "email_thread_summary", entity=p)
    def f4(r):
        p, t = person(r, "nom"), r.choice(TOPICS)
        return row(f"Fass kurz zusammen, was {p} und ich zu {t} per Mail besprochen haben", "email_thread_summary", entity=p, content=t)
    def f5(r):
        t = r.choice(TOPICS)
        return row(f"Kannst du den Mailwechsel zu {t} zusammenfassen?", "email_thread_summary", content=t)
    def f6(r):
        c = r.choice(COMPANIES)
        return row(f"Was ist bei der Konversation mit {c} bisher passiert? Kurz bitte", "email_thread_summary", entity=c)
    def f7(r):
        p = person(r)
        return row(f"Ich war im Urlaub: fass die Mailkette mit {p} zusammen", "email_thread_summary", entity=p)
    def f8(r):
        t = r.choice(SUBJECTS)
        return row(f"Kurze Zusammenfassung vom Mailverlauf {t}", "email_thread_summary", content=t)
    def f9(r):
        p = person(r)
        return row(f"Was steht zusammengefasst in der ganzen Korrespondenz mit {p}?", "email_thread_summary", entity=p)
    def f10(r):
        t = r.choice(SUBJECTS)
        return row(f"Brich mir den Mailverlauf zu {t} auf drei Sätze herunter", "email_thread_summary", content=t)
    def f11(r):
        c = r.choice(COMPANIES)
        return row(f"Gib mir die Kernpunkte aus dem Mailwechsel mit {c}", "email_thread_summary", entity=c)
    def f12(r):
        p = person(r)
        return row(f"Resümier mir kurz den Schriftwechsel mit {p}", "email_thread_summary", entity=p)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12]


def reschedule_task() -> list[Frame]:
    def f1(r):
        t = r.choice(TASKS)
        d, tf = day_phrase(r)
        return row(f"Verschieb die Aufgabe {t} {d}", "reschedule_task", timeframe=tf, content=t)
    def f2(r):
        t = r.choice(TASKS)
        return row(f"Die Aufgabe {t} schaffe ich heute nicht, leg sie auf morgen", "reschedule_task", timeframe="tomorrow", content=t)
    def f3(r):
        t = r.choice(TASKS)
        return row(f"Schieb {t} auf {week_phrase(r)}", "reschedule_task", timeframe="week", content=t)
    def f4(r):
        t = r.choice(TASKS)
        return row(f"Setz die Aufgabe {t} auf {r.choice(['den Montag', 'den Freitag', 'Mittwoch'])}", "reschedule_task", content=t)
    def f5(r):
        t = r.choice(TASKS)
        d, tf = day_phrase(r)
        return row(f"Kannst du die Aufgabe {t} {d} verlegen?", "reschedule_task", timeframe=tf, content=t)
    def f6(r):
        t = r.choice(TASKS)
        return row(f"Das To-do {t} soll erst {week_phrase(r)} fällig sein", "reschedule_task", timeframe="week", content=t)
    def f7(r):
        t = r.choice(TASKS)
        return row(f"Verleg die Aufgabe {t} um zwei Tage nach hinten", "reschedule_task", content=t)
    def f8(r):
        t = r.choice(TASKS)
        return row(f"{t} muss heute doch nicht sein, schieb es auf morgen", "reschedule_task", timeframe="tomorrow", content=t)
    def f9(r):
        t = r.choice(TASKS)
        return row(f"Ich komm heute nicht dazu: Aufgabe {t} bitte um einen Tag verschieben", "reschedule_task", content=t)
    def f10(r):
        t = r.choice(TASKS)
        return row(f"Schieb das To-do {t} in die {r.choice(['nächste', 'kommende'])} Woche", "reschedule_task", timeframe="week", content=t)
    def f12(r):
        t = r.choice(TASKS)
        return row(f"Die Aufgabe {t} verschieb i auf nächste Woch, trag das um", "reschedule_task", timeframe="week", content=t)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f12]


def delete_task() -> list[Frame]:
    def f1(r):
        t = r.choice(TASKS)
        return row(f"Lösch die Aufgabe {t}", "delete_task", content=t)
    def f2(r):
        t = r.choice(TASKS)
        return row(f"Die Aufgabe {t} brauche ich nicht mehr, weg damit", "delete_task", content=t)
    def f3(r):
        t = r.choice(TASKS)
        return row(f"Entfern das To-do {t} aus meiner Liste", "delete_task", content=t)
    def f4(r):
        t = r.choice(TASKS)
        return row(f"Streich {t} von meinen Aufgaben", "delete_task", content=t)
    def f5(r):
        t = r.choice(TASKS)
        return row(f"Kannst du die Aufgabe {t} komplett löschen?", "delete_task", content=t)
    def f6(r):
        t = r.choice(TASKS)
        return row(f"Mach die Aufgabe {t} weg, die war ein Irrtum", "delete_task", content=t)
    def f7(r):
        t = r.choice(TASKS)
        return row(f"Das To-do {t} hab ich doppelt angelegt, lösch eins davon", "delete_task", content=t)
    def f8(r):
        t = r.choice(TASKS)
        return row(f"Aufgabe {t} bitte entfernen, die ist hinfällig", "delete_task", content=t)
    def f9(r):
        t = r.choice(TASKS)
        return row(f"Schmeiß {t} aus den Aufgaben raus", "delete_task", content=t)
    def f10(r):
        t = r.choice(TASKS)
        return row(f"Die Aufgab {t} kannst löschen, brauch i nimmer", "delete_task", content=t)
    def f11(r):
        t = r.choice(TASKS)
        return row(f"Nimm {t} bitte komplett aus meiner Aufgabenliste", "delete_task", content=t)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11]


def complete_task() -> list[Frame]:
    def f1(r):
        t = r.choice(TASKS)
        return row(f"Hak die Aufgabe {t} ab", "complete_task", content=t)
    def f2(r):
        t = r.choice(TASKS)
        return row(f"Die Aufgabe {t} ist erledigt", "complete_task", content=t)
    def f3(r):
        t = r.choice(TASKS)
        return row(f"Setz {t} auf erledigt", "complete_task", content=t)
    def f4(r):
        t = r.choice(TASKS)
        return row(f"Markier die Aufgabe {t} als fertig", "complete_task", content=t)
    def f5(r):
        t = r.choice(TASKS)
        return row(f"{t} hab ich gerade gemacht, bitte abhaken", "complete_task", content=t)
    def f6(r):
        t = r.choice(TASKS)
        return row(f"Das To-do {t} kannst du als erledigt markieren", "complete_task", content=t)
    def f7(r):
        t = r.choice(TASKS)
        return row(f"Ich bin mit {t} durch, hak es ab", "complete_task", content=t)
    def f8(r):
        t = r.choice(TASKS)
        return row(f"Erledigt ist die Aufgabe {t}, trag das ein", "complete_task", content=t)
    def f9(r):
        t = r.choice(TASKS)
        return row(f"Die Aufgabe {t} hat sich erledigt, schließ sie ab", "complete_task", content=t)
    def f10(r):
        t = r.choice(TASKS)
        return row(f"Mit {t} bin i fertig, hak des ab", "complete_task", content=t)
    def f11(r):
        t = r.choice(TASKS)
        return row(f"Kannst du {t} als abgeschlossen setzen?", "complete_task", content=t)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11]


def write_email() -> list[Frame]:
    def f1(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"Schreib eine Mail an {p} wegen {t}", "write_email", entity=p, content=t)
    def f2(r):
        c, t = r.choice(COMPANIES), r.choice(TOPICS)
        return row(f"Verfass eine neue E-Mail an {c} zu {t}", "write_email", entity=c, content=t)
    def f3(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"Ich möchte {p} eine Mail schreiben, es geht um {t}", "write_email", entity=p, content=t)
    def f4(r):
        p, s = person(r), r.choice(SUBJECTS)
        return row(f"Mail an {p}, Betreff {s}", "write_email", entity=p, content=s)
    def f5(r):
        c, s = r.choice(COMPANIES), r.choice(SUBJECTS)
        return row(f"Setz eine Nachricht an {c} auf, Betreff {s}", "write_email", entity=c, content=s)
    def f6(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"Eine neue Mail bitte, Empfänger {p}, Thema {t}", "write_email", entity=p, content=t)
    def f7(r):
        p = person(r)
        return row(f"Schreib {p} eine kurze Mail und bedank dich für das Gespräch", "write_email", entity=p, content="Gespräch")
    def f8(r):
        c = r.choice(COMPANIES)
        return row(f"Ich muss {c} dringend mailen, mach mir einen Entwurf", "write_email", entity=c)
    def f9(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"Leg eine E-Mail an {p} an: {t}", "write_email", entity=p, content=t)
    def f10(r):
        c, t = r.choice(COMPANIES), r.choice(TOPICS)
        return row(f"Schreib dem {c} was zu {t}, ich brauch einen Text", "write_email", entity=c, content=t)
    def f11(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"I mecht {p} a Mail schreibn wegen {t}", "write_email", entity=p, content=t)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11]


def draft_reply() -> list[Frame]:
    def f1(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"Antworte {p} auf die Mail zu {t}", "draft_reply", entity=p, content=t)
    def f2(r):
        c = r.choice(COMPANIES)
        return row(f"Entwirf eine Antwort auf die Mail von {c}", "draft_reply", entity=c)
    def f3(r):
        p = person(r)
        return row(f"Formulier mir eine Antwort an {p} auf das Angebot", "draft_reply", entity=p, content="Angebot")
    def f4(r):
        p = person(r)
        return row(f"Auf die Mail von {p} brauche ich eine Antwort, sag zu", "draft_reply", entity=p)
    def f5(r):
        c = r.choice(COMPANIES)
        return row(f"Bereite die Antwort auf die Anfrage von {c} vor", "draft_reply", entity=c, content="Anfrage")
    def f6(r):
        p = person(r)
        return row(f"Schreib eine Antwort auf die letzte Mail von {p}, freundlich aber bestimmt", "draft_reply", entity=p)
    def f7(r):
        t = r.choice(TOPICS)
        return row(f"Beantworte die Mail wegen {t}", "draft_reply", content=t)
    def f8(r):
        p = person(r, "nom")
        return row(f"{p} hat mir geschrieben, entwirf bitte eine Rückantwort", "draft_reply", entity=p)
    def f9(r):
        c, t = r.choice(COMPANIES), r.choice(TOPICS)
        return row(f"Mach einen Antwortentwurf für die Mail von {c} zu {t}", "draft_reply", entity=c, content=t)
    def f10(r):
        p = person(r)
        return row(f"Die Mail von {p} muss ich beantworten, schlag mir einen Text vor", "draft_reply", entity=p)
    def f11(r):
        p = person(r)
        return row(f"Antworte {p} bitte höflich, dass ich erst nächste Woche Zeit habe", "draft_reply", entity=p)
    def f12(r):
        c = r.choice(COMPANIES)
        return row(f"Auf die Reklamation von {c} brauch i a Antwort, entwirf eine", "draft_reply", entity=c, content="Reklamation")
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, f12]


def start_timer() -> list[Frame]:
    def f1(r): return row(r.choice(["Starte die Zeiterfassung", "Zeiterfassung starten", "Stoppuhr an", "Starte die Arbeitszeit", "Fang an, meine Zeit zu messen"]), "start_timer")
    def f2(r):
        p = r.choice(PROJECTS)
        return row(f"Starte den Timer für das Projekt {p}", "start_timer", entity=p)
    def f3(r):
        a = r.choice(ACTIVITIES)
        return row(f"Ich fange jetzt mit {a} an, lass die Zeit mitlaufen", "start_timer", content=a)
    def f4(r):
        p = r.choice(PROJECTS)
        return row(f"Stempel mich ein für {p}", "start_timer", entity=p)
    def f5(r):
        p = r.choice(PROJECTS)
        return row(f"Arbeitszeit starten, Projekt {p}", "start_timer", entity=p)
    def f6(r):
        a = r.choice(ACTIVITIES)
        return row(f"Leg los mit der Zeitmessung für {a}", "start_timer", content=a)
    def f7(r):
        c = r.choice(COMPANIES)
        return row(f"Ab jetzt zählt die Zeit für {c}, starte den Timer", "start_timer", entity=c)
    def f8(r): return row(r.choice(["Ich bin wieder da, Zeit läuft", "Los geht's, schalt die Zeiterfassung ein", "Zeit ab jetzt mitschreiben", "Timer an bitte"]), "start_timer")
    def f9(r):
        a = r.choice(ACTIVITIES)
        return row(f"Starte die Stoppuhr, ich mach jetzt {a}", "start_timer", content=a)
    def f10(r):
        p = r.choice(PROJECTS)
        return row(f"Start die Zeiterfassung fürs Projekt {p}, i fang jetzt o", "start_timer", entity=p)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10]


def stop_timer() -> list[Frame]:
    def f1(r): return row(r.choice(["Stopp die Zeiterfassung", "Zeiterfassung beenden", "Timer aus", "Stoppuhr anhalten", "Beende die Arbeitszeit"]), "stop_timer")
    def f2(r): return row(r.choice(["Ich bin fertig, Zeiterfassung beenden", "Feierabend, stopp die Zeit", "Stempel mich aus", "Schluss für heute, Timer stoppen",
                                    "So, genug gearbeitet, Zeit anhalten"]), "stop_timer")
    def f3(r):
        p = r.choice(PROJECTS)
        return row(f"Beende die Zeiterfassung für das Projekt {p}", "stop_timer", entity=p)
    def f4(r):
        p = r.choice(PROJECTS)
        return row(f"Stopp den Timer bei {p}", "stop_timer", entity=p)
    def f5(r):
        a = r.choice(ACTIVITIES)
        return row(f"Mit {a} bin ich durch, Zeitmessung stoppen", "stop_timer", content=a)
    def f6(r):
        c = r.choice(COMPANIES)
        return row(f"Die Zeit für {c} kannst du jetzt anhalten", "stop_timer", entity=c)
    def f7(r): return row(r.choice(["Halt die Stoppuhr an", "Zeit nicht mehr mitlaufen lassen", "Arbeitszeit ist zu Ende, bitte stoppen", "Ich geh jetzt, Zeit aus"]), "stop_timer")
    def f8(r):
        p = r.choice(PROJECTS)
        return row(f"Mach die Stoppuhr für {p} aus, i hör auf", "stop_timer", entity=p)
    def f9(r): return row(r.choice(["Stopp amol die Zeiterfassung", "Zeiterfassung stoppe, bitte", "Hör auf, die Zeit mitzuschreiben"]), "stop_timer")
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9]


def create_project() -> list[Frame]:
    def f1(r):
        p = r.choice(PROJECTS)
        return row(f"Leg ein neues Projekt {p} an", "create_project", content=p)
    def f2(r):
        p = r.choice(PROJECTS)
        return row(f"Neues Projekt: {p}", "create_project", content=p)
    def f3(r):
        p = r.choice(PROJECTS)
        return row(f"Ich starte ein Projekt namens {p}, bitte anlegen", "create_project", content=p)
    def f4(r):
        p, c = r.choice(PROJECTS), r.choice(COMPANIES)
        return row(f"Richte das Projekt {p} für {c} ein", "create_project", entity=c, content=p)
    def f5(r):
        p = r.choice(PROJECTS)
        return row(f"Projekt {p} erstellen", "create_project", content=p)
    def f6(r):
        p = r.choice(PROJECTS)
        return row(f"Mach mir ein Projekt auf, es heißt {p}", "create_project", content=p)
    def f7(r):
        p = r.choice(PROJECTS)
        return row(f"Wir fangen {week_phrase(r)} mit {p} an, leg schon mal das Projekt an", "create_project", timeframe="week", content=p)
    def f8(r):
        p = r.choice(PROJECTS)
        return row(f"Erstell bitte einen Projektordner {p}", "create_project", content=p)
    def f9(r):
        p, c = r.choice(PROJECTS), person(r, "nom")
        return row(f"Neues Projekt {p}, Ansprechpartner ist {c}", "create_project", entity=c, content=p)
    def f10(r):
        p = r.choice(PROJECTS)
        return row(f"Leg des Projekt {p} o, des is neu", "create_project", content=p)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10]


def create_goal() -> list[Frame]:
    def f1(r):
        g = r.choice(GOALS)
        return row(f"Setz mir das Ziel: {g}", "create_goal", content=g)
    def f2(r):
        g = r.choice(GOALS)
        return row(f"Neues Ziel: {g}", "create_goal", content=g)
    def f3(r):
        g = r.choice(GOALS)
        return row(f"Ich möchte bis Jahresende {g}, trag das als Ziel ein", "create_goal", content=g)
    def f4(r):
        g = r.choice(GOALS)
        return row(f"Lege ein Ziel an: {g}", "create_goal", content=g)
    def f5(r):
        g = r.choice(GOALS)
        return row(f"Mein Ziel für {week_phrase(r)}: {g}", "create_goal", timeframe="week", content=g)
    def f6(r):
        g = r.choice(GOALS)
        return row(f"Wir wollen {g}, schreib das als Ziel auf", "create_goal", content=g)
    def f7(r):
        g = r.choice(GOALS)
        return row(f"Erfass bitte ein neues Ziel für mich, nämlich {g}", "create_goal", content=g)
    def f8(r):
        g = r.choice(GOALS)
        return row(f"Mach daraus ein Ziel: {g}", "create_goal", content=g)
    def f9(r):
        g = r.choice(GOALS)
        return row(f"Des Ziel setz i mir: {g}", "create_goal", content=g)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9]


def complete_goal() -> list[Frame]:
    def f1(r):
        g = r.choice(GOALS)
        return row(f"Das Ziel {g} ist erreicht", "complete_goal", content=g)
    def f2(r):
        g = r.choice(GOALS)
        return row(f"Markier das Ziel {g} als geschafft", "complete_goal", content=g)
    def f3(r):
        g = r.choice(GOALS)
        return row(f"Hak das Ziel {g} ab", "complete_goal", content=g)
    def f4(r):
        g = r.choice(GOALS)
        return row(f"Ziel {g} erreicht, bitte abschließen", "complete_goal", content=g)
    def f5(r):
        g = r.choice(GOALS)
        return row(f"Wir haben es geschafft, wir konnten {g}: setz das Ziel auf erreicht", "complete_goal", content=g)
    def f6(r):
        g = r.choice(GOALS)
        return row(f"Setz das Ziel {g} auf erledigt, das haben wir", "complete_goal", content=g)
    def f7(r):
        g = r.choice(GOALS)
        return row(f"Trag ein, dass mein Ziel {g} erreicht wurde", "complete_goal", content=g)
    def f8(r):
        g = r.choice(GOALS)
        return row(f"Das Ziel {g} steht auf geschafft, bitte so markieren", "complete_goal", content=g)
    def f9(r):
        g = r.choice(GOALS)
        return row(f"Des Ziel {g} hamma gschafft, mach des zu", "complete_goal", content=g)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9]


def help_lookup() -> list[Frame]:
    def f1(r):
        f = r.choice(FEATURES)
        return row(f"Wie kann ich in diesem Programm {f}?", "help_lookup", content=f)
    def f2(r):
        f = r.choice(FEATURES)
        return row(f"Wo finde ich in der Software die Funktion: {f}?", "help_lookup", content=f)
    def f3(r):
        f = r.choice(FEATURES)
        return row(f"Kann ich hier {f}?", "help_lookup", content=f)
    def f4(r):
        f = r.choice(FEATURES)
        return row(f"Wie funktioniert das in der App: {f}", "help_lookup", content=f)
    def f5(r):
        f = r.choice(FEATURES)
        return row(f"Erklär mir, wie ich in dem Programm {f} kann", "help_lookup", content=f)
    def f6(r):
        f = r.choice(FEATURES)
        return row(f"Hilfe: wie funktioniert das bei euch im System – {f}?", "help_lookup", content=f)
    def f7(r): return row(r.choice(["Was kann dieses Programm eigentlich alles?", "Welche Funktionen hat die Software?", "Was kannst du in diesem Büroprogramm für mich tun?",
                                    "Gibt es eine Anleitung für das Programm hier?", "Wo ist die Hilfe in der Software?"]), "help_lookup")
    def f8(r):
        f = r.choice(FEATURES)
        return row(f"Ich komm mit dem Programm nicht klar: {f}, wie mache ich das?", "help_lookup", content=f)
    def f9(r):
        f = r.choice(FEATURES)
        return row(f"Geht das in der Software überhaupt, {f}?", "help_lookup", content=f)
    def f10(r):
        f = r.choice(FEATURES)
        return row(f"Wia kann i do in dem Programm {f}?", "help_lookup", content=f)
    def f11(r):
        f = r.choice(FEATURES)
        return row(f"Zeig mir in der Hilfe den Abschnitt: {f}", "help_lookup", content=f)
    return [f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11]



# ── More syntax per intent: wishes, indirect requests, terse notes, DACH wording ────────────

def extra_frames() -> dict[str, list[Frame]]:
    E: dict[str, list[Frame]] = {}
    E["appointments_search"] = [
        lambda r: (lambda p: row(f"Ich müsste wissen, wann ich {p} das nächste Mal sehe", "appointments_search", entity=p))(person(r)),
        lambda r: (lambda k: row(f"Gab es nicht einen Termin zu {k}? Wann war der?", "appointments_search", content=k))(r.choice(KEYWORDS)),
        lambda r: row(f"Besprechungen im {r.choice(MONTHS)} bitte auflisten", "appointments_search"),
        lambda r: row(f"Wie viele Kundentermine habe ich {week_phrase(r)}?", "appointments_search", timeframe="week"),
        lambda r: (lambda c: row(f"Termin {c}: wann genau?", "appointments_search", entity=c))(r.choice(COMPANIES)),
        lambda r: (lambda p: row(f"Wärst du so nett und suchst mir den Termin mit {p} heraus?", "appointments_search", entity=p))(person(r)),
    ]
    E["tasks_search"] = [
        lambda r: (lambda t: row(f"Ich brauche die Aufgabe {t} noch mal, wo steht die?", "tasks_search", content=t))(r.choice(TASKS)),
        lambda r: (lambda p: row(f"Aufgaben mit {p}: zeig sie mir", "tasks_search", entity=p))(person(r)),
        lambda r: (lambda k: row(f"Gibt es überhaupt eine Aufgabe mit {k}?", "tasks_search", content=k))(r.choice(KEYWORDS)),
        lambda r: (lambda c: row(f"Was habe ich mir zu {c} als Aufgabe notiert?", "tasks_search", entity=c))(r.choice(COMPANIES)),
        lambda r: (lambda t: row(f"Wärst du so nett und suchst meine Aufgabe zu {t}?", "tasks_search", content=t))(r.choice(TOPICS)),
    ]
    E["emails_search"] = [
        lambda r: (lambda p, t: row(f"Ich such die Mail, die {p} wegen {t} geschickt hat", "emails_search", entity=p, content=t))(person(r, "nom"), r.choice(TOPICS)),
        lambda r: (lambda s: row(f"Mails mit dem Betreff {s}: alle anzeigen", "emails_search", content=s))(r.choice(SUBJECTS)),
        lambda r: (lambda c: row(f"Wann hat {c} zuletzt gemailt? Such die Mail", "emails_search", entity=c))(r.choice(COMPANIES)),
        lambda r: (lambda k: row(f"Irgendwo muss eine Mail mit {k} sein, finde sie", "emails_search", content=k))(r.choice(KEYWORDS)),
        lambda r: (lambda p: row(f"Was hat {p} mir die letzten Wochen alles gemailt? Such raus", "emails_search", entity=p))(person(r, "nom")),
    ]
    E["email_thread_summary"] = [
        lambda r: (lambda p: row(f"Ich steig bei {p} neu ein: was stand bisher im Mailverlauf?", "email_thread_summary", entity=p))(person(r)),
        lambda r: (lambda t: row(f"Fass die lange Mailkette zu {t} für mich zusammen", "email_thread_summary", content=t))(r.choice(TOPICS)),
        lambda r: (lambda c: row(f"Was haben wir mit {c} schriftlich vereinbart? Fass den Mailwechsel zusammen", "email_thread_summary", entity=c))(r.choice(COMPANIES)),
        lambda r: (lambda p: row(f"Mailverlauf {p}: Zusammenfassung in Stichpunkten", "email_thread_summary", entity=p))(person(r)),
        lambda r: (lambda s: row(f"Wie ist der Stand im Mailthread {s}? Kurz zusammenfassen", "email_thread_summary", content=s))(r.choice(SUBJECTS)),
    ]
    E["reschedule_task"] = [
        lambda r: (lambda t: row(f"Ich bräuchte mehr Zeit für {t}, setz die Aufgabe auf {week_phrase(r)}", "reschedule_task", timeframe="week", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Aufgabe {t}: Fälligkeit auf morgen ändern", "reschedule_task", timeframe="tomorrow", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Die Aufgabe {t} kann bis nächste Woche warten, trag sie um", "reschedule_task", timeframe="week", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Verschieb {t} bitte auf einen anderen Tag", "reschedule_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Wärst du so nett und verlegst die Aufgabe {t} auf Montag?", "reschedule_task", content=t))(r.choice(TASKS)),
    ]
    E["delete_task"] = [
        lambda r: (lambda t: row(f"Die Aufgabe {t} ist gegenstandslos, bitte aus der Liste löschen", "delete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Ich will {t} nicht mehr auf meiner Liste sehen, lösch es", "delete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"To-do {t}: löschen", "delete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Wärst du so nett und löschst die Aufgabe {t}?", "delete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Die Aufgabe {t} wurde storniert, nimm sie aus dem System", "delete_task", content=t))(r.choice(TASKS)),
    ]
    E["complete_task"] = [
        lambda r: (lambda t: row(f"{t}: erledigt", "complete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Ich hab die Aufgabe {t} heute Morgen abgearbeitet, setz sie auf fertig", "complete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Bitte {t} in meiner Liste als erledigt führen", "complete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Die Sache mit {t} ist durch, schließ die Aufgabe", "complete_task", content=t))(r.choice(TASKS)),
        lambda r: (lambda t: row(f"Wärst du so nett und hakst die Aufgabe {t} ab?", "complete_task", content=t))(r.choice(TASKS)),
    ]
    E["write_email"] = [
        lambda r: (lambda p, t: row(f"Ich bräuchte einen Mailentwurf an {p} zu {t}", "write_email", entity=p, content=t))(person(r), r.choice(TOPICS)),
        lambda r: (lambda c: row(f"Wärst du so nett und schreibst für {c} eine neue Mail auf?", "write_email", entity=c))(r.choice(COMPANIES)),
        lambda r: (lambda p, s: row(f"Neue E-Mail, An: {p}, Betreff: {s}", "write_email", entity=p, content=s))(person(r), r.choice(SUBJECTS)),
        lambda r: (lambda c, t: row(f"Es wäre gut, wenn {c} von mir eine Mail zu {t} bekäme, schreib sie", "write_email", entity=c, content=t))(r.choice(COMPANIES), r.choice(TOPICS)),
        lambda r: (lambda p: row(f"Fang eine Mail an {p} an, ich diktiere dir gleich den Rest", "write_email", entity=p))(person(r)),
    ]
    E["draft_reply"] = [
        lambda r: (lambda p: row(f"Ich bräuchte eine Antwort auf die Mail von {p}, mach einen Vorschlag", "draft_reply", entity=p))(person(r)),
        lambda r: (lambda c, t: row(f"{c} fragt nach {t}, formulier mir die Rückantwort", "draft_reply", entity=c, content=t))(r.choice(COMPANIES), r.choice(TOPICS)),
        lambda r: (lambda p: row(f"Wärst du so nett und beantwortest die Mail von {p} für mich?", "draft_reply", entity=p))(person(r)),
        lambda r: (lambda t: row(f"Auf die Anfrage wegen {t} antworte ich zustimmend, schreib den Entwurf", "draft_reply", content=t))(r.choice(TOPICS)),
        lambda r: (lambda p: row(f"Antwortentwurf für {p}, die Mail ist von heute früh", "draft_reply", entity=p))(person(r)),
    ]
    E["start_timer"] = [
        lambda r: (lambda p: row(f"Zeiterfassung: Projekt {p} starten", "start_timer", entity=p))(r.choice(PROJECTS)),
        lambda r: row(r.choice(["Ich fang jetzt an zu arbeiten, bitte die Uhr starten", "Starte meine Arbeitszeit, ich bin im Büro", "Zeit starten, ich bin da"]), "start_timer"),
        lambda r: (lambda a: row(f"Ab jetzt läuft die Zeit für {a}", "start_timer", content=a))(r.choice(ACTIVITIES)),
        lambda r: (lambda p: row(f"Wärst du so nett und startest die Zeiterfassung für {p}?", "start_timer", entity=p))(r.choice(PROJECTS)),
    ]
    E["stop_timer"] = [
        lambda r: (lambda p: row(f"Zeiterfassung Projekt {p} beenden", "stop_timer", entity=p))(r.choice(PROJECTS)),
        lambda r: row(r.choice(["Ich hab Feierabend, die Uhr kann aus", "Mittagspause, Zeit stoppen", "Zeiterfassung bitte jetzt beenden, ich bin weg", "Bin fertig mit der Arbeit, Stoppuhr aus"]), "stop_timer"),
        lambda r: (lambda a: row(f"Bei {a} ist Schluss, hör auf mit der Zeitmessung", "stop_timer", content=a))(r.choice(ACTIVITIES)),
        lambda r: (lambda p: row(f"Wärst du so nett und stoppst die Zeit für {p}?", "stop_timer", entity=p))(r.choice(PROJECTS)),
    ]
    E["create_project"] = [
        lambda r: (lambda p: row(f"Ich bräuchte ein neues Projekt: {p}", "create_project", content=p))(r.choice(PROJECTS)),
        lambda r: (lambda p, c: row(f"Für {c} läuft jetzt das Projekt {p}, bitte anlegen", "create_project", entity=c, content=p))(r.choice(PROJECTS), r.choice(COMPANIES)),
        lambda r: (lambda p: row(f"Wärst du so nett und legst das Projekt {p} an?", "create_project", content=p))(r.choice(PROJECTS)),
        lambda r: (lambda p: row(f"Projekt anlegen: {p}", "create_project", content=p))(r.choice(PROJECTS)),
    ]
    E["create_goal"] = [
        lambda r: (lambda g: row(f"Wärst du so nett und legst das Ziel an, {g}?", "create_goal", content=g))(r.choice(GOALS)),
        lambda r: (lambda g: row(f"Ziel für dieses Jahr: {g}", "create_goal", content=g))(r.choice(GOALS)),
        lambda r: (lambda g: row(f"Halt als neues Ziel fest, dass wir {g}", "create_goal", content=g))(r.choice(GOALS)),
    ]
    E["complete_goal"] = [
        lambda r: (lambda g: row(f"Ziel erreicht: {g}", "complete_goal", content=g))(r.choice(GOALS)),
        lambda r: (lambda g: row(f"Ich kann das Ziel {g} jetzt abhaken, es ist geschafft", "complete_goal", content=g))(r.choice(GOALS)),
        lambda r: (lambda g: row(f"Wärst du so nett und markierst das Ziel {g} als erreicht?", "complete_goal", content=g))(r.choice(GOALS)),
        lambda r: (lambda g: row(f"Schließ das Ziel {g} ab, wir sind am Ziel", "complete_goal", content=g))(r.choice(GOALS)),
    ]
    E["help_lookup"] = [
        lambda r: (lambda f: row(f"Zeig mir den Weg in der Software: {f}", "help_lookup", content=f))(r.choice(FEATURES)),
        lambda r: (lambda f: row(f"Gibt es in dem Büroprogramm die Funktion: {f}?", "help_lookup", content=f))(r.choice(FEATURES)),
        lambda r: (lambda f: row(f"Anleitung bitte: {f} im Programm", "help_lookup", content=f))(r.choice(FEATURES)),
        lambda r: (lambda f: row(f"Wo stell ich das in den Einstellungen ein: {f}?", "help_lookup", content=f))(r.choice(FEATURES)),
        lambda r: row(r.choice(["Welche Funktionen hat das Programm für Termine?", "Kann die Software auch Zeiten erfassen?", "Was kann man mit den Zielen in der App machen?"]), "help_lookup"),
    ]
    return E


LEADS = ["Bevor ich es vergesse:", "Kurze Bitte:", "Gerade fällt mir ein:", "Noch schnell vor dem Termin:", "Ganz nebenbei:", "Bitte:", "Hör mal:",
         "Vor Feierabend noch:", "Ich bin gleich weg:", "Entschuldige die Störung:"]
TAILS = [", das ist dringend", ", danke dir", ", wenn du kurz Zeit hast", ", bitte gleich", ", ich hab es eilig", ", das hängt mir schon lange nach"]
#: Situations around a request, written without any time word (so no timeframe changes) and without naming an intent: the request itself is the label.
SCENES_LEAD = ["Der Kunde steht schon im Laden.", "Gerade kam ein Anruf von der Hausverwaltung.", "Ich sitze im Zug und habe wenig Netz.", "Die Chefin hat eben nachgefragt.",
               "Nach der Besprechung ist mir etwas eingefallen.", "Ich habe die Hände voll.", "Falls ich es sonst vergesse:", "Die Kollegin ist krank und ich springe ein.",
               "Im Lager ist gerade viel los.", "Ich schreibe das schnell zwischen zwei Kunden.", "Das Telefon klingelt, deshalb kurz:", "Wir sind im Umbau und alles liegt durcheinander.",
               "Der Azubi fragt mich gerade danach.", "Ich bin auf der Baustelle und habe nur das Handy.", "Der Steuerberater wartet auf eine Rückmeldung.",
               "Mein Kopf ist heute voll, darum diktiere ich:", "Das Team hat es so besprochen.", "Es ist laut hier, ich fasse mich kurz:", "Der Drucker streikt wieder, aber egal:",
               "Ich schau noch kurz in die Liste:"]
SCENES_TAIL = [", weil sonst wieder alles an mir hängt", ", damit die Kollegin es sehen kann", ", sonst vergesse ich es wieder", ", die Kundschaft wartet schon",
               ", das habe ich mit dem Team so abgemacht", ", ich bin gerade unterwegs", ", das macht sonst keiner", ", danke fürs Mitdenken"]


# ── Contrast: the same words, but unknown (the boundary the DETAILED prompt names) ─────────

def unknown_contrast() -> list[Frame]:
    def send(r):
        p = person(r)
        return row(f"Schick die Mail an {p} jetzt ab", "unknown")
    def send2(r):
        c = r.choice(COMPANIES)
        return row(f"Verschick das Angebot an {c}", "unknown")
    def send3(r):
        p = person(r)
        return row(f"Versende die Nachricht an {p} sofort", "unknown")
    def pay(r):
        c = r.choice(COMPANIES)
        return row(f"Überweis die Rechnung von {c} noch heute", "unknown")
    def pay2(r):
        c = r.choice(COMPANIES)
        return row(f"Bezahl die offene Summe bei {c}", "unknown")
    def goaldel(r):
        g = r.choice(GOALS)
        return row(f"Lösch das Ziel {g}", "unknown")
    def goaldel2(r):
        g = r.choice(GOALS)
        return row(f"Streich das Ziel {g} komplett", "unknown")
    def goaldel3(r):
        g = r.choice(GOALS)
        return row(f"Das Ziel {g} gibt es nicht mehr, entfern es", "unknown")
    def prio(r): return row(r.choice(["Priorisier meine Aufgaben für die Woche", "Sortier meine Aufgaben nach Wichtigkeit", "Welche Aufgabe soll ich zuerst machen? Priorisier sie",
                                      "Bring meine To-dos in eine sinnvolle Reihenfolge"]), "unknown")
    def conflict(r): return row(r.choice(["Überschneiden sich meine Termine am Freitag?", "Gibt es Terminkonflikte nächste Woche?", "Prüf, ob sich morgen zwei Termine überlappen",
                                          "Habe ich irgendwo einen Doppeltermin?"]), "unknown")
    def others_tasks(r):
        p = person(r, "nom")
        return row(f"Welche Aufgaben hat {p} noch offen?", "unknown")
    def others_mail(r):
        p, q = person(r, "nom"), person(r)
        return row(f"Was hat {p} an {q} geschrieben?", "unknown")
    def others_appt(r):
        p = person(r, "nom")
        return row(f"Was hat {p} {week_phrase(r)} für Termine?", "unknown")
    def general(r): return row(r.choice(["Wie schreibe ich eine Kündigung?", "Was ist eigentlich ein Projekt im Sinne des Projektmanagements?",
                                         "Wie lange ist die gesetzliche Aufbewahrungsfrist für Rechnungen?", "Wie formuliere ich eine höfliche Absage an einen Bewerber?",
                                         "Wie führe ich ein gutes Mitarbeitergespräch?", "Wie geht eine Mahnung rechtlich?", "Was bedeutet Skonto?",
                                         "Wie lege ich eine Excel-Tabelle für meine Kasse an?", "Wie lege ich ein Konto bei meiner Bank an?",
                                         "Wie erstelle ich ein Ziel für ein Mitarbeitergespräch?", "Wie starte ich meinen Drucker neu?",
                                         "Wie verschiebe ich eine Datei auf dem Desktop?"]), "unknown")
    def changeappt(r):
        p = person(r)
        return row(f"Sag den Termin mit {p} ab", "unknown")
    def moveappt(r):
        p = person(r)
        return row(f"Verschieb den Termin mit {p} auf Freitag", "unknown")
    return [send, send2, send3, pay, pay2, goaldel, goaldel2, goaldel3, prio, conflict, others_tasks, others_mail, others_appt, general, changeappt, moveappt]


# ── Corrections and negations (the label follows what the speaker ends up asking for) ─────

def task_actions() -> dict[str, tuple[str, str, str | None]]:
    """action -> (verb phrase before the title, short form that refers to it as 'sie', timeframe)"""
    return {"delete_task": ("Lösch die Aufgabe", "lösch sie", None), "complete_task": ("Hak die Aufgabe", "hak sie ab", None),
            "reschedule_task": ("Verschieb die Aufgabe", "verschieb sie auf morgen", "tomorrow")}


def correction_frames() -> list[Frame]:
    acts = task_actions()
    firsts = {"delete_task": "Lösch die Aufgabe", "complete_task": "Hak die Aufgabe", "reschedule_task": "Verschieb die Aufgabe"}

    def corrected(r):
        t = r.choice(TASKS)
        a, b = r.sample(list(acts), 2)
        tail = {"delete_task": "lösch sie lieber", "complete_task": "hak sie ab", "reschedule_task": "verschieb sie auf morgen"}[b]
        lead = r.choice(["nee doch nicht", "ach nein, Quatsch", "warte, doch anders", "nein, ich meine"])
        first = firsts[a] + " " + t
        tf = acts[b][2]
        return row(f"{first} – {lead}, {tail}", b, timeframe=tf, content=t)

    def negated(r):
        t = r.choice(TASKS)
        a, b = r.sample(list(acts), 2)
        neg = {"delete_task": "löschen", "complete_task": "abhaken", "reschedule_task": "verschieben"}
        pos = {"delete_task": "löschen", "complete_task": "abhaken", "reschedule_task": "auf morgen verschieben"}
        text = f"Die Aufgabe {t} nicht {neg[a]}, sondern {pos[b]}"
        return row(text, b, timeframe=acts[b][2], content=t)

    def goals(r):
        g = r.choice(GOALS)
        return row(r.choice([f"Neues Ziel {g} – nein, das haben wir schon geschafft, markier es als erreicht", f"Das Ziel {g} nicht neu anlegen, sondern als erreicht markieren"]),
                   "complete_goal", content=g)

    def timers(r):
        p = r.choice(PROJECTS)
        return row(r.choice([f"Starte den Timer für {p} – nee, stopp ihn, ich bin schon fertig", f"Nicht die Zeiterfassung für {p} starten, sondern beenden"]),
                   "stop_timer", entity=p)

    def mails(r):
        p, t = person(r), r.choice(TOPICS)
        return row(f"Nicht neu schreiben, sondern {p} auf die Mail wegen {t} antworten", "draft_reply", entity=p, content=t)
    return [corrected, corrected, negated, negated, goals, timers, mails]


FAMILIES: dict[str, Callable[[], list[Frame]]] = {
    "appointments_search": appointments_search, "tasks_search": tasks_search, "emails_search": emails_search, "email_thread_summary": email_thread_summary,
    "reschedule_task": reschedule_task, "delete_task": delete_task, "complete_task": complete_task, "write_email": write_email, "draft_reply": draft_reply,
    "start_timer": start_timer, "stop_timer": stop_timer, "create_project": create_project, "create_goal": create_goal, "complete_goal": complete_goal,
    "help_lookup": help_lookup, "unknown": unknown_contrast,
}
#: Share of each intent's quota that comes from the correction and negation frames when their label is that intent.
CORRECTION_SHARE = 0.12


def fit(text: str, entity: str | None, content: str | None) -> tuple[str | None, str | None] | None:
    """The slots as they stand in the (changed) text; None when a slot can no longer be found."""
    out = []
    lower = text.lower()
    for value in (entity, content):
        if value is None:
            out.append(None)
            continue
        i = lower.find(value.lower())
        if i < 0:
            return None
        out.append(text[i:i + len(value)])
    return out[0], out[1]


def decorate(r: Row, rng: random.Random) -> Row | None:
    """Typed as people type: some lower case, no final punctuation, now and then a typo in the frame; slots stay findable."""
    text = r["text"]
    mod = rng.random()
    if mod < 0.12:
        text = f"{rng.choice(LEADS)} {text}"
    elif mod < 0.38:
        text = f"{rng.choice(SCENES_LEAD)} {text}"
    elif mod < 0.50 and not text.endswith("?"):
        text = text.rstrip(".!") + rng.choice(TAILS)
    elif mod < 0.62 and not text.endswith("?"):
        text = text.rstrip(".!") + rng.choice(SCENES_TAIL)
    draw = rng.random()
    if draw < 0.10:
        text = text.lower()
    elif draw < 0.20:
        text = text.rstrip(".!?… ")
    elif draw < 0.30:
        typed = typo(text, rng)
        if fit(typed, r["entity"], r["content"]) is not None:
            text = typed
    slots = fit(text, r["entity"], r["content"])
    if slots is None:
        return None
    return {**r, "text": text, "entity": slots[0], "content": slots[1]}


#: Contract 2 development, reserve, decision and shadow sets are not in the lexical lock of tools/check_holdout_leak.py (it guards the contract 1 holdouts);
#: the filter here compares against them as well, so a composed sentence never sits within 0.8 of any of their questions.
C2_SETS = ("holdout_dev_c2.json", "devset_c2_v2.json", "devset_candidates_c2_v2.json", "holdout_reserve_c2.json", "holdout_decision_c2.json", "holdout_shadow_c2.json")


def add_c2_sets(keep: "hard.Filter") -> int:
    n = 0
    for name in C2_SETS:
        path = ROOT / "data" / name
        if path.exists():
            for it in json.loads(path.read_text(encoding="utf-8")).get("items", []):
                keep.holdout.append((f"{name}:{it.get('id', '?')}", hard.lock.normalise(it["text"])))
                n += 1
    return n


_C2_ITEMS: list[dict] | None = None


def lock_hits(rows: list[dict]) -> list[dict]:
    """Pairs the lock of tools/check_c2_sets_leak.py (the lock's own pair test, threshold 0.8) finds between these rows and the contract 2 sets."""
    global _C2_ITEMS
    if _C2_ITEMS is None:
        _C2_ITEMS = check_c2.load_sets()
    return lock_find([(f"x:{i}", r["text"]) for i, r in enumerate(rows, 1)], _C2_ITEMS, 0.8)


def build(seed: int = SEED, max_similarity: float = 0.8) -> tuple[list[dict], dict]:
    rng = random.Random(seed)
    keep = hard.Filter(max_similarity, own=(OUT,))
    add_c2_sets(keep)
    rows: list[dict] = []
    stats: dict = {"per_intent": {}, "dropped": 0}
    corrections = correction_frames()
    extras = extra_frames()
    for intent, quota in QUOTAS.items():
        frames = FAMILIES[intent]() + extras.get(intent, [])
        got: list[dict] = []
        attempts = 0
        corr_target = round(quota * CORRECTION_SHARE) if intent != "unknown" else 0
        corr_got = 0
        while len(got) < quota and attempts < quota * 400:
            attempts += 1
            if corr_got < corr_target and attempts % 7 == 0:
                cand = rng.choice(corrections)(rng)
                if cand["intent"] != intent:
                    continue
                is_corr = True
            else:
                cand = frames[attempts % len(frames)](rng)
                is_corr = False
            cand = decorate(cand, rng)
            if cand is None or not keep.accept(cand["text"], cand["intent"]):
                continue
            got.append(cand)
            corr_got += is_corr
        # The filter above compares one way (difflib ratio of one order); the lock compares both orders and the words. A line the lock would flag is
        # dropped here and replaced, so the committed file has no pair that tools/check_c2_sets_leak.py finds.
        while True:
            flagged = {split_where(k["train"])[1] for k in lock_hits(got)}
            if not flagged:
                break
            stats["dropped_by_lock"] = stats.get("dropped_by_lock", 0) + len(flagged)
            got = [g for i, g in enumerate(got, 1) if i not in flagged]
            while len(got) < quota and attempts < quota * 800:
                attempts += 1
                cand = decorate(frames[attempts % len(frames)](rng), rng)
                if cand is not None and keep.accept(cand["text"], cand["intent"]):
                    got.append(cand)
        if len(got) < quota:
            raise SystemExit(f"{intent}: only {len(got)} of {quota} sentences left after filtering (add frames or pool entries)")
        stats["per_intent"][intent] = len(got)
        rows += got
    # Corrections whose label is an intent outside QUOTAS' loop keep their share inside the quota above; the rest is shuffled with it.
    rng.shuffle(rows)
    stats["dropped"] = len(keep.dropped)
    stats["compared_against_questions"] = len(keep.holdout)
    stats["dropped_near_holdout"] = sum(1 for _t, why in keep.dropped if why.startswith("near holdout"))
    stats.setdefault("dropped_by_lock", 0)
    return rows, stats


def render(rows: list[dict]) -> str:
    return "".join(json.dumps({k: r[k] for k in ("text", "intent", "timeframe", "entity", "content")}, ensure_ascii=False) + "\n" for r in rows)


def skeleton(r: dict) -> str:
    """The sentence with its slots, its lead-in and its tail taken out: what is left is the frame."""
    t = r["text"]
    for slot, mark in (("entity", "<E>"), ("content", "<C>")):
        if r[slot]:
            t = t.replace(r[slot], mark)
    for lead in (*SCENES_LEAD, *LEADS):
        t = t.replace(lead + " ", "")
    for tail in (*SCENES_TAIL, *TAILS):
        t = t.replace(tail, "")
    return " ".join(t.lower().rstrip(".!?").split())


def diversity(rows: list[dict]) -> dict:
    """Frames actually seen per intent: distinct skeletons, share of the commonest, and distinct word trigrams per 100 lines."""
    out = {}
    for intent in sorted({r["intent"] for r in rows}):
        part = [r for r in rows if r["intent"] == intent]
        sk = Counter(skeleton(r) for r in part)
        tri = {tuple(w.split()[i:i + 3]) for r in part for w in [r["text"].lower()] for i in range(max(1, len(w.split()) - 2))}
        out[intent] = {"lines": len(part), "distinct_skeletons": len(sk), "top_skeleton_share": round(sk.most_common(1)[0][1] / len(part), 3),
                       "distinct_trigrams_per_100_lines": round(100 * len(tri) / len(part), 1)}
    return out


def sidecar(rows: list[dict], stats: dict, seed: int) -> dict:
    return {
        "diversity": diversity(rows),
        "generator": "tools/build_c2_deterministic.py", "generator_version": GENERATOR_VERSION, "seed": seed, "lines": len(rows),
        "label_source": "deterministic (composed from a frame and slot values; no model labelled any line)",
        "teacher": None, "gold": False, "per_intent": dict(sorted(stats["per_intent"].items())),
        "slot_convention": "entity and content appear in the sentence as written; timeframe only when the sentence says today, tomorrow or this/next week",
        "sha256": hashlib.sha256(render(rows).encode("utf-8")).hexdigest(),
        "filter": {"max_similarity": 0.8, "compared_against_questions": stats.get("compared_against_questions"), "dropped_near_holdout": stats.get("dropped_near_holdout"), "dropped_by_the_lock_test": stats.get("dropped_by_lock"),
                   "sets": ["holdout_benchmarks", "blind v1 to v4", *[n.removesuffix(".json") for n in C2_SETS]]},
        "independent_check": "see research/reports/DATA_CHECK_c2_det_v1.md (blind reading of a sample by a reader who is given the intent definitions and no labels)",
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--seed", type=int, default=SEED, help="build seed; with --sample the seed of the draw")
    p.add_argument("--max-similarity", type=float, default=0.8)
    p.add_argument("--check", action="store_true")
    p.add_argument("--sample", type=int, default=0, help="print N unlabeled sentences (and write the key beside it with --key)")
    p.add_argument("--key", type=Path, help="with --sample: write the labels of the sample here")
    a = p.parse_args(argv)
    intents = bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8"))
    if a.sample:
        # the sample comes from the COMMITTED file, not from a new build (a build with another seed would be a different file)
        rows = [json.loads(line) for line in OUT.read_text(encoding="utf-8").splitlines() if line.strip()]
        pick = random.Random(a.seed).sample(rows, min(a.sample, len(rows)))
        for i, r in enumerate(pick, 1):
            print(f"{i}\t{r['text']}")
        if a.key:
            a.key.write_text(json.dumps([{"n": i, **{k: r[k] for k in ("intent", "timeframe", "entity", "content")}, "text": r["text"]} for i, r in enumerate(pick, 1)],
                                        ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    rows, stats = build(a.seed, a.max_similarity)
    for r in rows:
        if not bench.row_fits(r, intents):
            raise SystemExit(f"not in the output contract: {r}")
    side = json.dumps(sidecar(rows, stats, a.seed), ensure_ascii=False, indent=1) + "\n"
    if a.check:
        stale = [p for p, want in ((OUT, render(rows)), (SIDECAR, side)) if not p.exists() or p.read_text(encoding="utf-8") != want]
        for path in stale:
            print(f"{path.relative_to(ROOT)} differs from the generator; run tools/build_c2_deterministic.py")
        if not stale:
            print(f"matches the generator ({len(rows)} lines)")
        return 1 if stale else 0
    OUT.write_text(render(rows), encoding="utf-8")
    SIDECAR.write_text(side, encoding="utf-8")
    print(f"{len(rows)} lines -> {OUT.relative_to(ROOT)}")
    print(json.dumps(Counter(r["intent"] for r in rows), indent=1, ensure_ascii=False))
    print(f"dropped by the filter: {stats['dropped']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
