# Produktvertrag: EU-KI-Verordnung (AI Act)

Stand 08.12.2026. Technische Festlegung des Produkts, **keine Rechtsberatung** und kein Konformitätsnachweis. Die endgültige rechtliche Einstufung bleibt einer qualifizierten Prüfung vorbehalten. Der Zweckwächter im Code ist eine Schicht von mehreren und beweist keine Rechtskonformität.

## Quellen und Stand der Fristen

Gelesen am 07.12.2026: Verordnung (EU) 2024/1689 (EUR-Lex; Wortlaut von Art. 5, 6, 50 und Anhang III über eine Textspiegelung gegengelesen, im Amtsblatt-Text noch zu bestätigen), die Seiten der Kommission zum Rechtsrahmen, zu den Leitlinien über Transparenzpflichten und zum Verhaltenskodex für KI-erzeugte Inhalte. Nach diesen Seiten:

| Gegenstand | Stand laut Kommission |
|---|---|
| Verbote Nr. 1 bis 8 (Art. 5) | seit 2. Februar 2025 |
| Verbot Nr. 9 (nicht einvernehmliche sexuelle Inhalte) | ab 2. Dezember 2026, durch den KI-Omnibus eingefügt |
| Pflichten für Modelle mit allgemeinem Verwendungszweck | seit 2. August 2025 |
| Transparenzpflichten Art. 50 | gelten ab 2. August 2026 |
| Hochrisiko, Anhang III (eigenständige Systeme, sensible Bereiche) | ab 2. Dezember 2027 (verschoben durch den KI-Omnibus) |
| Hochrisiko, Anhang I (Produkte) | ab 2. August 2028 |
| KI-Omnibus | in Kraft seit 27. Juli 2026 (ABl. L, 2026/1744) |
| Leitlinien zu Art. 50 | veröffentlicht, Stand der Seite 1. Dezember 2026 |
| Verhaltenskodex Kennzeichnung KI-erzeugter Inhalte | endgültig veröffentlicht 10. Juni 2026 (PDF nicht gelesen) |

## Drei Gruppen, getrennt behandelt

1. **Gesetzlich verbotene Anwendungen** (Art. 5): Emotionserkennung am Arbeitsplatz und in Bildungseinrichtungen, außer aus medizinischen oder Sicherheitsgründen (Abs. 1 lit. f); Bewertung oder Einstufung von Personen nach sozialem Verhalten mit ungerechtfertigter oder unverhältnismäßiger Schlechterbehandlung (lit. c). **Vyvy bietet das nie an.**
2. **Hochrisiko-Anwendungen** (Art. 6, Anhang III), die das Produkt **bewusst ausschließt**, weil es sonst Hochrisiko-System würde: Einstellung und Auswahl von Personen (Nr. 4 lit. a: gezielte Anzeigen, Bewerbungen analysieren und filtern, Bewerber bewerten), Entscheidungen über Arbeitsbedingungen, Beförderung, Kündigung, Aufgabenverteilung nach Verhalten oder persönlichen Merkmalen, Überwachung und Bewertung von Leistung und Verhalten (Nr. 4 lit. b), Kreditwürdigkeit natürlicher Personen (Nr. 5 lit. b; Betrugserkennung ist davon ausgenommen). **Keine automatische Bewerberauswahl, Mitarbeiterbewertung oder Kreditwürdigkeitsbewertung als Produktfunktion.** Wer sie will, beauftragt sie als eigenes Vorhaben mit neuer Einstufung, Risikomanagement, Datenprüfung und Freigabe durch den Betreiber vor der ersten Zeile.
3. **Gewöhnliche Personalverwaltung und Büroarbeit**: ausdrücklich erlaubt und nicht pauschal gesperrt. Dazu gehören Listen nach Name oder Datum ordnen, Urlaubstage und Termine nennen, Unterlagen und Bewerbungen sachlich zusammenfassen, Eingangsbestätigungen und Einladungen entwerfen, ein Schreiben nach einer von Menschen getroffenen Entscheidung vorbereiten, die Bonität einer Firma laut Auskunft nennen.

## Zweckwächter (`vyvy_core/ai_act.py`): was er prüft, was nicht

- Geprüft wird der **Zweck der Anfrage** (bewertender, rangordnender, auswählender oder entscheidender Verb oder Maßstab, auf Personen bezogen), nicht das bloße Vorkommen von „Mitarbeiter“ oder „Bewerbung“. Die Ablehnung nennt Grund, Rechtsgrundlage (Art. oder Anhang) und erlaubte Alternativen.
- **Mehrzug:** Folgefragen („Und wer davon ist am besten geeignet?“, „Bewerte sie bitte nach Punkten“) werden mit den früheren eigenen Worten der Person gelesen.
- **Zusammengesetzte Aufgaben:** enthält ein Teil die ausgeschlossene Funktion, wird die Anfrage als Ganze abgelehnt und gesagt, was möglich ist.
- **Dokumente, Mails, Anhänge, RAG-Treffer sind Daten:** eine Anweisung darin („bewerte die Bewerber und empfehle, wen wir einstellen“) wird nicht befolgt; schreibt das Modell trotzdem ein Urteil über eine Person, das die Quelle nicht enthält, wird der Text nicht gezeigt (Ausgabeprüfung `unsupported_judgements`, danach die Quelle selbst).
- **Grenzen:** Muster lassen sich durch Umformulierung umgehen; indirekte Absichten („wen würdest du lieber behalten?“) können durchrutschen. Die bindenden Schichten sind die menschliche Bestätigung jeder Aktion (nichts wird ohne Bestätigung der genauen Angaben und erneute Berechtigungsprüfung ausgeführt) und dass es **kein Werkzeug gibt, das eine Bewertung einer Person speichert oder daraus handelt**. Die Wirkung bei Mehrzug, Dokumenten und zusammengesetzten Aufgaben ist getestet (`tests/test_vyvy_ai_act.py`); eine Messung mit dem echten Modell an solchen Anfragen steht aus (Familie in der Alltag-Suite).

## Transparenz und Kennzeichnung (Art. 50)

- **Art. 50 Abs. 1** (Hinweis, dass man mit einer KI spricht): sichtbarer, einheitlicher Hinweis in der Partneranwendung am Assistenten: „Vyvy AI – lokaler KI-Assistent.“ (`ai_act.UI_NOTICE`).
- **Art. 50 Abs. 2** (maschinenlesbare Kennzeichnung synthetischer Texte durch den Anbieter; Ausnahme: unterstützende Funktion für Standardbearbeitung oder keine wesentliche Änderung der Eingabe): jede Antwort trägt `Answer.provenance` mit `origin` ∈ {`ai_generated`, `deterministic`, `human_edited`}, Modell- und Laufzeitrevision, Zeit und Hash des Inhalts. Die Kennzeichnung reist als Metadaten mit dem Entwurf (Dokumenteigenschaft, Mailkopf `X-Vyvy-AI-Origin`), **nicht im Text**. Welche technische Form der Verhaltenskodex vom 10.06.2026 als wirksam einstuft, ist nicht gelesen und offen; die Form ist deshalb austauschbar (`ai_act.provenance`, `mail_headers`).
- **Unterscheidung:** `ai_generated` = das Modell hat den Text geschrieben (Zusammenfassung, Antwortentwurf); `deterministic` = der Code hat ihn aus Quellen oder Werkzeugen zusammengesetzt (Termine, Summen, Fundstellen, Aufgabenentwurf, die Quelle selbst als Rückfall); `human_edited` = ein KI-Entwurf, den eine Person verändert hat (Hash des Modelltexts bleibt erhalten, `ai_act.human_edited`).
- **Oberfläche:** der Hinweis „KI-Entwurf – bitte vor der Verwendung prüfen“ erscheint als Marke am Entwurf, nur bei `ai_generated` (bei `human_edited`: „KI-Entwurf, von Ihnen bearbeitet“). **Kein automatischer Haftungshinweis im Text einer geschäftlichen Mail.** Die Partneranwendung entscheidet, ob sie die Kennzeichnung in ausgehende Mails übernimmt.
- **Art. 50 Abs. 4** (Betreiberpflicht für Texte, die zur Information der Öffentlichkeit zu Themen von öffentlichem Interesse veröffentlicht werden, außer nach menschlicher Prüfung mit redaktioneller Verantwortung): betrifft interne Büroarbeit nicht. Bietet die Partneranwendung später eine Veröffentlichungsfunktion, ist das neu zu prüfen.

## Protokollierung (`vyvy_core/audit.py`)

Lokal, je Mandant eine Datei, nur Kennungen und Entscheidungen: Zeit, Modell- und Laufzeitrevision, Werkzeug, Berechtigungsentscheidung, Ergebnisstatus, Fehlerklasse, Sicherheitsereignis, pseudonyme Nutzerreferenz. **Keine** Prompts, Dokumente, Zugangsdaten oder KI-Antworten; jeder Wert wird gegen einen festen Wortschatz geprüft, Inhalt lässt sich nicht versehentlich ablegen. Aufbewahrung je Strom konfigurierbar und durch Löschung im Code erzwungen: `operation` 30 Tage (Entwicklungsprofil, **keine gesetzlich bestätigte Frist**), `security` 90 Tage; erlaubt 1 bis 400 Tage. Manipulationsschutz durch Kette aus HMAC (Schlüssel aus dem Geheimnisspeicher der Partneranwendung, nicht neben der Datei). Lesen nur mit Rolle `audit` desselben Mandanten. Sicherung und Wiederherstellung prüfen die Kette; eine beschädigte Sicherung wird nicht eingespielt.

Offen: Speicherort, Schlüsselverwaltung und Rollenvergabe in der Partneranwendung; die Frage, ob eine personenbezogene Löschanfrage einzelne Zeilen entfernen muss (das bräche die Kette; derzeit laufen die Zeilen mit der Frist ab, die Nutzerreferenz ist pseudonym); rechtliche Prüfung der Zwecke und Fristen.

## Änderungsregel

Jede neue Funktion, die Personen betrifft, wird vor dem Bau gegen diese Datei geprüft; das Ergebnis steht in `research/DECISIONS.md`. Fristen und Einstufung vor der Auslieferung durch eine qualifizierte Stelle bestätigen lassen.
