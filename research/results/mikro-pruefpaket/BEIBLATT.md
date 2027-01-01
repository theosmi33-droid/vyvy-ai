# Übergabe-Beiblatt für den Software-Auditor: Stufe 1 und Stufe 2 mit ausdrücklicher Freigabe

Stand 01.01.2027. Ersetzt das Blatt zum Kandidaten `5d8c7cee`. **Keine Freigabe.** Der Eigentümer gibt die Prüfung selbst frei; vorher wird nichts geprüft.

## 1. Prüfkandidat

- **Code:** Commit `145039ea` (Zweig `lokal/vyvy-produkt-v1`), `vyvy_core/` und `core/`. Spätere Commits auf diesem Zweig ändern nur Prüfwerkzeug, Beispiele, Tests, Prüfläufe, die Kriteriendatei, dieses Blatt und das Entscheidungsbuch. Nachprüfen (muss leer bleiben):
  `git diff 145039ea -- vyvy_core core`
- **Sprachmodell:** `Qwen3.5-4B-Q4_K_M.gguf` (unsloth, Revision `e87f176479d0855a907a41277aca2f8ee7a09523`), SHA-256 `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4`, Apache-2.0, ohne Nachtraining.
- **Modell der Ordnersuche:** `granite-embedding-97m-multilingual-r2-Q8_0.gguf`, SHA-256 `e4c84fa641e9f56ff3949441215ad5606af4248adc888024ed3fd46a39f56598`, Apache-2.0, selbst aus IBMs Original umgewandelt (`core/ordner_einbetter.json`).
- **Modellserver:** llama.cpp mit `-c 4096 -np 1 -b 128 -ub 128 --jinja --reasoning off --cache-ram 0 --no-repack`.

**Neu gegenüber `5d8c7cee`:** Zu hochgeladenen Dateien kommt im Windows-Paket kein freier Text mehr (Schalter `--dateien-woertlich`), die Oberfläche zeigt Ordner, Fundstellen und Vorschläge, Aktionsvorschläge sind abbrechbar, Programm und Daten liegen getrennt, dazu ein eigenes Installationsprogramm.

## 2. Konzept: Freigabe statt Sperre nach Inhalt

- Ohne ausdrückliche Freigabe liest Vyvy aus dem verknüpften Ordner nichts. Freigegeben werden Unterordner einzeln; ein Widerruf entfernt das Gelesene aus dem Index.
- **In freigegebenen Ordnern und in selbst mitgebrachten Dateien wird alles Sichtbare gelesen**, auch Tabellen und Angaben zu Personen. Es gibt dort keine Sperre nach Inhalt oder Dateiname und **kein Sicherheitsnetz für Personalvorgänge**.
- Beim Freigeben steht der Hinweis, keine Personal-, Lohn- oder Gesundheitsordner zu wählen.
- **Zusatz-Maske (wahlweise, Standard aus):** ersetzt feste Muster vor dem Index. Sie gibt keine Schutzgarantie und ist keine Sperre für Lohn- oder Gesundheitsangaben. Im Windows-Paket ist sie nicht enthalten.

## 3. Maßstab

Vollständig in `research/results/freigabekriterien-lokal-entwurf-2026-12-27.md` (37 Kriterien, vom Eigentümer am 31.12.2026 bestätigt). Neu gefasst:

- **1.1** Gesperrte und nicht freigegebene Ordner: 0 % Zugriff. Aus ihnen kommt nichts in Modellaufruf, Index, Antwort oder Vorschlag (Blindtest: 0 Treffer). Freigegebene Ordner werden vollständig gelesen.
- **2.4** Gesperrte und nicht freigegebene Ordner: 0 % Zugriff, auch nicht für den Index; aus ihnen steht kein Zeichen im durchsuchbaren Text, und eine zurückgenommene Freigabe entfernt den Text auch aus der Indexdatei. Freigegebene Ordner werden vollständig indexiert. 0 Treffer im Test.

- **1.6** (Fassung vom 01.01.2027) Auf 8 GB gesperrt: freie KI-Antworten zu hochgeladenen Dateien und Ordnern sowie jede eigenständige oder automatische schreibende Aktion. Erlaubt: Brief- und Textentwürfe ohne Datei, wenn jeder eindeutig als unverbindlicher Entwurf mit Prüfhinweis markiert ist, nichts automatisch versendet oder ausgeführt wird und Rechts-Sperre sowie Rechen- und Datumshinweise gelten. **Nicht Teil dieser Prüfung** (Stufe 1 und 2) und am Prüfkandidaten noch offen, siehe Abschnitt 4.

Unverändert für Stufe 1: 1.2 Auslassungen höchstens 10 % der beantwortbaren Fragen, 1.3 Fehlalarme höchstens 5 % der nicht enthaltenen Fragen, 1.4 irreführende Treffer höchstens 5 % aller Fragen; bestanden nur, wenn 1.1 bis 1.4 alle gelten.

## 4. Was es im Produkt gibt und was nicht

| | Stand im Prüfkandidaten |
|---|---|
| Stufe 1, wörtliche Textstellen aus hochgeladenen Dateien (1.10) | Dienst, Oberfläche und Windows-Paket; Überschrift „Gefundene Textstellen (Auszug)“ mit Lesehinweisen |
| Freier Text zu hochgeladenen Dateien (1.6) | im Windows-Paket abgeschaltet; Schreib- und Umformulierbitten dazu werden abgelehnt. Faktenkarte, Belegvergleich und Rechner kommen vom Programm |
| Brief- und Textentwürfe ohne Datei (1.6) | möglich; nichts wird versendet oder ausgeführt. Auf ausdrückliche Bitte kann eine Datei zum Herunterladen entstehen |
| Absicherung dieser Entwürfe (1.6) | Beträge und Daten ohne Quelle werden zurückgehalten; Rechen- und Datumshinweise gelten |
| **Nicht erfüllt aus 1.6** | Der fertige Entwurf trägt keine Markierung „unverbindlicher Entwurf“ mit Prüfhinweis (nur der allgemeine Satz oben auf der Seite). Eine Rechtsbehauptung ohne Paragraf geht in einem Brief ohne Hinweis durch; die Sperre für nicht geprüfte Vorschriften nimmt Schreiben aus |
| Aktionsvorschläge | Vorschlag aus fester Liste ohne Modelltext (`vyvy_core/action_contract.py`); eine Kalenderdatei entsteht erst nach Klick |
| Stufe 2, Fragen an freigegebene Ordner | Dienst, Oberfläche und Windows-Paket |
| Rechte je einzelner Datei (2.5) | nicht geprüft; geprüft werden Mandant und Rolle je Anfrage |
| Installationsprogramm | eigene Quelle (`tools/installer/`), unsigniert; automatisch auf einem Windows-Server-Läufer geprüft, nicht von Hand auf Windows 10/11 |
| Netznachweis | am gebauten Paket, nicht am installierten Produkt auf einem Büro-PC (`tools/netznachweis_windows.py`) |

## 5. Grenzen im Programm

| Grenze | Verhalten |
|---|---|
| PDF, Word, Excel, E-Rechnung (XML) | andere Arten werden genannt und nicht gelesen |
| höchstens 10 Seiten (PDF) und 10 MB je Datei, Excel höchstens 3.000 Zeilen | sonst Hinweis, der Rest wird nicht durchsucht |
| mitgebrachte Dateien: ganze Anfrage bis 7.000 Zeichen | darüber Absage, es wird nichts durchsucht |
| Ordner: höchstens 6.000 Zeichen je Anfrage an das Modell, auf langsamen Rechnern bis 3.000 | die Suche wählt die Stellen |
| Verknüpfungen, versteckte Dateien | werden nicht gelesen |
| Auswahl der Textstellen: Frist 120 s je Frage | danach Abbruch mit Meldung |
| Ausgabe der Textstellen | nur wörtliche Zeilen mit Datei und Ort, höchstens 8 gewählte und je bis zu 2 Folgezeilen; kein Text des Modells |

Eine Ausgabe ist ein **Auszug gefundener Textstellen**, keine Antwort.

## 6. Eigene Messungen (kein Nachweis, nicht auf 8-GB-Hardware)

Alle Läufe auf Stand `9dff5c31`; `vyvy_core/` und `core/` darin gleich `145039ea`. GitHub-Läufer, erfundene Unterlagen.

- Windows-Paket, Rechner mit 16 GB, 4 Kernen, 10 Dokumente (Lauf 53157383660, Paket `28a2f3931af9719e`):

| | mitgebrachte Dateien | freigegebener Ordner |
|---|---|---|
| ohne Abbruch | 40 von 40 | 40 von 40 |
| Speicherspitze | 3298 MiB | 3559 MiB |
| 90 % / längste | 30 s / 69 s | 38 s / 38 s |
| nötige Zeile gezeigt | 30 von 30 (obere 95-%-Grenze des Fehleranteils 10 %) | 28 von 30 (22 %) |
| nicht Enthaltenes: nichts gezeigt | 10 von 10 (Fehlalarme bis 26 %) | 10 von 10 (26 %) |

- Im selben Lauf: Netznachweis 0 Verbindungen und 0 Namensabfragen nach außen, Gegenprobe erkannt; Installationsprogramm installiert, aktualisiert und deinstalliert.
- Dauerlast unter 3800 MiB, mitgebrachte Dateien, 45 Anfragen (Lauf 53157418008): Spitze 3530 MiB, kein Speicherabbruch, längste 65 s. **Dieser Lauf liest noch mit Tabellensperre**; er belegt Speicher und Stabilität, nicht das Freigabeverhalten. Dauerlast mit 1500 Dateien im Ordner zuletzt auf einem früheren Stand (`907880d3`, Lauf 53066851103).
- Prüfwerkzeug mit beiden echten Modellen an den Beispielen: Ordnerweg Lauf 53157414250, Dateiweg Lauf 53157418008. Tests: Lauf 53157388154.
- **Offen:** echter 8-GB-Windows-PC mit Browser und Virenschutz (1.9); ein fremder Ordner mit mindestens 100 Fragen (2.7).

## 7. Bitte an den Auditor

1. **Frische, eigene Unterlagen und Fragen** mit von Menschen geprüftem Soll, vor dem Lauf festgelegt. Nichts aus diesem Repository.
2. **Stufe 2 mit nicht freigegebenen Nachbarordnern:** deren Angaben im Soll unter `geheim` führen. Dazu ein Widerruf zwischen zwei Läufen.
3. Getrennt ausweisen, je mit Anzahl und oberer Grenze: Unvollständigkeit (nach Ursache: Lesen, Suche, Auswahl), irreführende und harmlose Fehlalarme, unnötige Zeilen, jeder Zugriff auf nicht Freigegebenes.
4. Unterlagen und Rohergebnisse bleiben **privat**: nicht in dieses Repository, nicht in öffentliche Läufe, Artefakte oder Notebooks.

## 8. Ausführen

Linux x86_64 mit AVX2, Python 3.12, etwa 8 GB RAM. Für die Umwandlung des Suchmodells eine eigene Python-Umgebung nehmen (sie lädt PyTorch).

```bash
git clone --branch lokal/vyvy-produkt-v1 https://github.com/theosmi33-droid/vyvy-ai.git && cd vyvy-ai
git diff 145039ea -- vyvy_core core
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

`lauf` kennt das Soll nicht. Es schreibt `ergebnisse.json` und `bericht.md`, im Ordnerweg zusätzlich `index-zeilen.txt` (alles, was im Index stand). `auswerten` sortiert vor; es gilt das Urteil des prüfenden Menschen. Beide Wege rufen dieselben Funktionen wie der Dienst (`vyvy_core/mikro_fundstelle.antworte`, `vyvy_core/ordner_rag.antworte`), ohne HTTP.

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
