#!/usr/bin/env python3
"""Inventory of what Vyvy can do and WHERE that ability lives, so that a change of the base model touches only what is model-dependent.

Four places an ability can live: ENGINE (code and data of the repository: nothing to do when the model changes), RAG (knowledge handed to the model at question time), PROMPT/SCHEMA (instructions and output shapes the
model reads: written for one model, to be re-measured with another), WEIGHTS (learned inside a model: does not move to another architecture; to be re-trained from model-independent data, only where a measured gap
requires it). Every row names the files that carry it; the test fails when a named file does not exist, so the table cannot drift from the repository.

    python tools/capability_inventory.py [--out research/reports/CAPABILITY_INVENTORY.md]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
E, R, P, W = "Engine", "RAG", "Prompt/Schema", "Gewichte"
ROWS = [  # (ability, place, files, when the model changes)
    ("Berechtigung (Identität, Mandant, Rolle, Aktion, Objekt), Default-Deny", E, ["vyvy_core/auth.py", "vyvy_core/guard.py"], "nichts"),
    ("Datenherkunft je Zeile, Ausgabewächter, Gesprächsbindung an die Identität", E, ["vyvy_core/guard.py", "vyvy_core/state.py"], "nichts"),
    ("Löschen des Prompt-Caches bei Personen- und Rechtewechsel", E, ["vyvy_core/router.py", "vyvy_core/llm.py", "vyvy_core/model_pack.py"], "Laufzeit-Flag je Paket prüfen (--slot-save-path)"),
    ("Zweckprüfung (KI-Verordnung, Bewertung von Personen)", E, ["vyvy_core/ai_act.py"], "nichts"),
    ("Prüfschicht für geschriebene Texte (nur belegte Zahlen, Daten, Namen; Anweisungen in Fremdtext)", E, ["vyvy_core/verify.py"], "nichts"),
    ("Datumsverständnis (Wochentage, Zeiträume, Jänner/Feber, Korrekturen im Satz)", E, ["vyvy_core/tools.py"], "nichts"),
    ("Beträge und Tabellen (DE, AT, CH), Summen, Zeilenfilter", E, ["vyvy_core/tools.py", "vyvy_core/inputs.py"], "nichts"),
    ("Gesprächszustand (Entwürfe, nachgetragene Angaben, Korrekturen, Rückfragen, besprochene Objekte)", E, ["vyvy_core/state.py", "vyvy_core/router.py"], "nichts"),
    ("Aufteilung zusammengesetzter Anfragen, Bezug „die andere“, fremde Personen", E, ["vyvy_core/router.py", "vyvy_core/semantics.py"], "nichts"),
    ("Hostanbindung (Kalender, Mail, Ablage, Tabellen, Aufgaben, Projekte), nur lesend", E, ["vyvy_core/partner_data_http.py", "vyvy_core/partner_http.py", "tools/host_contract.py"], "nichts"),
    ("Dokumente lesen (PDF, Word, Excel, Mail, Anhänge), Mailkürzung ohne Faktenverlust", E, ["vyvy_core/inputs.py", "vyvy_core/attachments.py", "vyvy_core/mailtrim.py"], "nichts"),
    ("Audio (Wächter, Pipeline), Bild und OCR, E-Rechnung und Belegfelder", E, ["vyvy_core/audio_guard.py", "vyvy_core/audio_pipeline.py", "vyvy_core/vision.py", "vyvy_core/ocr.py", "vyvy_core/einvoice.py", "vyvy_core/invoice_fields.py"], "Schnittstellen prüfen (Bildmodell, Spracherkennung sind eigene Modelle)"),
    ("Betriebsmittel, Telemetrie, Hardwareprofile, Speicherbudget", E, ["vyvy_core/resources.py", "vyvy_core/telemetry.py", "vyvy_core/hardware.py", "core/profiles.json"], "Speicher je Modell neu messen"),
    ("Audit ohne Inhalt, Herkunftskennzeichnung", E, ["vyvy_core/audit.py", "vyvy_core/provenance_io.py"], "nichts"),
    ("Wissensabruf (RAG) und Kontextaufbau", R, ["vyvy_core/rag.py", "vyvy_core/context.py"], "Kontextlänge und Zitierformat je Modell prüfen"),
    ("Fehlerwissen aus fremden Projekten, Regressionsfamilien, Reality Lab, Isolations- und DACH-Suiten", E, ["research/upstream/failure_kb.json", "research/reality_lab", "vyvy_core/cases_isolation.py", "vyvy_core/cases_dach.py", "vyvy_core/cases_human.py"], "nichts"),
    ("Aufgabensteuerung (Büro-Spur, Controller), Telemetrie-Auswertung, Matrix, Wächter für Abnahmedaten", E, ["tools/office_next.py", "tools/regression_matrix.py", "tools/cloud_matrix.py", "tools/protect_guard.py"], "nichts"),
    ("Werkzeugwahl und Argumente: Anweisungstext des Routers", P, ["vyvy_core/router.py"], "neu messen, ggf. Wortlaut je Modell"),
    ("Strukturierte Ausgabe: JSON-Schema je Werkzeug (Grammatik des Servers)", P, ["vyvy_core/route_schema.py"], "Server-Unterstützung der Grammatik je Laufzeit prüfen"),
    ("Schreib-Anweisung (nur Quelle, keine Anweisungen aus Fremdtext)", P, ["vyvy_core/router.py", "vyvy_core/verify.py"], "neu messen"),
    ("Chat-Vorlage und Parameter (zum Beispiel enable_thinking)", P, ["core/model_packs.json", "vyvy_core/model_pack.py"], "Eintrag im Modellpaket"),
    ("Deutsche Sprachqualität, Anweisungsbefolgung, Werkzeugkompetenz des Sprachkerns", W, ["core/model_packs.json", "tools/model_qualify.py"], "Qualifikation Stufe 1 und 2; Nachtraining nur bei gemessener Lücke"),
    ("Trainingsdaten (alt: Absichtserkennung der früheren Adapterlinie, 16 706 Zeilen, Format text/intent)", W, ["data/train", "training/train_lora.py"], "Format der alten Architektur (Absichten statt Werkzeugrouten): nicht unmittelbar nutzbar"),
    ("Modellunabhängige Trainingsdaten (validierte Routen aus den Generatoren, Seed 3 und höher)", W, ["tools/export_training.py"], "Format vyvy-sft-v1; Nachtraining nur bei gemessener Lücke"),
]


def check() -> list[str]:
    return [f"{a}: {f} fehlt" for a, _, files, _ in ROWS for f in files if not (ROOT / f).exists()]


def markdown() -> str:
    out = ["# Bestandsaufnahme: wo Vyvys Fähigkeiten liegen", "", "Vier Orte: **Engine** (Code und Daten des Repositories: ändert sich beim Modellwechsel nichts), **RAG** (Wissen zur Fragezeit), **Prompt/Schema** (für ein Modell geschrieben, mit dem neuen neu zu messen), **Gewichte** (im Modell gelernt: wandert nicht in eine andere Architektur).", "",
           "| Fähigkeit | Ort | Dateien | Beim Modellwechsel |", "|---|---|---|---|"]
    for a, place, files, change in ROWS:
        out.append(f"| {a} | {place} | {', '.join(f'`{f}`' for f in files)} | {change} |")
    n = {p: sum(r[1] == p for r in ROWS) for p in (E, R, P, W)}
    out += ["", f"Zeilen: Engine {n[E]}, RAG {n[R]}, Prompt/Schema {n[P]}, Gewichte {n[W]}. Zu ersetzen oder neu zu messen sind nur die Zeilen der Orte Prompt/Schema und Gewichte.", "",
            "Die Tabelle wird von `tests/test_export_training.py` auf vorhandene Dateien geprüft; sie sagt nichts über die Güte einer Fähigkeit."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=ROOT / "research" / "reports" / "CAPABILITY_INVENTORY.md")
    a = p.parse_args(argv)
    bad = check()
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 1
    a.out.write_text(markdown(), encoding="utf-8")
    print(f"{len(ROWS)} Fähigkeiten, Bericht {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
