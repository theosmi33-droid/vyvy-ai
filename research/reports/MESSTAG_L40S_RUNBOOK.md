> **AUSGESETZT (Eigentümer 19.12.2026, No Billing).** Die bezahlte L40S-Buchung findet nicht statt; kein Messtag, keine Instanz. Dieses Runbook bleibt für jede spätere freigegebene GPU-Umgebung gültig. Der Qualitätsvergleich läuft stattdessen manuell und rein synthetisch auf kostenlosen GPUs (`tools/kaggle/`, Nachweisstand „Echtes Modell, Kaggle synthetisch“; ersetzt C06–C09 nicht).

# Messtag auf der EU-GPU-Instanz (Scaleway L40S, Paris): Ablauf

Stand 19.12.2026. Auftrag: Eigentümerentscheidung 19.12.2026 (erste GPU-Instanz, nur synthetische Daten, danach sofort löschen). Der Eigentümer prüft den aktuellen Preis und bucht selbst auf scaleway.com. Dieses Dokument legt fest, was danach geschieht, damit keine Instanzstunde für Einrichtung oder Tippfehler verloren geht.

Nachweisstand des Pakets: **Implementiert** und gegen eine Attrappe getestet (`tests/test_gpu_messtag.py`); das Abbild baut der Arbeitsablauf `messtag-abbild.yml` ohne GPU nach. **Nicht gemessen:** der Lauf auf der L40S, CUDA mit diesem Stand, Ladezeit und Tempo der Modelle. Ergebnisse vom Messtag haben erst dann die Stufe „EU-GPU-Test“.

## Zeit und Kosten [R]

| Schritt | Minuten |
|---|---|
| Einrichten, Abbild bauen, erster Download | 30 |
| Vier Modelle (Qwen3.5-9B 40, Mistral-Small-3.2-24B 45, Qwen3.5-35B-A3B 40, Qwen3.8-27B 50) | 175 |
| Dauerlauf 120 min am gewählten Modell | 120 |
| Zusammenfassung | 10 |
| **Summe** | **335 (5,6 h)**; ohne Dauerlauf 215 (3,6 h) |

Kosten etwa 8,21 € (ohne Dauerlauf 5,27 €) ohne Mehrwertsteuer, nur Instanzstunden, bei 1,47 €/h. Der Preis stammt aus einer Drittquelle und ist nicht auf scaleway.com geprüft; Speicher und Datenverkehr kommen nach Preisliste hinzu. Läuft ein Modell länger als geplant, entscheidet der Eigentümer über Abbruch; der Ablauf bricht von selbst nicht ab, ausgenommen die festen Zeitgrenzen für Start (15 min) und Laden (30 min).

## Vor der Buchung (Eigentümer)

1. Auftraggeber nennt den **Commit** (40 Zeichen) des geprüften Standes im öffentlichen Repository; nur dieser wird gebaut.
2. Instanz **L40S-1-48G** in Paris, Abbild mit NVIDIA-Treiber und Docker samt NVIDIA-Container-Werkzeug (die GPU-Abbilder des Anbieters bringen beides mit [Annahme: bei der Buchung prüfen]; `nvidia-smi` und `docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi` müssen die L40S zeigen). Mindestens 120 GB Platte. Öffentliche Adresse nur für SSH; kein Port des Modellservers wird geöffnet (der Server hört auf 127.0.0.1 im Container).
3. Es werden **keine Geheimnisse** gebraucht: die Modelle sind öffentlich, das Repository ist öffentlich. Kein Hugging-Face-Zugang, kein Schlüssel auf die Instanz kopieren.

## Auf der Instanz

```bash
export MESSTAG_COMMIT=<40 Zeichen vom Auftraggeber>
curl -fsSL https://raw.githubusercontent.com/theosmi33-droid/vyvy-ai/$MESSTAG_COMMIT/tools/gpu/messtag.sh -o messtag.sh
bash messtag.sh bauen
```

`bauen` holt genau diesen Commit, prüft ihn und baut das Abbild (etwa 10–20 min [E]). Danach:

```bash
bash messtag.sh pruefen
```

Die Vorabprüfung nennt GPU, freien Platz, das Serverprogramm und den Plan und ist nur „bestanden“, wenn alles stimmt. Bei „NICHT bestanden“ nichts weiter starten, die Meldung an den Auftraggeber geben.

```bash
bash messtag.sh vergleich
```

Der Vergleich dauert mit Einrichtung etwa 3,6 Stunden (215 min) und **startet keinen Dauerlauf**. Er lädt die vier Modelle im Hintergrund, während das erste gemessen wird, startet je Modell den Server **mit den Pflicht-Flags** (`--slot-save-path slots --cache-ram 0 --no-cache-idle-slots`, vier Slots à 8192 Token, nur 127.0.0.1), misst Tempo, gleichzeitige Mandanten, Qualität und Grafikspeicher und schreibt `ergebnis/ZUSAMMENFASSUNG.md`. Fällt ein Modell aus (Server wird nicht gesund, Fehler im Lauf), steht es in `ergebnis/FEHLGESCHLAGEN.txt`, und die übrigen laufen weiter. Danach hast du die Zusammenfassung und entscheidest in Ruhe:

```bash
bash messtag.sh dauerlauf
```

Der Dauerlauf (120 min) läuft **nur am klaren Sieger**: dem Modell mit der höchsten Qualität unter denen, die C06 und C07 erreichen. Erreicht keines beide, startet nichts und das Skript sagt es. Mit `bash messtag.sh alles` laufen beide Teile ohne Pause hintereinander. Jeder Download wird gegen die gepinnte Revision, die SHA-256 von Hugging Face **und** die SHA-256 des Plans geprüft; eine abweichende Datei wird gelöscht und nie geladen. Ohne die Pflicht-Flags startet der Server nicht.

**Zero-Retention (C12):** `--slot-save-path` schaltet beim Server nur die Slot-Schnittstellen frei (am festen Stand gelesen, `tools/server/server-context.cpp`: ohne die Angabe antwortet `/slots/<id>` mit „does not support slots action“). Eine Datei entsteht nur bei `action=save` oder `restore`; das Produkt ruft ausschließlich `action=erase` auf, das nichts schreibt. Trotzdem liegt das Verzeichnis im Messtag im Arbeitsspeicher (`--tmpfs /app/slots`), und `lauf.json` hält je Modell fest, ob nach dem Lauf Dateien darin standen (erwartet: leer). Im Echtbetrieb ist dasselbe vorzusehen (Speicherdatenträger statt Platte für das Slot-Verzeichnis); die Anforderung gehört in den Betriebsnachweis zu C12.

Einzelschritte bei einem Fehler: `bash messtag.sh schritt lauf <schluessel>` (Schlüssel: `qwen35-9b`, `mistral-24b`, `qwen35-35b-a3b`, `qwen38-27b`), `schritt dauerlauf <schluessel>`, `schritt zusammenfassung`.

## Danach

1. Ergebnisse abholen (Verzeichnis `~/messtag/ergebnis`, ohne die Modelle), zum Beispiel vom eigenen Rechner:
   `scp -r <benutzer>@<instanz>:messtag/ergebnis ./messtag-ergebnis`
2. **Instanz sofort löschen** (Instanz, Platte, öffentliche Adresse). Auf ihr liegen nur öffentliche Modelle und synthetische Daten; gelöscht wird trotzdem, weil jede Stunde Geld kostet und C14 für echte Daten eine eigene Prüfung verlangt.
3. Den Ordner dem Auftraggeber geben; er wertet aus und meldet C06–C11 (Nachweisstand „EU-GPU-Test“). Die Ergebnisdateien sind kein Geheimnis, ein Gewicht oder Adapter ist nicht darunter.

## Stoppregeln

- **Nur synthetische Daten.** Kein Partner-, kein Kundendokument, kein Satz der versiegelten Abnahme auf die Instanz. Das Abbild nimmt `data/sealed*` nicht auf (`tools/gpu/Dockerfile.dockerignore`, geprüft vom Arbeitsablauf).
- **Zwei Fehlversuche** am selben Schritt: anhalten, Ursache an `ergebnis/<schluessel>/server.log` und der Ausgabe bestimmen, nicht ein drittes Mal blind wiederholen.
- Erst nach dem Messtag und vor jeder Nutzung mit echten Daten: formeller AVV, Nachweis des Datenstandorts und DACH-Rechtsprüfung (C14). Der Messtag ersetzt davon nichts.

## Lizenzprüfung der Kandidaten (19.12.2026)

Maßstab des Eigentümers: nur kommerziell frei hostbare Open-Weight-Modelle, bevorzugt Apache 2.0 oder MIT; Unklares entfällt vor dem Messtag. Gelesen wurden die Hugging-Face-Metadaten des Original- und des GGUF-Repositories über die Schnittstelle, die LICENSE-Dateien und die Modellkarten [X]. Revisionen und Prüfsummen stehen im Plan (`research/gpu_messtag_plan.json`).

| Modell | Lizenz (Original / GGUF) | Beleg | Stärke des Belegs |
|---|---|---|---|
| Qwen3.5-9B | Apache-2.0 / Apache-2.0 | Metadaten beider Repositories, LICENSE-Datei im Original | stark |
| Qwen3.5-35B-A3B | Apache-2.0 / Apache-2.0 | wie oben | stark |
| Qwen3.8-27B | Apache-2.0 / Apache-2.0 | wie oben | stark |
| Mistral-Small-3.2-24B-Instruct-2506 | Apache-2.0 / Apache-2.0 | Metadaten beider Repositories; die Modellkarte nennt Apache 2.0 | **schwächer:** nur Metadaten und Modellkarte gelesen, keine eigene LICENSE-Datei belegt; vor einer Nutzung mit Kundendaten die Lizenzdatei des Herstellers prüfen |
| Gemma-4-26B-A4B-it, Gemma-4-31B-it | Metadaten zeigen Apache-Text | daneben eine Richtlinie zur untersagten Nutzung, deren Bindung aus den gelesenen Seiten nicht hervorgeht | **ausgeschlossen** bis zur Rechtsprüfung |
| gpt-oss-20b | Apache-2.0 laut Metadaten | zusätzlich eigene Nutzungsrichtlinie des Herstellers, Bindung nicht geprüft | **ausgeschlossen** |

Eine Lizenzprüfung ersetzt keine Rechtsberatung; sie entscheidet nur, was auf die Messinstanz darf. Für den Betrieb für Partner gilt weiter C15 (gepinnte Gewichte mit SHA-256, versionierte Abbilder) und die Rechtsprüfung nach C14.
