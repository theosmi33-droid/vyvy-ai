# Technische Unterlage für Auftragsverarbeitung und Datenschutz (Entwurf zu C14)

Stand 22.12.2026. **Technische Vorlage für die Prüfung durch Fachpersonal, keine Rechtsberatung und kein Konformitätsnachweis.** Jede Aussage nennt ihren Beleg im Repository. Was nicht belegt ist, steht unter „Lücken“ oder trägt den Vermerk UNBELEGT. Rechtsstellen sind Prüffragen; ihre geltende Fassung bestätigt die Fachstelle.

Nachweisstand je Maßnahme: **gemessen** (echter Modellserver), **getestet** (Test gegen Ersatz-Modellserver), **vorhanden** (im Code, ohne eigenen Test), **Konzept**.

## 1. Geltungsbereich

| Betriebsart | Beschreibung | Stand |
|---|---|---|
| A. Im Büro, Container | Büro-Box oder PC im eigenen Netz, `tools/service/Dockerfile` | gebaut, auf einem Runner geprüft, auf Zielhardware ungemessen |
| B. Im Büro, ohne Container | `tools/live/start.sh` auf einem PC | gemessen im Codespace; Slots, Dateien und Protokolle sind schwächer geschützt (Abschnitt 8) |
| C. Selbst betrieben auf gemieteter GPU in EU oder CH | dieselbe Software bei einem Vermieter | nicht in Betrieb, nur Entwurf (`research/reports/CLOUD_SERVING_BLUEPRINT.md`) |

Diese Unterlage beschreibt den HTTP-Dienst (`vyvy_core/dienst.py`). Bausteine mit dauerhafter Ablage (Gesprächsbezüge, Gedächtnis, Nachvollziehbarkeit) sind im Dienst nicht eingebunden; für sie gilt `docs/data-retention-concept.md`.

**Tatsachen zur Rollenfrage, ohne Entscheidung:** In A und B laufen Programm, Modell und Daten auf Geräten des Büros; der Hersteller erhält zur Laufzeit keine Inhalte. In C liegen Inhalte im Arbeitsspeicher eines Rechners, den ein Dritter vermietet.

## 2. Datenflüsse

```
Browser ──► Dienst (Prozess, Port 8000) ──► Modellserver (127.0.0.1:8080, Slot im Arbeitsspeicher)
               │
               ├──► Sitzungsordner  <Daten>/dateien/<Sitzung>/
               └──► Texterkennung   tesseract als lokales Programm
```

| Daten | Wo sie liegen | Wie lange | Was sie löscht | Beleg |
|---|---|---|---|---|
| Frage und Antwort | Arbeitsspeicher des Dienstes (Verlauf der Sitzung; Antworten gekürzt auf 800 Zeichen) | Sitzung | Ende der Sitzung | `dialog.antworte`, `Dienst._baue` |
| Auftrag | Arbeitsspeicher: Zustand und Ergebnis, nie die Frage | bis zur ersten Auslieferung, sonst höchstens 300 s | Auslieferung, Abbruch, 45 s ohne Abfrage, Ende der Sitzung | `Dienst.auftrag_abfragen`, `_wache_einmal`; `tests/test_vyvy_auftrag.py` |
| Rechenzustand des Modells (Slot) | Arbeitsspeicher des Modellservers | Sitzung | gezieltes Löschen des eigenen Slots; vor jeder Neuvergabe wird erneut gelöscht | `SlotBroker`; `tests/test_slot_broker.py` |
| Hochgeladene und erzeugte Dateien | Sitzungsordner; in A flüchtiges Laufwerk im Arbeitsspeicher, in B Datenträger | Sitzung | Ende der Sitzung | `Dienst.schliessen`; `tests/test_vyvy_bueroweg.py`, `tests/test_vyvy_alltag_dateien.py` |
| Seitenbild eines Scans | Arbeitsspeicher; `tesseract` nutzt kurzlebige Dateien im temporären Ordner | je Seite, höchstens 60 s | nach jeder Seite | `buerodatei.lies_pdf`; Rückstandsprüfung `tools/ocr_nachweis/lauf.py` |
| Erkannter Text und Faktenkarte einer Datei | Arbeitsspeicher des Dienstes | Sitzung | Ende der Sitzung | `faktenkarte.py`, `Dienst.schliessen`; `tests/test_vyvy_faktenkarte.py` |
| Allgemeiner Vorspann des Modells (Anweisungen, Werkzeugliste, „Hallo“) | Slot-Datei im Arbeitsspeicher; Kopie auf der Platte (`VYVY_VORSPANN_ORDNER`, in A das Volume `/cache`) | Arbeitsspeicher: Ende des Dienstes; Platte: bis zum nächsten Start nach Ablauf des Tages | Tageswechsel, Ende des Dienstes, von Hand | `vorspann.py`: Der Slot wird vorher geleert, Angaben zur Person verhindern die Datei; `tests/test_vyvy_vorspann.py`; Inhalt prüfbar mit `tools/service/vorspann_pruefen.py` |
| Dienstprotokoll | Standardfehlerausgabe, in B Datei `logs/dienst.log` | bis der Betreiber löscht | Betreiber | Verb, Pfad ohne Abfrage, Status, Dauer; Datei- und Auftragsname maskiert (`_protokoll`); `tests/test_vyvy_dienst.py` |
| Sitzungskennung im Browser | `sessionStorage` des Browsertabs | bis der Tab schließt | Browser, „Neues Gespräch“ | `vyvy_core/web/index.html` |

**Ende der Sitzung** heißt: „Neues Gespräch“ (`DELETE /v1/sitzung`), 30 Minuten ohne Aktivität, Verdrängung durch neuere Sitzungen oder geordnetes Abschalten.

**Grenzen:** Datei 10 MB, je Gespräch 20 Dateien und 30 MB, alle Gespräche 120 MB; entpackt höchstens 100 MB; Texterkennung höchstens 20 Seiten je Datei (`bueroweg.py`, `buerodatei.py`, `dienst.py`).

## 3. Zero Retention: Zusage, Messung, Ausnahmen

- **Zusage des Dienstes:** Nach dem Ende einer Sitzung bleiben weder Frage noch Antwort noch Datei noch Slot-Inhalt im Zugriff des Programms. Frage, Antwort und Dateiname stehen nie im Dienstprotokoll.
- **Gemessen** im Containerlauf (`service-check.yml`, echter Modellserver, Referenzmodell, Runner): Ein Kennwort aus einer Frage war danach weder in Protokollen noch in Daten, Slots, temporärem Ordner oder Containerprotokoll zu finden; im Slot-Ordner lag keine Datei einer Sitzung.
- **Gemessen mit hochgeladenen Dateien** (`last-und-browser.yml`, beide Modelle, ohne und mit Container): Nach dem Ende der Gespräche standen Rechnungsnummer, Betrag und Dateiname der Belege in keinem Protokoll, nicht in Daten, Slots, Vorspann-Ordner, temporärem Ordner oder Containerprotokoll; es blieb keine Datei und kein Sitzungsordner (Läufe 51066877658 und 51066889358, acht Aufträge).
- **Allgemeiner Vorspann auf der Platte:** `tools/service/vorspann_pruefen.py` liest jede Datei über den Modellserver zurück und vergleicht sie mit dem Text des Programms; in denselben Läufen wurde keine beanstandet.
- **Nicht gemessen:** ob Bytes im freigegebenen Arbeitsspeicher überschrieben werden (keine forensische Prüfung).
- **Ausnahmen außerhalb des Dienstes:** Das Kommandozeilenprogramm (`vyvy_core/product.py`) speichert auf Wunsch die letzten 16 Verlaufseinträge im Wortlaut; das Gedächtnis (`gedaechtnis.py`) speichert nur mit Einwilligung.

## 4. Netz

| Verbindung | Wann | Beleg |
|---|---|---|
| Dienst → Modellserver, nur 127.0.0.1 | Laufzeit | `llm.nur_lokal` (andere Ziele: `PermissionError`); `tests/test_beta_datenschutz.py` |
| Websuche | im Dienst aus | `web=False` in `Dienst._antworte` |
| Quellcode-Link im Fußbereich | nur wenn die Person ihn anklickt | die Seite lädt nichts von außen, `Content-Security-Policy: default-src 'self'` |
| Modell, Modellserver, Python-Pakete, Tesseract | nur beim Einrichten oder beim Bau des Abbilds | `tools/live/live.py`, `tools/service/Dockerfile` |

Der Containerlauf startet mit `--network none` und zählt 0 Verbindungsversuche des Dienstes. **Mit einem erreichbaren Port geht das nicht:** `tools/service/compose.yaml` legt den Dienst deshalb in ein Netz ohne Ausgang und stellt einen Weiterleiter davor, der nur Bytes durchreicht. Gemessen auf einem Runner (Lauf 51034419500): Aus dem Dienst kam keine Verbindung zustande, weder ins Internet noch zum Rechner selbst; aus dem Weiterleiter keine ins Internet. Der Weiterleiter sieht die Inhalte und kann Dienste auf dem Rechner selbst erreichen.

## 5. Technische und organisatorische Maßnahmen (Gliederung nach Art. 32 DSGVO)

| Bereich | Maßnahme | Beleg | Nachweis | Zuständig |
|---|---|---|---|---|
| Zutritt | Aufstellort, Schloss, Diebstahlschutz | – | – | Betreiber |
| Zugang | ohne Token nur auf der Loopback-Adresse; im Netz ein gemeinsames Token, Vergleich in gleichbleibender Zeit | `dienst.main`, `_erlaubt` | getestet | Produkt; Token: Betreiber |
| Zugang | zufällige Sitzungskennung mit 128 Bit | `Dienst.neue_sitzung` | vorhanden | Produkt |
| Zugang | Verschlüsselung der Verbindung (TLS) | nicht im Dienst | – | Betreiber, vorgeschalteter Zugang |
| Zugriff | Container ohne Root-Rechte (UID 10001), schreibgeschützte Wurzel, Modell nur lesbar | `Dockerfile`, Startbefehl in `README.md` | gemessen | Produkt; Startbefehl: Betreiber |
| Trennung | eine Sitzung, ein Slot, ein Ordner; Slot wird vor der Vergabe gelöscht | `slot_broker.py`, `cloud_sessions.py` | gemessen (Lauf 50498088182, Vertragstests) | Produkt |
| Trennung | Pflicht-Schalter des Modellservers gegen geteilten Zwischenspeicher | `flags_missing`, `live.server_befehl` | gemessen: ohne sie erschien fremder Vorspann im Slot | Produkt |
| Weitergabe | keine Inhalte an Dritte; keine ausgehende Verbindung zur Laufzeit | Abschnitt 4 | gemessen | Produkt; Firewall: Betreiber |
| Eingabe | Originaldateien werden nie überschrieben, Änderungen nur als neue Datei | `buerodatei._frei`, `bueroweg._pfad` | getestet | Produkt |
| Eingabe | kein Senden, Buchen oder Zahlen durch das Modell | `tests/test_vyvy_vertrag.py` | getestet | Produkt |
| Schutz vor Schaddateien | Prüfung von Endung und Inhalt, Grenze beim Entpacken, XML ohne DOCTYPE und ENTITY, Formeln nur aus fester Liste | `bueroweg.untersuche`, `einvoice.parse` | getestet | Produkt |
| Schutz vor Anweisungen in Dokumenten | Dokumentinhalte gelten als Daten; Musterprüfung (umgehbar) | `verify.py`; `tests/test_vyvy_rag_security.py` | getestet, nicht über den Upload-Weg des Dienstes | Produkt |
| Verfügbarkeit | Gesundheitsprüfung, Ende mit Fehlercode, wenn ein Prozess stirbt, Mengen- und Ratengrenzen | `entry.py`, `Begrenzer` | gemessen (Start, Ende), sonst getestet | Produkt; Neustartregel: Betreiber |
| Löschung | Abschnitte 2 und 3 | – | – | Produkt; Protokolle: Betreiber |
| Wiederherstellung | Der Dienst hält keine Bestandsdaten; wiederherzustellen sind Programm und Modell aus festen Ständen | `core/live_start.json` | Konzept | Betreiber |
| Lieferkette | Modell und Modellserver mit Größe und SHA-256, Stückliste (CycloneDX), Lizenzfilter, GitHub-Aktionen auf festen Commits | `live.modell_ok`, `tools/sbom.py`, `tests/test_lizenzfilter.py` | getestet | Produkt |
| Überprüfung | Testlauf und Regressionsmatrix vor jeder Landung, Containerlauf auf Anforderung | `.github/workflows/` | vorhanden | Produkt |

## 6. Unterauftragsverarbeiter

- **Betriebsart A und B:** technisch keiner nötig. Zur Laufzeit erhält kein Dienst eines Dritten Inhalte (Abschnitt 4). Modellanbieter und Entwickler der eingesetzten Bibliotheken erhalten nichts; die Dateien werden einmal geladen und laufen lokal.
- **Das ändert sich**, sobald ein Dritter zugreifen kann: Fernwartung, betreutes Backup des Rechners, ein vorgeschalteter Zugang bei einem Anbieter. Dann ist dieser Dritte zu bewerten.
- **Betriebsart C:** offen. Mindestens der Vermieter der GPU und sein Rechenzentrum, gegebenenfalls Fernwartung und Überwachung. Es ist noch niemand ausgewählt.

## 7. Prüffragen für Deutschland, Österreich und die Schweiz

| Frage an die Fachstelle | Was die Technik liefert | Offen |
|---|---|---|
| DSGVO Art. 28: Liegt in A und B überhaupt eine Auftragsverarbeitung durch den Hersteller vor? | keine Übermittlung an den Hersteller | Wartung, Support, Fehlerberichte |
| DSGVO Art. 30 und 35: Verzeichnis und Folgenabschätzung | Datenflüsse und Fristen (Abschnitt 2) | Vorlagen fehlen (Register DA-03) |
| DSGVO Art. 17: Löschung auf Verlangen | Ende der Sitzung löscht alles, was der Dienst hält | Dateien und Texte, die das Büro selbst ablegt |
| BDSG und Betriebsverfassung: Einsatz gegenüber Beschäftigten | kein Protokoll über Inhalte oder Personen | Beteiligung des Betriebsrats, betriebliche Regelung |
| § 203 StGB und Berufsgeheimnis (Kanzlei, Steuerberatung, Praxis) | Inhalte verlassen das Gerät nicht (A, B) | Mitwirkende Dritte bei Wartung; Betriebsart C |
| Österreich: DSG neben der DSGVO | wie oben | nationale Besonderheiten |
| Schweiz: revidiertes DSG, Bekanntgabe ins Ausland | A und B: keine Bekanntgabe | Betriebsart C: Standort und Zugriff des Vermieters |
| EU-KI-Verordnung: Transparenz, KI-Kompetenz | Texte und Einordnung in `ai_act.py`, Hinweis „Bitte jede Antwort prüfen“ | Die Seite nennt „KI“ nicht ausdrücklich; Dateien tragen keine maschinenlesbare Kennzeichnung (Register KI-06) |
| GoBD: E-Rechnungen und Belege | Original bleibt unverändert, Ergebnis ist eine neue Datei | Vyvy ist kein Archiv; Aufbewahrung im führenden System |

**Private KI-Dienste für Firmendaten.** Beschäftigte weichen auf fremde KI-Dienste aus, wenn ein schneller erlaubter Weg fehlt, aber auch aus Gewohnheit und weil ihnen Aufgaben fehlen, die das erlaubte Werkzeug nicht kann. Ein eigenes Werkzeug kann das verringern; dass es das beendet, ist nicht belegt. Eine kurze Nutzungsregel zum Ausfüllen liegt in `docs/nutzungsregel-ki.md`. Technisch hilft: Dateien lassen sich direkt verarbeiten, ohne das Haus zu verlassen; es braucht kein Konto bei einem fremden Anbieter; Beträge und Fristen rechnet das Programm nach. Die Grenze ist das Tempo ohne Grafikkarte (`research/DECISIONS.md`). Eine technische Sperre fremder Dienste gehört in die Netzverwaltung des Büros, nicht in dieses Produkt.

## 8. Bekannte Lücken

1. **Ein gemeinsames Token, keine Benutzerkonten.** Der Dienst unterscheidet Sitzungen, keine Personen; Rollen und Rechte je Person gibt es dort nicht.
2. **Kein TLS im Dienst.** Der Startbefehl für das LAN überträgt unverschlüsselt, solange kein verschlüsselter Zugang davorsteht.
3. **Ausgang:** Der Dienst hat mit Compose keinen (Abschnitt 4). Der vorgeschaltete Weiterleiter sieht Inhalte und erreicht Dienste auf der Box selbst. In Betriebsart B sperrt nichts den Ausgang.
4. **Betrieb ohne Container (B):** Dateien und Protokolle liegen auf dem Datenträger. Nach einem harten Absturz bleiben Sitzungsordner liegen, bis sie jemand löscht; Protokolle werden nicht rotiert.
5. **Container:** Das Grundabbild `ubuntu:24.04` ist nicht auf einen Digest festgelegt, Python-Pakete sind ohne Prüfsummen festgelegt.
6. **Keine Ratengrenze** für das Anlegen von Sitzungen und für Uploads; keine je Token oder Adresse.
7. **Bekannte Schwachstellen in Bibliotheken:** Der Bericht vom 18.12.2026 (`tools/dependency_audit.py`) nennt Meldungen für `pypdf` und `pillow`; Schweregrad und Betroffenheit sind nicht bewertet, die Prüfung ist kein Tor.
8. **Antwortdateien des Modells** zählen nicht gegen die 120-MB-Grenze aller Gespräche.
9. **Kein Meldeweg** für Schwachstellen (Register CR-01), kein Wiederherstellungsplan, keine Überwachung.
10. **Abbruch:** Auf virtuellen Maschinen war das Modell nach einem Abbruch in höchstens 0,3 s frei; auf Zielhardware ist das nicht gemessen.
11. **Keine Messung auf Zielhardware**, keine unabhängige Abnahme (C17).

## 9. Checkliste für die Fachstelle

- [ ] Rolle des Herstellers und des Büros je Betriebsart festlegen, Vertragsmuster bestimmen
- [ ] Maßnahmen aus Abschnitt 5 bestätigen, ergänzen oder verwerfen; Betreiberpflichten in den Vertrag übernehmen
- [ ] Bewerten, ob Zero Retention wie in Abschnitt 3 beschrieben zugesagt werden darf und in welchen Worten
- [ ] Lücken aus Abschnitt 8 einstufen: vor dem ersten Kunden zu schließen oder vertraglich zu regeln
- [ ] Vorlagen für Verzeichnis und Folgenabschätzung beauftragen
- [ ] Prüffragen aus Abschnitt 7 für DE, AT und CH getrennt beantworten, Fassung der Rechtsstellen bestätigen
- [ ] Betriebsart C erst nach Auswahl des Vermieters prüfen
