# Integrations-Lückenanalyse Partneranwendung und Vyvy AI (Stand 10.12.2026)

Grundlage: `research/PRODUCT_REQUIREMENTS_MATRIX.md` (aus dem Repository erzeugt, 55 Zeilen), `docs/VYVY_AI_INTEGRATION_CONTRACT.md`, `docs/product-interfaces.md`, `tools/host_contract.py`. **Nichts hier stammt aus privaten Quellen der Partneranwendung; keine Zeile ist vom Produkt-Auditor bewertet.**

## Status der Abstimmung

| Punkt | Stand |
|---|---|
| Product Auditor kontaktiert | **JA**: Anfrage am 10.12.2026 als Sitzungsnachricht zugestellt, Eingang bestätigt |
| Audit-Ergebnis | **ausstehend**: es liegt weder eine Matrix noch eine Stellungnahme zu den Motorbefunden vor |
| Blocker | Der Austausch interner Angaben des Produkts mit diesem öffentlichen Repository braucht eine ausdrückliche Freigabe des Nutzers; ohne sie gibt es keine Schnittstellen-, Datenmodell- oder Sicherheitsdetails des Produkts. Dieses Dokument enthält deshalb nur, was bereits öffentlich im Repository steht |
| Weitere Instanzen | keine weitere für die Integration zuständige Instanz erkennbar; keine neue Rolle angelegt |

## Priorisierte Lücken

### P0 – Release-Blocker
| # | Lücke | Beleg | Maßnahme |
|---|---|---|---|
| 1 | 22 von 22 Zusagen des Hosts offen (16 vom 08.12., drei neue vom 14.12., drei neue vom 15.12. aus dem Architekturentscheid der Partneranwendung); die Personentrennung hängt allein am Filter des Hosts und ist ohne Testinstanz unbelegt | `python tools/host_contract.py status`; `docs/product-interfaces.md` | Testinstanz mit erfundenen Daten beim Produkt-Verantwortlichen anfordern; bis dahin Release gesperrt |
| 2 | Eine Ausnahme der Laufzeit (`RuntimeError`) entkam dem Assistenten und wäre in die Anwendung geraten | Fälle A03-001, A06-001, H09-000 im Klon-Lauf | **behoben** (`EngineError(OSError)`, Status `unavailable`), Test vorhanden; Wirkung im Cloud-Lauf zu bestätigen |
| 3 | Eine Sammelantwort aus lauter Rückfragen meldete `answered`: die Anwendung hätte eine Rückfrage als Antwort angezeigt | L02-000 | Korrektur jetzt im Code (eine frühere Commit-Nachricht nannte sie, ohne sie zu enthalten); Bestätigung durch den nächsten Klon-Lauf offen; ein Einheitentest für genau diesen Weg fehlt |
| 4 | Nutzerisolation der Laufzeit (Klon, Cache) nur für eine Konfiguration belegt | Geschwister-Konsistenz bei 771, 1926 und 3004 Tokens bestanden, Laufzeit 0.20.1 | bei jedem Paket- oder Modellwechsel wiederholen; der Klon bleibt aus (Qualitätstor verfehlt) |

### P1 – Integrationsblocker
| # | Lücke | Maßnahme |
|---|---|---|
| 5 | Kalender-Lese- und Schreibvertrag, Mail-Vertrag, Rechte-Zähler, Statusabfrage nach unklarem Ausgang: nicht im Vertrag der Partneranwendung | Aufträge an den Produkt-Executor laut `docs/product-interfaces.md`; Vyvy baut nur Adapter, keine Eingriffe |
| 6 | Kein Abbruch einer laufenden KI-Operation, keine Fortschrittsmeldung (RQ-AI-07) | Schnittstelle der Engine entwerfen (Abbruch mit Frist), Laufzeit-Funktion `cancel_process` nutzen; Abbruchdauer 6 bis 11 s messen und begrenzen |
| 7 | Der native Prozess endet in der Isolationsprobe mit Exit 139 (RQ-AI-08) | Ursache klären (Teardown der Bibliothek); bis dahin Prozessüberwachung im Anwendungsdienst |
| 8 | Typisierung statt Zeichenfolgen-Heuristik beim Feld `person` | Frage an den Consumer im Vertrag (Abschnitt 5); bis zur Antwort bleibt die begrenzte Normalisierung |
| 9 | Gesamtprodukt auf Zielhardware nicht gemessen (nur KI-Seite) | siehe Ressourcenbudget unten |

### P2 – Qualität und Leistung
| # | Lücke | Stand |
|---|---|---|
| 10 | Qualitätstore clean 30/30, human 57/57, dach 10/10, lab 160/160 zugleich | letzter Stand ohne Motorkorrektur: human 53/57, dach 9/10, lab 160/160, clean 30/30; mit Korrektur laufen die Suiten (Läufe 48519172265, 48519178598) |
| 11 | Latenzbudgets (Nachschlagen p50 ≤ 1 s, Rückfrage ≤ 1 s) | Cloud ohne Klon: Nachschlagen p50 6,7 s; mit Klon 1,6 bis 2,2 s; Budgets verfehlt |
| 12 | Tippfehler in Spaltenwörtern | Robustheitssuite fehlt („Betrga“ fragt zurück) |
| 13 | DACH-Variantensuite `dach_v` | 17/20 vor der Motorkorrektur (Datumsabkürzung, Zeichenfolge null, Schrägstrich-Datum); Wiederholung läuft |

### P3 – Zukunft
Native Präfix-Wiederverwendung (Paket ohne Bindung), YNNPACK auf x86, andere Laufzeiten, Modelltraining (Trainingszugang beim Eigentümer).

## Gemeinsame Gates (Stand)

| Gate | Inhalt | Stand |
|---|---|---|
| A KI-Qualität | clean, human, dach, dach_v, lab | nicht bestanden (human 53 bis 54/57, dach 9/10); Entwicklungssätze, keine Abnahme |
| B Produktanforderungen | Matrix | nicht bestanden: 23 BLOCKED, 14 PARTIAL, 4 MISSING, 1 INCOMPATIBLE von 55 (Vorschläge) |
| C Vertragsverträglichkeit | `tests/test_contract_answer.py`, `tools/partner_contract_check.py` | Antwortvertrag gegen die Simulation bestanden; Host-Vertrag nur gegen die Beschreibung, nicht gegen den Dienst |
| D End-to-End | vollständige Abläufe | **nicht bestanden**: nur Suiten gegen die Attrappe `vyvy_core/data.py`, kein Lauf gegen den laufenden Dienst |
| E Sicherheit und Datenschutz | Isolation, Berechtigungen, Offline | teilweise: Engine-Isolation geprüft, Personentrennung des Hosts unbelegt |
| F Hardware und Leistung | Gesamtprodukt auf 4, 8 und 16 GB | nicht bestanden: nur KI-Seite gemessen, Cloud-VMs |
| G Stabilität | Zeitgrenze, Abbruch, Wiederherstellung | teilweise: Ausnahmevertrag neu, Abbruch fehlt, Exit 139 |
| H Unabhängiges Audit | Produkt-Auditor | ausstehend |

## End-to-End-Matrix (vorhanden gegen fehlend)

| Ablauf | Heute | Fehlt |
|---|---|---|
| Lesen: Termin, Aufgabe, Stunden, Mail, Dokument, Tabelle | Suiten gegen die Attrappe, mit Modell und Motor | Lauf gegen den Dienst der Partneranwendung (Testinstanz) |
| Schreiben: Aufgabe anlegen | Vorschlag und Bestätigung getestet, `Idempotency-Key` im Vertrag | Lauf gegen den Dienst; Bearbeiten und Löschen sind nicht Teil des Assistenten (keine Anforderung belegt) |
| Berechtigung, Mandant, fremde Daten | Motor: Ablehnung fremder Daten, `ForeignDataBlocked`; Lab-Fälle | Filter des Hosts (16 Zusagen) |
| Fehler, Wiederherstellung | `unavailable` mit Test | Abbruch, Zeitgrenze der Anwendung, Persistenz nach Absturz |
| Oberfläche während KI-Last | – | Reaktionsfähigkeit der Anwendung bei laufender Inferenz nicht gemessen |

## Ressourcenbudget (Gesamtprodukt)

Gemessen ist nur die KI-Seite: Edge 3810 von 4000 MB bei Clean-Last (Produktstartweg), Professional gegen 8000 MB (`core/measured_memory.json`), E2B-Gewichte rund 3,7 GB RSS in der Laufzeit (LiteRT-LM), Vorlagenspeicher +53 MB je 40 Klone. **Nicht gemessen:** Grundverbrauch der Anwendung, Oberfläche, Datenbank, CPU- und Speicherbandbreitenkonkurrenz zwischen Anwendung und KI, Reaktionsfähigkeit der Oberfläche, Verhalten bei Speicherdruck. Diese Messung braucht die Anwendung selbst (Auftrag an den Produkt-Executor) und Cloud-VMs mit Speichergrenzen; sie steht als Aufgabe in `research/experiments.json`.
