# Verbraucherabnahme: acht Schritte und ihr Nachweisstand (13.12.2026)

Etiketten: NOT_EXERCISED, SIMULATED (Ersatzdaten oder Attrappe), CLOUD_VERIFIED (gehosteter Runner), REAL_HARDWARE_VERIFIED (eine echte Maschine, ein echter Schritt), PRODUCT_QUALIFIED (nur die unabhängige Abnahme vergibt es). Ein mit Ersatzdaten bestandener Schritt ist kein Nachweis von Verbraucherreife. Maschinenlesbar: `python tools/e2e_acceptance.py` und `python tools/hardware_testkit.py`.

| Schritt der Person | Stand | Wo belegt | Was fehlt |
|---|---|---|---|
| 1. VYVY installieren | NOT_EXERCISED | Installer-Pakete und Prüfungen der Bestandteile existieren (`core/release_readiness.json`) | Installation und Entfernen auf echtem Windows und macOS durch eine Person ohne Fachwissen |
| 2. Automatisch ein Hardwareprofil erhalten | SIMULATED für die Klassenwahl, REAL_HARDWARE_VERIFIED für das Erkennen auf der Entwicklungsmaschine (8,6 GB, ARM, macOS) | `hardware.detect_host`, `e2e_acceptance` Stufen 1 und 2 | Erkennung auf Windows, Intel, AMD, Legacy; Freigabestatus der Klassen steht auf „nicht freigegeben“ |
| 3. Ohne Modellkonfiguration starten | SIMULATED | signierte Bereitstellung mit Prüfsumme und atomarem Umschalten mit einem Ersatzpaket (`model_update`, Stufe 3) | echte Modelldatei, Offline-Quelle, echter Start des Modellprozesses auf der Zielmaschine |
| 4. Natürliche Anfrage stellen | CLOUD_VERIFIED für E2B und E4B (Upstream) | Benchmarkläufe auf GitHub-Runnern, x86-64, Gate 577 Fälle | Zielhardware, Benutzeroberfläche |
| 5. Dokumente und zulässige Daten verarbeiten | CLOUD_VERIFIED für den bisherigen Pfad (Suiten office, lab, human, dach) | Gate-Läufe | Dokumentarten der Kundschaft, Größen, echte Partneranwendung |
| 6. Korrektes, verständliches Ergebnis | CLOUD_VERIFIED mit bekannten Grenzen | Suiten; Zyklus-Pfad nicht qualifiziert (E-100 bis E-108) | unabhängige Abnahme der Verständlichkeit durch echte Personen |
| 7. Fehler kontrolliert behandeln | CLOUD_VERIFIED für Pfad und Fallbacks (erzeugte Safety-Fälle, Mutationstests), SIMULATED für das Produkt | `cases_agent_safety`, Tests | Absturz und Wiederanlauf des Modellprozesses auf echter Hardware, Selbstdiagnose in der Oberfläche |
| 8. Updates und Wiederherstellung | SIMULATED | Update, fehlgeschlagenes Update, Rückweg, Aktualität und Rückfallschutz mit Testsignatur (`model_update`, Stufen 7 und 8) | echte Signatur des Eigentümers, Update über den Weg des Installers |

**Gesamturteil:** keine Stufe ist PRODUCT_QUALIFIED. Sechs Produktstufen sind nicht geprüft (Installer, echte Modellbereitstellung, echter erster Chat, Betriebssystem-Lebenszyklus, Signatur des Eigentümers, Verbraucheroberfläche). Das Produkt ist **nicht** verbraucherreif.

## Signierte Updates und The Update Framework (TUF)
Vorhanden: Ed25519-Signatur über das Manifest, SHA-256 beim Kopieren, Prüfung von Kernversion, Klasse und Speicher, atomares Umschalten mit Gesundheitsprüfung, Rückweg, Lizenzunterlagen. Neu seit 13.12.2026 (optionale signierte Felder): `expires` (Schutz gegen Einfrierangriff) und `sequence` (Schutz gegen Rückfallangriff durch erneutes Einspielen eines älteren, gültig signierten Pakets). Nicht übernommen, weil für den Offline-Weg ohne Server nicht nötig oder unverhältnismäßig: getrennte Rollen und Schwellenwerte für mehrere Schlüssel, Schlüsselrotation über Stammmetadaten, Mirror- und Zeitstempelrolle. Ein Wechsel auf ein vollständiges TUF-Repository ist **nicht** empfohlen, solange es keinen Update-Server gibt; die Schlüsselverwaltung liegt beim Eigentümer.

## Nachtrag 13.12.2026: Lebenszyklus auf fünf Systemen (E-111) und Produktstartweg mit eingefrorenen Dateien
| Stufe | Stand | Beleg |
|---|---|---|
| Installieren in frischem Ordner mit eigener Umgebung, Entfernen ohne Rest | CLOUD_VERIFIED auf Windows, macOS ARM und Intel, Linux x86 und ARM (Mechanik); kein signierter Betriebssystem-Installer | `product-lifecycle.yml` 49080366722 |
| Einrichten mit Voraussetzungsprüfung, Hardwareerkennung, Profilwahl, Prüfung und Einspielen eines signierten Pakets | CLOUD_VERIFIED (Mechanik), Modell SIMULATED | dasselbe |
| Erste Frage, Neustart mit erhaltenem Zustand | CLOUD_VERIFIED (Mechanik), Modell SIMULATED; echter Chat nur im Produktstartweg auf Linux x86 (CLOUD_VERIFIED) | dasselbe; `product-check.yml` |
| Update, beschädigtes Update, Rückweg, Selbstdiagnose | CLOUD_VERIFIED (Mechanik) auf allen fünf; Angriffs- und Fehlerfälle als Tests (SIMULATED, ohne Modell) | `tests/test_update_adversarial.py` |
| Deinstallation mit und ohne Daten, Datenmigration mit Sicherung | CLOUD_VERIFIED (Deinstallation), SIMULATED (Migration: Test) | `tests/test_product.py` |
Weiterhin PRODUCT_QUALIFIED: **keine** Stufe. Der Blocker-Bericht steht in `research/RELEASE_BLOCKERS.md`.

## Nachtrag 13.12.2026: erster echter Chat (E-113)
| Stufe | Stand | Beleg |
|---|---|---|
| Erster Chat über den Verbrauchereinstieg mit dem eingefrorenen Modell: deutsche Textarbeit, Datenfragen mit Quellen, verständlicher Satz bei Ausfall, kontrollierter Absturz und Neustart | **CLOUD_VERIFIED auf Linux x86** (Edge E2B und Professional E4B, je `verified: true`); Windows und macOS mit dem eingefrorenen Modell: NOT_EXERCISED | `product-check.yml` 49084661934, 49084665118 |
| Zeit vom Start bis zur ersten nutzbaren Antwort | Edge 2,7 s, Professional 6,2 s auf einer 2-Kern-VM (Cloud); auf Zielhardware nicht gemessen | dasselbe |
| Speicher der Klassen unter Last | E2B 3821 von 4000 MB, E4B 6943 von 8000 MB (Cloud) | dasselbe |

