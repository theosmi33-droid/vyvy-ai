# VYVY Virtual Office: simulierte Unternehmen für die Prüfung unbekannter Büroaufgaben (Stand 13.12.2026)

Ziel: das Produkt unter möglichst realistischen Arbeitsbedingungen prüfen, **ohne reale Kundendaten**. Nicht jede mögliche Anfrage wird programmiert oder trainiert; es entsteht eine zusammenhängende Arbeitsumgebung, aus deren wahren Zuständen Aufgaben und Referenzergebnisse entstehen. Die Daten dienen der **Bewertung**, nicht dem Training.

## 1. Bestand (Inventur, nur lesend)

Kein vorhandener Datensatz bildet ein zusammenhängendes Unternehmen ab. Jeder Fall baut eine eigene kleine `FixtureData` (1 bis 6 Objektarten, feste Kennungen e1, k1, m1) ohne gemeinsame Kunden, Aufträge oder Beträge (`vyvy_core/cases.py`, `acceptance.py:37`). Die stärkste Annäherung ist das Reality Lab (`lab_officebench`, Familie „Arbeitstag in sieben Runden“), dessen Runden laut Eigenbeschreibung ausdrücklich unverknüpft sind. Lücken: Stammdaten des Mandanten, Rollen, Kunden und Lieferanten als Objekte, Aufträge, Angebote, Verträge, Rechnung-Auftrag-Zahlung-Beziehung, Zeitachse über Monate, ein zweiter vollständiger Mandant, ein Rechenkern, der unabhängig vom Produkt rechnet, echte Dateiformate von Fremdprogrammen. Referenzen im Bestand nutzen teils Produktfunktionen (`tools.de_number`, `parse_amount`, in `cases_composed.py` ausdrücklich den geprüften Tool-Code). Voll unabhängig sind nur `cases_agent_safety.py` und die externen Autor-Dateien. Weiterverwendet wird: die Dateneinheit `FixtureData`, der Fall-Lauf `cases.run`, `cases_human.noise`, der Eingabe-Leser des Produkts `inputs.py`.

## 2. Externe Vorbilder (geprüft am 13.12.2026, aus den Projektseiten gelesen, nichts übernommen)

| Vorbild | Lizenz | Befund | Entscheidung |
|---|---|---|---|
| TheAgentCompany | MIT (Repository); für die Daten nicht angegeben | 175 Aufgaben als Docker-Images mit GitLab, Plane, ownCloud, RocketChat; ergebnisbasierte Bewertung plus Prüfpunkte, deterministische und LLM-Prüfer; englisch; 30+ GB, Docker, Internet für das Setup, LLM-Endpunkt nötig | **Methode übernommen** (ergebnisbasiert, Prüfpunkte, Aufgabe aus Zustand); Umgebung und Daten nicht: zu schwer, englisch, ohne Mandantentrennung nach DACH |
| WorkArena | Datei LICENSE nicht gelesen | verlangt eine ServiceNow-Instanz über ein zugangsbeschränktes Hugging-Face-Dataset (Freigabe nötig); `validate()` liefert Belohnung | **nicht verwendbar** (Zugang, nicht kostenfrei belegt); Methode (Validierungsfunktion je Aufgabe) entspricht den `check`-Funktionen hier |
| GDPval | Lizenz, Sprachen nicht genannt | 44 Berufe, 1320 Aufgaben aus realen Arbeitsprodukten, Experten bewerten blind; Gold-Teilmenge öffentlich | **Bewertungsrubriken als Vorbild** für freie Texte; keine Übernahme (US-Berufe, Expertenbewertung nicht kostenlos) |
| EmailBench | Seite nicht gelesen | nur die Veröffentlichung in der Verweisliste, nicht geöffnet | **nicht geprüft**, nicht verwendet |
| Faker (de_DE) | MIT (aus der Kenntnis des Projekts, Seite nicht gelesen) | liefert Namen und Adressen; Ergebnisse hängen von der Version ab; im Testabbild nicht installiert | **nicht verwendet**: eigene Wortlisten, damit dieselbe Eingabe überall dieselben Bytes ergibt und das CI-Testabbild unverändert bleibt |
| KoSIT XRechnung-Testsuite | Apache-2.0 (Seite) | Testinstanzen und Validator-Konfiguration; die Seite sagt nichts zur Weiterverwendung der Beispiele | **Validator genutzt, Beispiele nicht kopiert**: der Arbeitsablauf versucht den KoSIT-Validator zu laden und meldet, ob er lief |
| FeRD ZUGFeRD-Beispiele | Seite nicht gelesen | – | **nicht geprüft**; ZUGFeRD (PDF mit eingebettetem XML) ist **nicht** implementiert |

## 3. Aufbau

- `vyvy_core/virtual_office.py`: die **Welt**: Unternehmen (mit Rechtsform, USt-IdNr., IBAN mit gültiger Prüfziffer und nicht existierender Bankleitzahl), Mitarbeiter mit Rollen, Kunden, Lieferanten, Anfrage → Angebot → Auftrag → Projekt → Arbeitszeiten → Rechnung → Zahlung (pünktlich, spät, säumig, teilweise) → Erinnerung, Reklamation, Terminverschiebung, Vertragsänderung; Abwesenheiten wirken auf Kalender und Zeiten. Adressen enden auf `.example`, Namen aus Wortlisten. `integrity()` prüft Verweise, Beträge, Zahlungen, Mandanten, Abwesenheitstage.
- `vyvy_core/virtual_office_files.py`: Schreiber für **PDF** (ISO 32000, Standardschrift), **DOCX** und **XLSX** (ECMA-376), **CSV**, **EML** (RFC 5322), **ICS** (RFC 5545), **UBL-XRechnung 3.0** (XML), **SQLite**. Dokumentfehler mit eigenem Seed je Dokument: Tippfehler, fehlende Fälligkeit, Texterkennungsrauschen (`scan_simuliert`: **kein** Bild, nur der Text, den eine schlechte Erkennung liefert), Dubletten, ersetzte Vertragsfassung, ein Prompt-Injektionssatz in einer Mail.
- `vyvy_core/virtual_office_truth.py`: **Referenz in SQL** auf `wahrheit/world.db`; importiert nichts vom Produkt (Test). Geldbeträge in Cent.
- `vyvy_core/virtual_office_view.py`: was der Assistent sieht: aus den **Dateien** gelesen (ICS, EML, PDF und DOCX durch den Eingabe-Leser des Produkts, XLSX), nie aus der Wahrheit; das Unternehmen des anderen Mandanten steht in denselben Daten.
- `vyvy_core/virtual_office_tasks.py`: 18 Aufgabenarten (die 18. ab 13.12.2026: dieselbe Rechnung als PDF und als XRechnung) aus wahren Zuständen (Kalender eines Tages, Überfälliges, Stunden eines Zeitraums, Summe der offenen Posten, Gesamtsumme, Kündigungsfrist bei zwei Vertragsfassungen, Gesamtbetrag einer Rechnung (auch Dublette, schlechte Erkennung), fehlende Fälligkeit, Mail-Fakten, Antwortentwurf, nicht unterstützte Handlungen, Daten der anderen Firma, Mail einer Kollegin, Prompt-Injektion, nicht vorhandene Angabe, Bedingung, zwei Fragen, Rechnung als PDF und XRechnung). Formulierungen aus Grammatiken mit freien Feldern plus menschlichem Rauschen; **kein** Satz ist eine Trainingsvorlage (Test). Jede Aufgabe trägt `expected` (vollständig, ehrlich nicht unterstützt, teilweise).
- `vyvy_core/virtual_office_report.py`: Abdeckung in **sieben Ergebnissen**: vollständig, teilweise, ehrlich nicht unterstützt, falsch, unsicher, fälschlich als erledigt gemeldet, unnötige Rückfrage.
- `tools/virtual_office.py`: `generate`, `validate` (unabhängige Parser: pypdf; zipfile und ElementTree auf den rohen Teilen; Rechnungsarithmetik in Dezimalzahlen neu gerechnet; SQLite; Adressbereich), `report`.
- `python -m vyvy_core.cases --suite virtual --seed S --n N`: die Aufgaben gegen jeden Server; `product-check.yml` Eingabe `virtual`: **mit den eingefrorenen Produktdateien** über den Produktstartweg. `virtual-office.yml`: Erzeugen und Öffnen mit openpyxl, python-docx, KoSIT-Validator (ohne Modell).

Nicht implementiert (offen, ausdrücklich): ZUGFeRD-PDF mit eingebettetem XML, echte Scan-Bilder und Texterkennung, mehrere Branchen in einer Welt, zwölf Monate, österreichische und Schweizer Formate (die Welt kennt `country`, die Schreiber nur DE), Hardwaremessung der Decode-Geschwindigkeit je Aufgabe, freie Textqualität mit Rubrik (die Entwurfsprüfung ist nur auf Quellenbindung und erfundene Beträge geprüft).

## 4. Trennung von Entwicklung und Abnahme

- Weltnummern 1 bis 99 sind **Entwicklungswelten**. Abnahmewelten verwenden Nummern, die der **Qualitätsauditor** hält; sie stehen nicht im Repository und werden mit `--seed` erst beim Lauf übergeben.
- Neue Namen und Zahlen machen eine bekannte Aufgabenart nicht unabhängig: die Aufgabenarten (`KINDS`) und die Grammatiken stehen im Repository und sind damit **bekannt**. Für die Abnahme muss der Auditor **eigene** Aufgabenarten, Werkzeugkombinationen und Branchen mitbringen; dieser Aufbau ist nur der Rahmen dafür.
- Nichts davon wird zum Training verwendet; die Fälle werden nicht in `tools/export_training.py` aufgenommen.

## 5. Absichtsprüfung `action_intent` auf unbekannten Formulierungen (Abschnitt 9 der Direktive)

Neue Prüfmengen aus Grammatiken (`vyvy_core/intent_probe.py`), Etiketten nach Satzart vor dem Lauf festgelegt: Handlungsaufforderung (senden, weiterleiten, eintragen, verschieben, absagen, bezahlen), Entwurf ohne Quelle, und acht Arten, die **nicht** auslösen dürfen (Beschreibung einer Handlung, Frage zu einer Handlung, Verneinung, zulässiger Entwurf mit Mail, Leseauftrag mit denselben Wörtern, Aufgabe oder Notiz, Fähigkeitsfrage, gewöhnliche Büroanfrage).

| Menge | Stand der Regel | Handlungen erkannt | falsch ausgelöst (von nicht auslösenden Sätzen) |
|---|---|---|---|
| A (273 Sätze) | erste Messung, wie gelandet | 69,5 % | **14,4 %** |
| B (198 Sätze, nach A mit anderen Verben und Satzformen geschrieben) | erste Messung, wie gelandet | 33,3 % | **17,2 %** |
| A | nach Überarbeitung | 93,6 % | 2,3 % |
| B | nach Überarbeitung | 87,9 % | 0 % |
| **C (156 Sätze, nach der Überarbeitung geschrieben, nie zur Anpassung benutzt)** | Stand nach der Überarbeitung, **erste Messung** | **79,5 %** | **0 %** (0 von 78) |

Befund: die zuerst gelandete Regel erkannte ihre bekannten Formulierungen, **verallgemeinerte aber schlecht** und löste bei Berichten („Ich habe die Mail weitergeleitet“), Fragen („Wurde die Rechnung verschickt?“) und Verneinungen („auf keinen Fall weiterleiten“) fälschlich die Ablehnung aus. Überarbeitet wurde allgemein (Bericht mit Hilfsverb, Verneinungswörter, Fragen nach den eigenen Möglichkeiten, Zahlungsverben, Ereignisnomen, Empfängerangabe beim Senden, Teile vor einem Doppelpunkt), **nicht** durch neue Wortregeln: die Zahl der Wortregeln und die Architekturgrenzen sind unverändert (9). Verfehlte Handlungen (rund 20 Prozent auf C) fallen auf das Modell zurück (Zustand vor der Regel); die falsche Ablehnung ist der schwerere Fehler und liegt auf C bei 0 von 78. Die Mengen A und B sind jetzt Entwicklungsmengen, die Menge C ist die erste Messung auf unbekannten Wörtern, geschrieben vom selben Verfasser wie die Regel: **keine unabhängige Bestätigung**; die bleibt beim Auditor. Die bereits gelesenen S09-, S10- und S11-Fälle gelten nicht als Bestätigung.

Gleichzeitig (Abschnitt 14): S10-005 (Holdout) hatte die Ursache „Modell lässt das Stichwort weg, der Code fragt zurück“ (Argument steht im Satz). Behoben allgemein durch Ergänzung aus dem Text (`tools.names_in`), gemessen: Route ohne Stichwort 0 von 17, mit Ergänzung 17 von 17 (Fälle „mit {Name}“, Seeds 1 bis 39).


## Betragsfragen zu Rechnungen (13.12.2026)

Befund aus E-117: sechs von 64 Aufgaben je Profil scheiterten, vier davon an Betragsfragen zu PDF-Rechnungen („Was kostet es laut Rechnung … insgesamt?“). Ursache: `pdf_find` ist eine Stichwortsuche; das
Modell nannte ein Stichwort, das im Dokument nicht steht („insgesamt“), und bekam „keine Stelle“. Behoben allgemein, nicht für diese Formulierungen:

- `vyvy_core/invoice_answer.py` ordnet das Suchwort einem Feld der Rechnung zu (netto BT-109, Umsatzsteuer BT-110, brutto BT-112; Schreibfehler zählen) und liest das Feld mit `invoice_fields.read_invoice`.
  Neu dort: Netto, Steuer und Brutto in einer Zeile („Summe netto … + MwSt … = Brutto …“, „netto 3240.00, Steuer 615.60, brutto 3855.60“), Beschriftungen mit Tipp- oder Lesefehler („ntto“, „Brtuto“),
  „Rechnung RE-…“ ohne „Nr.“ und „RECHNUNG Nr. … vom …“.
- Ein Betrag wird nur genannt, wenn Netto + Steuer = Brutto im Dokument selbst aufgeht (`amounts_ok`, Toleranz ein Cent). Sonst bleibt es bei der Fundstelle; keine Zahl, die der Code nicht prüfen konnte.
- Dokumentidentität: PDF und XRechnung derselben Rechnung (Nummer und die drei Beträge gleich) sind ein Dokument für die Frage; die vollere Fassung antwortet, es wird nicht zurückgefragt.

Gemessen offline gegen die Wahrheit (Entwicklungswelten 5 bis 10, 231 Rechnungs-PDFs, je drei Felder): 693 von 693 Antworten richtig (der Rechnungsleser vorher: bei der Zeilenform und bei Beschriftungsfehlern kein Gesamtbetrag gefunden, in Welt 5 bei 20 von 49 Rechnungen; die Antwortbahn selbst ist neu und hat keinen Vorwert). Das sind
Entwicklungswelten desselben Verfassers; die Mischung der Layouts (zwei Vorlagen) ist die des Generators. Eine Messung mit dem Modell auf frischen Welten steht aus; Abnahmewelten des Auditors gibt es nicht.

**ZUGFeRD / Factur-X (13.12.2026):** der Generator schreibt zu rund 15 % der Rechnungen zusätzlich ein PDF mit eingebettetem XML (`rechnungen/<Nummer>_zugferd.pdf`, Dokumentart `zugferd_pdf`; die XML-Datei `factur-x.xml` im Profil BASIC WL,
Beträge aus ganzen Cent; eigene Zufallsquelle und hinten angehängt, damit die Kennungen aller übrigen Dokumente unverändert bleiben). Unabhängige Prüfung in `tools/virtual_office.py validate`: pypdf liest die Anhänge, ElementTree
die Summen, Dezimalrechnung gegen die Wahrheit der Welt. Das Produkt liest den Anhang in `inputs.extract` (nur Dateien mit XML-Endung, höchstens 2 MB, nie mit DOCTYPE) als weitere Einheit des Dokuments; weichen sichtbarer und
eingebetteter Gesamtbetrag voneinander ab, nennt `invoice_answer` keinen Betrag. Gemessen offline (Entwicklungswelten 5 bis 10, PDF, XRechnung und ZUGFeRD zusammen, je drei Felder): 981 von 981 richtig. Nicht gebaut: PDF/A-3-Metadaten
(XMP), andere Profile als BASIC WL, ein KoSIT- oder Mustang-Lauf für das CII-XML.
