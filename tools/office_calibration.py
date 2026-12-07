#!/usr/bin/env python3
"""Synthetic German office text for the importance matrix: the content the product depends on, so that quantisation protects exactly it.

Contents: short requests with their tool-call JSON (the routing format of vyvy_core), mails with amounts, dates and names in German number and date formats, contract and invoice
passages, table rows, notes for tasks. Seeded and template based; names, amounts and dates are random. No phrasing of the development or the sealed acceptance set is used
(checked by a test); it is added to the Wikipedia calibration articles, never to any evaluation text.

    python tools/office_calibration.py --out office_calib.txt [--seed 7] [--items 400]
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

NAMES = ["Schneider", "Fischer", "Weber", "Wagner", "Becker", "Hoffmann", "Koch", "Richter", "Klein", "Wolf", "Schröder", "Neumann", "Braun", "Zimmermann", "Krüger", "Hofmann", "Lange", "Huber", "Gruber", "Bauer", "Steiner", "Meier", "Keller", "Brunner"]
THINGS = ["das Angebot", "die Rechnung", "den Liefertermin", "die Bestellung", "den Wartungsvertrag", "die Preisliste", "die Projektplanung", "das Protokoll", "die Mahnung", "den Zahlungsplan"]
DAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag"]
REQUESTS = [
    ("calendar_day", ["Was steht {d} bei mir an?", "Gibt es {d} Termine für mich?", "Zeig mir den Kalender für {d}.", "Termine {d}?"]),
    ("tasks_overdue", ["Was ist noch offen und schon fällig gewesen?", "Welche Aufgaben habe ich liegen lassen?", "Überfälliges bitte."]),
    ("time_sum", ["Wie viel habe ich diese Woche geleistet?", "Stunden dieser Woche zusammenrechnen.", "Meine Zeiten im Monat, bitte die Summe."]),
    ("mail_summary", ["Worum geht es in der Nachricht von {n}?", "Gib mir die Kernpunkte der Mail von Herrn {n}.", "Was erwartet {n} von uns?"]),
    ("mail_draft", ["Setz eine Antwort an {n} auf.", "Formuliere eine höfliche Rückmeldung an Frau {n}.", "Beantworte die Mail von {n}."]),
    ("pdf_find", ["Wo steht im Dokument etwas zu {t}?", "Suche {t} im Vertrag.", "Welche Seite behandelt {t}?"]),
    ("sheet_sum", ["Addiere die Spalte {c} in der Tabelle.", "Gesamtwert der Spalte {c}?", "Was ergibt {c} zusammen?"]),
    ("project_gaps", ["Was fehlt noch im Projekt {n}?", "Ist das Projekt {n} vollständig angelegt?", "Offene Angaben im Projekt {n}."]),
    ("task_from_note", ["Erinnere mich {d} an {t} für {n}.", "Neue Aufgabe: {t} für Herrn {n} bis {d}.", "Bitte {t} für {n} bis {d} vormerken."]),
    ("none", ["Wie hoch war der Gewinn von {n} im Jahr {y}?", "Was hat {n} {y} bezahlt?", "Welche Note hat {n} im Zeugnis?"]),
]
COLUMNS = ["Betrag", "Netto", "Menge", "Stunden", "Preis"]
TOPICS = ["Kündigung", "Zahlungsfrist", "Gewährleistung", "Lieferung", "Haftung", "Datenschutz"]


def money(r: random.Random) -> str:
    v = r.randint(100, 250000) / 100
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def date(r: random.Random) -> str:
    return f"{r.randint(1, 28):02d}.{r.randint(1, 12):02d}.{r.choice([2026, 2027])}"


def generate(seed: int = 7, items: int = 400) -> str:
    r = random.Random(seed)
    out: list[str] = []
    for _ in range(items):
        kind = r.randrange(5)
        n, c, d, t, y = r.choice(NAMES), r.choice(COLUMNS), r.choice(DAYS + ["morgen", "übermorgen", "heute"]), r.choice(THINGS), str(r.randint(2018, 2024))
        if kind <= 1:
            tool, phr = r.choice(REQUESTS)
            args = {"tool": tool}
            utt = r.choice(phr).format(n=n, c=c, d=d, t=t, y=y)
            out.append(f"Anfrage: {utt}\nWerkzeug: {json.dumps(args, ensure_ascii=False)}")
        elif kind == 2:
            out.append(f"Betreff: {r.choice(['Anfrage', 'Nachfrage', 'Bestellung', 'Reklamation'])} {r.choice(THINGS)}\nSehr geehrte Frau {n},\nvielen Dank für Ihre Nachricht vom {date(r)}. Der Gesamtbetrag beträgt {money(r)}, zahlbar bis zum {date(r)}. "
                       f"Bitte bestätigen Sie den Liefertermin am {date(r)}.\nMit freundlichen Grüßen\n{r.choice(NAMES)}")
        elif kind == 3:
            out.append(f"§ {r.randint(1, 20)} {r.choice(TOPICS)}: Die Frist beträgt {r.choice(['zwei', 'drei', 'vier', 'sechs'])} Monate zum {r.choice(['Quartalsende', 'Monatsende', 'Jahresende'])}. Eine Änderung bedarf der Schriftform. "
                       f"Der Vertragsgegenstand wird mit {money(r)} vergütet.")
        else:
            out.append(f"Rechnung RE-{r.randint(2026, 2027)}-{r.randint(1, 999):03d} vom {date(r)}: Netto {money(r)}, Umsatzsteuer 19 %, zahlbar innerhalb von {r.choice([14, 30, 60])} Tagen. Kunde: {n} GmbH, Ansprechpartner Herr {r.choice(NAMES)}.")
    return "\n\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--items", type=int, default=400)
    a = p.parse_args(argv)
    text = generate(a.seed, a.items)
    a.out.write_text(text, encoding="utf-8")
    print(json.dumps({"chars": len(text), "items": a.items, "seed": a.seed}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
