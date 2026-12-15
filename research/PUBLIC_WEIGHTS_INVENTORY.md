# Inventar öffentlich abrufbarer Gewichte im Repository vyvy-ai (Stand 15.12.2026)

Anlass: Der Auditor wies am 15.12.2026 darauf hin, dass Actions-Artefakte eines öffentlichen Repositories von jedem angemeldeten GitHub-Nutzer geladen werden können. Eigentümerentscheid vom selben Tag: Gewichte, die nicht ausdrücklich zur Veröffentlichung freigegeben sind, werden künftig nicht als öffentliche Artefakte, Caches oder Release-Anhänge abgelegt; die beiden eingefrorenen Dateien werden nach geprüfter Sicherung im privaten Archiv gelöscht; für alles Ältere liegt hier das Inventar mit einer **Empfehlung, nicht mit einer Löschung** (keine pauschale Löschung nach Größe). Gemessen am 15.12.2026 mit der Programmierschnittstelle (nur lesend).

## Artefakte über 50 MB (abrufbar bis zum Ablauf)

| Artefakt | Stück, Größe | Erzeugt von | erstellt, läuft ab | Inhalt | Lizenz der Basis | Reproduzierbar | Nutzen heute | Empfehlung |
|---|---|---|---|---|---|---|---|---|
| `vyvy-quant-files` | 2, 9,0 GB | `vyvy-quantize.yml` (`keep`) | 09.12., **16.12.2026** | die zwei eingefrorenen Dateien `q40-ple-q3` (E2B, E4B) und weitere Ausgabedateien | Gemma 4 (Apache-2.0 laut Hugging-Face-Metadaten) | ja, byte-genau je einmal wiederholt (E-084, Lauf 48819976549 und 48827873996); Wochenbeständigkeit ungeprüft | Produktbasis | **nach verifizierter Sicherung im privaten Archiv löschen (Eigentümer 15.12.)** |
| `quant-ggufs` | 4, 47,9 GB | `quantize.yml` | 07. bis 08.12., 06. bis 07.01.2027 | Quantisierungsstufen und Matrizen der Qwen-Phase | Qwen3.5 (Apache-2.0) | ja, Pipeline mit festen Revisionen (Ergebnisse in `quant-results` und im Experimentbuch) | Vergleichsbasis der Qwen-Phase, überholt seit dem Freeze vom 09.12. | **löschen empfehlenswert**: überholt, neu erzeugbar, Zahlen bleiben erhalten |
| `qwen4-vyvy-candidate-c16` | 1, 7,6 GB | `qwen4-candidate.yml` | 07.12., 06.01.2027 | Kandidat der Qwen4-Linie | Lizenz **UNBELEGT** in dieser Prüfung | UNBELEGT | Qwen4 ist archiviert und abgeschaltet (Entscheid; nur auf Anweisung wieder aufnehmen) | **Eigentümer entscheidet**: Empfehlung löschen, Linie ist abgeschaltet |
| `qwen4-group-0, -1, -2, -joint` | 4, 7,7 GB | `qwen4-ingest.yml` | 07.12., 06.01.2027 | Zwischenstand der Aufnahme | wie oben | UNBELEGT | abgeschaltete Linie | wie oben |
| `router-gguf` | 7, 2,1 GB | `router-train.yml` | 12.12., 11.01.2027 | trainierte Routerkandidaten (Q4_K_M) | Basis je Kandidat (mehrere Familien, einzeln zu prüfen) | Trainingsläufe mit Samen, bytegleiche Wiederholung ungeprüft | nicht übernommen (Zusatzrouter ohne belegten Nutzen, Direktive 14.12.) | **vor einer Löschung entscheiden**, ob ein Kandidat privat gesichert werden soll; sonst löschen |

## Öffentliche Releases mit Gewichten (kein Ablaufdatum)

14 Adapter-Releases `vyvy-1.5b-*` und `vyvy-7b-*` (je 74 bis 162 MB, 4 bis 25 Anhänge, 03.12. bis 06.11.2026): LoRA-Adapter der **früheren Linie** (Qwen2.5, Altbestand, nicht weiterentwickelt). Lizenz der Basis: Apache-2.0 (Qwen2.5). Reproduzierbar: UNBELEGT. Sie laufen **nie ab**. Empfehlung: Eigentümer entscheidet, ob sie als Nachweis öffentlich bleiben (Apache-2.0 erlaubt es, das Ergebnis ist Altbestand) oder nach privater Sicherung entfernt werden.

## Was ab jetzt verhindert wird

- Die vier Schritte, die Gewichte als Artefakt ablegten (`quantize.yml` quant-ggufs, `vyvy-quantize.yml` `keep`, `router-train.yml` router-gguf, `train-clauses.yml` weights/), sind abgeschaltet beziehungsweise bereinigt.
- Die Vorabprüfung `weights_upload` (`tools/preflight.py`) schlägt an, wenn ein Arbeitsablauf Modelldateien oder Gewichtsordner als Artefakt, Cache oder Release ablegt, es sei denn, der Schritt ist abgeschaltet; sie läuft in den neuen Arbeitsabläufen vor jedem teuren Lauf.
- Der Ablauf `litert-export.yml` lädt nur Manifeste und Zahlen hoch (jede Datei über 5 MB wird vor dem Hochladen verworfen).

## Verbleibende Risiken des Archivierungswegs (keine Sicherheitszusage)

1. Das Token liegt als Geheimnis im **öffentlichen** Repository: wer dort Schreibrechte hat oder einen Arbeitsablauf auf dem Standardzweig ändern kann, kann es auslesen. Gegenmaßnahmen: nur der Eigentümer hat Schreibrechte, nur `workflow_dispatch`, Token auf ein Repository und Contents beschränkt, kurze Gültigkeit, Entfernen und Widerruf nach der Prüfung. Restrisiko: Fehlbedienung der Kontoeinstellungen.
2. Die Daten liegen im privaten Release unverschlüsselt (GitHub verschlüsselt im Ruhezustand, nicht clientseitig). Eine eigene Verschlüsselung der Teile vor dem Hochladen wäre möglich, ist hier nicht umgesetzt.
3. Läufer sind flüchtig, aber GitHub-Infrastruktur; Protokolle sind öffentlich: der Ablauf gibt Dateinamen, Größen und Prüfsummen aus, nie Inhalte oder Token (GitHub maskiert Geheimnisse, das schützt nicht vor jedem Muster).
4. Die Regel, dass Läufe öffentlicher Repositories kein privates Minutenkontingent verbrauchen, ist die bekannte Regel von GitHub; hier nicht gemessen und änderbar.
5. Aktionen sind auf Commit-Hashes festgelegt; ein Fehler in Werkzeugen des Läufers (zum Beispiel `gh`) bleibt möglich.
6. Eine zweite Sicherung (Forgejo im Heimnetz) existiert noch nicht; bis dahin ist das private GitHub-Archiv die einzige.
