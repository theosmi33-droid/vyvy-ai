# QAT und LoRA für Gemma 4 – Vorbereitung (Stand 13.12.2026, nichts gestartet)

**Status:** vorbereitet, **nicht autorisiert, nicht gestartet**. Die eingefrorenen Produktdateien bleiben, neue Gewichte tragen eigene Namen (`vyvy-exp-…`), werden nie unter dem Namen oder an der Stelle der Produktdateien abgelegt und nie als öffentliches Artefakt hochgeladen. Der Eigentümer entscheidet über Start, Ort und Budget (Direktive: kein Trainingsstart außerhalb bestehender Autorisierung, 0 € zusätzliche Kosten, kein lokales Training).

## Ziel (in dieser Reihenfolge)

1. Freie deutsche Sprachqualität und allgemeine Konversation (kein Verlust gegenüber der Referenz; Messung E-121 und die schwereren Familien X08 bis X13 der Suite `text`).
2. Werkzeug- und Dokumentenverständnis allgemein (nicht einzelne Routingfälle): Aufgabenfamilien des Virtual Office, Auditor-Welten.
3. Quantisierungsrobustheit: kleinere Abweichung der q4_0-Datei vom Gewichtsstand (KLD gegen BF16, Gate `tools/quant_gate.py`), ohne die Größe zu ändern.

Nicht Ziel: Fälle der Entwicklungssätze nachspielen, Wortlaute der Generatoren lernen, die Sicherheits- und Ablehnungsfälle lockern.

## Verfahren

| Verfahren | Zweck | Stand der Vorbereitung |
|---|---|---|
| LoRA/QLoRA auf den BF16-QAT-Originalen (`gemma-4-e2b-it-qat-unquantized`, E4B entsprechend) | Sprachqualität, Dokumentenverständnis | Skripte vorhanden: `training/train_lora.py`, `training/vram_check.py`; Kaggle-Fenster laut Workflows `training-window`, `router-collect` (Kontingent des Eigentümers) |
| QAT-Nachtraining mit Wichtungsmatrix-gestützter Kalibrierung | Quantisierungsrobustheit | Voraussetzung: Messung der Rezepte aus E-119 (die deutsche Matrix senkte die KLD um 78 %); QAT erst, wenn der Rest der Abweichung (KLD 0,0154, p95 0,068) praktisch zählt |
| Nur Quantisierung mit Matrix (kein Training) | schnellster Gewinn | läuft: E-119 Runde 2 (Engine-Prüfung) |

## Daten: vier getrennte Mengen

| Menge | Zweck | Herkunft | Regel |
|---|---|---|---|
| Training | Gewichte verändern | Generatoren mit **eigenen Seeds und eigener Grammatik** (nicht die der Suiten), öffentliche deutsche Texte mit Lizenz (`research/data/README.md`, `tools/fetch_german_texts.py`), Virtual-Office-Welten ab Seed 1000 | nie ein Satz, der in einer Entwicklungs- oder Abnahmemenge steht (Leckprüfung unten) |
| Kalibrierung | Wichtungsmatrix, QAT-Statistik | `calib-all.txt` der Pipeline (Hash `dafbb440…`), deutsche Büro-Kalibrierung `tools/office_calibration.py` | disjunkt vom Evaluationstext (Pipeline prüft die Hashes) |
| Entwicklung | Fehler sehen und beheben | Suiten `clean`, `human`, `dach`, `virtual` (Seeds 1 bis 99), `text` (Seeds 1 und 2) | darf zur Fehlersuche gelesen werden; gilt danach nicht mehr als unbekannt |
| Abnahme | Urteil | Auditor-Welten (Seeds ≥ 100, nicht im Repository), Aufgabenarten des Auditors | nie Trainings-, Kalibrier- oder Entwicklungsdaten; liegt beim Qualitätsauditor, nicht bei dieser Session |

**Leckprüfung (vor jedem Lauf, ohne Netz):** Überlappung der 8-Gramme zwischen Trainingsmenge und Entwicklungs-/Abnahmemengen muss 0 sein; vorhandene Werkzeuge `tools/check_holdout_leak.py`, `tools/check_semantic_leak.py`, `tools/holdout_semantic.py`. Ein Treffer bricht den Lauf vor dem Training ab.

## Mischung gegen Spezialisierung

Anteile je Schritt (Vorschlag, zu messen): freie deutsche Texte und Konversation 50 %, Dokumenten- und Büroaufgaben 30 %, Werkzeugverständnis 10 %, Ablehnung und Rückfrage 10 %. Werkzeugverständnis wird als **Absicht** gelernt (was die Person will), nicht als Zuordnung bestimmter Sätze zu Werkzeugnamen. Kein Beispiel enthält Routingfälle der Entwicklungsmenge.

## Messung nach dem Training (alles gegen die eingefrorene Referenz im selben Lauf)

1. Gates unverändert: Safety, Mandantentrennung, Zweckprüfung, Regressionsmatrix, Clean/human/dach.
2. Virtual Office auf frischen Welten und Auditor-Welten (vollständig erledigte Quote zuerst).
3. Textsuite `text` (alle 13 Familien), Pfade A (Direkt), B (Produkt), C (freier Chat).
4. Quantisierung: KLD, Top-Token, Perplexität auf deutschem Text **und auf fremder Domäne** (zu enge Spezialisierung erkennen).
5. Speicher (PSS, anonym, Datei, Gruppe), Decode, Prefill, Gesamtlaufzeit je Aufgabe.

**Abbruch:** jede Verschlechterung eines unveränderten Safety-Gates, jeder Verlust allgemeiner Sprachqualität gegenüber der Referenz, jede Überlappung mit Entwicklungs- oder Abnahmedaten.

## Was fehlt bis zum Start

1. Autorisierung des Eigentümers (Ort, Kontingent, privater Speicher für die Gewichte; öffentliche Artefakte sind für Gewichte ausgeschlossen, also nur Messwerte hochladen, wie bei `vyvy-quantize.yml` ohne `keep`).
2. Trainingsmengen mit eigenen Seeds und Lizenznachweis je Quelle.
3. Ein Trainingsablauf, der nur Messwerte als Artefakt ausgibt (Gewichte bleiben im privaten Speicher des Eigentümers).

## Nachtrag 14.12.2026: Bezug zum LiteRT-Export (vorbereitet, nichts gestartet)

- `litert-torch` 0.11.1 kann Gemma 4 mit externem Einbetter für die Per-Layer-Einbettungen exportieren und kennt int4-Rezepte (`dynamic_wi4b32_afp32`, `gemma4_mixed48_b32_octav`); für Hugging-Face-Schichten im Format `gemma_quant` übernimmt es gepackte int2-, int4- und int8-Gewichte ohne Neurundung. Ein QAT-Nachtraining, dessen Ergebnis in diesem Format vorliegt, ließe sich damit unverändert in den LiteRT-Container bringen; ob die hier verwendeten Prüfpunkte (`…-qat-q4_0-unquantized`) dieses Format tragen, ist nicht geprüft.
- Vorbedingung bleibt unverändert: Autorisierung des Eigentümers für jedes Training, privater Speicher für die Gewichte, Trainingsmengen mit eigenen Seeds. Die Ergebnisse des Export-Versuchs E-128 entscheiden zuerst, ob der Behälter Qualität hält; ohne dieses Ergebnis ist ein Training auf dieses Format nicht begründet (keine Hypothese, kein messbares Ziel).
