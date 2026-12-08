# Beobachtete Lese-Schnittstellen des Hostsystems (08.12.2026)

**Herkunft und Gültigkeit.** Aus dem Quellcode eines Hostsystems gelesen (lesender Erkundungsauftrag, nichts ausgeführt, keine Zugangsdaten und keine Konfigurationsdateien geöffnet). Das ist **kein Vertrag** und
**kein Lauf gegen eine Instanz**: Der Betreiber hat keine Zusage zu Stabilität oder Testinstanz gemacht (siehe `docs/product-interfaces.md`). Die Adapter in `vyvy_core/partner_data_http.py` und die Attrappen in
`tests/test_vyvy_partner_data_http.py` bilden diese Formen nach und sind **Simulation**. Was „UNBELEGT“ heißt, ist nicht gelesen worden.

## Gemeinsam

| Punkt | Beobachtung | Folge im Adapter |
|---|---|---|
| Anmeldung | Cookie-Sitzung des Benutzers (7 Tage Höchstdauer), Anmeldung mit Kennwort und CSRF-Wert; für **lesende** Aufrufe (GET) keine CSRF-Prüfung; kein Bearer- oder API-Schlüssel für Benutzer gefunden | Der Arbeitsplatzdienst braucht eine Benutzersitzung; Vyvy sieht keine Zugangsdaten (`transport` gehört dem Host-Programm) |
| Sitzungsende | `/api/...`: 401 mit Umschlag `{ok:false, error:{code:"auth_required", ...}}`; der Anhang-Download hat keinen `/api/`-Pfad und antwortet mit **302 auf die Anmeldeseite** (HTML) | 401 = `HostUnavailable("Sitzung abgelaufen")`; ein Transport darf der Weiterleitung nicht folgen |
| Fehlerformen | zwei: Umschlag `{ok:false, error:{code,message,details}}` und flach `{ok:false, error:"code", message}`; Anhänge: Klartext; Großbuchstaben-Codes der globalen Handler | `error_code()` liest beide; Klartext = kein Code |
| Statuscodes | 400, 401, 403, 404, 409, 413, 415, 422, 428, 429, 500, 503 | 403 und 404 = nicht sichtbar = nicht vorhanden; 503 `mandate_root_missing` ebenso (die fremde Ablage wird nicht verraten); alles andere = `HostUnavailable` (nie leeres Ergebnis, nie unbehandelte Ausnahme) |
| Ratenbegrenzung | je Absenderadresse im Arbeitsspeicher; Kalenderliste 120 je 60 s, Anmeldung 10 je 60 s; Antwortkörper bei 429 außerhalb der Anmeldung UNBELEGT, kein `Retry-After` im Begrenzer | 429 = nicht verfügbar, Wiederholung mit Pause im Host-Programm |
| Idempotenz | Lesewege zustandslos; Schreiben nur bei Aufgaben mit Schlüssel (siehe Bestandsaufnahme) | – |

## Kalender (älterer Pfad, nicht in der erzeugten Beschreibung)

`GET /api/calendar/events?start&end`: beide oder keiner (sonst 400); über 400 Tage 400 `range_too_large`; Antwort `{ok, events[]}` mit `event_id`, `title`, `start_at`/`end_at` (UTC mit Z), bei ganztägigen
`all_day`, `start_date`, `end_date` (Ende **exklusiv**), `status` (cancelled), `calendar_id`, `visibility`, Serien-Vorkommen mit Kennung `<Hauptkennung>::r<Zeit>`. Gespeichert wird UTC; Vergleich im Host auf
rohen Zeichenfolgen, deshalb sendet der Adapter ein um einen Tag erweitertes Fenster und prüft selbst. **Sichtbar** sind nur Kalender, deren Besitzer der Benutzer ist, und Team-Kalender mit eigener
Mitgliedszeile; persönliche Termine anderer erscheinen nie, auch nicht für die Administratorrolle. Das Sichtrecht gilt je Kalender, die Sichtbarkeit je Termin wird im Lesefilter nicht ausgewertet (UNBELEGT, ob
„privat“ Einzelheiten verbirgt). `GET /api/calendar/search?q` (min. 2 Zeichen, LIKE auf Titel und Ort, Limit vor dem Rechtefilter, ohne Zeitfenster).
**Adapter:** `calendar_range` holt ein Fenster in **einer** Anfrage (höchstens 360 Tage), statt 194 Einzelabfragen für „Wann ist mein Termin mit …“.

## E-Mail (älterer Pfad)

- Liste des Posteingangs: `GET /api/mailbox/mailbox?section=inbox&offset=` (feste Seite 50, kein `limit`, `has_more`), Eintrag mit `id` (Thread), `subject`, `from_redacted` (Absender der letzten Nachricht),
  `last_message_at`, `attachment_names`. `mailbox/search` braucht eine Suchanfrage (leer = leer). Besitz: nur eigene Konten; fremdes Konto 404 `mailbox_not_found`; ohne Konto leere Liste.
- Thread: `GET /api/mailbox/mailbox/thread/<id>` liefert die **ganze** Unterhaltung ohne Seitengrenze; je Nachricht `direction`, `from_redacted`, `subject`, `body`/`redacted_text`, `received_at`, `attachments[]`.
  **Die Felder „…_redacted“ sind Klartext, keine Maskierung.** **Achtung:** `attachments[].content_ref_json.storage_path` ist ein Pfad auf dem Server und steht in der Antwort; der Adapter gibt ihn nie weiter (Test).
- Anhang: `GET /email/thread/<thread>/attachment/<id>`, Dateistrom, Fehler als Klartext (404, 409 „nicht verfügbar“, 403 „außerhalb des Speichers“), keine Größengrenze belegt.
**Adapter:** `catalog()` baut die Auswahl „E-Mail von Absender: Betreff“ aus der Liste (bis zu 2 Seiten).

## Ablage und Tabellen (älterer Pfad)

`GET /api/upload-v2/mandate?path&recursive&limit` listet Ordner und Dateien eines **Dateisystemordners** (`files[]` mit `id` = base64url des relativen Pfads, `name`, `display_name`, `size_bytes`, `date`);
**die `id` ändert sich beim Umbenennen oder Verschieben**; die Antwort enthält zusätzlich den absoluten Serverpfad der Ablage (`quelle`), den der Adapter nicht weitergibt. Lesen darf jeder angemeldete Benutzer des
besitzenden Büros (Rolle wirkt nur auf Schreiben). Fremdes Büro: 503 `mandate_root_missing`, nicht 403. Datei: `…/mandate/datei?id` (Rohbytes). Tabelle: `…/mandate/tabelle?id&blatt&start&anzahl` (höchstens
200 Zeilen je Anfrage, 256 Spalten, Zelle auf 1000 Zeichen gekappt, Datei über 40 MB 413), Zeilen als `[Anzeige, Art]`. **Zwei Dokumentnamensräume** (Dateisystem-Ablage und Dokumente der Datenbank mit
Volltextsuche `GET /api/upload/documents?q=`, UUID) lassen sich nicht ineinander auflösen (UNBELEGT). Die Dateinamensuche im Dateisystem hat keinen Endpunkt.

## Projekte und Aufgaben (erzeugte Beschreibung, Vertragstest vorhanden)

`GET /api/v1/projects` ohne Seiten und Filter (`include_archived`), Eintrag mit `id`, `name`, Kunde, Meilenstein, `metrics`. Sichtrecht: Administrator, Entwickler und Support sehen alle Projekte des Mandanten,
alle anderen nur eigene oder als Teammitglied. Aufgaben, Zeit und Wissenssuche: siehe `docs/product-interfaces.md`.

## Offene Lücken für eine echte Anbindung

Verhalten der Zeitfenster bei Offsets außer UTC (UNBELEGT); Zellform von `…/tabelle` nur aus der Beschreibung im Quelltext; Größengrenzen der Downloads; Antwort bei 429; ob einzelne Termine mit
„privat“ Einzelheiten maskieren; die Abbildung zwischen den zwei Dokumentnamensräumen; ob die Felder „…_redacted“ in Einzelnachrichten immer Klartext sind. **Ohne Betreiberzusage und Testinstanz bleibt jede
dieser Formen ein Befund aus dem Quelltext.**
