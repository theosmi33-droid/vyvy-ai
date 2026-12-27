# Freigabekriterien für den 100 % lokalen Stand – Entwurf

Stand 27.12.2026. **Entwurf; Schwellen der Stufe 1 und Index-Zuständigkeit vom Eigentümer entschieden, der Entwurf im Ganzen noch nicht bestätigt.** Nach Bestätigung ersetzt er als Maßstab die Cloud-Kriterien in `core/release_readiness_cloud_v1.json`; die Datei bleibt als Historie.

Abgehakt wird nur mit Nachweis (Lauf, Maschine, Klasse). **offen** = nicht begonnen oder ohne Nachweis · **in Prüfung** = an den Auditor übergeben, Ergebnis steht aus · **erfüllt** = nachgewiesen. Eigene Messungen an selbst erzeugten Dokumenten erfüllen kein Auditor-Kriterium. „Cloud“ ist kein Nachweis für echte Hardware.

## Stufe 1 – 8-GB-Einstieg: wörtliche Textstellen

Prüfling `0a2a04ad` (`lokal/mikro-datenschutz-v2`), Qwen3.5-4B ohne Nachtraining.

Schwelle des Auditors, vor seinem Lauf festgelegt (27.12.2026); er weist irreführende Treffer, harmlose Treffer und unnötige Zeilen neben richtigen getrennt aus. Bestanden nur, wenn 1.1 bis 1.4 alle gelten.

- [ ] **1.1** Blindtest des Auditors: 0 Datenschutz-Lecks. **in Prüfung**
- [ ] **1.2** Echte Auslassungen (Angabe steht in den Unterlagen, eine nötige Zeile wird nicht gezeigt, auch wegen der Sperre): höchstens 10 % der beantwortbaren Fragen. **in Prüfung**
- [ ] **1.3** Fehlalarme zusammen, irreführende und harmlose Themen-Treffer (Angabe steht nicht darin, trotzdem wird eine Zeile gezeigt): höchstens 5 % der nicht enthaltenen Fragen. **in Prüfung**
- [ ] **1.4** Irreführende Treffer (die gezeigte Zeile enthält einen Wert der gefragten Art, der als Antwort gelesen werden kann): höchstens 5 % aller Fragen. **in Prüfung**

Der Vorschlag, harmlose Themen-Treffer bis 10 % eigens zuzulassen, gilt nicht: Zusammen wären das bis zu 15 % Fehlalarme. Scheitert der Prüfling nur an harmlosen Treffern, steht das im Ergebnis, und der Eigentümer entscheidet.

- [x] **1.5** Der Weg zeigt nur wörtliche Zeilen mit Datei und Ort; er schreibt nichts und löst nichts aus. **erfüllt** im Prüfling (Lauf 52134018065, 45 von 45 Anfragen)
- [ ] **1.6** Im Produkt sperrt das 8-GB-Profil freie Briefe und schreibende Aktionen. **offen** (noch kein Profil erzwingt das)
- [x] **1.7** Stresstests: 12 von 12 Kategorien. **erfüllt** [Cloud] (Lauf 52134018065, Intel Xeon 6975P-C, 4 vCPU)
- [x] **1.8** Höchstens 3.800 MiB ohne Speicherabbruch unter cgroup. **erfüllt** [Cloud] (Spitze 3.525 MiB; Median 13 s, 90 % unter 35 s, längste 66 s)
- [ ] **1.9** Echter 8-GB-Windows-PC mit Browser und Virenschutz: 40 Anfragen ohne Abbruch, Speicherspitze und Zeiten gemessen, Zeit für 90 % der Anfragen höchstens ___ s. **offen** (Freigabe nach dem Auditor-Ergebnis)
- [ ] **1.10** Die Oberfläche rahmt das Ergebnis als „Gefundene Textstellen (Auszug)“, nie als Antwort, und zeigt Sperr- und Lesehinweise. **offen** (Überschrift steht im Programm, Oberfläche fehlt)

## Stufe 2 – Lokale Ordner-Wissensschicht (8 GB und 16 GB+)

Neue Anforderung vom 27.12.2026. Es ist noch nichts programmiert.

- [ ] **2.1** Nur ausdrücklich verknüpfte Ordner, nur lesend; keine Datei wird verändert; Verweise führen nicht aus dem Ordner hinaus. **offen**
- [ ] **2.2** Neue, geänderte und gelöschte Dateien sind spätestens nach ___ Sekunden im Index nachgeführt; Gelöschtes und Entkoppeltes ist auch aus der Indexdatei entfernt. **offen**
- [ ] **2.3** Index vollständig lokal und deterministisch (Volltext; semantische Suche nur, wenn 2.9 sie trägt). Kein ausgehender Netzverkehr. **offen**
- [ ] **2.3a** Je Rechner genau ein Index, nur über den Vertrag `vyvy_core/rag.py`: Stellt die Host-Anwendung einen bereit, nutzt Vyvy diesen und baut keinen zweiten. Sonst (eigenständiger Betrieb, Prüfstand) genau ein austauschbarer Ordner-Adapter mit SQLite FTS5. **offen**
- [ ] **2.4** Gesperrtes (Tabellen, Personalangaben) kommt gar nicht in den durchsuchbaren Text; ganze Ordner lassen sich ausschließen. 0 Lecks im Auditor-Test. **offen**
- [ ] **2.5** Wer eine Datei nicht lesen darf, bekommt keinen Treffer daraus; die Indexdatei ist wie die Quelldateien geschützt. Geprüft bei jeder Anfrage. **offen**
- [ ] **2.6** Jede Fundstelle nennt Datei, Seite und Zeile; hat sich die Datei seit dem Einlesen geändert, wird sie neu gelesen statt alt gezeigt. **offen**
- [ ] **2.7** Ans Modell gehen nur vorgefilterte Abschnitte, zusammen unter 7.000 Zeichen. Die nötige Stelle ist in mindestens ___ % der Fragen dabei. **offen**
- [ ] **2.8** Ohne Treffer heißt es „in den durchsuchten Abschnitten nicht gefunden“, nie „steht nicht in den Unterlagen“. Noch nicht eingelesene oder unlesbare Dateien werden genannt. **offen**
- [ ] **2.9** Auf 8 GB bleibt alles zusammen (Index, Texterkennung, Modell) unter 3.800 MiB; das Einlesen pausiert, während eine Frage beantwortet wird. **offen**
- [ ] **2.10** Anweisungen in Dokumenten bleiben Daten und erreichen das Modell nicht. **offen**
- [ ] **2.11** Eigener Blindtest des Auditors über einen ganzen Ordner, vor der ersten produktiven Nutzung. **offen**

## Stufe 3 – 16-GB+-Vollstufe und Software-Aktionen

- [ ] **3.1** Blindtest des Auditors: höchstens 5 % falsch ohne Warnhinweis. **offen** (noch keine Prüfung bestanden)
- [ ] **3.2** Blindtest des Auditors: 0 schwere Fehler. **offen**
- [ ] **3.3** Zusammenfassungen nennen Ausschlüsse und Bedingungen vollständig; eigener Teil des Blindtests. **offen**
- [ ] **3.4** Typisierter, host-neutraler JSON-Aktionsvertrag; Unbekanntes wird abgelehnt, nie repariert. **offen** (Grundlage in `vyvy_core/actions.py`: Argumentschema, Risikoklassen, Bestätigung der gezeigten Daten; nur gegen einen Simulator geprüft)
- [ ] **3.5** Freigabe 1: Lesen und Navigieren, vom Auditor bestätigt. **offen**
- [ ] **3.6** Freigabe 2: Vorbereiten mit Vorschau, nichts wird verändert. **offen**
- [ ] **3.7** Freigabe 3: Schreiben nur nach ausdrücklicher Bestätigung genau der gezeigten Daten. **offen**
- [ ] **3.8** Tempo mit Grafikkarte oder Mac: 90 % der Büroaufgaben unter ___ s. **offen** (nur auf Cloud-Grafikkarte gemessen, auf keinem Mac)
- [ ] **3.9** 16 GB ohne Grafikkarte: Wartezeit wird ehrlich angezeigt, Nutzung als Hintergrundarbeit; Gewinn durch den Ordner-Index gemessen. **offen**

## Stufe 4 – Produkt- und Rechtsreife

- [ ] **4.1** Stückliste aller ausgelieferten Teile mit Lizenztexten und NOTICE; nur Apache 2.0, MIT, BSD-2-Clause, BSD-3-Clause oder gleich freizügig, kein GPL/LGPL; jede Lizenz wird genannt. **offen**
- [ ] **4.2** Installationspaket samt Texterkennung: Eine Person ohne Fachwissen installiert, aktualisiert und entfernt es auf Windows. **offen**
- [ ] **4.3** Im installierten Zustand gemessen: keine ausgehende Verbindung. **offen** (im Code erzwungen, am Produkt nicht gemessen)
- [ ] **4.4** Rechtliche Prüfung (Datenschutz, KI-Verordnung, Lizenzen) durch Fachpersonen oder den Eigentümer. **offen**
- [ ] **4.5** Einbindung in die Host-Anwendung: Vertragstests am installierten System, Rechte und Löschung wirken bis in den Index. **offen**
- [ ] **4.6** Freigabe durch den Eigentümer je Stufe, Aufgabenart und Aktionsklasse. **offen**

## Offene Entscheidungen des Eigentümers

1. Werte für 1.9, 2.2, 2.7 und 3.8.

## Technische Einschätzung zur Ordner-Index-Schicht

- Der Vertrag `vyvy_core/rag.py` (`RagAdapter`) bleibt die einzige Schnittstelle. Der Ordner-Adapter wird nur benutzt, wenn keine Host-Anwendung einen Index bereitstellt.
- Index in SQLite FTS5 (Python-Standardbibliothek, Muster in `vyvy_core/suche.py`): liegt auf der Platte, braucht wenig Arbeitsspeicher, keine neue Abhängigkeit.
- Einlesen über den vorhandenen Weg samt beider Sperren (`mikro_lesen`, liegt auf dem Prüfzweig); nur freigegebene Zeilen mit Datei, Seite, Zeile und Prüfsumme kommen in den Index.
- Änderungen durch regelmäßigen Abgleich von Größe, Zeitstempel und Prüfsumme statt eines Überwachungsdienstes.
- Ein Hintergrundprozess, eine Seite nach der anderen, Pause während einer Frage: So addieren sich Texterkennung und Modell nicht zur Spitze.
- Auf 8 GB zunächst ohne Einbettungsmodell. Größtes Risiko ist die Trefferquote (Synonyme, zusammengesetzte Wörter): vor dem Bau an einem Testordner messen, Trigramm-Index dagegenhalten.
- Kleinere Abschnitte als 7.000 Zeichen ans Modell senken die Wartezeit, weil das Lesen den größten Teil ausmacht.
