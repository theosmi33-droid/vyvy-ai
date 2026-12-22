# Aufbewahrungs- und Löschkonzept (Entwurf, Stand 09.12.2026)

Gilt für das, was der Kern selbst speichert. Alle Fristen sind **Entwicklungsprofile, keine rechtlich festgelegten Zeiträume**; sie sind vor der Auslieferung mit einer qualifizierten Stelle festzulegen. Die rechtliche Prüfung (Register: `legal_review`) steht aus und wird nicht von diesem Dokument ersetzt. Daten der Partneranwendung (Mails, Kalender, Aufgaben, Dokumente) speichert der Kern nicht; sie bleiben dort.

## Was der Kern speichert

| Datenart | Inhalt | Ort | Frist (Entwicklungsprofil) | Löschen |
|---|---|---|---|---|
| Gesprächsbezüge | nur Werkzeug und kennungsartige Felder der letzten Antworten, keine Wörter | `ConversationStore` (SQLite) | 24 Stunden ohne Zugriff (1 bis 720 einstellbar) | von selbst beim nächsten Zugriff; sofort mit `forget` (eine Sitzung) und `forget_user` (alle Sitzungen einer Person) |
| Nachvollziehbarkeit | je Anfrage eine Zeile ohne Text: Zeit, pseudonyme Nutzerreferenz, Modell- und Laufzeitstand, Werkzeug, Entscheidung, Status, Fehlerklasse, Ereignis | `AuditStore`, getrennt je Mandant, Hash-Kette mit beglaubigten Ankern | Betrieb 30 Tage, Sicherheit 90 Tage | `purge` je Mandant, die Schnittstelle schneidet die Kette und versiegelt den Schnitt |
| Ergebnisse bestätigter Aktionen | Schlüssel (Hash über Person, Mandant, Aktion, Angaben), Zustand, Ergebnis, Zeitpunkt | `SqliteLedgerStore` | Frist bestimmt der Betreiber; mindestens das Doppelte der Gültigkeit einer Bestätigung | `Ledger.purge`, nur für abgeschlossene Einträge; unklare (`in_flight`, `unknown`) bleiben |
| Prompt-Zustände des Modellprozesses | Zwischenzustand der Sitzung im Arbeitsspeicher des Servers | Prozess, kein Datenträger (im Verzeichnis für gespeicherte Zustände und auf der Platte liegt nur der allgemeine Vorspann, nie der Zustand einer Sitzung) | Lebensdauer des Prozesses | Wechsel der Person oder der Rechte löscht den Zustand (`reset_cache`); gelingt das nicht, trägt die Antwort `cache_isolation: not_assured` |
| Protokoll des Modellprozesses | Zeitmessungen und Zustände | `server.log` im Arbeitsverzeichnis | bis zur Rotation oder Löschung durch den Betreiber | Betreiber |
| Hochgeladene Dateien und Ergebnisdateien des Dienstes | Dateien einer Sitzung (Word, Excel, PDF, E-Rechnung), höchstens 20 je Sitzung und 10 MB je Datei | `daten/dateien/<Sitzung>` des Dienstes (im Container nur Arbeitsspeicher) | Lebensdauer der Sitzung, höchstens 30 Minuten nach dem letzten Aufruf (`LEERLAUF_S`) | `DELETE /v1/sitzung`, Ablauf der Leerlauffrist, Verdrängung durch eine neuere Sitzung, Abschaltung des Dienstes (`Dienst.schliessen`, `Dienst.beenden`) |
| Faktenkarten und gelesener Text hochgeladener Dateien | Rechnungsnummer, Datum, Beträge, geprüfte IBAN und Umsatzsteuer-Nummern, erkannter Text eines Scans | Arbeitsspeicher des Dienstes (`Dienst._karten`, `buerodatei.merke_ordner`) | wie die Datei | wie die Datei |
| Vorspann des Modells | Anweisungen und Werkzeugliste des Programms und das Wort „Hallo“; keine Angaben einer Person | Slot-Datei im Arbeitsspeicher (Ordner von `--slot-save-path`); Kopie auf der Platte (`VYVY_VORSPANN_ORDNER`, Rechte 0700 und 0600), höchstens acht je Tag, für heute und die ein bis zwei nächsten Tage | Slot-Ordner: bis zum Ende des Dienstes; Platte: bis der Dienst nach Ablauf des Tages wieder läuft | `Vorspann.aufraeumen`, `Vorspann.pflege`; von Hand: Ordner löschen; Prüfung des Inhalts: `tools/service/vorspann_pruefen.py` |
| Modellpakete | Dateien mit Prüfsumme, Manifest, Lizenzen | Speicher der Aktualisierung | die aktive und die vorherige Fassung | `prune` |

## Was bewusst nicht gespeichert wird

Wortlaut von Anfragen und Antworten, Mail- und Dokumentinhalte, Suchwörter, Notiztexte. Belegt für das Protokoll des Modellprozesses: im Echtlauf 48299734991 enthält `server.log` (403 Zeilen, Prompt von 7488 Token) weder Text des Prompts noch der Antwort (Suche nach der eingefügten Ablagenummer und nach Wörtern des Prompts: 0 Treffer). Das gilt für die Standardeinstellung des Modellprozesses; ein Betreiber, der ausführliche Protokolle einschaltet, ändert das.

## Datenfluss des Dienstes

Frage, Antwort und Dateien gehen vom Client an den Dienst (`/v1/auftrag`, `/v1/hochladen`, `/v1/buero`; `/v1/antwort` bleibt als synchroner Weg für Skripte) und von dort nur an den Modellserver auf 127.0.0.1; es gibt keinen ausgehenden Verkehr zu anderen Adressen, die Websuche ist aus. Der Zustand der Sitzung liegt im Slot des Modellservers (Arbeitsspeicher oder der RAM-Ordner `--slot-save-path`) und wird beim Ende der Sitzung gelöscht. Ein Auftrag (`POST /v1/auftrag`, Antwort 202 mit Kennung; Abfrage `GET`, Abbruch `DELETE` unter `/v1/auftrag/<Kennung>`) liegt nur im Arbeitsspeicher der Sitzung, wird nach der einmaligen Auslieferung des Ergebnisses vergessen und beim Abbruch, beim Ende der Sitzung und nach Ablauf von `--verwaist` Sekunden ohne Abfrage verworfen; ein Abbruch schließt die Verbindung zum Modellserver, der die Berechnung dann beendet. Protokolle des Dienstes tragen weder Frage noch Antwort noch Dateiname. Dateien einer Sitzung sind begrenzt: höchstens 20 Stück und 30 MB je Gespräch (hochgeladene und vom Dienst erzeugte zusammen), 120 MB für alle Gespräche des Dienstes; darüber lehnt der Dienst ab (507), statt das flüchtige Laufwerk zu füllen. Nachweis: Containerlauf 50609983803 (Messung auf einem Runner, nicht auf dem Zielrechner), `service-check.yml`, Schritt Zero-Retention.

## Löschverlangen einer Person (DSGVO Art. 17)

1. Gesprächsbezüge: `forget_user` entfernt alle Zeilen sofort.
2. Nachvollziehbarkeit: einzelne Zeilen werden nicht entfernt, weil das die Hash-Kette bräche. Die Nutzerreferenz ist pseudonym (HMAC über Mandant und Person), die Zeilen enthalten keinen Text und laufen mit der Frist ab. **Ob das für eine Löschanfrage genügt, ist rechtlich zu klären** (offen, `docs/ai-act-product-contract.md`).
3. Ergebnisse bestätigter Aktionen: der Schlüssel ist ein Hash, das Ergebnis kann personenbezogene Angaben der Aktion enthalten. Löschen nach der Frist mit `Ledger.purge`; ein früheres Löschen einzelner Einträge ist nicht vorgesehen, weil es die Sperre gegen doppelte Ausführung aufhöbe.

## Doppelte Ausführung und Löschen

Ein gelöschtes Ergebnis darf keine alte Bestätigung wieder wirksam machen. Darum verfällt jede Bestätigung (`ConfirmationSeal`: Ausgabezeit und MAC über Person, Mandant, Aktion, Angaben; Standard 30 Minuten) und wird vor dem Ledger geprüft. `Ledger.purge` verweigert sich (`ReplayRisk`), wenn ein Bestätigender des Ledgers keine ablaufenden Bestätigungen hat oder die Frist nicht länger ist als das Doppelte der Gültigkeit. Der Siegelschlüssel gehört dem Produkt, nicht dem Modell und nicht dem Client; ihn und die Gültigkeit setzt die Partneranwendung beim Aufbau des Assistenten.

## Offen

- Rechtlich festgelegte Fristen je Datenart und die Antwort auf die Frage zur Hash-Kette (qualifizierte Stelle).
- Schlüsselverwaltung und Speicherort in der Partneranwendung.
- Rotation und Löschung des Protokolls des Modellprozesses im Betrieb (Betreiberaufgabe, keine Funktion des Kerns).
- Messung auf Zielhardware, ob ein Neustart des Modellprozesses alle Zustände verwirft (Echtlauf: neuer Prozess in derselben Gruppe, Zustand nicht geprüft).
