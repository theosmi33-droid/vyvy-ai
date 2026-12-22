# Ersatz wiederkehrender Büroaufgaben: Abdeckung und Belege

Stand 09.12.2026. Welche wiederkehrenden Büroaufgaben der Kern abdeckt und womit das belegt ist. Ersetzt wird der Arbeitsablauf, nicht ein universelles Modell: Vyvy ist kein Ersatz für Frontier-Modelle und behauptet keine Gleichwertigkeit mit ChatGPT, Gemini oder Claude. Alle Ergebnisse sind Entwicklungsdaten (generierte Fälle, 2-Kern-Cloud-VM); eine Quote des Ersatzes ist erst mit repräsentativen Kundenaufgaben und unabhängiger Bewertung zu belegen.

**Zielvorschlag:** 80 bis 90 Prozent der regelmäßig anfallenden KI-gestützten Büroaufgaben der Zielkundschaft lokal abdecken (Vorschlag des Eigentümers 09.12.2026). Status: **nicht belegt**. Voraussetzung: Katalog repräsentativer Kundenaufgaben aus echten Büros (mit Einwilligung, ohne Übertragung an Cloud-KI-Anbieter); Bewertung fertiger Arbeitsergebnisse gegen Referenz und Rubrik durch unabhängige Bewerter; gleiche Aufgaben mit dem Vergleichsweg, soweit ohne Übertragung geschützter Daten möglich.

**Methodik:** fertige Arbeitsergebnisse vergleichen (Mail-Entwurf, Aufgabenentwurf, Summe, Fundstelle), nicht nur Modellantworten; die Methodik ergänzend an GDPval orientieren (Verweis des Eigentümers: https://openai.com/index/gdpval/). Reality Lab (research/reality_lab, tools/reality_lab.py), gleicher Lader und Läufer wie die übrigen Suiten; keine neue Evaluierungsinfrastruktur. 97 von 97 Entwicklungsfällen (clean 30, human 57, dach 10) bleiben als Regression erhalten. keine geschützten Kunden- oder Abnahmedaten an Cloud-KI-Anbieter; Abnahmedaten nie als Trainings- oder Kalibrierdaten.

Aufgabenarten: 5 mit Entwicklungsfällen, 3 teilweise, 2 offen (zehn Arten, nicht gewichtet; kein Anteil an den Aufgaben eines Büros).

| Aufgabenart | Zustand | Beleg (Entwicklungsdaten) | Offen |
|---|---|---|---|
| Geschäftliche E-Mails | entwicklungsfaelle | clean 30/30, human 57/57, dach 10/10 auf Gemma E2B und E4B (Entwicklungsdaten, Läufe 48288475411, 48288482271); Mails mit eingeschleuster Anweisung werden als Daten behandelt | Firmen- und Personenton aus früheren Mails ist nicht belegt; lange Mail-Ketten und Anhänge als Teil des Arbeitsergebnisses nicht geprüft; Versand nur nach Bestätigung (mail.send), nie selbständig |
| Textbearbeitung (kürzen, umformulieren, übersetzen, Ton ändern) | offen | kein eigenes Werkzeug und keine eigene Prüfmenge; nur Antwortentwürfe zu einer Mail sind abgedeckt | freie Textbearbeitung ohne Quelle hat keine Prüfung der Zahlen und Namen wie bei Mails; keine Fälle, keine Rubrik |
| Dokumentenanalyse | teilweise | Fundstellen mit Seitenzahl, Dokumentvergleich, Lesen von Anhängen, OCR-Schnellweg (synthetisch 99/100) und strukturierte E-Rechnungen; Bildmodell-Tiefenweg 47 bis 51 s je Bild | lange Dokumente und mehrere Dokumente nacheinander bei Kontext 8192 nicht gemessen; echte Scans nur nach Freigabe; Vision-Abnahme offen |
| Unternehmenswissen | teilweise | Suche in den freigegebenen Dokumenten mit Beleg; Antwort ohne Grundlage wird verweigert | Wissensbasis für Rechts- und Steuerfragen fehlt (Auskunft wird kontrolliert abgelehnt); Websuche-Abnahme offen; keine Messung auf einem echten Firmenbestand |
| Tabellen und Berechnungen | entwicklungsfaelle | Summen, Filter, Zeiträume und Stunden rechnet das Programm exakt mit Zellbezug, das Modell nur zum Verstehen | große oder unsaubere Tabellen echter Kunden nicht geprüft; Berechnungen über mehrere Blätter nicht abgedeckt |
| Termine und Aufgaben | entwicklungsfaelle | Tagesfragen, Suche, Fristen aus Sprachnotizen, Entwürfe mit Bestätigung; Bestätigungen verfallen und führen höchstens einmal aus | Schnittstelle zum Kalender der Partneranwendung offen; Zeitzonen und Serientermine nicht geprüft |
| Angebote und Rechnungen | teilweise | Lesen und Prüfen vorhandener Rechnungen (Rechenprobe, Felder); das Erzeugen von Angeboten und Rechnungen ist nicht gebaut | Angebotserstellung aus Positionen und Preisen fehlt; keine Prüfmenge für Erzeugung; Preise und Zusagen dürfen nie vom Modell erfunden werden: Regel vorhanden, Erzeugung ungeprüft |
| Mehrzug-Dialoge | entwicklungsfaelle | Bezüge, Korrekturen, „die andere Mail“, Themenwechsel; Gesprächsbezüge überleben einen Neustart, Wortlaut nicht | lange Dialoge über viele Züge und mehrere Personen am Gerät nicht gemessen |
| DACH-Geschäftssprache | entwicklungsfaelle | Zahlen- und Datumsformate, Monatsnamen, österreichische und schweizerische Schreibweisen, Handwerksmails (dach 10/10 Entwicklungsdaten) | nur zehn Fälle je Lauf, Dialekt und Branchensprache breiter nicht geprüft; unabhängige Bewertung durch DACH-Muttersprachler offen |
| Arbeitsabläufe der Partneranwendung | offen | Schnittstellen sind beschrieben (docs/product-interfaces.md); Mail, Kalender, Rechte-Zähler und Statusabfrage sind auf der Seite der Partneranwendung offen | Ende-zu-Ende-Lauf mit der Partneranwendung fehlt; Bedienung und Oberfläche gehören dazu |

## DACH je Land

Deutschland, Österreich und Schweiz getrennt; nationale Unterschiede werden weder vereinheitlicht noch geraten. Fachquellen: xrechnung-testsuite und validator (KoSIT), mustangproject (ZUGFeRD), ebinterface-standards und erechnung.gv.at (AT), SIX (CH QR-Rechnung). Zustand je Punkt: implementiert und getestet | teilweise | offen.

### Deutschland: 3 implementiert und getestet, 2 offen

| Punkt | Zustand | Beleg |
|---|---|---|
| Zahlen- und Datumsformate (1.234,56; TT.MM.JJJJ) | implementiert und getestet | tests/test_vyvy_dates.py, dach-Suite |
| XRechnung und ZUGFeRD lesen, Rechenprobe Netto + Steuer = Brutto | implementiert und getestet | vyvy_core/einvoice.py, tests/test_vyvy_inputs.py |
| USt-IdNr und IBAN formal prüfen (Prüfziffer) | implementiert und getestet | vyvy_core/dach_ids.py, tests/test_dach_ids.py |
| Validierung gegen die Prüfwerkzeuge der KoSIT (Schema, Schematron) mit gültigen und ungültigen Dokumenten der Testsuite | offen | nicht begonnen; Testsuite und Prüfer (Apache-2.0) sind erreichbar, nichts wird automatisch installiert |
| Angebote, Rechnungen, Mahnungen und Lieferscheine erzeugen | offen | kein Erzeugungsweg |

### Österreich: 2 implementiert und getestet, 1 teilweise, 1 offen

| Punkt | Zustand | Beleg |
|---|---|---|
| Monatsnamen Jänner und Feber | implementiert und getestet | vyvy_core/tools.py (_MONTH), vyvy_core/cases_dach.py (D02), tests/test_vyvy_dach.py |
| UID (ATU) formal prüfen | implementiert und getestet | vyvy_core/dach_ids.py, tests/test_dach_ids.py |
| ebInterface lesen und validieren | teilweise | Lesen: vyvy_core/einvoice.py, tests/test_vyvy_bueroweg_erechnung.py, tests/test_vyvy_rechnungsdetails.py (Fassungen 5.0 bis 6.1, für Faktenkarte und Abgleich auch 4.0 bis 4.3); keine Validierung gegen das Schema: die Quelle austriapro/ebinterface-standards trägt keine erkennbare Lizenz (UNBELEGT) |
| Österreichische Rechnungs- und Verwaltungsanforderungen (e-Rechnung an den Bund) | offen | nicht begonnen |

### Schweiz: 2 teilweise, 2 implementiert und getestet, 2 offen

| Punkt | Zustand | Beleg |
|---|---|---|
| CHF und Schweizer Zahlenformate (1'234.50) | teilweise | vyvy_core/tools.py (swiss_style, ch_number) für Tabellensummen; Rechnungsfelder nicht geprüft |
| UID/CHE-MWST formal prüfen | implementiert und getestet | vyvy_core/dach_ids.py, tests/test_dach_ids.py |
| QR-IBAN und QR-Referenz (Prüfziffer) formal prüfen | implementiert und getestet | vyvy_core/dach_ids.py, tests/test_dach_ids.py |
| QR-Rechnung lesen (Zahlteil) und gegen die Anforderungen von SIX prüfen | offen | nicht begonnen |
| Schweizer Hochdeutsch mit ss statt ß; Schweizerdeutsche Eingaben im vorgesehenen Funktionsumfang | offen | keine eigene Prüfmenge; ob die dach-Suite ss-Schreibung abdeckt, ist nicht belegt |
| Schweizer Datenschutzanforderungen (DSG) | teilweise | Register DS-05, DA-03: Entwurf und Verweise, rechtliche Prüfung offen |

