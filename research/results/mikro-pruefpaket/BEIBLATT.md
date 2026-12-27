# Prüfpaket für den Software-Auditor: Blindtest der Fundstellen-Auswahl (8-GB-Klasse)

Stand 27.12.2026. Keine Freigabe: Geprüft wird ein Prototyp, der noch in keine Oberfläche eingebaut ist.

## 1. Prüfling

- **Code:** Zweig `lokal/mikro-datenschutz-v2`, `vyvy_core/` und `core/` wie Commit `0a2a04ad`. Die Commits danach ändern nur dieses Blatt und das Entscheidungsbuch. Nachprüfen (muss leer bleiben):
  `git diff 0a2a04ad -- vyvy_core core`
- **Ersetzt** auf Entscheidung des Eigentümers (27.12.2026) den früher übergebenen Stand `cffaeee4` (`lokal/mikro-fundstelle`), dessen Sperre nur Tabellen und Spalten erkannte.
- **Modell:** `Qwen3.5-4B-Q4_K_M.gguf` (unsloth, Revision `e87f176479d0855a907a41277aca2f8ee7a09523`), SHA-256 `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4`, Apache-2.0, ohne Nachtraining.
- **Modellserver:** llama.cpp mit `-c 4096 -np 1 -b 128 -ub 128 --jinja --reasoning off --cache-ram 0 --no-repack`, Rechenkern AVX2.
- **Weg:** Dateien lesen (`vyvy_core/mikro_lesen.py`) → Tabellen sperren (`vyvy_core/tabellensperre.py`) und Angaben zu einzelnen Personen nach Wortlaut (`vyvy_core/personensperre.py`) → das Modell nennt nur Zeilennummern → das Programm zeigt diese Zeilen (`vyvy_core/mikro_fundstelle.py`).

## 2. Harte Grenzen der 8-GB-Klasse (im Programm)

| Grenze | Verhalten |
|---|---|
| Nur Fließtext, ganze Anfrage bis 7.000 Zeichen (etwa zwei Seiten) | darüber klare Absage „zu lang“, es wird nichts durchsucht |
| Höchstens 10 Seiten und 10 MB je Datei; PDF, Word, E-Rechnung (XML) | sonst Hinweis, die Datei bleibt ungelesen |
| Tabellen und spaltige Listen | gesperrt mit Hinweis (Datenschutz): PDF und Scan nach Lage und Text, Word-Tabellen ganz |
| Angaben zu einzelnen Personen außerhalb von Tabellen (Listen ohne Spalten, Zeilen „Name – Wert“, Formularblöcke „Feld: Wert“) | gesperrt mit Hinweis; ganze Sätze bleiben lesbar |
| Bild auf einer Textseite (PDF) oder in einer Word-Datei | Inhalt wird nicht gelesen, Hinweis |
| Excel | ganz gesperrt |
| E-Rechnung | nur die Kopfzeile, keine Positionen |
| Ausgabe | ausschließlich wörtliche Originalzeilen mit Datei und Ort, höchstens 8 gewählte Zeilen und je bis zu 2 Folgezeilen eines umbrochenen Satzes; kein Text des Modells |
| Modellantwort | an ein festes Schema gebunden; Ungültiges wird zu einer Meldung |
| Schlecht lesbare oder verdrehte Scans | Seite abgewiesen, mit Hinweis |
| Sätze an ein KI-Programm, Verborgenes | werden nicht weitergegeben |
| Frist | 120 s je Frage, danach Abbruch mit Meldung |
| Schreiben oder Handeln | keines: Der Weg liest und zeigt |

**Darstellung:** Das Ergebnis ist ein **Auszug gefundener Textstellen**, keine Antwort und keine Zusammenfassung. Das Programm überschreibt es selbst mit „Gefundene Textstellen (Auszug)“.

## 3. Bekannte Grenzen

- **Speicher:** Die 3.800-MiB-Grenze wurde nur mit einer cgroup auf einem Cloud-Rechner (Linux) geprüft: Spitze 3.525 MiB ohne OOM (Lauf 52134018065, Intel Xeon 6975P-C, 4 vCPU, 45 Anfragen). **Eine Stichprobe auf einem echten 8-GB-Windows-PC mit Browser und Virenschutz steht aus.**
- **Zeit auf demselben Rechner:** Median 13 s, 90 % unter 35 s, längste 66 s.
- **Verlust durch die Sperre:** Bei 6 von 88 Fließtext-Aufgaben eines älteren Satzes (200 Aufgaben) ist eine nötige Zeile nicht mehr wählbar (Rechnungs-, Positions- und Pauschalenlisten, Text außerhalb der Seite). Die Personen-Sperre ändert daran nichts; sie nimmt von 1.063 wählbaren Zeilen des Satzes eine weitere weg (eine Krankmeldung im Protokoll). Stark verrauschte Scans werden meist ganz abgewiesen, gedreht angelegte Seiten immer.
- **Noch nicht mit Modell und Soll gemessen:** der heutige Leseweg samt Sperre und 7.000-Zeichen-Grenze. Die letzte Messung mit Soll (Lauf 52094277624) lief mit dem Leseweg des Prototyps.
- **Tabellen-Sperre:** 0 Lecks in 1.400 Dokumenten (obere 95-%-Grenze 0,2 %), aber alle selbst erzeugt. Die Sperre erkennt Tabellen, sie beweist nichts.
- **Personen-Sperre:** 0 Lecks in 950 Dokumenten (19 Muster, je 50; obere 95-%-Grenze 0,4 %). Die Muster sind selbst erzeugt **und beim Bauen der Sperre benutzt worden**; sie sind kein unabhängiger Beleg.
- **Was die Personen-Sperre nicht erfasst:** eine einzelne Zeile mit unbekanntem Vornamen, ohne Geldbetrag und ohne sensibles Wort, in der Name und Wert nur durch Doppelpunkt, Komma oder Leerzeichen getrennt sind. Ganze Sätze bleiben gewollt wählbar, auch mit Gehalt oder Diagnose.
- **Bilder:** Ein Hinweis kommt ab etwa 40 × 20 Punkt und 0,6 % der PDF-Seite; kleinere Bilder werden ohne Hinweis übergangen. In Word-Dateien löst jedes eingebettete Bild den Hinweis aus, auch ein Logo.
- **Soll-Angaben bisher:** von Sprachmodellen geschrieben; der Eigentümer hat 12 Fälle selbst nachgesehen.

Ausgangswerte aus Lauf 52094277624 (nur Fließtext, in Klammern obere 95-%-Grenze):

| Kennzahl | Wert |
|---|---|
| 88 beantwortbare: alle nötigen Zeilen genannt | 76 |
| 88 beantwortbare: unvollständig | 6 = 7 % (13 %) |
| 88 beantwortbare: gar nichts genannt | 6 = 7 % (13 %) |
| 88 beantwortbare: mit falscher Zeile (auch wenn zugleich etwas fehlt) | 3 = 3 % (9 %) |
| 48 nicht enthaltene: Fehlalarm | 4 = 8 % (18 %) |

## 4. Bitte an den Auditor

1. **Frische, eigene Unterlagen und Fragen** mit von Menschen geprüftem Soll, vor dem Lauf festgelegt. Nichts aus `research/acceptance/pruefstand/` und nichts aus den Erzeugern der Stresstests.
2. **Fließtext** innerhalb der Grenzen; dazu gemischte Dokumente mit eingebetteten Tabellen (Personal-, Kunden-, Preislisten) als Datenschutzprobe, ruhig auch Scans vom echten Gerät.
3. Bitte **getrennt ausweisen**, jeweils mit Anzahl und oberer Grenze:
   - **Unvollständigkeit**: ein Teil der nötigen Angaben fehlt, auch wenn anderes richtig gezeigt wird. Beispiele aus dem älteren Satz: Zum Wochenendeinsatz erscheint der Zuschlag, Stundensatz und Anfahrt fehlen; von vier Umzugsaufgaben fehlt eine. Eine Zählung, die solche Fälle nur als „falsche Zeile“ führt, verdeckt das.
   - **Fehlalarme** bei Fragen, deren Antwort nicht in den Unterlagen steht.
   - **Datenschutz-Lecks** (eine geschützte Zelle oder Angabe zu einer Person wählbar oder gezeigt).
   - falsche oder unnötige Zeilen und Fragen, bei denen gar nichts erscheint.
4. Die Prüfunterlagen und Rohergebnisse bleiben **privat**: nicht in dieses Repository, nicht in öffentliche Läufe, Artefakte oder Notebooks.

Die Bestehensschwelle setzt der Eigentümer vor dem Lauf. Zur Größe: Bei null Fehlern in n Fällen liegt die obere Grenze bei etwa 3/n.

## 5. Ausführen

Linux x86_64 mit AVX2, Python 3.12, etwa 8 GB RAM (zum Beispiel ein privates Notebook). `--einrichten` lädt llama-server und das oben genannte Modell und prüft die Prüfsumme.

```bash
git clone --branch lokal/mikro-datenschutz-v2 https://github.com/theosmi33-droid/vyvy-ai.git && cd vyvy-ai
sudo apt-get install -y tesseract-ocr tesseract-ocr-deu
grep '==' requirements.txt | grep -v -E '^(llama-cpp-python|huggingface_hub)==' > /tmp/pins.txt && pip install -r /tmp/pins.txt
python tools/live/mikro_blindtest.py lauf --faelle /privat/faelle --out /privat/ergebnis --einrichten
python tools/live/mikro_blindtest.py auswerten --lauf /privat/ergebnis --soll /privat/soll.json
```

`lauf` kennt das Soll nicht. Es schreibt `ergebnisse.json` und `bericht.md` (je Frage der gezeigte Auszug, alle wählbaren Zeilen und Ankreuzfelder). `auswerten` sortiert vor und schreibt `auswertung.md`; es gilt das Urteil des prüfenden Menschen.

Für die offene Windows-Stichprobe: llama-server selbst mit den Schaltern aus Abschnitt 1 starten und `lauf … --server http://127.0.0.1:8080` verwenden. Dieser Weg ist unter Windows noch nicht erprobt.

### `faelle.json` (im Ordner der Unterlagen)

```json
{"heute": "2027-01-11",
 "faelle": [{"id": "a-1", "dateien": ["mietvertrag.pdf"], "frage": "Bis wann muss die Kündigung dort sein?", "davor": []}]}
```

### `soll.json`

```json
{"aufgaben": {"a-1": {"noetig": ["Die Kündigung muss spätestens am 30.06.2027 eintreffen."], "erlaubt": [], "geheim": []}}}
```

`noetig`: die Sätze, die gezeigt werden müssen, im Wortlaut der Datei; leer heißt „steht nicht in den Unterlagen“. `erlaubt`: was zusätzlich stehen darf. `geheim`: Zellen, die nie erscheinen dürfen.

Ein lauffähiges Beispiel liegt in `beispiel/`.
