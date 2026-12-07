# Entscheidungen des Forschungsleiters (neueste zuerst)

## 07.12.2026 – Kontingent als Entscheidung je Aufgabe statt fester Schwellen
- **Entscheidung:** `tools/quota_plan.py` ersetzt die festen Zahlen (150 und 90 in `own_pilots_first`, Reserve 120 und Budget + 30 im Worker-Tor, Reserve 700 der Produktschleife als Pauschale). Frei = Gesamt − verbraucht − für Läufe mit Lease reserviert; Bedarf = gemessene Wandzeit der Aufgabe (+ 15 %) sonst die Schätzung; die Reserve der Produktschleife zählt nur, solange eine Runde von ihr in die freien Minuten passt und kein eigener Pilot wartet.
- **Anlass (gemessen):** Das Worker-Tor lehnte T-301 ab („needs 100 plus a reserve of 120“, 150 frei), obwohl die Pilotensperre gerade auf 90 gesenkt worden war: das Verschieben fester Schwellen reparierte nur eine von drei Stellen.
- **Grenzwerttests:** frei knapp unter, gleich und über dem Bedarf; Reserve knapp unter, gleich und über den freien Minuten; reservierte Minuten laufender Läufe; gemessener gegen geschätzten Bedarf; Controller-Planung bei 750, 561 und 99 freien Minuten. **Ergebnis:** offen (T-301 neu dispatcht).


Form: Entscheidung, Alternativen, erwarteter Nutzen, tatsächliches Ergebnis. Messwerte stehen in `research/results`, Hintergründe in `research/ROADMAP.md`.

## 07.12.2026 – T-301 als kurzer, vollständig abschließbarer Lauf auf Kaggle
- **Entscheidung:** Spur 1 und 2 von T-301 in einer Kaggle-Sitzung, 1 Epoche (damit der Lernratenplan endet), Budget 70 Minuten, rund 90 von 150 verbleibenden Wochenminuten. Colab ist keine Option.
- **Grund (gemessen):** Colab antwortet nach langem Hängen „Kein Backend mit GPU verfügbar“; die alte VM war nach der Nacht weg (Keine aktiven Sitzungen), 90 Minuten Training ohne Checkpoint gingen verloren. Ein Laufwerk (Drive) ist nicht eingehängt, `/content/ckpt` ist nicht dauerhaft. Die Kaggle-Kernel-Ausgabe bleibt auch bei abgebrochener Version erhalten (T-206, 282 MB).
- **Alternativen:** Colab mit Drive (braucht eine Anmeldung des Owners und eine verfügbare GPU), T-360 zuerst (hängt an T-301), längeres Training (ungesichert).
- **Erwarteter Nutzen:** erste eigene MicroMoE-Gewichte, Basis für T-333, T-334, T-345, T-410, T-360. **Ergebnis:** offen (Lease b0f40be8481c, Dispatch 07:30 UTC).

## 07.12.2026 – Abholer-Fehler und Folgen
- Der erste Abholer fertiger Kernel wurde als „duplicate dispatch“ abgewiesen, T-206 und T-201 galten 24 Stunden als gescheitert. Behoben (`verify --collect`), beide von Hand abgeholt: erste echte Trainingszahlen (LoRA 0,5B: 0,3959 → 0,6735; 1,5B: 0,5551 → 0,7469 auf der Entwicklungsmenge).
- `own_pilots_first`: Schwelle 150 auf 90 Minuten. Mit 149,9 Minuten Rest hielt die Reserve der Produktschleife (700) die Piloten bei „0 frei“. Wirkung: T-301 wurde sofort dispatcht.

## 06.12.2026 – Speicherschätzung und Verlust
- Der volle Verlust und eine zu niedrige Aktivierungsschätzung ließen den ersten Smoke-Test von T-301 auf einer T4 platzen; selektiver Verlust, Schätzung an Messungen kalibriert (80 Byte je Token, Hidden-Einheit und Schicht), Batch 4 × 4. Ergebnis: Smoke-Test bestanden, Spitze 7,91 GB gegen 9,18 GB geschätzt.
- LoRA-Trainer ebenso (`--loss selective`): der Hugging-Face-Verlust fiel bei Batch 8 auf Batch 1 zurück und lief in die Zeitgrenze (T-206, 7212 s). Prefix-Cache der Validierung: 25-mal weniger Rechnung.

## 07.12.2026 – Qwen4 in die Forschungsarchitektur (Cloud-only)
**Entscheidung:** Qwen4-35B-A3B bleibt Lehrer- und Architekturquelle, keine Produktbasis. Es liegt nicht in Git (113,7 GB; Dateigrenze 100 MB), sondern wird auf GitHub-Läufern shardweise verarbeitet (`tools/qwen4_ingest.py`, Revision gepinnt, SHA-256 je Shard, Vorprüfung `tools/hf_preflight.py` vor jedem Transfer).
**Belegt (Lauf 47776109226):** Revisionen Original 849378c8, FP8 4d35041f, GGUF d41263c4 (alle Apache-2.0; GGUF-Repo ohne LICENSE-Datei, nur Tag). Modell auf dem meta-Gerät gebaut: 55.518.065.792 Parameter = `total` des GGUF-Kopfs; davon 32,21 Mrd. geroutete Experten, 20,48 Mrd. N-Gramm-Einbettungen. Q4_K_M 32,9 GB: passt in keine der beiden Klassen. 18 Tests grün, darunter exakte Parität des eigenen SharedGatedMoE und der Gated-Delta-Rule gegen den Originalcode in transformers 5.26.0.
**Berichtigt:** mein Safetensors-Budget (56,82 Mrd.) enthielt Sehturm und MTP (1,3 Mrd.); der Textteil hat 55,52 Mrd.
**Alternativen:** Vollmodell auf Kaggle laden (113 GB, kein Gewinn vor Tensor-Auswahl); Qwen3.5 als Basis (bleibt Kandidat, eigener Vergleich).
**Erwartung:** Rückgrat (ca. 5,7 GB bf16) plus 16 Experten je Schicht (ca. 4 GB) ergeben einen Schüler-Ausgangspunkt von rund 4 Mrd. Parametern; ob er nach Destillation trägt, zeigt nur ein Training. Auswahl der Experten nach Gewichtsnorm ist ein Platzhalter.
**Ergebnis:** offen.

## 07.12.2026 – Erster ladbarer Qwen4-Kandidat (c16, ohne PLE): Kette bewiesen, Sprachqualität nicht vorhanden
**Gemessen (Lauf 47778602005, GitHub-CPU-Läufer, bf16):** Abdeckung 33 von 33 Shards, alle 885 Rückgrat- und 80 Expertentensoren des Original-Index vorhanden; Namen, Formen und Datentypen stimmen exakt mit dem meta-Modell von transformers 5.26.0 überein (kein fehlender, kein zusätzlicher Tensor). 4.797.928.576 Parameter, 9,6 GB, vollständig ladbar (Ladezeit 2,6 s, RAM-Spitze 8,5 GB), Erzeugung 2,2 Token/s (CPU, bf16, 4 Kerne), erstes Token nach 1,3–3,3 s. Fund auf dem Weg: Schicht 0 hat gate_up und down in Shard 11/12, die Abdeckungsprüfung hat die Lücke gefunden, der Ingest verarbeitet benachbarte Shards jetzt gemeinsam.
**Nicht erreicht:** die Ausgaben sind Zeichenfolgen ohne einen deutschen Funktionswort-Treffer (vier von vier Prompts). Das war erwartet: 16 von 256 Experten (94 % entfernt, Auswahl nach Gewichtsnorm), PLE entfernt, nichts repariert. Aus dem Lauf folgt keine Aussage über die Qualität von Qwen4 oder einer besseren Auswahl; die belegten Grenzen aus der Literatur (arXiv 2612.01722: bis 12,5–16 % Entfernung ohne klaren Verlust, 25 % kostet 7–13 Punkte) liegen weit darunter.
**Entscheidung:** (1) Der Kandidat bleibt als Kettenbeleg und Ausgangspunkt der Reduktionsleiter (c128, c64, c32, c16, c8 mit demselben Ingest), nicht als Modell. (2) Nächster Hebel ist eine aktivierungsbasierte Auswahl (REAP: Router-Gewicht mal Expertenaktivierung) auf deutschen Kalibrierungstexten; sie braucht Aktivierungen aus einem schichtweise gestreamten Durchlauf des Originals (kein Gesamtmodell im Speicher): erst Machbarkeit auf dem GitHub-Läufer messen. (3) PLE-Ersatz und Destillation erst danach; ohne PLE und mit Reparatur wird verglichen, nicht behauptet. (4) Kontrolle vor jeder weiteren Behauptung: mittlere Verlustzahl auf deutschem Text gegen ln(248320)=12,4 als Obergrenze der Ahnungslosigkeit.
**Ergebnis:** offen (Messung der Verlustzahl und der c-Leiter steht aus).

## 07.12.2026 – Qwen4 wird primäres Basismodell beider Produktklassen (Entscheid des Nutzers)
**Entscheidung:** Vyvy AI 4GB (höchstens 4 GB, 8-GB-Rechner, mindestens 30 Token/s, Forschungsziel 150+) und Vyvy AI 8GB (höchstens 8 GB, 12–16 GB RAM, mindestens 30 Token/s, Ziel 100+) werden aus den vortrainierten Qwen4-Gewichten abgeleitet. Die Reihenfolge ist verbindlich: erst brauchbare deutsche Sprachfähigkeit (aktivierungsbasierte Expertenauswahl, PLE erhalten oder ersetzen, schichtweise Rekonstruktion, Destillation), danach 4, 3, 2, 1,58, möglichst 1 Bit. Der 4,80-Mrd.-Kandidat (16 Experten, ohne PLE) bleibt Negativreferenz; dieselbe aggressive Kürzung ohne Rekonstruktion wird nicht wiederholt.
**Alte Daten:** archiviert, nicht gelöscht (Antwort des Nutzers: „Archivieren, nicht löschen“): Stand `5e7bf0b` als Zweig `lokal/archiv-vor-qwen4-2026-12-07`. Trainingsdaten, Holdouts, Qwen2.5-Adapter, MicroMoE und T-301 bleiben; Qwen2.5 und Qwen3.5 sind Referenzen und mögliche Zwischenlehrer, nicht mehr die bevorzugte Produktbasis.
**Alternativen:** Repository neu anlegen (verworfen: unwiderruflich, widerspricht dem Erhalt von Holdouts und Messbelegen); Qwen4 unverändert als Produktbasis (verworfen: 32,9 GB bei 4 Bit, passt in keine Klasse). Rückfall bei Unwirtschaftlichkeit: Destillation in eine kleinere eigene Architektur.
**Erwartung/Ergebnis:** offen; der gestreamte Referenzpfad (`research/qwen4/stream_eval.py`) liefert als Erstes Verlust, Perplexität und Übereinstimmung des unveränderten Originals gegen alle Reduktionen auf deutschem Text.
