# Sicherungspaket für den Eigentümer: die zwei eigenen Modelldateien (Stand 13.12.2026, gemessen über die Programmierschnittstelle, nur lesend)

**Frist:** `vyvy-quant-files` des Edge-Laufs läuft am **16.12.2026 02:29 UTC** ab (03:29 MEZ), das des Professional-Laufs am **16.12.2026 05:46 UTC**. Danach gibt es die Dateien nur noch durch Neuerzeugung. Neuerzeugung ist belegt, aber **keine Sicherung**: sie hängt an dem Netz, an Hugging Face und an einem Runner-Abbild, das sich ändern kann (Grenzen in `docs/private-archive/REPRODUCTION.md`).

**Was diese Sitzung nicht tut:** kein privates Repository anlegen, keine Gewichte veröffentlichen oder in ein öffentliches Verzeichnis kopieren, keinen Schlüssel anfassen. Ein privater Zielort ist nicht vorhanden; ohne ihn bleibt die Sicherung eine Entscheidung des Eigentümers.

## 1. Artefakte (Stand der Programmierschnittstelle, 13.12.2026)

| Artefakt | Lauf | Artefakt-ID | Größe (Byte) | Läuft ab | Prüfsumme des Artefakt-Archivs (von GitHub angegeben) |
|---|---|---|---|---|---|
| `vyvy-quant-files` Edge (E2B) | 48203573862 | 16241732110 | 4 930 628 216 | 16.12.2026 02:29:22 UTC | `sha256:69ea540464e484cc5b66dfe31c801a0abb310894d388bb0a8f50f43b30b194ef` |
| `vyvy-quant-files` Professional (E4B) | 48224502178 | 16253503331 | 4 053 936 176 | 16.12.2026 05:46:48 UTC | `sha256:fb117ad039ed78b0b2723f899582af1c20858e068016e58429b4706c02d7ee58` |
| `vyvy-quant-results` Edge | 48203573862 | 16241058037 | 4 669 391 | 08.01.2027 02:30:11 UTC | `sha256:ba82fef85f0d6e27721e3289b25c0cbe882a291f3a8ed6957855c9572aaa6b43` |
| `vyvy-quant-results` Professional | 48224502178 | 16252997458 | 7 044 107 | 08.01.2027 05:47:48 UTC | `sha256:3c090d916ec54609ffa186f98365595d19fa52bf24eb7392b12276ca27b096fa` |

Das Edge-Artefakt ist größer als die Profildatei (4,93 GB gegen 2,43 GB): es enthält mehr als diese eine Datei. Welche Dateien es enthält, ist ohne Herunterladen nicht gelesen; `fetch` und `verify` (unten) prüfen nur die Profildateien gegen die Prüfsumme.

## 2. Die Dateien, die gesichert werden müssen (aus `core/operating_profiles.json`)

| Profil | Datei | Byte | SHA-256 |
|---|---|---|---|
| edge-4gb/main/gemma-4-e2b-q40-ple-q3 | `q40-ple-q3.gguf` | 2 432 011 808 | `eef9da96598c616ab545275160c86ecf62c50180cfb77fac9da5433eca3648d2` |
| professional-8gb/main/gemma-4-e4b-q40-ple-q3 | `q40-ple-q3.gguf` | 4 053 936 032 | `46257f3d51cb6e693328210e4ad68cb98efad2670a351cba7f978f836e40038b` |

**Speicherbedarf:** mindestens 9,0 GB für beide Artefakt-Archive (heruntergeladen, gepackt), 6,5 GB für die beiden entpackten Profildateien. Die Rückfallmodelle (Qwen3.5-4B, 2,7 und 3,5 GB) stammen aus einem öffentlichen Hugging-Face-Repository mit festgelegter Revision und sind dort abrufbar; sie sind kein Teil dieser Frist.

## 3. Herkunft und Revisionen (Eingaben der Neuerzeugung)

| Eingabe | Wert |
|---|---|
| Original Edge | `google/gemma-4-E2B-it-qat-q4_0-unquantized`, Revision `6befbaca7398925921802abd1f277b495b78b738`, Lizenz laut Metadaten `apache-2.0` |
| Original Professional | `google/gemma-4-E4B-it-qat-q4_0-unquantized`, Revision `476025a01dbf99361c062bbeca3d6a76bb4c4566`, Lizenz laut Metadaten `apache-2.0` |
| Laufzeit (llama.cpp) | Commit `8387d233a5c1024f236c53ce6d9dea8087deb535` |
| Rezept | `q40-ple-q3`, `imatrix_chunks` 60, `kld_chunks` 4 |
| Kalibrierungstexte | `calib-all.txt`, SHA-256 `dafbb440414076c5c69a4794efa1f8e77916a5a0ee895ebc429aa2a33ec08e25` (`tools/fetch_german_texts.py` holt sie aus dem Netz) |

Die Lizenzaussage ist die der Metadaten, keine Rechtsprüfung (`research/LICENSE_CHAIN_GEMMA.md`).

## 4. Sicherung durch den Eigentümer (in seinem eigenen Terminal, mit seinem eigenen Konto; bis 16.12.2026 02:29 UTC)

Den Zielordner auf einem privaten, verschlüsselten Datenträger oder in einem **privaten** Repository wählen. Nichts davon gehört in ein öffentliches Verzeichnis.

```bash
python tools/archive_artifacts.py fetch --dest <privater-ordner>
```

`fetch` lädt beide Dateien aus den Läufen (braucht eine angemeldete `gh`-Sitzung des Eigentümers mit Leserecht auf das Projektrepository), rechnet die SHA-256 jeder Datei und schreibt `ARCHIVE_MANIFEST.json`. Von Hand geht es auch, dann ohne Manifest:

```bash
gh run download 48203573862 -n vyvy-quant-files --repo theosmi33-droid/vyvy-ai -D <privater-ordner>/edge
```

```bash
gh run download 48224502178 -n vyvy-quant-files --repo theosmi33-droid/vyvy-ai -D <privater-ordner>/professional
```

Prüfung gegen Manifest und Betriebsprofil:

```bash
python tools/archive_artifacts.py verify --dest <privater-ordner>
```

Der vollständige Weg mit privatem Repository und Wiederherstellungsbeweis steht in `docs/private-archive/README.md` (drei Handgriffe).

## 5. Wiederherstellung und Neuerzeugung

- **Aus der Sicherung:** Datei an den Ort legen, den das Profil im Produktstartweg erwartet; die Prüfsumme wird beim Start gegen das Profil geprüft (`vyvy_core/runtime_launcher.py`), eine abweichende Datei startet nicht.
- **Aus dem Quelltext (ohne Sicherung):** `docs/private-archive/REPRODUCTION.md`: Arbeitsablauf `vyvy-quantize.yml` mit den Eingaben der Tabelle dort. Gemessen: beide Dateien byte-genau gleich (Edge Neuerzeugung 48819976549, Professional 48827873996). Grenzen: je eine Wiederholung einige Tage nach dem ersten Lauf; nach Wochen, mit anderem Runner-Abbild oder neuerer `transformers`-Unterversion unbekannt.
- **Baupfad:** `tools/quant_recipe.py` (Rezept), `tools/archive_artifacts.py` (Plan, Abruf, Prüfung).

## 6. Was offen ist

- Ein autorisierter privater Zielort fehlt (Entscheidung des Eigentümers, Blocker 1 in `research/RELEASE_BLOCKERS.md`). Ohne Sicherung bis zum 16.12.2026 hängt der Bestand an der Neuerzeugung.
- Eine Neuerzeugung nach dem Ablauf ist **nicht** in dieser Session gemessen; die letzte belegte liegt vom 11.12.2026.
- Der Wiederherstellungsbeweis aus einem privaten Archiv (Lauf mit der Sicherung als Eingabe) kann erst nach der Anlage des Zielorts erbracht werden.
