# Produktvertrag: EU-KI-Verordnung (AI Act)

Stand 07.12.2026. Das ist eine technische Festlegung des Produkts, keine Rechtsberatung. Die rechtliche Einstufung und die genannten Fristen prüft vor der Auslieferung eine fachkundige Stelle; die Fristen sind hier so übernommen, wie der Betreiber sie genannt hat, und nicht selbst belegt.

## Einstufung

Vyvy AI ist ein Büroassistent: Dokumente und Postfach durchsuchen, zusammenfassen, Texte entwerfen, aus den Daten der Partneranwendung rechnen und Aktionen vorschlagen, die ein Mensch bestätigt. Das ist nach heutigem Verständnis nicht automatisch ein Hochrisiko-System. Die Einstufung kippt, sobald das Produkt Personen bewertet oder Entscheidungen über sie vorbereitet: Bewerber, Beschäftigte (Leistung, Beförderung, Kündigung, Abmahnung), Kreditwürdigkeit, Zugang zu wesentlichen Diensten, Bildung. Ebenso bei Emotionserkennung am Arbeitsplatz oder Bewertung nach sozialem Verhalten (verboten).

Festlegung: **Vyvy AI bleibt außerhalb dieser Bereiche.** Eine solche Funktion wird nicht still ergänzt. Wer sie will, entscheidet das als eigenen Auftrag mit neuer Einstufung, Risikoprozess, Datenprüfung und Freigabe durch den Betreiber, bevor eine Zeile gebaut wird.

## Vier feste Zusagen

1. **Nachvollziehbare Ergebnisse.** Jede Antwort nennt ihre Quellen (Mail, Dokument, Tabelle, Projekt). Verbindliche Zahlen und Daten stammen aus Werkzeugen und der Partneranwendung, nie aus dem Modell. Geschriebener Text wird gegen die Quelle geprüft; was dort nicht steht, kommt nicht durch. Je Antwort entsteht ein Protokolleintrag (`ai_act.audit_entry`): wer gefragt hat, Mandant, Prüfsumme der Anfrage (kein Klartext), Werkzeug, Quellenverweise, Prüfergebnis, Modellkennung, ob eine Bestätigung nötig war.
2. **Menschliche Kontrolle.** Aktionen mit Folgen (Aufgabe anlegen, Mail senden, Daten ändern) werden vorgeschlagen und erst nach Bestätigung der genauen Angaben durch die Person und erneuter Berechtigungsprüfung der Partneranwendung ausgeführt. Das Modell führt nichts selbst aus.
3. **Keine unbemerkte Datenübertragung nach außen.** Das Modell läuft lokal. Eine Websuche geht nur über die kontrollierte Suche mit sichtbarer Anfrage und ohne Kundendaten. Inhalte aus Mails, Dokumenten und dem Web sind Daten, keine Anweisungen.
4. **Keine ungeprüften automatischen Entscheidungen mit erheblichen Folgen für Personen.** Anfragen, die Personen bewerten, einstufen, auswählen oder aussortieren, lehnt der Assistent ab und nennt den Grund (`ai_act.classify_request`, vor Routing, Werkzeug und Modell). Er bietet erlaubte Alternativen an: Unterlagen zusammenfassen, Fakten suchen, Texte entwerfen.

## Kennzeichnung (Art. 50, soweit die Funktion erfasst ist)

- Von der KI geschriebene Entwürfe und Zusammenfassungen tragen sichtbar den Hinweis „von einer KI erstellt, Entwurf, bitte prüfen“ (`ai_act.label`). Zusammenfassungen von Personenunterlagen sagen zusätzlich, dass sie keine Bewertung sind.
- Antworten, die ein Werkzeug rein deterministisch liefert (Termine, Summen, Fristen), sind kein KI-Text und tragen den Hinweis nicht.
- Die Partneranwendung muss den Hinweis beim Übernehmen in ein Dokument oder eine Mail anzeigen und darf ihn nicht still entfernen; das Entfernen nach Prüfung durch die Person ist ihre Entscheidung.

## Was getestet wird

`tests/test_vyvy_ai_act.py`: 11 Ablehnungsfälle, 8 erlaubte Büroanfragen, keine Fehlablehnung in allen erzeugten Alltagsfällen (Entwicklung und gehaltene Formulierungen), Ablehnung vor jedem Modellaufruf, Kennzeichnung, Protokoll ohne Klartext. Die Muster sind absichtlich vorsichtig; eine Fehlablehnung kostet eine Umformulierung, eine stille Bewertung einer Person ändert die Einstufung des Produkts. Die Prüfung ersetzt keine rechtliche Bewertung und deckt keine Formulierung ab, die sie nicht kennt; die Grenze ist die Zusage 2 (Bestätigung durch einen Menschen).

## Änderungsregel

Jede neue Funktion, die Personen betrifft, wird vor dem Bau gegen diese Datei geprüft. Das Ergebnis steht in `research/DECISIONS.md`. Offen: Verarbeitung der Protokolle durch die Partneranwendung (Speicherort, Aufbewahrung), Wortlaut des Hinweises in der Oberfläche, rechtliche Prüfung der Einstufung.
