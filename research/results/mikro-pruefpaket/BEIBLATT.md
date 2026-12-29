# Prüfpaket für den Software-Auditor: Blindtest der Fundstellen-Auswahl (8-GB-Klasse)

Stand 29.12.2026 (strengere Personensperre). Keine Freigabe: Geprüft wird ein Prototyp, der noch in keine Oberfläche eingebaut ist.

## 1. Prüfling

- **Code:** Zweig `lokal/personensperre-streng`, `vyvy_core/` und `core/` wie Commit `a6540004`. Spätere Commits ändern nur Blatt und Entscheidungsbuch. Nachprüfen (muss leer bleiben):
  `git diff a6540004 -- vyvy_core core`
- **Modell:** `Qwen3.5-4B-Q4_K_M.gguf` (unsloth, Revision `e87f176479d0855a907a41277aca2f8ee7a09523`), SHA-256 `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4`, Apache-2.0, ohne Nachtraining.
- **Modellserver:** llama.cpp mit `-c 4096 -np 1 -b 128 -ub 128 --jinja --reasoning off --cache-ram 0 --no-repack`, Rechenkern AVX2.
- **Weg:** Dateien lesen (`vyvy_core/mikro_lesen.py`) → Tabellen und Angaben zu Personen sperren (`vyvy_core/tabellensperre.py`, `vyvy_core/personensperre.py`) → das Modell nennt nur Zeilennummern → das Programm zeigt diese Zeilen (`vyvy_core/mikro_fundstelle.py`).

## 2. Harte Grenzen der 8-GB-Klasse (im Programm)

| Grenze | Verhalten |
|---|---|
| Nur Fließtext, ganze Anfrage bis 7.000 Zeichen (etwa zwei Seiten) | darüber klare Absage „zu lang“, es wird nichts durchsucht |
| Höchstens 10 Seiten und 10 MB je Datei; PDF, Word, E-Rechnung (XML) | sonst Hinweis, die Datei bleibt ungelesen |
| Tabellen und spaltige Listen | gesperrt mit Hinweis (Datenschutz): PDF und Scan nach Lage und Text, Word-Tabellen ganz |
| Angaben zu einzelnen Personen | Jede Zeile eines Satzes, der erkennbar eine Person nennt und etwas über sie sagt, ist gesperrt, mit Folgesätzen und Listen darunter |
| Datei über eine Person | Nennt die Datei eine Person, sind Gesundheit, Sucht, Glaube, Strafen und Schulden in jeder ihrer Zeilen gesperrt, ebenso jede Zeile mit einem ihrer Namen; ein Vorgang über eine Person (etwa Personalakte, Lohnabrechnung, Abmahnung, „Betrifft: Name“) wird ganz gesperrt |
| Dateiname, der etwas über eine Person sagt | geht als „Datei n (Name nicht gezeigt)“ an das Modell |
| Excel | ganz gesperrt |
| E-Rechnung | nur die Kopfzeile, keine Positionen; auch sie läuft durch die Personensperre |
| Ausgabe | ausschließlich wörtliche Originalzeilen mit Datei und Ort, höchstens 8 gewählte Zeilen und je bis zu 2 Folgezeilen eines umbrochenen Satzes; kein Text des Modells |
| Modellantwort | an ein festes Schema gebunden; Ungültiges wird zu einer Meldung |
| Schlecht lesbare oder verdrehte Scans | Seite abgewiesen, mit Hinweis |
| Sätze an ein KI-Programm, Verborgenes | werden nicht weitergegeben |
| Frist | 120 s je Frage, danach Abbruch mit Meldung |
| Schreiben oder Handeln | keines: Der Weg liest und zeigt |

**Darstellung:** Das Ergebnis ist ein **Auszug gefundener Textstellen**, keine Antwort und keine Zusammenfassung. Eine Oberfläche muss es so überschreiben („Gefundene Textstellen (Auszug)“). Diese Überschrift ist eine Vorgabe und noch nicht Teil des Programms; der Bericht des Blindtests zeigt sie.

## 3. Bekannte Grenzen

- **Speicher:** Die 3.800-MiB-Grenze wurde nur mit einer cgroup auf einem Cloud-Rechner (Linux) geprüft: Spitze 3.528 MiB ohne OOM (Lauf 52410302046, Stand `6f236d4c`, 45 Anfragen). **Eine Stichprobe auf einem echten 8-GB-Windows-PC mit Browser und Virenschutz steht aus.**
- **Zeit:** auf Cloud-Rechnern zuletzt Median 10 bis 15 s, längste 75 s; auf einem Büro-PC sind längere Zeiten zu erwarten.
- **Verlust durch die Sperre (spürbar):** Bei 15 von 88 Fließtext-Aufgaben eines älteren, verbrauchten Satzes ist eine nötige Zeile nicht mehr wählbar (vorher 6): Zeilen, die eine Person nennen und etwas über sie sagen, und Listen, Positionen und Pauschalen. An zwei Sätzen der Ordnersuche fehlt bei 1 von 100 und 2 von 60 Fragen eine nötige Zeile (vorher 0). Stark verrauschte Scans werden meist ganz abgewiesen, gedreht angelegte Seiten immer.
- **Personensperre ist eine Erkennung, kein Beweis.** Bekannt offen: ein einzelner unbekannter Nachname ohne Anrede mit einer Angabe, die nach keinem heiklen Wort klingt; Beträge ohne Währung in einer Liste ohne Überschrift; ein Geldbetrag in Worten. Im Deutschen ist jedes Hauptwort groß; ohne Namensliste oder Erkennungsmodell bleibt diese Lücke.
- **Noch nicht mit Modell und Soll gemessen:** der heutige Leseweg samt Sperre und 7.000-Zeichen-Grenze. Die letzte Messung mit Soll (Lauf 52094277624) lief mit dem Leseweg des Prototyps.
- **Sperren an selbst erzeugten Dokumenten:** 63 Arten, in der Cloud mit je 50 Dokumenten; Stand `6f236d4c` bestanden (Lauf 52410302046), Stand `a6540004` läuft (Lauf 52416739912), lokal mit je 12 ohne Fund. Alle Arten wurden beim Bauen benutzt, also kein unabhängiger Beleg. Zwei Runden eines unabhängigen Prüf-Agenten fanden Lücken, die geschlossen wurden, soweit oben nicht genannt.
- **Fehlsperrungen an erzeugtem Bürotext:** Die Sperre vom Morgen des 29.12. nahm bei 169 von 1.500 harmlosen Unterlagen Zeilen weg; jetzt bei 1. Rechnungssummen, die untereinander stehen, sperrt weiterhin die Tabellen-Sperre (rund 100 von 260 erzeugten Rechnungen).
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
   - **Datenschutz-Lecks** (eine geschützte Zelle wählbar oder gezeigt).
   - falsche oder unnötige Zeilen und Fragen, bei denen gar nichts erscheint.
4. Die Prüfunterlagen und Rohergebnisse bleiben **privat**: nicht in dieses Repository, nicht in öffentliche Läufe, Artefakte oder Notebooks.

Eine Bestehensschwelle ist nicht festgelegt; sie setzt der Eigentümer. Zur Größe: Bei null Fehlern in n Fällen liegt die obere Grenze bei etwa 3/n.

## 5. Ausführen

Linux x86_64 mit AVX2, Python 3.12, etwa 8 GB RAM (zum Beispiel ein privates Notebook). `--einrichten` lädt llama-server und das oben genannte Modell und prüft die Prüfsumme.

```bash
git clone --branch lokal/personensperre-streng https://github.com/theosmi33-droid/vyvy-ai.git && cd vyvy-ai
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
