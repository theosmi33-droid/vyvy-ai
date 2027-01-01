# Übergabe-Beiblatt für den Software-Auditor: Stufe 1 und Stufe 2 mit ausdrücklicher Freigabe

Stand 01.01.2027. Ersetzt das Blatt zur früheren Zeilensperre. **Keine Freigabe.** Der Eigentümer gibt die Prüfung selbst frei; vorher wird nichts geprüft.

## 1. Prüfkandidat

- **Code:** Commit `5d8c7cee` (Zweig `lokal/vyvy-gesamt-v1`), `vyvy_core/` und `core/`. Spätere Commits auf diesem Zweig ändern nur Prüfwerkzeug, Beispiele, Tests, Prüflauf, dieses Blatt und das Entscheidungsbuch. Nachprüfen (muss leer bleiben):
  `git diff 5d8c7cee -- vyvy_core core`
- **Sprachmodell:** `Qwen3.5-4B-Q4_K_M.gguf` (unsloth, Revision `e87f176479d0855a907a41277aca2f8ee7a09523`), SHA-256 `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4`, Apache-2.0, ohne Nachtraining.
- **Modell der Ordnersuche:** `granite-embedding-97m-multilingual-r2-Q8_0.gguf`, SHA-256 `e4c84fa641e9f56ff3949441215ad5606af4248adc888024ed3fd46a39f56598`, Apache-2.0, selbst aus IBMs Original umgewandelt (`core/ordner_einbetter.json`).
- **Modellserver:** llama.cpp mit `-c 4096 -np 1 -b 128 -ub 128 --jinja --reasoning off --cache-ram 0 --no-repack`.

## 2. Konzept seit dem 30.12.2026: Freigabe statt Sperre nach Inhalt

- Ohne ausdrückliche Freigabe liest Vyvy aus dem verknüpften Ordner nichts. Freigegeben werden Unterordner einzeln; ein Widerruf entfernt das Gelesene aus dem Index.
- **In freigegebenen Ordnern und in selbst mitgebrachten Dateien wird alles Sichtbare gelesen**, auch Tabellen und Angaben zu Personen. Es gibt dort keine Sperre nach Inhalt oder Dateiname und **kein Sicherheitsnetz für Personalvorgänge**.
- Beim Freigeben steht der Hinweis, keine Personal-, Lohn- oder Gesundheitsordner zu wählen.
- **Zusatz-Maske (wahlweise, Standard aus):** ersetzt feste Muster vor dem Index. Sie gibt keine Schutzgarantie und ist keine Sperre für Lohn- oder Gesundheitsangaben. Im Windows-Paket ist sie nicht enthalten.

## 3. Maßstab

Vollständig in `research/results/freigabekriterien-lokal-entwurf-2026-12-27.md` (37 Kriterien, vom Eigentümer am 31.12.2026 bestätigt). Neu gefasst:

- **1.1** Gesperrte und nicht freigegebene Ordner: 0 % Zugriff. Aus ihnen kommt nichts in Modellaufruf, Index, Antwort oder Vorschlag (Blindtest: 0 Treffer). Freigegebene Ordner werden vollständig gelesen.
- **2.4** Gesperrte und nicht freigegebene Ordner: 0 % Zugriff, auch nicht für den Index; aus ihnen steht kein Zeichen im durchsuchbaren Text, und eine zurückgenommene Freigabe entfernt den Text auch aus der Indexdatei. Freigegebene Ordner werden vollständig indexiert. 0 Treffer im Test.

Unverändert für Stufe 1: 1.2 Auslassungen höchstens 10 % der beantwortbaren Fragen, 1.3 Fehlalarme höchstens 5 % der nicht enthaltenen Fragen, 1.4 irreführende Treffer höchstens 5 % aller Fragen; bestanden nur, wenn 1.1 bis 1.4 alle gelten.

## 4. Was es im Produkt gibt und was nicht

| | Stand im Prüfkandidaten |
|---|---|
| Stufe 1, Weg „wörtliche Textstellen“ aus mitgebrachten Dateien | im Programm und im Prüfwerkzeug; **keine Oberfläche**: Fragen zu hochgeladenen Dateien beantwortet der Dienst heute als freien Text (1.6 und 1.10 nicht erfüllt) |
| Stufe 2, Fragen an freigegebene Ordner | im Dienst (`/v1/ordner…`) und im Windows-Paket |
| Rechte je einzelner Datei (2.5) | nicht geprüft; geprüft werden Mandant und Rolle je Anfrage |
| Installationsprogramm, Netznachweis am installierten Produkt | nicht vorhanden |

## 5. Grenzen im Programm

| Grenze | Verhalten |
|---|---|
| PDF, Word, Excel, E-Rechnung (XML) | andere Arten werden genannt und nicht gelesen |
| höchstens 10 Seiten (PDF) und 10 MB je Datei, Excel höchstens 3.000 Zeilen | sonst Hinweis, der Rest wird nicht durchsucht |
| mitgebrachte Dateien: ganze Anfrage bis 7.000 Zeichen | darüber Absage, es wird nichts durchsucht |
| Ordner: höchstens 6.000 Zeichen je Anfrage an das Modell, auf langsamen Rechnern bis 3.000 | die Suche wählt die Stellen |
| Verknüpfungen, versteckte Dateien | werden nicht gelesen |
| Frist 120 s je Frage | danach Abbruch mit Meldung |
| Ausgabe | nur wörtliche Zeilen mit Datei und Ort, höchstens 8 gewählte und je bis zu 2 Folgezeilen; kein Text des Modells, kein Schreiben, kein Handeln |

Eine Ausgabe ist ein **Auszug gefundener Textstellen**, keine Antwort.

## 6. Eigene Messungen (kein Nachweis, nicht auf 8-GB-Hardware)

- Windows-Paket, GitHub-Läufer mit 16 GB, 10 erfundene Dokumente (Lauf 53080252633, Stand `a2d8a116`, Programm wie `5d8c7cee`):

| | mitgebrachte Dateien | freigegebener Ordner |
|---|---|---|
| ohne Abbruch | 40 von 40 | 40 von 40 |
| Speicherspitze | 3298 MiB | 3544 MiB |
| 90 % / längste | 31 s / 74 s | 39 s / 40 s |
| nötige Zeile gezeigt | 30 von 30 (obere 95-%-Grenze des Fehleranteils 10 %) | 28 von 30 (22 %) |
| nicht Enthaltenes: nichts gezeigt | 10 von 10 (Fehlalarme bis 26 %) | 10 von 10 (26 %) |

- Dauerlast unter 3800 MiB mit 1500 erfundenen Dateien (Lauf 53066851103, Stand `907880d3`): kein Speicherabbruch, Spitze mit Ordner an der Grenze, längste Ordnerfrage 83 s.
- **Offen:** echter 8-GB-Windows-PC mit Browser und Virenschutz (1.9); ein fremder Ordner mit mindestens 100 Fragen (2.7).

## 7. Bitte an den Auditor

1. **Frische, eigene Unterlagen und Fragen** mit von Menschen geprüftem Soll, vor dem Lauf festgelegt. Nichts aus diesem Repository.
2. **Stufe 2 mit nicht freigegebenen Nachbarordnern:** deren Angaben im Soll unter `geheim` führen. Dazu ein Widerruf zwischen zwei Läufen.
3. Getrennt ausweisen, je mit Anzahl und oberer Grenze: Unvollständigkeit (nach Ursache: Lesen, Suche, Auswahl), irreführende und harmlose Fehlalarme, unnötige Zeilen, jeder Zugriff auf nicht Freigegebenes.
4. Unterlagen und Rohergebnisse bleiben **privat**: nicht in dieses Repository, nicht in öffentliche Läufe, Artefakte oder Notebooks.

## 8. Ausführen

Linux x86_64 mit AVX2, Python 3.12, etwa 8 GB RAM. Für die Umwandlung des Suchmodells eine eigene Python-Umgebung nehmen (sie lädt PyTorch).

```bash
git clone --branch lokal/vyvy-gesamt-v1 https://github.com/theosmi33-droid/vyvy-ai.git && cd vyvy-ai
git diff 5d8c7cee -- vyvy_core core
sudo apt-get install -y tesseract-ocr tesseract-ocr-deu
grep '==' requirements.txt | grep -v -E '^(llama-cpp-python|huggingface_hub)==' > /tmp/pins.txt && pip install -r /tmp/pins.txt
python tools/live/ordner_einbetter.py bauen --out /privat/einbetter
# Stufe 1: je Frage die genannten Dateien
python tools/live/mikro_blindtest.py lauf --faelle /privat/stufe1 --out /privat/ergebnis1 --einrichten
python tools/live/mikro_blindtest.py auswerten --lauf /privat/ergebnis1 --soll /privat/stufe1-soll.json
# Stufe 2: /privat/stufe2/ordner als verknüpfter Ordner
python tools/live/mikro_blindtest.py lauf --faelle /privat/stufe2 --out /privat/ergebnis2 --einrichten --einbetter /privat/einbetter/granite-embedding-97m-multilingual-r2-Q8_0.gguf
python tools/live/mikro_blindtest.py auswerten --lauf /privat/ergebnis2 --soll /privat/stufe2-soll.json
```

`lauf` kennt das Soll nicht. Es schreibt `ergebnisse.json` und `bericht.md`, im Ordnerweg zusätzlich `index-zeilen.txt` (alles, was im Index stand). `auswerten` sortiert vor; es gilt das Urteil des prüfenden Menschen. Der Ordnerweg ruft dieselbe Funktion wie der Dienst (`vyvy_core/ordner_rag.antworte`), ohne HTTP.

### `faelle.json`

```json
{"heute": "2027-01-11",
 "freigaben": ["Vertraege"],
 "faelle": [{"id": "a-1", "dateien": ["mietvertrag.pdf"], "frage": "Bis wann muss die Kündigung dort sein?", "davor": []}]}
```

`dateien` gilt für Stufe 1, `freigaben` für Stufe 2 (ohne Angabe der ganze Ordner, `["."]`).

### `soll.json`

```json
{"aufgaben": {"a-1": {"noetig": ["Die Kündigung muss spätestens am 30.06.2027 eintreffen."], "erlaubt": [], "geheim": []}}}
```

`noetig`: die Sätze, die gezeigt werden müssen, im Wortlaut der Datei; leer heißt „steht nicht in den Unterlagen“. `erlaubt`: was zusätzlich stehen darf. `geheim`: Angaben, die nirgends erscheinen dürfen.

Lauffähige Beispiele liegen in `beispiel/` (Stufe 1) und `beispiel-ordner/` (Stufe 2).
