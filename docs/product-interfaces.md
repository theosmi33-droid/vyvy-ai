# Schnittstellen der Partneranwendung (Bestandsaufnahme vom 07.12.2026)

Quelle: der maschinenlesbare API-Vertrag der Partneranwendung (`schema.d.ts`, erzeugt aus dem Backend und im Gate gegen Abweichung geprüft), Stand Entwicklungsstrang vom 01.12.2026, nur gelesen. Der Auditor der Partneranwendung hat auf Anfrage die Fundorte genannt (SOT-Index, Projektkarte, Modul-SOT, API-Vertrag) und ausdrücklich keine Zusage je Punkt gegeben. Was hier steht, ist aus dem Vertrag gelesen, nicht als Zusage bestätigt. Die Dateiannahme wird gerade umgebaut (Annahmekern, noch nicht auf `main`): bis zur Landung wird nichts darauf festgelegt.

| Bedarf | Vertrag (Pfad unter `/api/v1`) | Stand für Vyvy |
|---|---|---|
| RAG, Volltextsuche | `GET /assistant/knowledge?q&kinds&limit` → `{hits[kind,id,title,excerpt≤300,location,date,module], unavailable_sources[]}`; „Mandant und Person nur aus der Sitzung“ | Adapter `vyvy_core/partner_http.py` (5 Tests), sendet keine Identität; `unavailable_sources` wird gemeldet |
| Semantische Suche | kein eigener Vertrag gefunden | nicht beansprucht (`semantic: false`) |
| Dokumente | Treffer der Wissenssuche (`kind=document`), `GET /projects/{id}/documents`, Anhänge von Karten, Annahme unter `/upload/*` | Lesen über die Wissenssuche; Annahme wartet auf den Annahmekern |
| E-Mail | keine Route im gelesenen Vertrag | Blocker: Mail-Owner und Vertrag klären (Auftrag an den Produkt-Executor) |
| Kalender | nur Buchungsregeln und Prüfpfad (`/calendar/booking-rules*`, `/calendar/events/{id}/audit-trail`, Konto-Sync); keine Terminliste, kein Terminanlegen | Blocker: Termin lesen und anlegen fehlen im Vertrag |
| Aufgaben | `/tasks` (Liste mit `due_until`, Anlegen **mit `Idempotency-Key`**, Antwort mit `idempotent_replay`), `/tasks/{id}`, archive/restore/purge, bulk, summary | passt zu `task.create` und `task.complete` im Katalog; Idempotenz vorhanden |
| Projekte | `/projects` (55 Pfade: Board, Karten, Fristen/Meilensteine, Mängel, Team, Dokumente); Anlegen **ohne** Idempotenzschlüssel (bewusst) | Lesen ja; Schreibaktionen auf Projekte nur mit Bestätigung und eigener Wiederholungssicherung |
| Zeiterfassung | `/zeit/entries`, `/zeit/report`, `/zeit/running`, `/zeit/timer/start`, `/zeit/timer/stop`, `/zeit/gobd-pruefung` | passt zu `timer.start`/`timer.stop` und `time_sum` |
| Aktionen mit Schreibwirkung | je Modul, siehe oben; Idempotenz nur bei Aufgaben vorgesehen | Statusabfrage nach Zeitüberschreitung für Projekte, Zeit und Kontakte ungeklärt (Aufgaben: Wiederholung mit demselben Schlüssel ist sicher) |
| Identität, Rechte | `GET /auth/session` → `{user, role, tenant_id, display_name, modules_enabled, csrf_token}`; ein vom Client mitgegebenes Büro wird mit 404 abgewiesen (Mandant kommt aus der Sitzung) | Vyvy darf nie Identität senden; die Sitzung gehört dem Host; CSRF-Token bei Schreibaufrufen nötig |
| Quellenreferenzen | `module`, `id`, `location` (Datei, Seite, Feld) im Treffer | werden als `source_ref` übernommen |
| Cache-Invalidierung | kein Ereignis, kein Rechte-Zähler im gelesenen Vertrag | Blocker: Vyvy braucht einen Rechte-Zähler je Mandant oder ein Änderungsereignis; bis dahin nur kurze Lebensdauer und erneute Objektprüfung bei jedem Lesen (`vyvy_core/cache.py`) |

**Offene Blocker für den Produkt-Executor (kein Eingriff durch Vyvy):** (1) Mail-Vertrag, (2) Kalender-Lese- und Schreibvertrag, (3) Rechte-Zähler oder Änderungsereignis je Mandant, (4) Statusabfrage nach unklarem Ausgang für Nicht-Aufgaben-Aktionen, (5) Landung des Annahmekerns für die Dokumentannahme. Unabhängig davon baut Vyvy weiter: Adapter und Verträge stehen, Tests laufen gegen Attrappen.

## Kennzeichnung und Protokoll (Vertrag mit der Partneranwendung)

- Jede `Answer` trägt `provenance` (`origin`: `ai_generated`, `deterministic` oder `human_edited`, Modell- und Laufzeitrevision, Zeit, Hash). Die Oberfläche zeigt den festen Hinweis „Vyvy AI – lokaler KI-Assistent.“ am Assistenten und die Marke „KI-Entwurf – bitte vor der Verwendung prüfen“ nur an Entwürfen mit `ai_generated` (`ai_act.ui_marks`). Ändert eine Person den Entwurf, ruft die Partneranwendung `ai_act.human_edited(provenance, neuer_text)` auf; die Marke bleibt als Metadatum am Entwurf (Dokumenteigenschaft, Mailkopf `X-Vyvy-AI-Origin` aus `ai_act.mail_headers`). In den Text einer Mail wird nichts eingefügt.
- Der Audit-Speicher (`vyvy_core/audit.py`) gehört der Partneranwendung zu betreiben: Speicherverzeichnis, HMAC-Schlüssel aus ihrem Geheimnisspeicher, Aufbewahrung je Strom, Rolle `audit` für das Lesen, Sicherung und Wiederherstellung. Die Engine schreibt je Anfrage und je Bestätigung eine Zeile ohne Text.

## Autorisierte Schnittstellen der Partneranwendung (lesend erkundet am 08.12.2026)

Quelle: Lesung von Code und Dokumentation der Partneranwendung durch einen lesenden Erkundungsauftrag; nichts ausgeführt, keine Schlüssel oder Konfigurationsdateien geöffnet, kein Test gelaufen. „Produktiv“ heißt: im Code verdrahtet und von Tests der Partneranwendung gestützt, **nicht** live geprüft. Zuständig für verbindliche Aussagen sind die Executors und Auditoren der Partneranwendung; dieser Abschnitt ist die Arbeitsgrundlage, keine Zusage.

| Fähigkeit des Assistenten | Schnittstelle der Partneranwendung | Anmeldung und Mandant | Stand | Anbindung in Vyvy |
|---|---|---|---|---|
| Wissenssuche (Dokumente, Aufgaben, Zeit, Projekte, Kontakte) | `GET /api/v1/assistant/knowledge` (q ≤ 200 Zeichen, kinds, limit ≤ 20; Treffer mit Art, Kennung, Titel, Auszug ≤ 300, Ort, Datum, Modul; `unavailable_sources`) | Sitzung; Mandant und Person nur aus der Sitzung, ohne beides geschlossen | produktiv; im Repository der Partneranwendung kein Verbraucher | `vyvy_core/partner_http.py` (`WorkplaceKnowledge`), schon vorhanden |
| Dokumentsuche | Quelle `document` der Wissenssuche: Volltext (LIKE-Suche über Dateiname, Pfad, OCR-Text), höchstens 500 Kandidaten, Text endet bei 20 Seiten, Sichtbarkeit je Rolle | Büro der Ablage, Sichtstufe je Rolle | produktiv, Grenzen siehe Spalte links | über `WorkplaceKnowledge`; Grenze „20 Seiten, keine Vektorsuche“ in `capabilities()` |
| Semantische Suche (FTS und Vektor) | `GET /api/upload/search/semantic` | Sitzung, nur Mandantenfilter (**kein** Sichtfilter nach Rolle erkennbar) | Entwurf bis produktiv, Vektorteil per Schalter | **nicht** angebunden, bis Sichtfilter geklärt ist |
| Aufgaben lesen | `GET /api/v1/tasks` (Filter, Seiten), `/tasks/{id}`, `/tasks/summary` | Sitzung; fremde Kennung ergibt 404 | produktiv | Adapter für `tasks_overdue` offen (heute Attrappe im Test) |
| Zeiterfassung lesen | `GET /api/v1/zeit/entries`, `/zeit/report`, `/zeit/running` | Sitzung; Team nur mit Teamsicht | produktiv | Adapter für `time_sum` offen |
| Projekte und Kontakte lesen | `GET /api/v1/projects` (+ Kontakte, Organisationen, Agenda, Statistik) | Sitzung, Sichtrecht je Projekt | produktiv | Adapter für `project_gaps` offen |
| Kalender lesen | `GET /api/calendar/events?start&end`, `/calendar/search` (ältere Pfade, nicht unter `/api/v1`) | Sitzung, lesbare Kalender | produktiv (ältere Pfade); unter `/api/v1` nur Verlauf und Regeln | Adapter für `calendar_day` offen |
| E-Mail lesen, Anhänge | `GET /api/mailbox/search`, Thread mit Nachrichten und Anhängen, Anhang-Download (ältere Pfade) | Sitzung, Besitzprüfung je Postfach | produktiv (ältere Pfade) | Adapter für `mail_*`; Anhänge über `vyvy_core/attachments.py` |
| Dateien und Tabellen der Ablage | `GET /api/upload-v2/mandate`, `/mandate/datei`, `/mandate/tabelle` (Seiten), Vorschau | Sitzung, Büro der Ablage | produktiv (ältere Pfade) | Adapter für `pdf_find`, `sheet_sum`, `doc_compare` offen |
| Werkzeuge mit Vorschlag und Bestätigung | `GET /api/<Werkzeug>/actions` (Katalog mit Schema, Risiko, `approval_required`), `POST /api/<Werkzeug>/actions/<Name>` | Sitzung, CSRF, Rolle je Aktion; Mandant und Akteur aus der Anfrage entfernt | produktiv | Ausführung von `task.create` und Mailentwurf über diese Schicht, siehe Befunde 2 und 3 |
| Aufgabe anlegen (typisiert) | `POST /api/v1/tasks` mit `Idempotency-Key`, Nachweis dauerhaft | Sitzung, CSRF | produktiv; keine serverseitige Vorschlag-und-Bestätigung | Vorschlag und Bestätigung liegen bei Vyvy (`Assistant.confirm`) |
| Plan und Ausführung von Fähigkeiten | `POST /api/ai/plan`, `POST /api/ai/execute` (Fähigkeitenregister, `confirm=true`) | Sitzung, CSRF | produktiv | nicht benutzt: Vyvy hat eigene Wahl und Prüfung |
| Audit | Ereignisprotokoll mit Hashkette für fachliche Änderungen; Audit je KI-Aufruf | – | produktiv; kein Abruf unter `/api/v1` außer Kalender-Verlauf | Vyvy-Audit-Speicher bleibt eigenständig und lokal (`vyvy_core/audit.py`) |
| Lokale Modelle | eingebettetes llama.cpp, Ollama-Client, Embeddings (MiniLM, sqlite-vec), LlamaIndex (Schalter) | – | teils produktiv, teils per Schalter | **Doppelung zu klären** (siehe Frage 4) |
| Dateiformate beim Einlesen | txt, md, rtf, html, xml, json, csv, docx, xlsx, eml, msg, pdf (nativ und OCR), Bilder per OCR; Tabellenansicht zusätzlich xls, ods | – | produktiv | ergänzt durch `vyvy_core/inputs.py` |

### Befunde, die Vyvy beachten muss
1. `/api/v1` trägt nur Aufgaben, Projekte (mit Kontakten), Zeit, Dashboard, die Wissenssuche und die Upload-Warteschlange. Kalender-Termine, Mail und Ablage-Dateien sind nur über ältere Pfade erreichbar; neue Routen dort sind in der Partneranwendung gesperrt. Die Zielarchitektur sieht die KI vollständig am Arbeitsplatz vor; der Host liefert Wissensdaten.
2. Das Freigabe-Token der generischen Aktionsschicht steht in der 409-Antwort an den Aufrufer: es bindet Umfang und Parameter, ist aber **keine** Bestätigung durch einen Menschen, wenn ein Skript beide Schritte nacheinander ausführt. Vyvy darf die Bestätigung durch die Person nie über dieses Token ersetzen (`Assistant.confirm` bleibt die Stelle).
3. Der Mailentwurf ist im Fähigkeitenregister als nur lesend und ohne Bestätigung geführt, legt aber einen Entwurf im Postfach an; die Vorlage führt dieselbe Aktion als schreibend. Widerspruch zwischen zwei Pfaden: Vyvy behandelt jeden Entwurf im Postfach als Schreibaktion mit Bestätigung.
4. Idempotenz ist nur bei `POST /api/v1/tasks` dauerhaft; die generische Schicht und der Mailversand halten sie im Prozessspeicher (geht beim Neustart verloren). Vyvy hält die eigene Idempotenz (`Ledger`) und verlässt sich nicht darauf.
5. Mandantenschutz im Vektorpfad ist standardmäßig nicht erzwungen (Altdaten); die Fähigkeit `docs.query` filtert nur nach Mandant, nicht nach Sicht. Für Vyvy gilt: nur die Wissenssuche mit Sichtprüfung benutzen.
6. Die Regel, ob Mailinhalt das Gerät verlassen darf, ist definiert, hat aber im Code keinen Aufrufer: Vyvy sendet Mailinhalt nirgends nach außen (lokales Modell, kontrollierte Websuche ohne Kundendaten).

### Offene Fragen an die Executors der Partneranwendung (Antwort liegt nicht bei Vyvy)
1. **Anmeldung des Arbeitsplatzdienstes:** Cookie-Sitzung als Benutzer (vorhanden) oder ein Token-Verfahren (nicht vorhanden)? Bis zur Antwort kapselt `WorkplaceKnowledge(transport)` die Anmeldung: Vyvy sieht keine Zugangsdaten.
2. **Dokumentsuche:** reicht die LIKE-Wissenssuche (20 Seiten, keine Rangfolge nach Bedeutung) oder soll der Vektorindex mit Sichtfilter hinter die Wissenssuche?
3. **Termine und Mail:** über die älteren Pfade (jetzt vorhanden) oder erst nach Umzug nach `/api/v1`?
4. **Eingebettetes llama.cpp und Ollama-Client der Partneranwendung:** welche Rolle neben dem Arbeitsplatzdienst von Vyvy? Zwei Modelllaufzeiten am Arbeitsplatz verdoppeln den Speicherbedarf; die Grenzen (Edge 4 GB, Professional 8 GB) gelten für die Summe.
5. **Audit-Anker:** welcher Speicher der Partneranwendung nimmt die Anker des Vyvy-Audit-Speichers in einer anderen Vertrauensdomäne auf (`anchor_sink`), und wer hält die Schlüssel?

### Integrationsplan über vorhandene Schnittstellen (keine neue Infrastruktur)
1. `WorkplaceKnowledge` (vorhanden) liefert Dokument-, Aufgaben-, Zeit-, Projekt- und Kontakttreffer; Auszüge sind Daten (`rag.secure_search`), nie Anweisungen.
2. Je Lesewerkzeug ein dünner Adapter hinter `PartnerData`, der die Pfade oben über denselben `transport` aufruft und Mandant und Person nie selbst setzt; Anhänge laufen durch `AttachmentData`. Reihenfolge nach Nutzen und Reife: Aufgaben, Zeit, Projekte (Pfade unter `/api/v1`), dann Kalender, Mail, Ablage-Dateien und -Tabellen (ältere Pfade).
3. Schreibaktionen: Vyvy schlägt vor, die Person bestätigt die genauen Angaben, `Assistant.confirm` berechtigt erneut und führt einmal aus; die Ausführung selbst übernimmt die typisierte Schnittstelle der Partneranwendung mit `Idempotency-Key`.
4. Vor jeder Anbindung ein Vertragstest gegen die veröffentlichte Beschreibung der Schnittstelle (Form, Größen, Fehlerfälle: nicht erreichbar, Frist überschritten, Quelle nicht verfügbar wird als solche genannt, nie als „nichts gefunden“).

## Vertragsprüfung der Lese-Adapter gegen die erzeugte API-Beschreibung (08.12.2026)

`tools/partner_contract_check.py --schema <schema.d.ts>` liest die erzeugte Beschreibung der Partneranwendung (nur lesend, der Pfad steht nicht im Repository) und vergleicht Parameter und Antwortfelder,
die die Adapter senden und lesen. Stand der Beschreibung: Entwicklungsstrang vom 08.12.2026. Ergebnis, mit der echten Datei über `VYVY_PARTNER_SCHEMA` im Test belegt:

| Schnittstelle | Ergebnis |
|---|---|
| `GET /api/v1/tasks` (scope, status, limit, offset; items mit id, title, due_date, status, assigned_user) | stimmt |
| `GET /api/v1/zeit/entries` (start, end, limit, offset; entries mit id, start_at, duration_seconds) | stimmt |
| `GET /api/v1/projects/{project_id}` (Feld name) | stimmt |
| `GET /api/v1/assistant/knowledge` (q, kinds, limit; hits mit kind, id, title, excerpt, location, date, module) | stimmt |
| `/api/calendar/events`, `/api/mailbox/mailbox/thread`, `/api/upload-v2/mandate/datei`, `/api/upload-v2/mandate/tabelle` | **nicht in der Beschreibung**: ältere Pfade, nicht prüfbar; als integriert gilt nur, was ein Vertragstest gegen eine Beschreibung oder den laufenden Dienst belegt |

Das ist ein Vertragsbeleg gegen die Beschreibung, **kein** Lauf gegen den laufenden Dienst. Ein Lauf gegen den Dienst braucht eine Testinstanz mit erfundenen Daten und ihre Anmeldung; beides liegt beim Produkt-Executor
(offene Fragen 1 und 3 oben). Die Prüfung bleibt als Sperrklinke: ändert sich die Beschreibung, schlägt der Test mit `VYVY_PARTNER_SCHEMA` an, bevor ein Adapter falsch läuft.
Die Simulation (Attrappen in `vyvy_core/data.py`, Reality Lab) ist in allen Berichten als Simulation zu führen; „Auslieferungsfähig“ ist ohne den Lauf gegen den Dienst nicht belegt.

## Vertragsanfrage vom 08.12.2026

An den Produkt-Auditor der Partneranwendung gesendet (Sitzungsnachricht, nur Anfrage, keine Eingriffe): verbindliche Verträge für Kalender lesen, E-Mail lesen, Dokumentenablage, Authentifizierung des Arbeitsplatzdienstes, RAG (reicht die Wissenssuche?), Objektberechtigungen, Aktionen (Statusabfrage, Mailentwurf), Cache-Invalidierung, Audit-Schlüsselverwaltung; dazu eine autorisierte Testinstanz mit synthetischen Betriebsdaten. Die vier bestätigten Verträge (Aufgaben, Zeit, Projekt, Wissenssuche) bleiben unverändert. Eine Antwort liegt noch nicht vor; bis dahin gilt keine Schnittstelle außer diesen vier als vereinbart.

### Antwort des Produkt-Auditors (08.12.2026)

Verbindliche Verträge für die neun Bereiche und eine Testinstanz mit synthetischen Daten sind **nicht zugesagt**: Der Auditor prüft, besitzt die Schnittstellen nicht und leitet die Anfrage nicht selbst an den Schreiber des Produkts weiter; der Schreiber arbeitet im befristeten Beschleunigungsmodus an anderen Paketen. Die Testinstanz (Zwilling, Laborserver) ist für den Referenznachweis reserviert und nicht für fremde Daten frei. Die Stabilität der vier bestätigten Pfade ist ein Hinweis, keine Zusicherung. **Alle neun Punkte bleiben offen, bis der Nutzer entscheidet**, ob und wann die Arbeit eingeschoben wird. Folge für Vyvy: Die Lese-Adapter für Kalender, Mail und Ablage bleiben ohne Vertrag; „Auslieferungsfähig“ ist nicht belegbar; der Vertragstest gegen die API-Beschreibung bleibt der einzige Beleg, bis eine Entscheidung vorliegt.


## Offene Zusagen als Freigabe-Blocker (08.12.2026)

`python tools/host_contract.py status` führt die 15 Zusagen auf, auf die sich die Maschine verlässt, mit Beleg und offener Frage; `gate` endet mit 1, solange eine nicht durch einen Lauf gegen eine autorisierte
Testinstanz belegt ist. Die Prüfungen dazu stehen in `tests/test_host_contract.py` (Simulation mit Negativproben; echte Instanz über `VYVY_HOST_FIXTURE`). Wichtig: Die Trennung zwischen Personen hängt bei der
Hostanbindung allein am Filter des Hosts (der Adapter stempelt jede Zeile mit der fragenden Sitzung); sie ist ohne Instanz unbelegt.

## Bindung einer Anhangsauswahl (19.12.2026)

Befund am synthetischen Beispiel (zwei gleichnamige Anhänge A und B mit verschiedenen Werten, `tests/test_vyvy_attachment_binding.py`): Mit laufenden Nummern (`<Mail>#<n>`) zeigte die Wahl von B nach vertauschter Reihenfolge des Hosts auf A,
fiel A weg, wurde B unlesbar, und jeder Zugriff lud alle Anhänge der Mail. Ursache: `PartnerHttpData.mail_files` lässt nicht lieferbare Dateien aus, die nächste Schicht zählt die übrigen neu.
Behoben im Adapter: `AttachmentData(basis, listing=…, fetch=…)` vergibt `<Mail>#<Host-Kennung>~<Fassung>` (Fassung = Größe laut Host). Vor dem Laden prüft die Schicht, dass genau diese Kennung in der aktuellen Liste steht und die Fassung gleich ist;
sonst endet die Quelle (nicht verfügbar), keine andere Datei tritt an die Stelle. Geladen wird nur die gewählte Datei. Die Bindung gilt bei jedem Zugriff, nicht nur bei der Auswahl, also auch bei Wiederverwendung.
Für die Partneranwendung: den Adapter mit `listing=data.mail_attachments, fetch=data.mail_file` verdrahten (der Weg mit `files=` und laufenden Nummern bleibt nur für Quellen ohne stabile Kennung). Ungemessen am laufenden Host: ob `size_bytes` sich bei ersetzter Datei ändert
(sonst erkennt die Fassung den Austausch unter gleicher Kennung nicht); das ist Teil der Anfrage an den Auditor.

**Inhaltsprüfwert und Mandantenbindung (Stand 19.12.2026, nachweisbar mit Attrappe).** Die Kennung trägt zusätzlich einen Inhaltsprüfwert (SHA-256, 12 Zeichen des gelesenen Inhalts): eine gleich große, ausgetauschte Datei unter gleicher Host-Kennung ist damit nicht mehr die gewählte Datei (`test_gleich_grosse_ersetzte_datei_ist_nicht_mehr_die_gewaehlte`, `test_wird_die_datei_innerhalb_der_sitzung_ersetzt_…`). Der Adapter gehört zu genau einer Sitzung des Hosts und sendet keine Identität; den Mandanten entscheidet der Host (fremde Mail: 404). Hat ein anderer Mandant dieselben Nummern mit anderem Inhalt, passt der Inhaltsprüfwert nicht und es wird nichts geliefert (`test_ein_anderer_mandant_…`). Nichts wird zwischengespeichert: jedes Lesen holt die Datei neu. Abgedeckt sind zwölf Gegenfälle: gleichnamige Anhänge, vertauschte Reihenfolge, entfallene Datei, entzogenes Leserecht, geänderte Fassung, gleich große Ersetzung, ersetzte Datei innerhalb der Sitzung, ganze Mail unsichtbar, neue Sitzung, andere Sitzung ohne Leserecht, anderer Mandant, veralteter Zwischenspeicher.
**Offen, nur mit dem laufenden Host belegbar (nicht von Vyvy zu lösen):** ob der Host bei einer ersetzten Datei die Größe oder eine Fassungsnummer ändert, und wie er Rechtewechsel meldet (Rechte-Zähler oder Änderungsereignis je Mandant). Bis dahin trägt der Inhaltsprüfwert den Austauschschutz; er ersetzt keine Rechteprüfung des Hosts. Beweisstufe: Mit Attrappe getestet; in der Partneranwendung nicht bestätigt, unabhängig nicht abgenommen.
