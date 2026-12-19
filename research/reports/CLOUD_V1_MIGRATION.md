# Cloud v1: Abbildung der Kriterien und Migrations-Diff (ANGEWENDET am 19.12.2026 nach Bestätigung des Eigentümers)

Stand 19.12.2026. Grundlage: Eigentümerentscheidung 19.12.2026 (Strategiewechsel auf 100 % selbst gehosteten EU-Cloud-Dienst), Bestätigung zu Code 0370ddf8. Nachweisstand dieses Dokuments: **Implementiert** (Konfiguration und Tests), kein GPU-Lauf. Angewendet sind: `core/release_readiness_cloud_v1.json` (in Kraft), `core/model_registry.json` (`freeze.superseded`, Klassen `cloud-pilot` und `cloud-kmu` als geplant ohne Rollen), `core/operating_profiles.json` (`superseded`, `cloud_stufen` ohne Zahlen), `tools/rc_entscheidung.py` und `tools/fortschritt_dashboard.py` (Cloud-Register als Standard), `vyvy_core/model_registry.py` (Wächter: nach `superseded` keine Freeze-Meldung, geplante Klassen ohne Rollen). Unverändert als Historie: `core/release_readiness.json`, der Bericht `research/reports/RC_ENTSCHEIDUNG_LOKAL_BIS_2026-12-19.md` und alle Messwerte der Profile.

Entscheide des Eigentümers zu den offenen Punkten: Punkt 9 (gepinnte Gewichte mit SHA-256) bleibt als Unteranforderung in C15; Punkt 10 (netzisolierter Wiederaufbau) entfällt; Punkt 11 (signierte Client-Updates) entfällt, an die Stelle treten versionierte, nachvollziehbare Container-Releases in C15. C08: P95 höchstens 15 s (reguläre Büroaufgaben) und höchstens 30 s (mehrstufige Vorgänge, lange Anhänge). Erste EU-GPU-Stufe: Pilot mit 16–24 GB VRAM; die KMU-Stufe (24–48+ GB) wird im Blueprint mitgedacht. Nichts gemietet.

## 1. Abbildung der 17 bisherigen Punkte auf C01–C17

| Alt (`core/release_readiness.json`) | Neu | Anmerkung |
|---|---|---|
| 1 Büroqualität 98 % | C01, C02, C03 | gleiche Strenge, verdeckter Satz nur beim Auditor |
| 2 Keine Verschlechterung | C04 | jetzt auch unverbrauchte Varianten und DACH |
| 3 30 Decode-TPS auf Zielhardware (CPU) | C07 | ersetzt: 40 Token/s je Stream auf der EU-GPU-Instanz |
| 4 4/8 GB KI-Gesamtspeicher | entfällt | ersetzt durch die VRAM-Dimensionierung (Blueprint), kein Freigabekriterium |
| 5 Stabiler Betrieb unter Büro-Last | C09 | 120-Minuten-Lauf mit Parallel-Last |
| 6 Keine SSD-Auslagerung | entfällt | Endgerätethema |
| 7 Mandanten- und Sitzungsisolation | C10, C11 | verschärft: Cache-Isolation im Mehrbenutzerbetrieb |
| 8 Kontrollierter Prozessabbruch | C15 | Health-Checks, Überlastschutz, Neustart im Container |
| 9 Privates Modellarchiv (gepinnte Gewichte, SHA-256) | C15 (a) | Eigentümerentscheid 19.12.2026: behalten als Unteranforderung |
| 10 Netzisolierter Wiederaufbau | entfällt | Eigentümerentscheid 19.12.2026; C13 deckt nur den Ausgangsverkehr ab |
| 11 Signierte Updates und Rollback | C15 (b) | Eigentümerentscheid 19.12.2026: signierte Client-Updates entfallen, versionierte Container-Releases treten an die Stelle |
| 12 Herkunfts- und Lizenznachweise | C13, C14 (teilweise) | Lizenz der Cloud-Modelle in der Shortlist; ob NOTICE-Pflichten ohne Weitergabe der Modelle an Kunden entfallen, ist rechtlich zu prüfen (nicht entschieden) |
| 13 Windows- und Linux-Freigabe | entfällt | Windows-Paket gestoppt; Linux-Server in C15 |
| 14 DACH-Kompetenz | C04, C05 | |
| 15 EU- und Schweizer Rechtsprüfung | C14 | technische Unterlagen durch die Session, Bewertung beim Eigentümer |
| 16 Unabhängige Qualitätsabnahme | C01, C17 | |
| 17 Ende-zu-Ende-Nutzererfahrung | C16 | |

Übergang: `tools/rc_entscheidung.py` und der Bericht `research/reports/RC_ENTSCHEIDUNG.md` laufen jetzt gegen die Cloud-Kriterien (GESPERRT, 0 VERIFIED); der alte Bericht steht unverändert in `RC_ENTSCHEIDUNG_LOKAL_BIS_2026-12-19.md`, die alte Datei lässt sich mit `--register core/release_readiness.json` weiter auswerten.

## 2. `core/model_registry.json` (angewendet)

- `freeze`: `until` und `decision` bleiben als Historie; neuer Schlüssel `superseded` mit Datum 19.12.2026 und Verweis auf die Eigentümerentscheidung (Text: lokale Edge-Linie nicht weiterverfolgt; E2B nur noch Referenzwert).
- `classes`: zwei neue Klassen neben den vorhandenen, `edge-4gb` und `professional-8gb` bekommen `"status": "eingefroren, nicht weiterverfolgt"`.

```json
"cloud-pilot": {"stable": null, "candidate": null, "vram_gb": "16-24", "nutzer": "1-10",
  "baselines": ["gemma-4-e2b-qat (nur Referenzwert)", "gemma-4-e4b-qat", "qwen3.5-4b"],
  "note": "Kandidat wird erst nach dem ersten EU-GPU-Lauf gesetzt"},
"cloud-kmu": {"stable": null, "candidate": null, "vram_gb": "24-48+", "nutzer": "Mehrbenutzerbetrieb",
  "note": "Kandidat wird erst nach dem ersten EU-GPU-Lauf gesetzt"}
```

Angepasst wurden dabei: `tests/test_model_registry.py` (Freeze-Prüfung, Kernmodulgrenze), `tools/champion_challenger.py` (Schwellen 25 %/20 % gelten für die Edge-Linie), `vyvy_core/operating_profile.py` (`assert_unchanged`, feste Flags `--slot-save-path` und `--reasoning`).

## 3. `core/operating_profiles.json` (angewendet)

- `edge-4gb`, `professional-8gb`: Feld `"status": "eingefroren (Eigentümer 19.12.2026)"`, keine Änderung an den Messwerten.
- Neue Profile `cloud-pilot` und `cloud-kmu` mit: Serverengine auf Linux mit GPU, Kontext je Nutzer, **Slot je Mandant** (siehe Abschnitt 4), `cache_prompt` nur innerhalb eines Slots desselben Mandanten, Ausgangsverkehr gesperrt, Parallelität, Überlastgrenze. Zahlenwerte erst nach dem ersten EU-GPU-Lauf; bis dahin bleiben sie `null` (keine geschätzten Werte).

## 4. Befund für den Cloud-Betrieb (Eingang in P4)

`vyvy_core/llm.py` trennt Gespräche heute, indem es beim Wechsel von Person oder Rechten **alle** Slots des Modellservers löscht (`--slot-save-path` ist dafür Pflicht, `cache_prompt: true` ist gesetzt). Das passt zu einer Sitzung je Server. Im Mehrbenutzerbetrieb gilt: (a) das Löschen aller Slots würde laufende Gespräche anderer Nutzer stören; (b) gemeinsam genutzte Slots mit `cache_prompt: true` können Zustände einer Sitzung in eine andere zurückholen (llama.cpp #27148, im Quelltext vermerkt). Nötig ist deshalb eine feste Bindung Mandant → Slot (oder eine Serverinstanz je Mandant) und ein Test mit zwei Mandanten am echten Server. Nachweisstand heute: **Implementiert** für eine Sitzung, **Attrappe** für den HTTP-Adapter; für den Mehrbenutzerbetrieb **Konzipiert**.
