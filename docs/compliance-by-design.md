# Compliance by Design: Einordnung, Rollen, Grundsätze

Stand 09.12.2026. Technische Festlegung des Produkts, **keine Rechtsberatung** und kein Konformitätsnachweis. Rechtliche Freigabe bleibt beim Owner beziehungsweise bei qualifiziertem Fachpersonal. Die überprüfbaren Einzelanforderungen mit ihren Nachweisen stehen in `core/compliance_register.json` (Prüfung: `python tools/compliance_check.py`); die Pflichten der KI-Verordnung im Einzelnen in `docs/ai-act-product-contract.md`.

## Risikoklassifizierung

Vyvy AI ist ein lokaler Büro-Assistent (Termine, Aufgaben, Mails, Dokumente, Tabellen, Entwürfe, Suche in eigenen Daten) mit Werkzeugen und menschlicher Bestätigung jeder Aktion.

| Einordnung | Anwendung | Folge im Produkt |
|---|---|---|
| Verboten (Art. 5) | Emotionserkennung am Arbeitsplatz, Bewertung nach sozialem Verhalten | wird nicht angeboten, Anfrage wird mit Grund abgelehnt |
| Hochrisiko (Art. 6, Anhang III) | Auswahl und Bewertung von Bewerbern und Beschäftigten, Entscheidungen über Arbeitsverhältnisse, Kreditwürdigkeit natürlicher Personen | **ausgeschlossen**, nicht angeboten; Aufnahme nur nach gesonderter rechtlicher und technischer Prüfung |
| Transparenzpflichtig (Art. 50) | Interaktion mit einer KI, KI-erzeugte Texte | Hinweis in der Oberfläche, maschinenlesbare Kennzeichnung, Entwurfsmarke |
| Übrige Büroarbeit | Zusammenfassen, Suchen, Entwerfen, Ordnen nach Name oder Datum | keine besonderen Pflichten über Transparenz, Datenschutz und Sicherheit hinaus |

Die Einordnung gilt für den vorgesehenen Zweck. Ein Betreiber, der das Produkt zu einem anderen Zweck einsetzt, verändert die Einordnung; der Zweckwächter ist deshalb nur eine von mehreren Schichten (siehe Produktvertrag).

## Rollen (zur Prüfung durch Fachpersonal)

| Rolle | Wer | Anmerkung |
|---|---|---|
| Anbieter des KI-Systems | Vyvy AI (Owner) | stellt das System unter eigenem Namen bereit |
| Betreiber | das Büro, das die Partneranwendung mit Vyvy AI einsetzt | verantwortlich für Zweck, Aufsicht und Unterrichtung der Nutzer |
| Anbieter des KI-Modells | der Hersteller der Ausgangsgewichte (derzeit Google für Gemma 4, Alibaba/Qwen für Qwen3.5) | Pflichten für Modelle mit allgemeinem Verwendungszweck liegen bei ihm; Lizenz Apache-2.0 |
| Verarbeiter im Sinn der DSGVO | je nach Vertrag Anbieter oder Partner | Auftragsverarbeitung schriftlich klären, bevor Kundendaten über Entwicklungstests hinausgehen |
| Partneranwendung | liefert Oberfläche, Rollen und Daten | Hinweis- und Aufsichtspflichten in der Oberfläche sind dort nachzuweisen |

Offen: ob eine Änderung der Gewichte (bisher nur Quantisierung, kein Nachtraining) die Anbieterrolle für das Modell selbst auslöst. Fachprüfung.

## Datensouveränität (Grundsätze, Nachweise im Register)

Lokale Verarbeitung als Standard; keine verpflichtende Hersteller-Cloud; keine unbemerkte Telemetrie (im Kern öffnen nur drei benannte Module eine Verbindung (Client, Zeitmessung, Gesundheitsprüfung des Wächters), alle zum lokalen Modellserver, per Test erzwungen; die Websuche geht über einen austauschbaren Adapter des Wirts); keine Weitergabe von Kundendaten; kein Nachtraining mit Kundendaten ohne Rechtsgrundlage; Mandanten- und Personentrennung; Löschen und Aufbewahrung begrenzt; datensparsame Protokollierung; kontrollierter Netzzugang (Websuche nur eingeschaltet, mit sichtbarer, bereinigter Anfrage); menschliche Freigabe sensibler Aktionen. Kostenlose Entwicklungs-Clouds nur mit synthetischen oder rechtmäßig nutzbaren Daten.

## DACH

Deutschland, Österreich und Schweiz haben eigene Datenschutz- und Steuerregeln (BDSG, DSG AT, DSG CH, jeweilige Umsatzsteuer- und Rechnungsregeln). Das Produkt macht keine Rechts- oder Steuerauskunft aus Modellgewichten; solche Aussagen kommen nur aus gepflegten, datierten Quellen oder werden abgelehnt (Register DA-01). Die Zuordnung der nationalen Besonderheiten ist Aufgabe von Fachpersonal (DA-02).
