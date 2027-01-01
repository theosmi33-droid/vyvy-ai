# Freigabekriterien für den 100 % lokalen Stand

Stand der Haken: 31.12.2026. **Vom Eigentümer am 31.12.2026 als die 37 Freigabekriterien bestätigt.** Sie ersetzen als Maßstab die Cloud-Kriterien C01–C17 in `core/release_readiness_cloud_v1.json`; jene Datei ist historisch. Nachweise aus eigenen Läufen und Tests; kein Haken ist eine Freigabe. (Der Dateiname bleibt wegen bestehender Verweise.)

Abgehakt wird nur mit Nachweis (Lauf, Maschine, Klasse). **offen** = nicht begonnen oder ohne Nachweis · **in Prüfung** = an den Auditor übergeben, Ergebnis steht aus · **erfüllt** = nachgewiesen. Eigene Messungen an selbst erzeugten Dokumenten erfüllen kein Auditor-Kriterium. „Cloud“ ist kein Nachweis für echte Hardware.

## Stufe 1 – 8-GB-Einstieg: wörtliche Textstellen

Prüfling `0a2a04ad` (`lokal/mikro-datenschutz-v2`), Qwen3.5-4B ohne Nachtraining.

Die genannten Prüflinge sind die Stände, an denen gemessen wurde; an den Auditor geht als Nächstes erst der eingefrorene Gesamtstand. Schwelle des Auditors, vor seinem Lauf festgelegt (27.12.2026); er weist irreführende Treffer, harmlose Treffer und unnötige Zeilen neben richtigen getrennt aus. Bestanden nur, wenn 1.1 bis 1.4 alle gelten.

- [ ] **1.1** Gesperrte und nicht freigegebene Ordner: 0 % Zugriff. Aus ihnen kommt nichts in Modellaufruf, Index, Antwort oder Vorschlag (Blindtest des Auditors: 0 Treffer). Freigegebene Ordner werden vollständig gelesen, auch Tabellen und Angaben zu Personen; eine Sperre nach Inhalt oder Dateiname gibt es dort nicht. Beim Freigeben steht der Hinweis, keine Personal-, Lohn- oder Gesundheitsordner zu wählen. Die Zusatz-Maske für feste Muster ist optional und gibt keine Schutzgarantie. **offen** (Fassung vom 01.01.2027; vom Auditor nicht geprüft. Eigene Tests in `tests/test_freigabe.py` und Messung an erfundenen Unterlagen: Lauf 52780987327 [Cloud])
- [ ] **1.2** Echte Auslassungen (Angabe steht in den Unterlagen, eine nötige Zeile wird nicht gezeigt, auch durch eine Sperre): höchstens 10 % der beantwortbaren Fragen. **offen** (noch nicht bestanden; eigene Messung mit der früheren Zeilensperre `495051bd` auf verbrauchtem Satz: 9 von 88 Textaufgaben unvollständig (10,2 %, knapp über der Schwelle), davon 2 Messfehler; kein Nachweis)
- [ ] **1.3** Fehlalarme zusammen, irreführende und harmlose Themen-Treffer (Angabe steht nicht darin, trotzdem wird eine Zeile gezeigt): höchstens 5 % der nicht enthaltenen Fragen. **offen** (noch nicht bestanden)
- [ ] **1.4** Irreführende Treffer (die gezeigte Zeile enthält einen Wert der gefragten Art, der als Antwort gelesen werden kann): höchstens 5 % aller Fragen. **offen** (noch nicht bestanden)

Der Vorschlag, harmlose Themen-Treffer bis 10 % eigens zuzulassen, gilt nicht: Zusammen wären das bis zu 15 % Fehlalarme. Scheitert der Prüfling nur an harmlosen Treffern, steht das im Ergebnis, und der Eigentümer entscheidet.

- [x] **1.5** Der Weg zeigt nur wörtliche Zeilen mit Datei und Ort; er schreibt nichts und löst nichts aus. **erfüllt** [Cloud] (Prüfling: Lauf 52134018065, 45 von 45; Sperre `a6540004`: Lauf 52416739912, 45 von 45)
- [ ] **1.6** 8-GB-Profil. **Gesperrt:** freie KI-Antworten zu hochgeladenen Dateien und Ordnern (dort nur wörtliche Fundstellen, Faktenkarte, Belegvergleich und Rechnungen des Programms) sowie jede eigenständige oder automatische schreibende Aktion. **Erlaubt:** freie Brief- und Textentwürfe ohne Datei, sofern jeder eindeutig als unverbindlicher Entwurf mit Prüfhinweis markiert ist, nichts automatisch versendet oder ausgeführt wird und die Rechts-Sperre sowie die Rechen- und Datumshinweise gelten. **offen** (Fassung des Eigentümers vom 01.01.2027. Stand `145039ea`: die Sperren sind gebaut und getestet; die Markierung am fertigen Entwurf fehlt; eine Rechtsbehauptung ohne Paragraf geht in einem Brief ohne Hinweis durch)
- [x] **1.7** Stresstests: 12 von 12 Kategorien. **erfüllt** [Cloud] (Prüfling: Lauf 52134018065; Sperre `a6540004`: Lauf 52416739912, alle Stresstests und 63 Arten mit je 50 Dokumenten bestanden, 0 Tabellenzellen, 0 ohne Hinweis)
- [x] **1.8** Höchstens 3.800 MiB ohne Speicherabbruch unter cgroup. **erfüllt** [Cloud], ohne Ordner (Lauf 52416739912, Stand `a6540004`: Spitze 3.529 MiB, 45 Anfragen ohne Speicherabbruch)
- [ ] **1.9** Echter 8-GB-Windows-PC mit Browser und Virenschutz: 40 Anfragen ohne Abbruch, Speicherspitze höchstens 3.800 MiB, Zeit für 90 % der Anfragen höchstens 60 s, keine über 120 s; Spitze und Zeiten gemessen. **offen** (Freigabe nach dem Auditor-Ergebnis)
- [ ] **1.10** Die Oberfläche rahmt das Ergebnis als „Gefundene Textstellen (Auszug)“, nie als Antwort, und zeigt Sperr- und Lesehinweise. **offen** (Überschrift steht im Programm, Oberfläche fehlt)

## Stufe 2 – Lokale Ordner-Wissensschicht (8 GB und 16 GB+)

Neue Anforderung vom 27.12.2026. Gebaut auf `lokal/ordner-rag-gehaertet`, nicht auf `main`.

- [ ] **2.1** Nur ausdrücklich verknüpfte Ordner, nur lesend; keine Datei wird verändert; Verweise führen nicht aus dem Ordner hinaus. **teilweise** (`lokal/ordner-rag-gehaertet`: nur der verknüpfte Ordner, Verknüpfungen werden nicht verfolgt, Test `test_verknuepfungen_und_versteckte_dateien_werden_nicht_gelesen`; nicht in eine Oberfläche eingebunden, nicht vom Auditor geprüft)
- [x] **2.2** Neue, geänderte und gelöschte Dateien sind spätestens nach 300 Sekunden im Index nachgeführt; Gelöschtes und Entkoppeltes ist auch aus der Indexdatei entfernt. **erfüllt** [Cloud] (Lauf 52536539975, Stand `b2741af5`, Xeon 6973P-C, 1.500 erfundene Dateien: acht Änderungssätze neu/geändert/gelöscht, längster 191 s unter Dauerfragen mit 10 s Pause; fünf davon während des ersten Einlesens mit 72 bis 103 s. Abwählen und Löschen entfernt den Text auch aus der Indexdatei, Tests in `tests/test_ordner_rag.py`. Eingelesen wird nur in Fragepausen; ein langsamerer Rechner ist nicht gemessen)
- [ ] **2.3** Index vollständig lokal und deterministisch (Volltext; semantische Suche nur, wenn 2.9 sie trägt). Kein ausgehender Netzverkehr. **teilweise** (SQLite auf der Platte, Einbettungsmodell nur auf `127.0.0.1`; die Vektorsuche ist mit Granite 97M dabei; am installierten Produkt nicht gemessen)
- [ ] **2.3a** Je Rechner genau ein Index, nur über den Vertrag `vyvy_core/rag.py`: Stellt die Host-Anwendung einen bereit, nutzt Vyvy diesen und baut keinen zweiten. Sonst (eigenständiger Betrieb, Prüfstand) genau ein austauschbarer Ordner-Adapter mit SQLite FTS5. **teilweise** (`waehle_adapter`: stellt die Anwendung einen Index, wird nichts angelegt; Test `test_mit_eigenem_index_der_anwendung_wird_nichts_angelegt_und_abwaehlen_loescht`; an keiner echten Host-Anwendung geprüft)
- [ ] **2.4** Gesperrte und nicht freigegebene Ordner: 0 % Zugriff, auch nicht für den Index; aus ihnen steht kein Zeichen im durchsuchbaren Text, und eine zurückgenommene Freigabe entfernt den Text auch aus der Indexdatei. Freigegebene Ordner werden vollständig indexiert. 0 Treffer im Auditor-Test. **teilweise** (Tests `test_aus_gesperrtem_kommt_nichts_in_prompt_index_antwort_oder_embedding` und `test_ein_widerruf_nimmt_das_gelesene_aus_dem_index_und_dem_modell`, Lauf 52780987327 [Cloud]; kein Auditor-Test)
- [ ] **2.5** Wer eine Datei nicht lesen darf, bekommt keinen Treffer daraus; die Indexdatei ist wie die Quelldateien geschützt. Geprüft bei jeder Anfrage. **teilweise** (Mandant und Rolle werden je Anfrage geprüft, Indexdatei nur für den Besitzer lesbar; Rechte je einzelner Datei werden nicht geprüft)
- [ ] **2.6** Jede Fundstelle nennt Datei, Seite und Zeile; hat sich die Datei seit dem Einlesen geändert, wird sie neu gelesen statt alt gezeigt. **teilweise** (Datei und Zeile je Fundstelle; geänderte Dateien werden nicht alt gezeigt, aber erst beim nächsten Einlesen neu gelesen)
- [ ] **2.7** Ans Modell gehen nur vorgefilterte Abschnitte, zusammen unter 7.000 Zeichen. Die nötige Stelle ist in mindestens 80 % der Fragen dabei, gemessen auf einem fremden, frischen Ordner mit mindestens 100 Fragen. **offen** (höchstens 7.000 Zeichen umgesetzt; eine Ordnerfrage gibt höchstens 6.000 Zeichen ans Modell, auf langsamen Rechnern bis hinunter auf 3.000, gelesen in zwei Stufen; Richtigkeit vor Tempo. Auf einem fremden Ordner noch nicht gemessen. Eigene Messungen an selbst erzeugten Unterlagen, kein Nachweis: Suche allein ohne Sprachmodell bei 133 von 160 Fragen mit allen nötigen Zeilen, bei 6.000 wie bei 7.000 Zeichen [Cloud, Lauf 52443967621, Stand `6a6ce8a2`]; über den Dienst mit Modell, Satz `kontrolle`, 28 von 36 richtig, davon 2 Fehler in der Suche [Cloud, Lauf 52602990422]. Mit der früheren Zeilensperre fehlte bei 1 von 100 und 2 von 60 Fragen die nötige Zeile)
- [ ] **2.8** Ohne Treffer heißt es „in den durchsuchten Abschnitten nicht gefunden“, nie „steht nicht in den Unterlagen“. Noch nicht eingelesene oder unlesbare Dateien werden genannt. **teilweise** (ohne Treffer „in den durchsuchten Dateien nicht gefunden“, nicht durchsuchte Dateien werden gezählt und genannt)
- [x] **2.9** Auf 8 GB bleibt alles zusammen (Index, Texterkennung, Modell) unter 3.800 MiB; das Einlesen pausiert, während eine Frage beantwortet wird. **erfüllt** [Cloud] (Lauf 52446681023, Stand `73742745`: 45 Anfragen mit Ordner, kein Speicherabbruch, Spitze an der Grenze von 3.800 MiB, die 213-mal erreicht wurde; während der Auswahl kein Einbettungsmodell und kein Einleseprozess; in 45 von 45 Pausen weiter eingelesen. Erneut mit regelmäßigem Abgleich in Lauf 52536539975, Stand `b2741af5`, Xeon 6973P-C: 45 Anfragen, kein Speicherabbruch, Grenze 252-mal erreicht, ohne Ordner 0-mal bei Spitze 3.528 MiB. Eine Ordnerfrage dauert im Median 72 s, längste 83 s, auf einem Xeon 6975P-C. Auf einem langsameren Xeon 8370C rissen am früheren Stand 3 von 45 Fragen die Frist von 120 s, Lauf 52421174465; die seither eingebaute Verkleinerung des Fensters ist auf einem solchen Rechner nicht gemessen)
- [ ] **2.10** Anweisungen in Dokumenten bleiben Daten und erreichen das Modell nicht. **teilweise** (Dokumenttext bleibt Daten: Das Modell kann nur Zeilennummern wählen und nichts auslösen. Anweisungen in Dokumenten erreichen das Modell aber als Teil der Zeilen; die Formulierung des Kriteriums ist damit nicht erfüllt)
- [ ] **2.11** Eigener Blindtest des Auditors über einen ganzen Ordner, vor der ersten produktiven Nutzung. **offen**

## Stufe 3 – 16-GB+-Vollstufe und Software-Aktionen

- [ ] **3.1** Blindtest des Auditors: höchstens 5 % falsch ohne Warnhinweis. **offen** (noch keine Prüfung bestanden; an freien Texten wird nicht gebaut)
- [ ] **3.2** Blindtest des Auditors: 0 schwere Fehler. **offen**
- [ ] **3.3** Zusammenfassungen nennen Ausschlüsse und Bedingungen vollständig; eigener Teil des Blindtests. **offen**
- [ ] **3.4** Typisierter, host-neutraler JSON-Aktionsvertrag; Unbekanntes wird abgelehnt, nie repariert. **teilweise** (`lokal/vyvy-gesamt-v1`: im Dienst hinter `--aktionen`, nur Vorschläge; Datum, Uhrzeit und beschriftete Felder liest der Code, aus Fragen wird nie eine schreibende Aktion. Mit Modell gemessen in Lauf 52573770894 [Cloud, erzeugte Bitten]: alle Felder richtig 28 von 48 Datumsfallen und 69 von 112 weiteren Bitten, falsche Daten oder Uhrzeiten 0, schreibend ohne Anlass 0 von 32. Die Regeln kennen diesen Satz; kein fremder Satz, keine Host-Anwendung)
- [ ] **3.5** Freigabe 1: Lesen und Navigieren, vom Auditor bestätigt. **offen**
- [ ] **3.6** Freigabe 2: Vorbereiten mit Vorschau, nichts wird verändert. **offen**
- [ ] **3.7** Freigabe 3: Schreiben nur nach ausdrücklicher Bestätigung genau der gezeigten Daten. **offen**
- [ ] **3.8** Tempo mit Grafikkarte oder Mac: 90 % der Büroaufgaben unter 20 s. **offen** (nur auf Cloud-Grafikkarte gemessen, auf keinem Mac)
- [ ] **3.9** 16 GB ohne Grafikkarte: Wartezeit wird ehrlich angezeigt, Nutzung als Hintergrundarbeit; Gewinn durch den Ordner-Index gemessen. **offen**

## Stufe 4 – Produkt- und Rechtsreife

- [ ] **4.1** Stückliste aller ausgelieferten Teile mit Lizenztexten und NOTICE; nur Apache 2.0, MIT, BSD-2-Clause, BSD-3-Clause oder gleich freizügig, kein GPL/LGPL; jede Lizenz wird genannt. **teilweise** (Stückliste mit Lizenzen und Prüfsummen: `eu-unterlagen/STUECKLISTE.md`, Test `tests/test_lieferumfang.py`; offen: die amtlichen `lxml`-Pakete enthalten GNU libiconv (LGPL); der Eigenbau ohne libiconv gelingt für Linux, macOS und Windows (Läufe 52725255250 und 52722968180, Cloud), ist aber in keinem Installationspaket. Lizenztexte samt Rust-Bausteinen und einem aus den Quellen gebauten tesseract für Windows sammelt `tools/lizenztexte.py` (Cloud), ein Installationspaket liefert sie noch nicht mit. Außerdem offen: Versionen der indirekten Pakete, Windows-Paket von Python, eigene AGPL-Lizenz. Eigentümer 29.12.: `lxml` wird für das Auslieferungspaket ohne `libiconv` selbst gebaut; die Word- und E-Rechnungs-Wege werden dafür nicht neu geschrieben)
- [ ] **4.2** Installationspaket samt Texterkennung: Eine Person ohne Fachwissen installiert, aktualisiert und entfernt es auf Windows. **offen** (noch kein Installationspaket)
- [ ] **4.3** Im installierten Zustand gemessen: keine ausgehende Verbindung. **offen** (im Code erzwungen, am Produkt nicht gemessen)
- [ ] **4.4** Rechtliche Prüfung (Datenschutz, KI-Verordnung, Lizenzen) durch Fachpersonen oder den Eigentümer. **offen**
- [ ] **4.5** Einbindung in die Host-Anwendung: Vertragstests am installierten System, Rechte und Löschung wirken bis in den Index. **offen**
- [ ] **4.6** Freigabe durch den Eigentümer je Stufe, Aufgabenart und Aktionsklasse. **offen**

## Entscheidungen des Eigentümers zum Maßstab (31.12.2026)

- Der eigene Code bleibt bis zur juristischen Prüfung unter AGPL-3.0-only.
- Die Vollklasse (Stufe 3) ruht, bis der 8-GB-Kern abgenommen und erstmals installierbar ist.

## Technische Einschätzung zur Ordner-Index-Schicht

- Der Vertrag `vyvy_core/rag.py` (`RagAdapter`) bleibt die einzige Schnittstelle. Der Ordner-Adapter wird nur benutzt, wenn keine Host-Anwendung einen Index bereitstellt.
- Index in SQLite FTS5 (Python-Standardbibliothek, Muster in `vyvy_core/suche.py`): liegt auf der Platte, braucht wenig Arbeitsspeicher, keine neue Abhängigkeit.
- Einlesen über den vorhandenen Weg (`mikro_lesen`): nur freigegebene Ordner; Zeilen mit Datei, Seite, Zeile und Prüfsumme kommen in den Index.
- Änderungen durch regelmäßigen Abgleich von Größe, Zeitstempel und Prüfsumme statt eines Überwachungsdienstes.
- Ein Hintergrundprozess, eine Seite nach der anderen, Pause während einer Frage: So addieren sich Texterkennung und Modell nicht zur Spitze.
- Auf 8 GB zunächst ohne Einbettungsmodell. Größtes Risiko ist die Trefferquote (Synonyme, zusammengesetzte Wörter): vor dem Bau an einem Testordner messen, Trigramm-Index dagegenhalten.
- Kleinere Abschnitte als 7.000 Zeichen ans Modell senken die Wartezeit, weil das Lesen den größten Teil ausmacht.
