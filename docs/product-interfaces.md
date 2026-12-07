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
