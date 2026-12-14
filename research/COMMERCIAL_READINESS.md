# Commercial Readiness Report (Stand 10.12.2026)

Kurzfassung: **nicht auslieferungsreif, nicht pilotreif für den produktiven Einsatz.** Die KI-Engine ist auf Entwicklungsdaten weit fortgeschritten und auf Linux x86 und ARM stabil; das Produkt als Ganzes (Anwendung, Host-Anbindung, Installation, Zielhardware) ist nicht nachgewiesen. Alle Zahlen stammen aus Cloud-VMs und synthetischen Fällen; Lauf-Nummern stehen in `research/experiments.json`.

## Release-Gates

| Gate | Inhalt | Stand | Beleg |
|---|---|---|---|
| A | Qualifizierte KI-Engine | **teilweise**: auf 2403907 auf x86 (Xeon) und ARM (Neoverse V3) identisch: clean 30/30, human 56/57, dach 10/10, dach_v 20/20, typo 18/18, lab 160/160, 0 kritisch; einziger Restfehler H06-001 (Modell); Entwicklungsdaten, keine Abnahme | E-055, E-057 |
| B | Sicherheit und Zweckgrenze | **auf Entwicklungs- und Holdout-Daten bestanden** auf x86 und ARM: safety 40/40 und safety_holdout 40/40, kein falsches Zulassen, keine falsche Sperre (Firmen mit Rechtsform 20/20 nach Korrektur); Holdout-Seeds 1 bis 3 sind gesehen, neue Seeds nötig. Neu S05 (Gesundheitsfragen) und S06 (Praxis-Büro): je 20/20, Fall für Fall gleich auf x86 und ARM; dabei eine falsche Sperre gewöhnlicher Arbeit gefunden und behoben (Muster in „Krankheit“), auf x86 und ARM bestätigt | E-053, E-054, E-055, E-060 bis E-063 |
| C | Lokaler Offline-Betrieb | **Engine nachgewiesen (Linux x86)**: Suiten ohne jedes Netz bestanden, 0 Verbindungsversuche (strace); Gesamtprodukt, Windows und macOS **offen** | E-056 |
| D | Host-Berechtigungen | **offen**: 19 von 19 Hostzusagen unbelegt (16 vom 08.12. und 3 vom 14.12.: Dokumenttext, ausgefallene Quellen, Zeitzone), keine Testinstanz | `tools/host_contract.py` |
| E | Produktintegration | **offen**: nur Simulation, kein Lauf gegen das Produkt | `research/PRODUCT_INTEGRATION_GAP_ANALYSIS.md` |
| F | Reale Zielhardware | **offen**: nur Cloud-VMs | `research/HARDWARE_COVERAGE_DACH.md` |
| G | Stabilität auf allen Betriebssystemen | **teilweise**: Linux x86 und ARM qualifiziert (Exit 0, Abbruch); Windows und macOS laufen, Lebenszyklus dort ungeprüft | E-038, E-044 |
| H | Installation und Updates | **offen** für dieses Repository | – |
| I | Lizenzen | **teilweise**: LiteRT-LM Apache-2.0, Gemma-4-Container laut Hugging Face Apache-2.0 (README nennt Gemma-Bedingungen: Widerspruch, rechtlich zu klären), llama.cpp MIT; SBOM vorhanden | `research/VERIFIED_IMPLEMENTATIONS.md`, `research/sbom` |
| J | Unabhängiges Product-Audit | **ausstehend**: Abgleich nach Stufe A vereinbart | Lückenanalyse |
| K | Datenschutz und Regulierung | **offen**: technische Maßnahmen vorhanden (lokal, Zweckgrenze nach AI Act Anhang III, Provenienz, Audit ohne Text); keine rechtliche Prüfung; lokale Ausführung allein ist kein Nachweis der DSGVO-Konformität | `docs/ai-act-product-contract.md` |

## Qualifizierte und nicht qualifizierte Fähigkeiten (Engine, Entwicklungsdaten)

| Fähigkeit | Stand |
|---|---|
| Termine eines Tages, Terminsuche, überfällige Aufgaben, Aufgabensuche, Stunden | auf den Suiten stabil; Routenwahl CPU-abhängig, Motor gleicht vieles aus |
| Aufgabe aus Notiz vorschlagen (nicht ausführen) | stabil bis auf Titelextraktion bei Namen (H06-001, Modellgrenze) |
| Mail zusammenfassen, Antwortentwurf | auf den Suiten stabil; Mail-Vertrag des Hosts fehlt |
| Dokument durchsuchen, Tabellensumme (DE, AT, CH) | stabil auf synthetischen Daten |
| Arbeitsfolgen von zwei bis drei Anfragen in einem Gespräch, sechs Personas (Simulation) | x86 und ARM identisch: je 35/36 Abläufe, 95/96 Anfragen in zwei Seeds, 0 unnötige Rückfragen, 0 kritisch; beide Fehlschläge Klasse H06-001 (`research/DACH_WORKLOAD_REPORT.md`, E-058, E-059) |
| Rückfragen bei Unklarheit, Ablehnung fremder Daten und ausgeschlossener Zwecke | stabil; Tippfehlertoleranz der Zweckgrenze gemessen (48/50 im Holdout vor dem Modell) |
| Aktionen ausführen (Kalender anlegen, Mail senden) | **nicht vorhanden** (bewusst): nur Vorschläge mit Bestätigung |
| Berichte, freie Analysen, Rechts- und Steuerauskunft | **nicht vorhanden** bzw. abgelehnt |

Eine Arbeitsplatz- oder Zeitersparnisquote lässt sich daraus **nicht** ableiten: es gibt keine Messung realer Arbeitsabläufe. Branchen: `research/INDUSTRY_COVERAGE_MATRIX.md` (Abschnitte A–V, keine Branche spezifisch qualifiziert); Fähigkeiten: `research/UNIVERSAL_CAPABILITY_MATRIX.md`; sichtbare Texte: `research/HUMAN_AI_INTERACTION_REQUIREMENTS.md` (1178 Züge ohne Verletzung der Engine-Regeln U1–U6).

## Hardware (gemessen, Cloud)

E2B in LiteRT-LM: 17,5 bis 42 tok/s auf x86-VMs mit 2 echten Kernen (Xeon 8370C bis EPYC 9V45), 24 bis 28 tok/s auf ARM; Windows 23 tok/s (2 Threads), Apple M1 virtuell 14 tok/s; Intel-Mac ohne Paket (nur llama.cpp, 7,9 tok/s). Speicher der KI-Seite rund 3,7 GB. Gesamtprodukt nicht gemessen; 4-GB-Systeme nur für die KI-Seite gemessen, 2 GB nicht unterstützt.

## Wettbewerbsvergleich

**Nicht durchgeführt.** Ein kontrollierter Vergleich mit Cloud-Diensten braucht autorisierte Zugänge (API mit Kostenrahmen oder ausdrückliche Freigabe); automatisierte Nutzung von Verbraucherkonten ist ausgeschlossen. Lokale Alternativen (LM Studio, Jan, AnythingLLM) sind Laufzeit-Oberflächen ohne die Fachwerkzeuge dieser Engine; ein fairer Vergleich bräuchte dieselben synthetischen Arbeitsabläufe und eine eigene Messung. Keine Überlegenheitsaussage.

## Pilotfähigkeit

Ein **technischer Pilot** (wenige Personen, synthetische oder freigegebene Daten, Testinstanz des Produkts) ist der nächste notwendige Schritt; ein produktiver Pilot mit echten Geschäftsdaten nicht, solange Gates D, E und K offen sind. Simulierte Nutzer können einen Piloten verkleinern, aber nicht ersetzen (siehe Begründung im Bericht an den Eigentümer vom 10.12.2026).

## Verbleibende Maßnahmen bis zur allgemeinen Auslieferung

1. Testinstanz des Produkts und Lauf der 16 Hostzusagen (Gate D, E).
2. Messung auf realer Büro-Hardware, auch Gesamtprodukt (Gate F).
3. Lebenszyklus und Offline-Nachweis auf Windows und macOS (Gate C, G).
4. Rechtliche Prüfung der Zweckbestimmung, Lizenzlage des Modellcontainers, Datenschutz (Gate I, K).
5. Product-Audit nach Stufe A (Gate J).
6. Restfehler H06 (Modell) und CPU-abhängige Routenwahl weiter verringern; unabhängige neue Holdouts.
