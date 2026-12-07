# RAG- und Schnittstellen-Bestandsaufnahme der Partneranwendung

Stand 07.12.2026. Zweck: trennen, was belegt vorhanden ist, was der Auftrag behauptet und was die Engine neu braucht. Quellen: die öffentlichen Produktseiten (Funktionsübersicht und Seite zur lokalen Assistenz). Der Quellcode und die internen Schnittstellen der Partneranwendung liegen außerhalb dieses Repositorys und außerhalb der hier freigegebenen Bereiche; sie wurden nicht gelesen und nicht verändert.

## Öffentlich belegt

| Bereich | Belegte Aussage |
|---|---|
| Suche | Volltextsuche findet Dokumente über ihren Text |
| E-Mail | mehrere vorhandene Postfächer gemeinsam, nur Nachrichten der letzten 14 Tage, Anhänge per Upload |
| Kalender | persönliche und Team-Kalender, Buchung von Räumen und Geräten, Konflikte werden gehalten |
| Aufgaben | Fälligkeit, Erinnerung, Verantwortliche, Wiederholung, Wiedervorlage |
| Projekte | Board mit Meilensteinen und Beteiligten, Zeit je Projekt und Person |
| Zeiterfassung | Timer, Tages- und Wochenübersicht |
| Lokale KI | Standard ist die lokale Laufzeit, einfache Datenfragen und Tabellensummen beantwortet das Programm selbst, Aktionen nach Bestätigung und protokolliert, externe KI nur per Schalter, mindestens 8 GB Arbeitsspeicher |
| Betrieb | Desktop-Anwendung für Windows und macOS, eine Installation je Standort |

## Vom Auftraggeber genannt, hier nicht belegbar

Ein RAG-Server und weitere direkte Schnittstellen. Öffentlich steht dazu nichts. Bis eine Schnittstellenbeschreibung vorliegt, gilt jede Fähigkeit unten als „zu klären“.

## Was die Engine braucht (Vertrag des austauschbaren Adapters, `vyvy_core/rag.py`)

| Fähigkeit | Anforderung | Stand |
|---|---|---|
| Retrieval mit Quellenreferenz | je Treffer Text, Dokumentkennung, lesbare Fundstelle, Mandant | Vertrag und Testimplementierung vorhanden; Anbindung zu klären |
| Volltext, Semantik, Metadatenfilter | mindestens Volltext; Semantik und Filter wünschenswert | Volltext öffentlich belegt, Rest zu klären |
| Mandanten- und Rollentrennung | Prüfung in der Anwendung; die Engine prüft jeden Treffer zusätzlich | Engine-Seite umgesetzt und getestet |
| Objektberechtigung | Antwort je Person und Objekt | zu klären |
| Aktualisierung und Löschung | Löschung wirkt sofort auf die Suche | Testimplementierung belegt das Verhalten; Anbindung zu klären |
| Gesprächsgedächtnis | persistent, nur für Person und Mandant, mit Herkunft je Eintrag | Engine-Schicht vorhanden; Speicherort zu klären |
| Live-Datenzugriff | Kalender, Aufgaben, Zeit, Projekte als autorisierte Werkzeuge | Werkzeugvertrag vorhanden (`vyvy_core/data.py`); Anbindung zu klären |
| Dokumentimport | gemeinsames Eingabeformat mit Extraktion, Verweisen und Warnungen | Eingabe-Engine vorhanden (`vyvy_core/inputs.py`) |

Keine zweite Wissensdatenbank wird gebaut, solange die Anwendung eine geeignete bereitstellt. Eine Umgehung von Sperren oder Berechtigungen ist ausgeschlossen.
