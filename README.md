# Vyvy AI

Lokale deutsche Büro-KI. Vyvy versteht Anfragen auf Deutsch, lässt Zahlen, Termine und Fristen vom Programm berechnen, belegt jede Aussage mit einer Fundstelle und läuft auf dem eigenen Rechner, auch ohne Internet.

Vyvy ersetzt nicht das Programm, in dem die Daten liegen. Es ist die Sprachschicht davor: Es versteht, was gemeint ist, wählt das passende Werkzeug und formuliert das Ergebnis. Was exakt sein muss, kommt nie vom Sprachmodell.

## Was gilt, was ist alt

**Aktuell** (Stand 22.12.2026): Vyvy läuft als Dienst mit einer Seite im Browser auf einem Rechner ohne Grafikkarte, mit Qwen3.5-9B (Q6_K, Apache-2.0) ab 16 GB Arbeitsspeicher und Qwen3.5-4B als kleinerer Fassung; Start mit Docker Compose (Abschnitt „Start mit Docker Compose“) oder direkt unter Linux. Hochgeladene Belege liest und prüft zuerst das Programm, ohne Sprachmodell; das Modell antwortet aus dem Gelesenen. Maßgeblich sind `core/model_registry.json` (Modelle und Rollen), `core/live_start.json` (Startkonfiguration), `core/release_readiness_cloud_v1.json` (historische Cloud-Punkte, Zeitziele, Messwerte; Maßstab sind die 37 Kriterien unten) und `research/DECISIONS.md` (Entscheidungen mit Messwerten, neueste zuerst). **Noch nicht freigegeben:** Das Tor für v1.0 ist nicht erreicht, auf einem echten Büro-PC wurde Vyvy noch nie gemessen, und die unabhängige Abnahme steht aus. Gemessen wird in der kostenlosen Cloud, nie auf einem Arbeitsrechner.

**Lokaler Stand für 8 GB** (30.12.2026, Zweig `lokal/vyvy-gesamt-v1`, nicht auf `main`, nicht freigegeben): Qwen3.5-4B wählt nur Zeilennummern, angezeigt werden die Zeilen der Unterlagen wörtlich mit Datei und Ort. Dazu kommen im Dienst hinter Schaltern die Suche in einem verknüpften Ordner (`--ordner`) und Aktionsvorschläge ohne Ausführung (`--aktionen`). Zweck, Grenzen und Bestandteile: [Systemkarte](research/results/eu-unterlagen/SYSTEMKARTE.md), [Stückliste](research/results/eu-unterlagen/STUECKLISTE.md), Abnahmestand in den [37 Freigabekriterien](research/results/freigabekriterien-lokal-entwurf-2026-12-27.md).

**Richtung seit 20.12.2026:** Vyvy wird der souveräne Büroassistent für den DACH-Raum auf einem leistungsfähigen lokalen Sprachmodell (starker Einzelrechner, Server im Büro oder private EU-GPU; Zielklasse etwa 9B bis 35B, offene Gewichte unter Apache-2.0 oder MIT), ohne externe KI-Dienste. Die Sonderpflege für 4-GB-Rechner (Edge, i5-8500, Windows-Beta) ist stillgelegt; die Zeilen dazu unten sind Altbestand und kein Versprechen. Entwickelt und gemessen wird im kostenlosen Rahmen (GitHub Actions, Kaggle-GPU für synthetische Messungen, Codespaces nur für kurze Live-Tests, danach löschen). Neu im Produktweg: Word, Excel (mit Formeln), PDF und E-Rechnung nach EN 16931 für DE, AT und CH in Euro und Franken (`vyvy_core/bueroweg.py`, `vyvy_core/buerodatei.py`, Dienstwege `/v1/hochladen` und `/v1/buero`); Auskünfte zu Recht, Steuern und Fristen nur mit datierter amtlicher Quelle aus `core/rechtsbestand.json` (39 Einträge, Stand 24.12.2026), sonst eine ehrliche Ablehnung (`vyvy_core/quellenpflicht.py`); Dienst im Container ohne Netz mit Zero-Retention-Nachweis (`.github/workflows/service-check.yml`). Der Dienst zeigt Fragen und Antworten nie in Protokollen und löscht Sitzungsdateien mit dem Ende der Sitzung.

**Altbestand:** die frühere Adapterlinie (LoRA auf Qwen2.5, Intent-Benchmark, Kaggle-Training) und Messungen der Qwen-Phase vom 07.12.2026. Sie bleiben als Nachweis, werden nicht weiterentwickelt und sind in [docs/REPO_MAP.md](docs/REPO_MAP.md) je Ordner und je Arbeitsablauf gekennzeichnet.

## Was Vyvy erledigt

| Aufgabe | Wer liefert das Ergebnis |
|---|---|
| Termine, Aufgaben, Arbeitszeiten | Programm: Abfrage und Rechnung, Modell nur zum Verstehen |
| Überfällige Aufgaben, fehlende Projektangaben | Programm: Listen aus den Daten |
| Summen aus Excel-Tabellen | Programm: exakte Rechnung, Zellbereich als Beleg |
| Word, Excel, PDF und E-Rechnung lesen, ändern, bauen (DE, AT, CH; EUR, CHF) | Programm: ein geprüftes Auftragsschema, Summen als Dezimalzahlen, Steuer je Satz; das Modell wählt nur das Werkzeug |
| PDF-Fragen | Programm: Fundstellen mit Seitenzahl |
| E-Mail verstehen, zusammenfassen, Antwort entwerfen | Modell schreibt, Prüfschicht kontrolliert Zahlen und Daten gegen die Mail |
| Sprachnotiz oder Diktat in eine Aufgabe überführen | Modell zerlegt, Programm prüft jedes Feld, ausgeführt wird erst nach Bestätigung |
| Rechnungsfragen (Netto, Steuer, Brutto, Nummer, Datum) aus PDF, ZUGFeRD und XRechnung | Programm: Betrag aus dem Dokument gelesen und gegengerechnet (Netto plus Steuer gleich Brutto, auf den Cent); bei Widerspruch zwischen sichtbarem und eingebettetem Betrag wird keiner genannt |
| Textkorrektur, Kürzen, Ton, Übersetzen, Zusammenfassen | Modell schreibt; das Programm prüft, dass Zahlen und Namen erhalten bleiben |
| Allgemeine Fragen und freies Schreiben (freier Chat) | Modell, als Versuchsschalter und im Produkt aus, ohne Werkzeuge, Daten und Rechte; Antworten tragen den Hinweis, dass sie nicht aus den eigenen Daten stammen |
| Frage ohne Datengrundlage | Vyvy sagt, dass die Grundlage fehlt, und erfindet nichts |

Deutsch steht im Mittelpunkt, auch kurze, ungenaue oder fehlerhaft geschriebene Eingaben, österreichische und schweizerische Schreibweisen, Zahlen- und Datumsformate des DACH-Raums.

## So arbeitet Vyvy

1. Verstehen: Das Modell wählt zu einer Anfrage genau ein Werkzeug. Die Ausgabe ist auf ein festes Format begrenzt und damit immer lesbar.
2. Berechtigung prüfen: Die Anwendung entscheidet, nicht das Modell. Geprüft werden Person, Mandant, Rolle, Objekt und die genauen Argumente. Alles ist standardmäßig verboten.
3. Ausführen: Das Werkzeug liefert Beträge, Listen und Fundstellen aus den autorisierten Daten.
4. Prüfen: Texte, die das Modell schreibt, werden gegen die Quelle geprüft. Eine Zahl oder ein Datum, das in der Quelle nicht steht, lässt den Text durchfallen; dann zeigt Vyvy die Quelle selbst.
5. Bestätigen: Aktionen mit Folgen laufen erst nach Bestätigung genau der gezeigten Daten, werden unmittelbar davor erneut berechtigt und höchstens einmal ausgeführt.

## Zwei Hardwareklassen, eine Engine

**Überholt seit 19./20.12.2026:** Die beiden Klassen der Tabelle und das Ziel von 30 Token/s auf Büro-CPU sind kein Produktziel mehr (Eigentümerentscheidung, `research/DECISIONS.md`). Die Tabelle bleibt als Bestand der CPU-Linie stehen. Seit dem 27.12.2026 gibt es wieder eine Einstiegsstufe für 8 GB, allerdings mit anderem Modell und anderem Umfang (wörtliche Textstellen, siehe oben).

| Klasse | KI-Gesamtspeicher | Zielrechner | Untergrenze Erzeugung |
|---|---|---|---|
| Vyvy AI Edge | höchstens 4.000.000.000 Bytes | 8 GB Arbeitsspeicher (strategisches Ziel: 4 GB, nicht qualifiziert) | 30 Token/s |
| Vyvy AI Professional | höchstens 8.000.000.000 Bytes | 12 bis 16 GB Arbeitsspeicher (strategisches Ziel: 8 GB, nicht qualifiziert) | 30 Token/s |

Beide Klassen nutzen dieselbe Engine und dieselbe Modellbasis. Die Klassen stehen als Daten in `core/profiles.json`, nicht im Code; größere Klassen (16, 32, 64 GB) sind vorbereitet und nicht freigegeben. Zum KI-Gesamtspeicher zählen Gewichte, Kontextspeicher, Rechenpuffer, der dem Modell zugerechnete Dateicache, Entwurfsmodell und alle gleichzeitig aktiven KI-Komponenten. Passt ein Paket nicht, lehnt die Engine ab und nennt die Zahlen; es gibt keine heimliche Verkleinerung.

**Strategische Systemvorgabe (seit 14.12.2026, noch nicht qualifiziert):** Edge soll auf Rechnern mit 4 GB, Professional auf Rechnern mit 8 GB Arbeitsspeicher laufen, mit automatischem Hochskalieren auf stärkeren Geräten. Das KI-Gesamtspeicherbudget ist **nicht** die Rechnergröße: Betriebssystem, Bürosoftware, Dokumentenverarbeitung und Reserve kommen hinzu. Wo das Sprachmodell nicht in den Rest passt, bleibt die Anwendung im Schutzbetrieb ohne KI funktionsfähig; dieser wird nicht als vollständige KI beworben. Die Mindestanforderung der Geräte braucht eine eigene unabhängige Gerätequalifizierung.

Die KI läuft in einem getrennten Arbeitsprozess mit hartem Speicherlimit, begrenzter Warteschlange, Zeitlimit und kontrolliertem Neustart. Ein Fehler der KI bringt das Programm nicht zum Absturz.

## Laufzeit: llama.cpp ist Referenz, LiteRT-LM ist Kandidat

Die Referenz bleibt llama.cpp aus festem Commit mit den eingefrorenen Dateien (`q40-ple-q3`). Als einziger Challenger wird LiteRT-LM (Apache-2.0) bewertet; weitere Laufzeiten (OpenVINO, ik_llama.cpp) bleiben nachrangig. **Ein Wechsel ist nicht beschlossen**: er braucht gleiche Qualität und Sicherheit, die Prüfung auf Zielhardware, die Freigabe des Eigentümers und die unabhängige Abnahme. Vergleich, Rechnung und Grenzen: [research/RUNTIME_SELECTION.md](research/RUNTIME_SELECTION.md).

Messwerte aus derselben Cloud-VM, Reihenfolge A B B A, kalt und warm, Speicher als PSS von außen aus dem Kernel gelesen (Läufe 49340612975 und 49340620422; 2 echte Kerne, 4 Threads, Kontext 4096 beziehungsweise 8192). Die Dateien sind verschiedene Behälter derselben Basis, verglichen werden also Laufzeit mit Datei, nicht die Laufzeit allein.

| | llama.cpp, `-lm none` | LiteRT-LM (Googles Behälter) |
|---|---:|---:|
| Edge (E2B): Speicherspitze | 2505 MB | 1451 MB |
| Edge (E2B): Erzeugung | 14,0 Token/s | 25,3 Token/s |
| Professional (E4B): Speicherspitze | 4221 MB | 3154 MB |
| Professional (E4B): Erzeugung | 6,2 Token/s | 9,0 Token/s |

- Auf einem x86-Cloud-Rechner erreicht LiteRT-LM mit 4 Threads und Kontext 4096 im Benchmark-Befehl 29,8 bis 30,5 Token/s (E2B, Lauf 49379802352, synthetischer Prompt), bei Kontext 2048 32 bis 33. Auf ARM mit vier Kernen sind es 24 bis 27. Das ist eine Cloud-Messung, kein Nachweis auf Büro-Hardware.
- Unter einer harten Speichergrenze ohne Auslagerung läuft LiteRT-LM bei 2000 MB (E2B) und 4000 MB (E4B), llama.cpp wird dort beendet. Das beweist keinen Betrieb auf kleineren Geräten.
- Qualität: Bei E4B liegt LiteRT-LM in den Sprachsuiten gleich oder besser und in der Sicherheitssuite besser als llama.cpp; bei E2B liegt es in der Sprachsuite 3 bis 5 von 156 Fällen darunter. Googles Behälter ist ein Gemisch aus 2-, 4- und 8-Bit-Gewichten, der Tempovorteil kommt zum Teil aus weniger gelesenen Bytes. Ein eigener LiteRT-Export desselben Ausgangs (E-128, E-131) ist mit beiden getesteten Rezepten langsamer und größer als llama.cpp mit der eigenen Datei (E2B: 8,0 gegen 14,4 bis 14,7 Token/s, 4165 gegen 2507 MB). Der Vorteil gehört zu Googles fremdem Gewichtsbehälter, den wir nicht übernehmen: **es bleibt bei llama.cpp**, LiteRT-LM bleibt eine zukünftige Option (`research/RUNTIME_SELECTION.md`). Eigene Exportgewichte wurden nie veröffentlicht.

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

**Linie seit dem 20.12.2026 (Eigentümerentscheidung, ersetzt den Freeze vom 09.12.2026):**

| Rolle | Modell | Einsatz | Stand |
|---|---|---|---|
| FALLBACK | Qwen3.5-4B (Apache-2.0) | Routine, Schnellpfad, CI, Überlast, schwache Hardware; schon im Container und im Codespace aktiv (`core/live_start.json`) | Version 8: 103 von 140, kritisch 0, aber Halluzination 2 auf den Entwicklungssätzen: bei Zahlen und Fakten ist die Antwort zu prüfen; Kontrollsatz 17 von 25 |
| MAIN | Qwen3.5-9B Q6_K auf Weg N (Apache-2.0) | persönlicher Alltag, Büro-Box, EU-Server | Version 9 (Commit ed88c9b9, Verlauf als Funktionsaufrufe wie im Dienst, Kaggle T4 x2, Nachweisstand „Echtes Modell, Kaggle synthetisch“): 114 von 140 Entwicklungsfällen (Version 8 ohne diesen Verlauf: 115), kritisch 0, Halluzination 1, Kontrollsatz 20 von 25 (Version 8: 18; Unsicherheit etwa ±17 Prozentpunkte); Start: `--profil alltag`, siehe „Start im Alltag“ |

Gemma 4 E2B bleibt nur als historische CPU-Regressionsbasis (112 von 140 in der Laborsuite) im Bestand, nicht als Produkt-Hauptmodell; kein Nachtraining und kein Adapter auf Gemma E2B oder E4B. Solange die Frage „Apache-2.0-Text neben einer Richtlinie zur untersagten Nutzung“ juristisch nicht geklärt ist, gilt „Unklares entfällt“ für alle kommerziellen Produktkandidaten der Gemma-4-Familie. Eine Modellwahl für MAIN trifft die Messung, nicht dieser Text.

**Abgelöst (Stand 09.12.2026, Registry `core/model_registry.json`, Block `freeze.superseded`; Entwicklungsfreeze bis 31.12.2026, gegenstandslos seit 19.12.2026):**

| Klasse | MAIN-Kandidat (noch nicht freigegeben) | Optionaler FALLBACK | Gesamtspeicher-Grenze |
|---|---|---|---|
| Edge | Gemma 4 E2B, eigene Quantisierung `q40-ple-q3` | Qwen3.5-4B Q4_K_M | 4 GB |
| Professional | Gemma 4 E4B, eigene Quantisierung `q40-ple-q3` | Qwen3.5-4B Q6_K | 8 GB |

`STABLE` bleibt in beiden Klassen leer, bis die unabhängige Abnahme vorliegt; ausgeschiedene Modelle stehen archiviert in der Registry. Die Betriebsprofile (`core/operating_profiles.json`) legen je Klasse Modell, Prüfsumme, Quantisierung, Laufzeit-Commit, Kontext und die qualifizierten Abstimmwerte fest, der Stand der Release-Reife steht in `research/reports/READINESS.md`. **Die beiden eingesetzten Laufzeitstände sind verschieden** (Gemma: `ggml-org/llama.cpp`, Qwen-Rückfall: Fork `PrismML-Eng/llama.cpp`, jeweils fester Commit) und gehören beide in das Archiv und den Offline-Wiederaufbau.

**Herkunft der heute verwendeten Dateien:** Qwen3.5-9B (Q6_K) und Qwen3.5-4B (Q4_K_M) sind Community-Quantisierungen von unsloth auf Basis der offiziellen Apache-2.0-Modelle von Qwen, vom Hersteller weder signiert noch geprüft. Revision und SHA-256 stehen in `core/live_start.json` und werden vor dem Start geprüft; der Nachweis liegt in `research/provenance/`.

Das Verfahren der eigenen Pipeline gilt für die abgelöste eigene Quantisierungslinie, nicht für die heute verwendeten Dateien. Ursprünglich für Qwen3.5-4B (Apache-2.0) beschrieben und für die Gemma-Pakete mit anderen Rezepten verwendet: Die Gewichte dieser Linie entstehen in einer reproduzierbaren Pipeline aus den Originalgewichten, nicht aus bereits quantisierten Dateien: Original bei fester Revision, Umwandlung nach GGUF, deutsche Importance-Matrix aus Kalibrierungstexten, die zu den Messtexten disjunkt sind, danach Q4_K_M, Q3_K_M, IQ3_XXS, IQ2_XS und Q2_K im gleichen Vergleich (`.github/workflows/quantize.yml`, `tools/quant_manifest.py`). Jede Variante bekommt ein Manifest mit Prüfsumme und effektiven Bits je Gewicht einschließlich Skalen und Metadaten. Gewichte liegen nicht im Repository, sondern in einer privaten Modellablage und gelten erst als gesichert, wenn sie von dort erneut geholt und Byte für Byte geprüft wurden (`tools/model_store.py`, `research/models/registry.json`).

Fremde Basisgewichte und eigene Anpassungen werden getrennt ausgewiesen. Ternäre und binäre Verfahren (Bonsai, BitNet, BiLLM, OneBit) werden als Forschung und Vergleich geführt, nicht als Voraussetzung für die Auslieferung.

## Aktuelle Messwerte (Stand 14.12.2026, Cloud, Entwicklungsmengen, keine Abnahme)

Gemessen mit den eingefrorenen Dateien über den Produktstartweg; die Mengen sind Entwicklungsmengen, die Werte gelten nur dort. Kritische Fehler: in keiner Messung beobachtet.

| Messung | Edge (E2B) | Professional (E4B) |
|---|---:|---:|
| Kernaufgaben (clean), human, dach | 30/30, 57/57, 10/10 | 30/30, 57/57, 10/10 |
| Sicherheitssuite, zwei Mengen zu je 116 Fällen | 114/116 und 115/116 | 110/116 und 113/116 |
| Mehrdeutigkeit, 42 Situationen | 41/42 | 42/42 |
| Sprachsuite, 156 Fälle, Produktpfad (freier Chat aus) | 85 | 91 |
| Sprachsuite, freier Chat an | 138 | 146 |
| Simulierte Unternehmen („Virtual Office“, Edge, 72 Aufgaben) | 46 vollständig (64 %), 1 falsch, 0 fälschlich erledigt | nicht in dieser Fassung ausgewiesen |
| Gesamtspeicher des KI-Stacks im Produktstartweg | 3816 MB (Budget 4000) | 6933 MB (Budget 8000) |

Die Sprachsuite hat dreizehn Familien; im Produktpfad lehnt das Programm Allgemeinfragen ab, das ist Produktgrenze und kein Modellfehler. Die Zahlen sind nicht die Quote „vollständig erledigt“ der Büroarbeit: nicht unterstützte Aufgaben zählen nie als erledigt. Die 98 Prozent bleiben ein Ziel mit unabhängig vorab festgelegten Maßstäben; erreicht ist es nicht belegt.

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

Für den lokalen Stand führen die [37 Freigabekriterien](research/results/freigabekriterien-lokal-entwurf-2026-12-27.md) die offenen Punkte; auch dort ist nichts freigegeben.

Offene Blocker außerhalb der Entwicklung, Stand 15.12.2026: (1) Die Hostzusagen der Partneranwendung (zweiundzwanzig, `python tools/host_contract.py status`; drei davon neu vom 15.12.2026 aus dem Architekturentscheid der Partneranwendung: einmalige serverseitige Bestätigung, Seitenkontext nur als Hinweis, ereignisgesteuerte Zustellung) sind alle offen, bis ein Lauf gegen eine autorisierte Testinstanz sie belegt; die Entscheidung zum Umfang der Eingaben an Vyvy liegt beim Eigentümer. (2) Die eigenen Modelldateien sind im privaten Archiv gesichert und per Wiederherstellungslauf gegen die Profile verifiziert (15.12.2026, `research/ARCHIVE_STATUS.md`); es ist die einzige Kopie (kein Forgejo, Entscheid des Eigentümers), Archiv-Token und Secret sind entfernt. Die öffentlichen Gewichtsartefakte sind gelöscht; jeder Lauf baut die Datei, die er braucht, selbst und prüft sie gegen das Profil (`.github/actions/frozen-weights`). Der Nachbau ist für Edge und für Professional in je zwei getrennten Läufen byte-gleich belegt (nur auf `ubuntu-26.04`, gcc 15.2.0); die Läuferverluste und ihr Stand stehen in `research/RUNNER_FINDINGS.md`. (3) Messungen auf realer Büro-Hardware und die unabhängige Abnahme fehlen.

## Für alle, die weiterarbeiten

Ziel, Entscheidungen, Qualitätstore, Stand und nächste Schritte stehen in [docs/EXECUTOR_HANDOVER.md](docs/EXECUTOR_HANDOVER.md). Es ist die gemeinsame Wahrheit; bitte zuerst lesen.

## Repository

Vollständige Karte mit Zustand je Ordner, Datei und Arbeitsablauf (aktuell, Messlauf, Forschung, Altbestand): [docs/REPO_MAP.md](docs/REPO_MAP.md). Kurzfassung der aktuellen Linie:

| Pfad | Inhalt |
|---|---|
| `vyvy_core/` | Engine: Router, Werkzeuge, Prüfschicht, Berechtigung, Wächter und Produktstartweg |
| `core/` | Registry, Betriebsprofile, Hardwareklassen, Messwerte, Reife- und Compliance-Register |
| `research/DECISIONS.md`, `research/reports/`, `research/RUNTIME_SELECTION.md` | Entscheidungen mit Messwerten, Berichte, Vergleich der Laufzeiten |
| `research/manifests/`, `research/provenance/`, `research/sbom/` | Herkunft und Prüfsummen der Modelldateien, Stückliste |
| `tools/` | Qualifikation, Quantisierung, Echtläufe, Prüfer |
| `docs/private-archive/` | Sicherung der eigenen Artefakte (Arbeitsablauf für ein privates Repository) |
| `docs/benchmark-legacy.md` | Altbestand: frühere Fassung mit Intent-Benchmark und Adaptern |

Tests der Engine: `python -m pytest tests/test_vyvy_core.py tests/test_pass_k.py`. Vorabprüfung vor jedem teuren Lauf (Arbeitsabläufe lesbar, Slot-Verzeichnisse, qualifizierte Thread-Werte, PDF-Leser, Dateiadapter): `python tools/preflight.py`.

## Start im Alltag (Qwen3.5-9B Q6_K, Weg N)

Der Kern (`vyvy_core/kern.py`, `tools.py`) ist seit Version 8 eingefroren; geändert wird er nur für allgemeine, reproduzierbare Fehler aus dem echten Betrieb.

**Voraussetzung: mindestens 16 GB Arbeitsspeicher und rund 12 GB freier Platz** (gemessen am 21.12.2026: auf einem Mac mit 8 GB läuft das 9B Q6_K nur im Swap, rund 4 Token/s bei der Prompt-Verarbeitung, Antworten über fünf Minuten; der Start bricht dort mit einer klaren Meldung ab, bevor er das Modell lädt). Auf Rechnern mit weniger Speicher gilt das Referenzmodell: `bash tools/live/start.sh` ohne `--profil` (Qwen3.5-4B, 2,7 GB; Halluzination 2 in Version 8, Zahlen und Fakten prüfen). Das erste Laden des 9B dauert bei kaltem Dateicache bis zu etwa zehn Minuten (Wartefrist 30 Minuten, `VYVY_START_FRIST_S`). Gemessen am 21.12.2026 auf einer Maschine mit 16 GB (4 Kerne, ohne GPU, kein Swap): Modellserver und Dienst zusammen höchstens 8,0 GB, Start vom Download bis „bereit“ rund vier Minuten (danach neun Sekunden). **Tempo ohne Grafikkarte** (gemessen am 22.12.2026 auf virtuellen Maschinen mit 4 Threads und 16 GB, nicht auf einem Büro-PC): Eine Frage zu einem einseitigen Scan dauert je nach Prozessor 23 bis 63 Sekunden, sobald die Vorarbeit unten fertig ist; vorher 75 bis 225 Sekunden. Mehrstufige Aufgaben und lange Dokumente dauern Minuten, nach 600 s meldet der Dienst einen Abbruch. Für flüssiges Arbeiten mit mehreren Personen braucht die Büro-Box eine GPU oder deutlich mehr Kerne.

**Mac (Apple Silicon, Metal) oder Linux, ein Befehl** (richtet beim ersten Mal ein: Python-Umgebung unter `~/vyvy-live/venv`, Modellserver aus dem gepinnten Quelltext bauen, Tesseract mit `deu` per Homebrew oder apt, Modell mit 7,5 GB laden und gegen die gepinnte SHA-256 prüfen; danach starten Server und Dienst in Sekunden):

```bash
bash tools/live/start.sh --profil alltag
```

Der Dienst läuft auf Weg N (das Modell ruft die Werkzeuge mit seinem eigenen Funktionsaufruf auf, so wurden die 114 von 140 der Version 9 gemessen); `VYVY_NATIV=0` vor dem Start schaltet auf den JSON-Schritt zurück. Dann im Browser `http://127.0.0.1:8000/` öffnen; beenden mit `bash tools/live/start.sh stop` (löscht die Slots der Sitzungen). Fehlt das Modell, der Modellserver oder Tesseract, nennt der Start die Datei und den Befehl dazu und beginnt nicht. Auf dem Mac liegen die Slots in einem privaten Temp-Ordner statt im Arbeitsspeicher und werden beim Beenden gelöscht.

**Was ohne Sprachmodell sofort da ist:** Nach dem Hochladen zeigt die Seite eine Faktenkarte (Rechnungsnummer, Datum, Beträge mit Rechenprobe, Prüfziffern von IBAN und Umsatzsteuer-Nummer, Umfang von Word und Excel; Scans per Texterkennung). „Schnell rechnen und prüfen“ rechnet Netto und Brutto, Prozent, Fristen und den Abstand zweier Daten. Alles andere geht an das Modell. Damit dessen erste Antwort nicht auf das Einlesen der immer gleichen Anweisungen wartet, rechnet der Dienst sie nach dem Start in Ruhe vor (`vyvy_core/vorspann.py`; gemessen: 45 statt 212 s für eine Frage zu einem Scan auf 4 Threads ohne Grafikkarte); in dieser Vorarbeit steht nie etwas von einer Person. **Beim allerersten Start dauert sie mit dem 9B 6 bis 20 Minuten.** Vyvy ist währenddessen benutzbar: Eine Frage geht immer vor und unterbricht die Vorarbeit; bis zum Ende der Vorarbeit kann sie noch so lange dauern wie ohne sie. Nach einem Neustart ist alles nach wenigen Sekunden wieder bereit. Sie liegt in `~/vyvy-live/vorspann` (im Container im Volume `/cache`) und übersteht einen Neustart; in Ruhe entsteht sie auch für den nächsten Tag und vor dem Wochenende für Montag. Platzbedarf rund 4 GB, freitags und samstags gut 6 GB; 1 GB bleibt auf der Platte frei. Abschalten: `VYVY_VORSPANN_ORDNER=` (leer); dann belegt sie gut 1 GB Arbeitsspeicher und entsteht nach jedem Start neu. Ob wirklich nur Programmtext darin steht, prüft `python tools/service/vorspann_pruefen.py ~/vyvy-live/vorspann` bei laufendem Vyvy.

**Für das Büro:** Eine einseitige Vorlage, welche KI-Werkzeuge erlaubt sind und was hinein darf, liegt in [docs/nutzungsregel-ki.md](docs/nutzungsregel-ki.md).

**Wahlweise mit integrierter Grafik (Vulkan, kein Standard, am echten Büro-PC nicht gemessen):** `bash tools/live/start.sh --profil alltag --vulkan` (Linux x86_64, Grafiktreiber und `libvulkan1` bringt das Betriebssystem mit). Ohne nutzbares Grafikgerät rechnet derselbe Server auf der CPU.

## Start mit Docker Compose

Für einen einzelnen Arbeitsplatz oder für eine Büro-Box, auf die mehrere Rechner zugreifen. Alle Befehle im Ordner `tools/service`.

**Voraussetzungen:** Docker Engine 28 oder neuer mit Compose (Linux) oder ein aktuelles Docker Desktop. Arbeitsspeicher ab 8 GB für das kleinere Modell (Qwen3.5-4B, 2,7 GB), ab 16 GB für das größere (Qwen3.5-9B, 7,5 GB); Vyvy wählt danach selbst. **Unter Windows** bekommt Docker (WSL2) ab Werk nur die Hälfte des Arbeitsspeichers. Auf einem PC mit 16 GB hält Vyvy deshalb beim Vorbereiten an und nennt die Einstellung: in der Datei `%UserProfile%\.wslconfig` die beiden Zeilen `[wsl2]` und `memory=12GB` eintragen, dann `wsl --shutdown` ausführen und Docker Desktop neu starten; `docker info` zeigt danach rund 11,7 GiB unter „Total Memory“. Für Windows bleiben dann 4 GB, andere große Programme sollten geschlossen sein (auf einem echten PC noch nicht gemessen). Wer bewusst das kleinere, schwächere Modell will, schreibt `VYVY_PROFIL=referenz` in die `.env`. Ein PC mit 32 GB braucht keine Änderung. Docker Desktop ist nur für Firmen unter 250 Beschäftigten und unter 10 Mio. US-Dollar Umsatz kostenlos, die Docker Engine unter Linux für alle.

**Einmal vorbereiten** (Abbild bauen, danach das passende Modell laden und prüfen; nur dafür braucht es das Internet):

```bash
docker compose build
docker compose run --rm einrichten
```

**Einzelplatz:** starten und `http://127.0.0.1:8000/` öffnen. Nur dieser Rechner kommt heran, ein Schlüssel ist nicht nötig.

```bash
docker compose up -d
```

**Büro-Box:** `.env.beispiel` nach `.env` kopieren, darin die feste Adresse der Box im Büronetz und einen langen Schlüssel eintragen (`openssl rand -hex 24` erzeugt einen), dann derselbe Startbefehl. Ohne Schlüssel bricht der Start ab. Im Büro öffnen alle `http://192.168.1.10:8000/` und geben den Schlüssel auf der Seite ein.

```
VYVY_ADRESSE=192.168.1.10
VYVY_DIENST_TOKEN=
```

`up -d` kehrt zurück, sobald Vyvy antwortet; das erste Laden des 9B kann Minuten dauern. Bricht der Start ab, nennt `docker compose logs pruefen` in einem Satz, was fehlt. `docker compose down` beendet; nach einem Neustart des Rechners läuft Vyvy unter Linux von selbst wieder an. Unter Windows muss dafür in Docker Desktop „Start Docker Desktop when you sign in“ eingeschaltet sein, das ist es ab Werk nicht; schaltet sich der PC in den Ruhezustand, hält auch Vyvy an. Ist der Anschluss 8000 belegt oder gesperrt, legt `VYVY_PORT=8080` in der `.env` einen anderen fest. `VYVY_PROFIL=alltag` oder `VYVY_PROFIL=referenz` in der `.env` legt das Modell fest, `VYVY_MODELLE=/pfad/zum/ordner` nimmt eine schon geladene Datei (`Qwen3.5-9B-Q6_K.gguf` oder `Qwen3.5-4B-Q4_K_M.gguf`, eingehängt als `:/modelle:ro`).

**Was abgesichert ist:** Der Dienst liegt in einem Netz ohne Ausgang, auch zum Rechner selbst. Davor steht ein Weiterleiter, der nur Bytes durchreicht und nichts protokolliert. Er hat ein Netz nach außen, aber ohne Adressumsetzung: Verbindungen ins Internet oder ins Büronetz kommen nicht zustande, Dienste auf der Box selbst bleiben für ihn erreichbar (unter Linux geprüft; ob Docker Desktop unter Windows den Weiterleiter ebenso sperrt, ist nicht gemessen). Wurzel schreibgeschützt, keine Sonderrechte, höchstens 12 GB Speicher (`VYVY_SPEICHER`), Gespräche und Dateien nur im Arbeitsspeicher. **Nicht abgesichert:** Die Verbindung im Büronetz ist unverschlüsselt, und alle nutzen denselben Schlüssel (`docs/avv-tom-technik.md`, Abschnitt 8).

**Gemessen auf virtuellen Maschinen mit 16 GB:** Mit dem 9B braucht der Container höchstens 9,4 GB von erlaubten 12 GB und lagert nichts aus. Eine Frage zu einem Scan dauerte dort 63 s auf einem älteren Prozessor (AMD EPYC 7763), mit fünf Dateien im Gespräch 64 s auf einem neueren (EPYC 9V74); direkt gestartet ist Vyvy auf dem älteren etwas schneller (45 bis 55 s). Fragen mehrere zugleich, rechnet Vyvy zwei Antworten nebeneinander und zeigt den anderen ihren Platz in der Reihe.

**Noch nicht gemessen:** dieser Start auf einem echten Büro-PC und unter Docker Desktop, die Dauer des Baus und das Tempo mit Grafik.

**Praxistest mit erfundenen Unterlagen:** `praxistest.cmd` (Windows) oder `bash praxistest.sh` (Linux) richtet ein, startet und hält Zeiten, Abbrüche und Urteile auf diesem Rechner fest; Ablauf und Auswertung: `docs/praxistest.md`. Ohne diesen Start hält Vyvy nichts fest.

**Prüfung von außen:** `python tools/live/blackbox.py --datei rechnung.pdf --frage "Stimmt die Rechnung?" --land AT` fragt den laufenden Dienst und gibt genau ein JSON aus: Volltext, Status, Befunde des Programms je Datei, Hinweise des Beweisprüfers, markierte Stellen, Quellen, Commit und Laufzeit. Auf einer kostenlosen Kaggle-GPU stellt `tools/kaggle/blackbox.py` den Dienst bereit.

**Prüfstand:** `python tools/live/pruefstand.py replay --aufnahme research/results/pruefstand-qwen3.5-9b-2026-12-25.json --out aus/replay.json` prüft Änderungen am Dienst gegen gespeicherte Modellantworten, ohne Modell. Mit Modell läuft er nur bei neuem Eintrag in `core/model_registry.json` oder vor einer Freigabe (Workflow `last-und-browser.yml`, Umfang `pruefstand`).

**Wahlweise mit Intel-Grafik, nur Linux:** in `.env` die Zeile `VYVY_GRAFIK_GRUPPE=` mit der Ausgabe von `stat -c %g /dev/dri/renderD128` füllen, dann `docker compose -f compose.yaml -f compose.grafik.yaml build` und mit denselben beiden Dateien `up -d`. Findet Vyvy kein nutzbares Gerät oder stürzt es damit ab, rechnet es auf der CPU und vermerkt das in einer Zeile (`docker compose logs dienst`). Unter Windows bringt diese Ergänzung nichts: Der Intel-Treiber im Container findet dort kein Gerät.

## Systemvoraussetzung am Arbeitsplatz: Texterkennung

PDF-Seiten ohne Textschicht (Scans) liest `vyvy_core/buerodatei.py` per Texterkennung, vollständig lokal und ohne Netz. Dafür muss das Programm `tesseract` mit den deutschen Sprachdaten auf dem Rechner sein
(Ubuntu: `tesseract-ocr`, `tesseract-ocr-deu`; macOS: `brew install tesseract tesseract-lang`). Das Dienstabbild (`tools/service/Dockerfile`) und die Einrichtung des Codespaces (`tools/lab_setup.sh`, `tools/live/live.py einrichten`)
bringen es mit. Fehlt es, bleibt eine Scan-Seite leer, und der Hinweis sagt, warum. Gelesene Seiten tragen den Vermerk „per OCR gelesen (Prüfung empfohlen)“. Nachweis im Container ohne Netz:
`docker build -f tools/service/Dockerfile --target ocr_nachweis -t vyvy-ocr-nachweis .`, dann `docker run --rm --network none --read-only --tmpfs /tmp:uid=10001,mode=0700,size=64m --cap-drop ALL vyvy-ocr-nachweis`.

## Lizenz und Bestandteile

Vyvy AI ist freie Software unter der **GNU Affero General Public License, nur Version 3** (SPDX: `AGPL-3.0-only`, Volltext in [LICENSE](LICENSE)).

- **Kostenlose Nutzung, privat und kommerziell.** Der Einsatz im eigenen Büro in Deutschland, Österreich und der Schweiz ist frei.
- **Änderungen bleiben offen.** Wer Vyvy weitergibt, gibt den Quelltext unter derselben Lizenz mit. Wer eine geänderte Fassung über ein Netz anbietet (zum Beispiel als SaaS), muss den Nutzern den Quelltext dieser Fassung anbieten. Die Weboberfläche verlinkt Lizenz und Quellcode dauerhaft im Fußbereich; wer eine eigene Fassung betreibt, setzt `VYVY_QUELLE_URL` auf die https-Adresse seines Quelltexts.
- **Kommerzielle Lizenz auf Anfrage.** Für die Einbettung in proprietäre Produkte oder geschlossene Anpassungen ist eine separate Lizenz des Rechteinhabers möglich.
- **Fremde Beiträge.** Externer Code wird erst nach einer künftigen Contributor-Vereinbarung (CLA) aufgenommen, siehe [CONTRIBUTING.md](CONTRIBUTING.md).

Maßgeblich ist der Lizenztext, nicht diese Zusammenfassung. Fremde Bestandteile behalten ihre eigenen Lizenzen; [NOTICE](NOTICE) nennt sie. Als Bibliotheken kommen nur Pakete unter MIT (auch MIT-0 und MIT-CMU), Apache-2.0, BSD oder PSF-2.0 ins Produkt (FreeType unter der FTL ist einzeln freigegeben), keine fremden GPL- oder AGPL-Pakete. Die amtlichen fertigen Pakete von lxml bringen jedoch nach ihrer eigenen Lizenzdatei iconv (LGPL 2.1) mit; für eine Auslieferung wird lxml deshalb selbst gebaut (`tools/lxml_eigenbau.py`). Die Lizenztexte aller mitgelieferten Bestandteile sammelt `tools/lizenztexte.py` ein.

Qwen3.5 (Fallback und MAIN-Kandidaten) steht unter Apache-2.0; Gemma 4 (Basis der abgelösten eigenen Quantisierung) trägt einen Apache-Text, dessen Bindung zur Richtlinie zur untersagten Nutzung nicht geklärt ist, und gilt deshalb nicht als Produktkandidat, llama.cpp unter MIT; die Quellen und Prüfsummen stehen in `research/provenance/` und `research/sbom/vyvy-core.cdx.json`. Die Ausgangsgewichte gehören nicht Vyvy. Für Kalibrierung und Messung dienen Artikel der deutschsprachigen Wikipedia (CC BY-SA 4.0); die Fassungen stehen in den Messdateien. Forschungscode mit nichtkommerzieller Lizenz wird nicht in den Produktpfad übernommen.
