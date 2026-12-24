# Praxistest: eine Woche mit 3 bis 5 Büroleuten

Geprüft wird, ob Vyvy im Büroalltag hilft: Fragen zu Dateien, Belege prüfen, Briefe und E-Mails schreiben. Rechtsfragen beantwortet Vyvy nur mit amtlicher Quelle, sonst lehnt es ab. Es ist ein Test des Programms, nicht der Personen, und keine Freigabe.

## Regeln
- Nur erfundene Unterlagen. Keine echten Namen, Adressen, Beträge oder Dokumente von Kunden oder Beschäftigten, auch nicht zum Ausprobieren.
- Es wird nichts wirklich verschickt. „So verschickt“ heißt: Ich hätte es so abgeschickt.
- Während der Woche wird am Programm nichts geändert. Alle arbeiten mit demselben Stand.

## Rechner
16 GB Arbeitsspeicher, 4 Kerne oder mehr, 25 GB freier Platz, Internet nur für die Einrichtung.
- **Linux (empfohlen):** Docker Engine 28 oder neuer. So ist Vyvy gemessen, allerdings auf gemieteten Rechnern, nicht auf einem Büro-PC.
- **Windows:** Docker Desktop, dazu in `%UserProfile%\.wslconfig` die Zeilen `[wsl2]` und `memory=12GB`, danach `wsl --shutdown`. Für Windows bleiben 4 GB; andere große Programme schließen. Auf einem echten PC noch nicht gemessen.

## Einrichten und starten (Testleitung)
1. Diesen Stand des Repositorys als ZIP laden und entpacken, den Ordner `tools/service` öffnen.
2. Windows: Doppelklick auf `praxistest.cmd`. Linux: `bash praxistest.sh`.
3. Beim ersten Mal baut der Rechner das Programm und lädt das Modell (7,5 GB). Dafür einen Vormittag einplanen und den Ruhezustand ausschalten. Danach öffnet sich die Seite von selbst.
4. Vyvy nach dem ersten Start mindestens 20 Minuten in Ruhe lassen: Es bereitet Anweisungen vor, danach sind Antworten deutlich schneller.

Oben auf der Seite muss „Praxistest“ stehen, sonst wird nichts festgehalten. Alle Personen arbeiten nacheinander an diesem Rechner. Der Zugriff von anderen Rechnern (Büro-Box, README) ist unverschlüsselt und braucht einen Schlüssel.

## In der Woche
- Jede Person etwa 5 Aufgaben am Tag, so formuliert wie im eigenen Alltag. Für jede Aufgabe „Neues Gespräch“.
- Nach jeder Antwort einen der drei Knöpfe wählen und bei „Hätte ich so nicht verschickt“ kurz den Grund nennen.
- Dauert es zu lange, einfach abbrechen. Auch das ist ein Ergebnis.
- Beträge, Daten und Namen vor dem Urteil mit der Unterlage vergleichen.

## Was festgehalten wird
Von selbst: Uhrzeit, Dauer, Wartezeit, Zahl der Dateien, Ausgang (beantwortet, abgebrochen, Seite geschlossen, Fehler) und ob eine Stelle als ungeprüft markiert war. Erst mit dem Urteil: Aufgabe, mitgeschickter Text, Antwort und Grund. Keine Namen der Testpersonen, keine Dateien. Alles bleibt auf dem Rechner.

## Auswerten (Testleitung)
`praxistest.cmd auswerten` oder `bash praxistest.sh auswerten` schreibt `praxistest-auswertung.md`. Danach alle Antworten mit „So verschickt“ gegen die Lösungen lesen: Eine falsche Antwort, die niemand bemerkt hat, wiegt am schwersten.

Vorher festgelegt, bestanden bei:
- kein falscher Geldbetrag in einem Schreiben, das jemand so verschickt hätte,
- höchstens 5 % der Antworten falsch ohne Hinweis,
- mindestens 75 % „So verschickt“ oder „Nach Änderung verschickt“,
- die Hälfte der Antworten in höchstens 60 Sekunden.

## Beenden und löschen
`praxistest.cmd beenden` oder `bash praxistest.sh beenden`. Das Protokoll löscht `docker volume rm vyvy_praxistest`.
