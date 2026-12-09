# Vyvy AI

Lokale deutsche Büro-KI. Vyvy versteht Anfragen auf Deutsch, lässt Zahlen, Termine und Fristen vom Programm berechnen, belegt jede Aussage mit einer Fundstelle und läuft auf dem eigenen Rechner, auch ohne Internet.

Vyvy ersetzt nicht das Programm, in dem die Daten liegen. Es ist die Sprachschicht davor: Es versteht, was gemeint ist, wählt das passende Werkzeug und formuliert das Ergebnis. Was exakt sein muss, kommt nie vom Sprachmodell.

## Was gilt, was ist alt

**Aktuell** (Stand 09.12.2026): modellunabhängiger Kern, Modellbasis eingefroren bis zum internen Release Candidate am 31.12.2026, eigene Quantisierung, Betriebsprofile, Produktstartweg mit Wächter. Maßgeblich sind `core/model_registry.json` (Rollen und Freeze), `core/operating_profiles.json` (Betriebsprofile), `core/release_readiness.json` (Stand der Freigabe, Bericht `research/reports/READINESS.md`) und `research/DECISIONS.md` (Entscheidungen mit Messwerten, neueste zuerst). **Noch nicht freigegeben:** kein Modell ist STABLE, kein Betriebsprofil freigegeben; Zielhardware und unabhängige Abnahme stehen aus.

**Altbestand:** die frühere Adapterlinie (LoRA auf Qwen2.5, Intent-Benchmark, Kaggle-Training) und Messungen der Qwen-Phase vom 07.12.2026. Sie bleiben als Nachweis, werden nicht weiterentwickelt und sind in [docs/REPO_MAP.md](docs/REPO_MAP.md) je Ordner und je Arbeitsablauf gekennzeichnet.

## Was Vyvy erledigt

| Aufgabe | Wer liefert das Ergebnis |
|---|---|
| Termine, Aufgaben, Arbeitszeiten | Programm: Abfrage und Rechnung, Modell nur zum Verstehen |
| Überfällige Aufgaben, fehlende Projektangaben | Programm: Listen aus den Daten |
| Summen aus Excel-Tabellen | Programm: exakte Rechnung, Zellbereich als Beleg |
| PDF-Fragen | Programm: Fundstellen mit Seitenzahl |
| E-Mail verstehen, zusammenfassen, Antwort entwerfen | Modell schreibt, Prüfschicht kontrolliert Zahlen und Daten gegen die Mail |
| Sprachnotiz oder Diktat in eine Aufgabe überführen | Modell zerlegt, Programm prüft jedes Feld, ausgeführt wird erst nach Bestätigung |
| Frage ohne Datengrundlage | Vyvy sagt, dass die Grundlage fehlt, und erfindet nichts |

Deutsch steht im Mittelpunkt, auch kurze, ungenaue oder fehlerhaft geschriebene Eingaben, österreichische und schweizerische Schreibweisen, Zahlen- und Datumsformate des DACH-Raums.

## So arbeitet Vyvy

1. Verstehen: Das Modell wählt zu einer Anfrage genau ein Werkzeug. Die Ausgabe ist auf ein festes Format begrenzt und damit immer lesbar.
2. Berechtigung prüfen: Die Anwendung entscheidet, nicht das Modell. Geprüft werden Person, Mandant, Rolle, Objekt und die genauen Argumente. Alles ist standardmäßig verboten.
3. Ausführen: Das Werkzeug liefert Beträge, Listen und Fundstellen aus den autorisierten Daten.
4. Prüfen: Texte, die das Modell schreibt, werden gegen die Quelle geprüft. Eine Zahl oder ein Datum, das in der Quelle nicht steht, lässt den Text durchfallen; dann zeigt Vyvy die Quelle selbst.
5. Bestätigen: Aktionen mit Folgen laufen erst nach Bestätigung genau der gezeigten Daten, werden unmittelbar davor erneut berechtigt und höchstens einmal ausgeführt.

## Zwei Hardwareklassen, eine Engine

| Klasse | KI-Gesamtspeicher | Zielrechner | Untergrenze Erzeugung |
|---|---|---|---|
| Vyvy AI Edge | höchstens 4.000.000.000 Bytes | 8 GB Arbeitsspeicher | 30 Token/s |
| Vyvy AI Professional | höchstens 8.000.000.000 Bytes | 12 bis 16 GB Arbeitsspeicher | 30 Token/s |

Beide Klassen nutzen dieselbe Engine und dieselbe Modellbasis. Die Klassen stehen als Daten in `core/profiles.json`, nicht im Code; größere Klassen (16, 32, 64 GB) sind vorbereitet und nicht freigegeben. Zum KI-Gesamtspeicher zählen Gewichte, Kontextspeicher, Rechenpuffer, der dem Modell zugerechnete Dateicache, Entwurfsmodell und alle gleichzeitig aktiven KI-Komponenten. Passt ein Paket nicht, lehnt die Engine ab und nennt die Zahlen; es gibt keine heimliche Verkleinerung.

Die KI läuft in einem getrennten Arbeitsprozess mit hartem Speicherlimit, begrenzter Warteschlange, Zeitlimit und kontrolliertem Neustart. Ein Fehler der KI bringt das Programm nicht zum Absturz.

## Zuverlässigkeit wird gemessen, nicht behauptet

Ein Wert wie 98 Prozent je Aufgabe klingt hoch, ergibt aber bei zehn Aufgaben hintereinander nur 81,7 Prozent fehlerfreie Tage. Vyvy wird deshalb nach pass^k bewertet: Wie oft lösen wiederholte Versuche dieselbe Aufgabe jedes Mal richtig?

- Zehn Büroaufgaben mit je drei Formulierungen als erster Funktionstest (`research/acceptance/tasks_v1.json`, `vyvy_core/acceptance.py`).
- 70 versiegelte Formulierungen, die nie zum Abstimmen von Prompt, Werkzeugen oder Prüfregeln dienen (`research/acceptance/sealed_v1.json`, Prüfsumme in `research/DECISIONS.md`).
- Eine Verweigerung zählt als Fehler, eine begründete Enthaltung bei fehlender Datengrundlage als Erfolg.
- Berichtet werden Fehlerrate mit oberer 95-Prozent-Grenze, Antwortabdeckung, kritische Fehler, pass^k und die Zeit pro Aufgabe. Absolute Fehlerfreiheit wird nicht behauptet.

## Sicherheit

- Mandanten- und Rollenprüfung in der Anwendung, nicht im Modell; Identitäten aus Modelltext werden abgelehnt.
- Dokumente, E-Mails, Webseiten und Werkzeugantworten sind unvertrauenswürdige Eingaben: Sie können keine Rechte erteilen, keine Regeln ändern und nichts auslösen. Eine Erkennung von Anweisungen im Text meldet Auffälligkeiten, ist aber nicht die Sicherheitsgrenze.
- Bei unklarem Ausgang nach einer Zeitüberschreitung wird zuerst der tatsächliche Status geprüft, nie automatisch wiederholt.
- Interne Dokumente, Kundendaten und Verläufe bleiben lokal. Websuche ist eine ausdrücklich gewählte Onlinefunktion mit begrenzten Anfragen.
- Modellupdates brauchen signierte Manifeste, Integritätsprüfung, atomare Aktivierung und einen getesteten Rückweg.

## Modellbasis und eigene Quantisierung

**Verbindliche Quelle der Rollen ist die Registry `core/model_registry.json`** (Entwicklungsfreeze bis zum internen Release Candidate am 31.12.2026; Änderungen nur durch den Eigentümer, Ausnahmen bei Sicherheits- oder Lizenzproblemen):

| Klasse | MAIN-Kandidat (noch nicht freigegeben) | Optionaler FALLBACK | Gesamtspeicher-Grenze |
|---|---|---|---|
| Edge | Gemma 4 E2B, eigene Quantisierung `q40-ple-q3` | Qwen3.5-4B Q4_K_M | 4 GB |
| Professional | Gemma 4 E4B, eigene Quantisierung `q40-ple-q3` | Qwen3.5-4B Q6_K | 8 GB |

`STABLE` bleibt in beiden Klassen leer, bis die unabhängige Abnahme vorliegt; ausgeschiedene Modelle stehen archiviert in der Registry. Die Betriebsprofile (`core/operating_profiles.json`) legen je Klasse Modell, Prüfsumme, Quantisierung, Laufzeit-Commit, Kontext und die qualifizierten Abstimmwerte fest, der Stand der Release-Reife steht in `research/reports/READINESS.md`. **Die beiden eingesetzten Laufzeitstände sind verschieden** (Gemma: `ggml-org/llama.cpp`, Qwen-Rückfall: Fork `PrismML-Eng/llama.cpp`, jeweils fester Commit) und gehören beide in das Archiv und den Offline-Wiederaufbau.

Das Verfahren der Pipeline, ursprünglich für Qwen3.5-4B (Apache-2.0) beschrieben und für die Gemma-Pakete mit anderen Rezepten verwendet: Die auszuliefernden Gewichte entstehen in einer reproduzierbaren Pipeline aus den Originalgewichten, nicht aus bereits quantisierten Dateien: Original bei fester Revision, Umwandlung nach GGUF, deutsche Importance-Matrix aus Kalibrierungstexten, die zu den Messtexten disjunkt sind, danach Q4_K_M, Q3_K_M, IQ3_XXS, IQ2_XS und Q2_K im gleichen Vergleich (`.github/workflows/quantize.yml`, `tools/quant_manifest.py`). Jede Variante bekommt ein Manifest mit Prüfsumme und effektiven Bits je Gewicht einschließlich Skalen und Metadaten. Gewichte liegen nicht im Repository, sondern in einer privaten Modellablage und gelten erst als gesichert, wenn sie von dort erneut geholt und Byte für Byte geprüft wurden (`tools/model_store.py`, `research/models/registry.json`).

Fremde Basisgewichte und eigene Anpassungen werden getrennt ausgewiesen. Ternäre und binäre Verfahren (Bonsai, BitNet, BiLLM, OneBit) werden als Forschung und Vergleich geführt, nicht als Voraussetzung für die Auslieferung.

## Messwerte der Qwen-Phase (Stand 07.12.2026, überholt)

**Überholt für die Modellwahl:** Diese Tabelle misst Qwen3.5 als Basis. Seit dem Freeze vom 09.12.2026 stehen Gemma 4 E2B und E4B mit eigener Quantisierung als MAIN in der Registry, Qwen3.5-4B ist FALLBACK. Aktuelle Messungen (Qualifikation, Echtläufe über den Produktstartweg, Gesamtspeicher) stehen in `research/DECISIONS.md` und `core/measured_memory.json`. Die Werte unten bleiben als Vergleichsbasis stehen.

Alle Werte stammen von GitHub-Läufern mit 4 Threads. Sie sind Forschungsreferenzen und ersetzen keine Abnahme auf der Zielhardware.

| Messung | Ergebnis | Beleg |
|---|---|---|
| Zehn Büroaufgaben, Entwicklungssatz, Qwen3.5-4B Q4_K_M allein (zweiter Lauf, nach Korrektur der Fristen) | 100 von 100 Versuchen richtig, 0 kritische Fehler beobachtet, obere Grenze der Fehlerrate 3,0 % (exakte Grenze, bezogen auf Wiederholungen derselben zehn Aufgaben; als unabhängige Fallabdeckung gilt nur die Zahl der Aufgaben: zehn); erster Lauf zuvor 97 von 100 | Workflow-Läufe 47806875171, 47802294457 |
| Derselbe Satz mit Qwen3.5-2B als Werkzeugwähler | 70 von 100: fällt durch, bleibt aus dem Produkt | Lauf 47806882793 |
| Antwortzeit auf dem Läufer (Entwicklungssatz) | deterministische Aufgaben P50 7 s, geschriebene Antworten P50 17 s: weit über dem Ziel, in Arbeit | `research/results/bench-de/` |
| Deutsche Sprachmodellierung, Bits je Zeichen, gleicher Text | Qwen3.5 9B 0,545; Qwen3.5 4B 0,604; Granite 4.0 H Tiny 0,639; Ling 3.0 Tiny 0,786 (alle Q4_K_M) | `research/results/bench-de/` |
| Erzeugung, Qwen3.5-4B Q4_K_M | 11 Token/s auf dem Läufer, Ziel 30 Token/s noch nicht erreicht | `research/results/bench-de/` |
| Ternäres Bonsai 2 4B gegen seine eigene Basis | 0,872 gegen 0,604 Bits je Zeichen: etwa 44 % schlechter | `research/DECISIONS.md` |

## Stand der Freigabe

Interner Release Candidate: 31.12.2026. Auslieferungsziel: Q1 2027, spätestens 31.03.2027, nur nach bestandener Abnahme. Offen und für eine Freigabe zwingend: Abnahme beider Klassen auf repräsentativer Zielhardware, 30 Token/s ausgegebene Modell-Token, Audio-, Vision- und Websuche-Abnahmen, Installations-, Update- und Rückwegtest. Die Produktfreigabe liegt beim Eigentümer des Projekts.

## Für alle, die weiterarbeiten

Ziel, Entscheidungen, Qualitätstore, Stand und nächste Schritte stehen in [docs/EXECUTOR_HANDOVER.md](docs/EXECUTOR_HANDOVER.md). Es ist die gemeinsame Wahrheit; bitte zuerst lesen.

## Repository

Vollständige Karte mit Zustand je Ordner, Datei und Arbeitsablauf (aktuell, Messlauf, Forschung, Altbestand): [docs/REPO_MAP.md](docs/REPO_MAP.md). Kurzfassung der aktuellen Linie:

| Pfad | Inhalt |
|---|---|
| `vyvy_core/` | Engine: Router, Werkzeuge, Prüfschicht, Berechtigung, Wächter und Produktstartweg |
| `core/` | Registry, Betriebsprofile, Hardwareklassen, Messwerte, Reife- und Compliance-Register |
| `research/DECISIONS.md`, `research/reports/` | Entscheidungen mit Messwerten, Berichte |
| `research/manifests/`, `research/provenance/`, `research/sbom/` | Herkunft und Prüfsummen der Modelldateien, Stückliste |
| `tools/` | Qualifikation, Quantisierung, Echtläufe, Prüfer |
| `docs/private-archive/` | Sicherung der eigenen Artefakte (Arbeitsablauf für ein privates Repository) |
| `docs/benchmark-legacy.md` | Altbestand: frühere Fassung mit Intent-Benchmark und Adaptern |

Tests der Engine: `python -m pytest tests/test_vyvy_core.py tests/test_pass_k.py`.

## Lizenz und Bestandteile

Gemma 4 (Basis der eigenen Quantisierung) und Qwen3.5 (Rückfall) stehen unter Apache-2.0, llama.cpp unter MIT; die Quellen und Prüfsummen stehen in `research/provenance/` und `research/sbom/vyvy-core.cdx.json`. Die Ausgangsgewichte gehören nicht Vyvy. Für Kalibrierung und Messung dienen Artikel der deutschsprachigen Wikipedia (CC BY-SA 4.0); die Fassungen stehen in den Messdateien. Forschungscode mit nichtkommerzieller Lizenz wird nicht in den Produktpfad übernommen.
