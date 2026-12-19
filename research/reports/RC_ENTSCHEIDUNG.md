# RC-Entscheidung (interne Release-Candidate-Entscheidung, Register-Stand 15.12.2026)

**Empfehlung: GESPERRT.** Stand der 17 Kriterien: VERIFIED 0, PARTIAL 13, BLOCKED 3, OPEN 1.
Die Frist senkt keine Anforderung. BEREIT verlangt für jedes Kriterium VERIFIED (Nachweis in der Datei, gemessene Läufe, keine offene Lücke). Die Freigabe selbst bleibt beim Eigentümer; die unabhängige Abnahme steht aus.

| Nr. | Kriterium | Status | Was fehlt (Register) | Wer entsperrt |
|---|---|---|---|---|
| 1 | Mindestens 98 % repräsentative Büroqualität | PARTIAL | frische, nicht gesehene Fälle und die versiegelten Abnahmedaten durch den Qualitätsauditor | Session (Messung), Qualitätsauditor (Abnahme) |
| 2 | Keine Verschlechterung gegenüber der Referenz | PARTIAL | Fehlerursachen trennen: Engine, Adapter, Quantisierung, Modell | Session (Messung), Qualitätsauditor (Abnahme) |
| 3 | Mindestens 30 Decode-TPS auf freigegebener Zielhardware | BLOCKED | llama-bench-Kurzlauf (vyvy_core/install_check.py) auf der Zielhardware | Eigentümer (Zielgeräte); Session (Messpaket tools/hardware_testkit.py) |
| 4 | 4 GB (Edge) beziehungsweise 8 GB (Professional) vollständiger KI-Gesamtspeicher | PARTIAL | Gesamtstack-Messung (Server plus Engine plus Hilfsdienste gleichzeitig) | Session (Messung), Qualitätsauditor (Abnahme) |
| 5 | Stabiler Betrieb unter typischer Büro-Last | PARTIAL | Dauer- und Lastlauf auf Zielhardware mit echter Büroanwendung parallel; Speicher-Reserve Edge (184 MB seit 16.12.2026, Lauf 49672025267) auf Zielhardware prüfen | Session (Messung) |
| 6 | Keine fortlaufende SSD-Auslagerung | PARTIAL | Messung auf Zielhardware und Windows | Session (Messung) |
| 7 | Unabhängige Mandanten- und Sitzungsisolationstests | PARTIAL | Sicherheitsabnahme durch eine unabhängige Stelle | Session (Messung), Qualitätsauditor (Abnahme) |
| 8 | Kontrollierter Prozessabbruch und Wiederherstellung | PARTIAL | Speicherdruck am echten Modell einspritzen (Gruppe unter der Spitze), Professional-Lauf, Windows, Anbindung an den Wirt | Session (Messung) |
| 9 | Privates vollständiges Modellarchiv | PARTIAL | Zweite unabhängige Wiederherstellung nach einer Frist prüfen (Archiv unverändert, Wiederherstellungslauf wiederholen); Nachbau Professional belegen (Punkt 10) | Eigentümer (Zielort), Session (Sicherungspaket research/ARCHIVE_PACKAGE.md) |
| 10 | Netzisolierter Wiederaufbau | PARTIAL | Aufbau ohne Netz auf einem Läufer ohne Zugriff (Pakete und Quelltext vorab ins Archiv, Prüfsumme vergleichen); Windows, macOS, ARM | Session (Messung) |
| 11 | Signierte Updates und sicherer Rollback | PARTIAL | Probelauf mit einem echten Paket und Testschlüssel des Owners; Schlüssel bleiben beim Owner | Eigentümer (Signaturschlüssel), Session (Verfahren) |
| 12 | Vollständige Herkunfts- und Lizenznachweise | PARTIAL | Innenaufbau der Pakete lesen, NOTICE ins Paket | Eigentümer, Recht (Prüfung); Session (Innenaufbau der Pakete) |
| 13 | Windows- und Linux-Freigabe | PARTIAL | Windows-Implementierung und Echtlauf auf windows-latest | Session (Messung) |
| 14 | DACH-Sprach- und Dokumentenkompetenz | PARTIAL | Suiten ausbauen, Wissensbasis mit Quelle und Stand | Session (Messung), Qualitätsauditor (Abnahme) |
| 15 | EU- und Schweizer Rechtsprüfung | BLOCKED | rechtliche Bewertung durch den Eigentümer oder Fachpersonal | Eigentümer, qualifiziertes Fachpersonal |
| 16 | Unabhängige Qualitätsabnahme | BLOCKED | Abnahmemengen und Läufe an den Qualitätsauditor übergeben | Qualitätsauditor (Abnahme) |
| 17 | Geprüfte Ende-zu-Ende-Nutzererfahrung | OPEN | Bedienprüfung gemeinsam mit der Partneranwendung | Partneranwendung (Oberfläche), Session (Antwortvertrag) |

Nur durch Eigentümer, Auditor oder Partneranwendung zu entsperren (keine Session-Arbeit möglich): 15, 16.
Offene Umfänge laut Register: 6 (`rc_scope_open`).
