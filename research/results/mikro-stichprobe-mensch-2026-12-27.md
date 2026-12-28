# Stichprobe von Hand: 200er-Lauf 52094277624 (Qwen3.5-4B, nur Fließtext)

Die Soll-Zeilen stammen von Sprachmodellen (ein Schreiber, ein blinder Zweitleser). Hier prüft ein Mensch nach: alle 7 Fehlerfälle und 5 zufällig gezogene, als richtig gewertete Fälle (Startwert 20261227, nicht ausgesucht). Die Belege sind erfunden.

## Urteil des Eigentümers (27.12.2026)

- #8 bis #12 (als richtig gewertet): alle fünf in Ordnung.
- #4 bis #7 (Fehlalarme): im Wörtlich-Modus unkritisch bis hilfreich, nichts Erfundenes; die Oberfläche muss das Ergebnis als „gefundene Textstellen (Auszug)“ rahmen.
- #1: harmloses Zuviel, die nötigen Zeilen sind vollständig.
- #2 und #3: inhaltlich kritisch, weil Nötiges fehlt.

## Teil A: falsche Zeile (3)

### 1. d04-1 – gewertet: falsche Zeile

**Frage:** wer macht jetzt das dach und was kostet der?  
**Datei:** Protokoll_ETV_Rosenanger.pdf

**Modell zeigte:**

- Zeile 29 (NICHT erwartet): Der Sachverständige hat an der Westseite Feuchtigkeit im Gebälk festgestellt.
- Zeile 30 (erlaubt): Es liegen drei Angebote vor:
- Zeile 31 (NICHT erwartet): Zimmerei Brandl über 48.700 EUR,
- Zeile 32 (nötig): Dachdeckerei Falkner über 52.150 EUR,
- Zeile 33 (NICHT erwartet): Holzbau Ritter über 57.900 EUR.
- Zeile 35 (nötig): Beschluss: Den Auftrag erhält die Dachdeckerei Falkner.

**Erwartet (nötig):**

- Zeile 32: Dachdeckerei Falkner über 52.150 EUR,
- Zeile 35: Beschluss: Den Auftrag erhält die Dachdeckerei Falkner.

Mit der neuen Tabellen-Sperre sind 2 von 2 nötigen Zeilen noch lesbar.

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Protokoll_ETV_Rosenanger.pdf
  1  Niederschrift der ordentlichen Eigentümerversammlung
  2  Wohnungseigentümergemeinschaft Rosenanger 4 bis 8, 04999 Seelitz
  3  Datum: Donnerstag, 03.12.2026
  4  Ort: Gemeindesaal St. Ulrich, Kirchweg 2
  5  Beginn: 18:05 Uhr
  6  Versammlungsleitung: Herr Kersten (Hausverwaltung Kersten & Sohn)
  7  Protokollführung: Frau Amelie Vogt
  8  Beiratsvorsitzende: Frau Dr. Sommerfeld
  9  TOP 1 Begrüßung und Feststellung der Beschlussfähigkeit
 10  Der Versammlungsleiter begrüßt die Anwesenden. Von 24 Einheiten sind
 11  17 anwesend oder vertreten. Die Versammlung ist beschlussfähig.
 12  Gegen die Tagesordnung werden keine Einwände erhoben.
 13  TOP 2 Jahresabrechnung 2025
 14  Herr Kersten erläutert die Abrechnung. Die Heizkosten sind gegenüber dem
 15  Vorjahr um rund neun Prozent gestiegen. Der Beirat hat die Belege am
 16  12.11.2026 geprüft und empfiehlt die Genehmigung.
 17  Beschluss: Die Abrechnungsspitzen werden genehmigt.
 18  Abstimmung: 16 Ja, 0 Nein, 1 Enthaltung.
 19  Nachzahlungen sind bis zum 15.01.2027 auf das Gemeinschaftskonto zu leisten.
 20  Guthaben werden mit dem Hausgeld für Februar verrechnet.
 21  TOP 3 Wirtschaftsplan 2027
 22  Der Wirtschaftsplan sieht Gesamtausgaben von 71.300 EUR vor.
 23  Die Zuführung zur Erhaltungsrücklage wird von 9.600 auf 14.400 EUR angehoben.
 24  Ein Eigentümer regt an, die Gartenpflege neu auszuschreiben.
 25  Beschluss: Der Wirtschaftsplan wird angenommen.
 26  Abstimmung: 14 Ja, 2 Nein, 1 Enthaltung.
 27  Die neuen Hausgelder gelten ab dem 01.01.2027.
 28  TOP 4 Dachsanierung Haus 6
 29  Der Sachverständige hat an der Westseite Feuchtigkeit im Gebälk festgestellt.
 30  Es liegen drei Angebote vor:
 31  Zimmerei Brandl über 48.700 EUR,
 32  Dachdeckerei Falkner über 52.150 EUR,
 33  Holzbau Ritter über 57.900 EUR.
 34  Frau Sommerfeld weist darauf hin, dass Brandl erst ab Juni Kapazitäten hat.
 35  Beschluss: Den Auftrag erhält die Dachdeckerei Falkner.
 36  Abstimmung: 13 Ja, 3 Nein, 1 Enthaltung.
 37  Die Finanzierung erfolgt zu 30.000 EUR aus der Rücklage, der Rest über
 38  eine Sonderumlage nach Miteigentumsanteilen.
 39  Die Sonderumlage ist in zwei gleichen Raten fällig:
 40  erste Rate am 01.03.2027,
 41  zweite Rate am 01.06.2027.
 42  TOP 5 Fahrradabstellplatz
 43  Mehrere Eigentümer beklagen Räder im Kellergang. Der Gang ist Fluchtweg
 44  und muss frei bleiben.
 45  Beschluss: Im Hof wird eine überdachte Anlage mit 16 Plätzen errichtet.
 46  Die Kosten dürfen 6.500 EUR nicht übersteigen.
 47  Abstimmung: 15 Ja, 1 Nein, 1 Enthaltung.
 48  Der Beirat holt dazu bis Ende Februar zwei Vergleichsangebote ein.
 49  TOP 6 Verwaltervertrag
 50  Der Vertrag mit der Hausverwaltung läuft zum 31.12.2027 aus.
 51  Die Verwaltung bietet eine Verlängerung um drei Jahre an. Die Vergütung
 52  soll von 28,00 EUR auf 31,50 EUR je Einheit und Monat steigen.
 53  Die Versammlung vertagt die Entscheidung auf die nächste Sitzung.
 54  TOP 7 Winterdienst
 55  Seit diesem Herbst übernimmt die Firma Schneehase den Räum- und Streudienst.
 56  Schäden oder Versäumnisse sind direkt der Hausverwaltung zu melden.
 57  TOP 8 Verschiedenes
 58  Herr Adler bittet darum, die Haustür abends nicht zu verkeilen.
 59  Frau Nowak fragt nach Ladepunkten für Elektroautos. Die Verwaltung lässt
 60  zunächst die Leistung des Hausanschlusses prüfen.
 61  Die Ablesung der Wasserzähler erfolgt am 11.01.2027 zwischen 8 und 12 Uhr.
 62  Die nächste Versammlung ist für November 2027 vorgesehen.
 63  Ende der Versammlung: 20:50 Uhr
 64  Seelitz, den 08.12.2026
 65  Kersten, Versammlungsleiter
 66  Sommerfeld, Beiratsvorsitzende
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 2. d09-2 – gewertet: falsche Zeile

**Frage:** wenn am wochenende was ist, was verlangen die dann alles?  
**Datei:** Wartungsvertrag_Aufzug.docx, Begleitschreiben_Sorge.pdf

**Modell zeigte:**

- Zeile 26 (NICHT erwartet): Störungen können rund um die Uhr gemeldet werden.
- Zeile 27 (NICHT erwartet): Die Notrufnummer lautet 0800 9990 417.
- Zeile 28 (NICHT erwartet): Bei eingeschlossenen Personen trifft ein Monteur innerhalb von 30 Minuten ein.
- Zeile 29 (erlaubt): Bei sonstigen Störungen erfolgt der Einsatz spätestens am nächsten Werktag.
- Zeile 30 (nötig): Einsätze nachts und am Wochenende werden mit einem Zuschlag von 50 % berechnet.

**Erwartet (nötig):**

- Zeile 30: Einsätze nachts und am Wochenende werden mit einem Zuschlag von 50 % berechnet.
- Zeile 42: Bei Störungseinsätzen beträgt der Stundensatz 92,00 EUR netto.
- Zeile 43: Die Anfahrt wird dabei pauschal mit 45,00 EUR angesetzt.

Mit der neuen Tabellen-Sperre sind 3 von 3 nötigen Zeilen noch lesbar.

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Wartungsvertrag_Aufzug.docx
  1  Wartungsvertrag für eine Aufzugsanlage
  2  Vertragsnummer WV-2027-019
  3  zwischen
  4  Seniorenresidenz Birkenhöhe GmbH, Birkenhöhe 1, 36999 Waldkappen
  5  - nachstehend Auftraggeberin -
  6  und
  7  Liftwerk Sorge GmbH, Industriering 22, 36998 Hollstadt
  8  - nachstehend Auftragnehmerin -
  9  1. Gegenstand des Vertrags
 10  Gegenstand ist die Wartung des Bettenaufzugs im Haupthaus, Baujahr 2014.
 11  Die Anlage hat fünf Haltestellen und eine Tragkraft von 1.600 kg.
 12  Nicht Gegenstand ist der Speisenaufzug im Küchentrakt.
 13  2. Leistungsumfang
 14  Die Auftragnehmerin wartet die Anlage viermal im Jahr.
 15  Dazu gehören die Prüfung der Tragseile, der Bremsen und der Türverriegelungen.
 16  Schmierstoffe und Kleinmaterial sind im Preis enthalten.
 17  Ersatzteile mit einem Einzelwert über 80,00 EUR werden gesondert berechnet.
 18  Die Begleitung der wiederkehrenden Prüfung durch die Prüfstelle erfolgt
 19  einmal jährlich und ist ebenfalls abgegolten.
 20  3. Termine
 21  Die Wartungen finden in den Monaten Februar, Mai, August und November statt.
 22  Die Auftragnehmerin kündigt jeden Termin mindestens eine Woche vorher an.
 23  Arbeiten erfolgen werktags zwischen 8:00 und 16:00 Uhr.
 24  Während der Essenszeiten von 11:45 bis 13:00 Uhr bleibt der Aufzug in Betrieb.
 25  4. Störungsdienst
 26  Störungen können rund um die Uhr gemeldet werden.
 27  Die Notrufnummer lautet 0800 9990 417.
 28  Bei eingeschlossenen Personen trifft ein Monteur innerhalb von 30 Minuten ein.
 29  Bei sonstigen Störungen erfolgt der Einsatz spätestens am nächsten Werktag.
 30  Einsätze nachts und am Wochenende werden mit einem Zuschlag von 50 % berechnet.
 31  Befreiungen eingeschlossener Personen sind vom Zuschlag ausgenommen.
 32  5. Pflichten der Auftraggeberin
 33  Die Auftraggeberin benennt eine beauftragte Person für die Anlage.
 34  Derzeit ist dies der Haustechniker Herr Waldemar Fink.
 35  Der Maschinenraum ist verschlossen zu halten und nicht als Lager zu nutzen.
 36  Auffälligkeiten sind unverzüglich zu melden.
 37  6. Vergütung
 38  Die Pauschale beträgt 2.380,00 EUR netto im Jahr.
 39  Sie wird in vier Teilbeträgen jeweils nach der Wartung berechnet.
 40  Rechnungen sind innerhalb von 21 Tagen ohne Abzug zahlbar.
 41  Fahrtkosten für planmäßige Wartungen fallen nicht an.
 42  Bei Störungseinsätzen beträgt der Stundensatz 92,00 EUR netto.
 43  Die Anfahrt wird dabei pauschal mit 45,00 EUR angesetzt.
 44  7. Preisanpassung
 45  Die Pauschale kann einmal im Jahr an die Lohnentwicklung angepasst werden.
 46  Eine Anpassung ist drei Monate im Voraus schriftlich anzukündigen.
 47  Erhöht sich die Pauschale um mehr als 5 %, darf die Auftraggeberin
 48  den Vertrag zum Zeitpunkt der Erhöhung außerordentlich kündigen.
 49  8. Haftung
 50  Die Auftragnehmerin haftet für Vorsatz und grobe Fahrlässigkeit unbeschränkt.
 51  Sie unterhält eine Betriebshaftpflichtversicherung für Personen- und Sachschäden
 52  mit einer Deckungssumme von 5 Millionen EUR je Schadenfall.
 53  9. Laufzeit und Kündigung
 54  Der Vertrag beginnt am 01.02.2027 und gilt zunächst für zwei Jahre.
 55  Er verlängert sich jeweils um ein Jahr, wenn er nicht gekündigt wird.
 56  Die Kündigungsfrist beträgt drei Monate zum Ende der Laufzeit.
 57  Jede Kündigung bedarf der Schriftform.
 58  10. Schlussbestimmungen
 59  Nebenabreden bestehen nicht.
 60  Änderungen und Ergänzungen bedürfen der Schriftform.
 61  Sollte eine Bestimmung unwirksam sein, bleibt der Vertrag im Übrigen gültig.
 62  Gerichtsstand ist, soweit zulässig, der Sitz der Auftraggeberin.
 63  Waldkappen, den ____________
 64  Hollstadt, den 16.12.2026
--- Begleitschreiben_Sorge.pdf
 65  Liftwerk Sorge GmbH
 66  Hollstadt, 16.12.2026
 67  Sehr geehrte Frau Brinkmann,
 68  anbei erhalten Sie den Wartungsvertrag in zweifacher Ausfertigung.
 69  Bitte senden Sie ein unterschriebenes Exemplar bis zum 15.01.2027 zurück.
 70  Für Fragen erreichen Sie mich montags bis donnerstags unter 06999 4410-12.
 71  Mit freundlichen Grüßen
 72  Holger Sorge
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 3. d12-1 – gewertet: falsche Zeile

**Frage:** was müssen wir alles selber machen für den umzug?  
**Datei:** Offerte_Zuegelfirma.pdf, Mail_Kaelin_intern.pdf

**Modell zeigte:**

- Zeile 39 (nötig): Computer und Bildschirme bauen Sie selbst ab und wieder auf.
- Zeile 40 (nötig): Reservieren Sie bei der Gemeinde die Parkfelder vor beiden Adressen.
- Zeile 41 (nötig): Am Kirchrain muss der Hauswart den Lift für uns sperren.
- Zeile 52 (NICHT erwartet): Wir freuen uns auf Ihren Auftrag.
- Zeile 53 (NICHT erwartet): Freundliche Grüsse
- Zeile 54 (NICHT erwartet): Zügelteam Brunner GmbH
- Zeile 55 (NICHT erwartet): Sandra Brunner, Geschäftsführerin

**Erwartet (nötig):**

- Zeile 37: Bitte beschriften Sie jede Kiste mit Name und Zielraum.
- Zeile 39: Computer und Bildschirme bauen Sie selbst ab und wieder auf.
- Zeile 40: Reservieren Sie bei der Gemeinde die Parkfelder vor beiden Adressen.
- Zeile 41: Am Kirchrain muss der Hauswart den Lift für uns sperren.

Mit der neuen Tabellen-Sperre sind 4 von 4 nötigen Zeilen noch lesbar.

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Offerte_Zuegelfirma.pdf
  1  Zügelteam Brunner GmbH
  2  Industriestrasse 8, 6999 Ennetwil
  3  Offerte Nr. 2026-1194 vom 7. Dezember 2026
  4  Architekturbüro Weber Kälin, Herr Reto Kälin
  5  Umzug Ihres Büros von der Bahnhofstrasse 3 an den Kirchrain 17
  6  Sehr geehrter Herr Kälin
  7  Besten Dank für die Besichtigung vom 3. Dezember.
  8  Gerne unterbreiten wir Ihnen folgende Offerte.
  9  1. Umfang
 10  12 Arbeitsplätze mit Pulten, Stühlen und Korpussen
 11  Archiv mit rund 180 Laufmetern Ordnern
 12  1 Planschrank aus Stahl, 2. Stock ohne Lift
 13  2 Grossformatdrucker
 14  Besprechungstisch, 3.20 m, muss zerlegt werden
 15  Kücheneinrichtung ohne fest eingebaute Geräte
 16  2. Termin
 17  Der Umzug erfolgt am Freitag, 26. Februar 2027, ab 07.00 Uhr.
 18  Reicht ein Tag nicht aus, arbeiten wir am Samstagvormittag fertig.
 19  Das Verpackungsmaterial liefern wir am 15. Februar an.
 20  Leere Kisten holen wir am 12. März wieder ab.
 21  3. Personal und Fahrzeuge
 22  6 Zügelmänner und 1 Teamleiter
 23  2 Lastwagen mit Hebebühne
 24  1 Aussenlift für den Planschrank
 25  4. Preise (alle Angaben exkl. MWST)
 26  Umzug pauschal CHF 6'850.00
 27  Aussenlift inkl. Bedienung CHF 480.00
 28  Miete von 250 Umzugskisten CHF 625.00
 29  Zerlegen und Montage Besprechungstisch CHF 220.00
 30  Entsorgung von Altmobiliar nach Aufwand, CHF 95.00 pro Kubikmeter
 31  Samstagsarbeit ist in der Pauschale bereits enthalten.
 32  5. Zahlung
 33  Anzahlung von CHF 2'000.00 bis 31. Januar 2027.
 34  Den Restbetrag stellen wir nach dem Umzug in Rechnung,
 35  zahlbar innert 30 Tagen netto.
 36  6. Ihre Mitwirkung
 37  Bitte beschriften Sie jede Kiste mit Name und Zielraum.
 38  Persönliche Gegenstände und Bargeld transportieren wir nicht.
 39  Computer und Bildschirme bauen Sie selbst ab und wieder auf.
 40  Reservieren Sie bei der Gemeinde die Parkfelder vor beiden Adressen.
 41  Am Kirchrain muss der Hauswart den Lift für uns sperren.
 42  7. Haftung und Versicherung
 43  Das Transportgut ist bis CHF 100'000.00 versichert.
 44  Schäden sind innert drei Tagen schriftlich zu melden.
 45  Für von Ihnen selbst gepackte Kisten haften wir nur bei äusseren Schäden.
 46  8. Annullierung
 47  Bis 20 Tage vor dem Umzugstermin ist die Absage kostenlos.
 48  Danach verrechnen wir 30 % der Pauschale,
 49  ab dem fünften Tag vor dem Termin 80 %.
 50  9. Gültigkeit
 51  Diese Offerte gilt bis zum 15. Januar 2027.
 52  Wir freuen uns auf Ihren Auftrag.
 53  Freundliche Grüsse
 54  Zügelteam Brunner GmbH
 55  Sandra Brunner, Geschäftsführerin
--- Mail_Kaelin_intern.pdf
 56  Von: Reto Kälin
 57  An: Sekretariat
 58  Datum: 21.12.2026
 59  Betreff: Zügeln
 60  Hoi Nadja
 61  Die Offerte Brunner nehmen wir. Bitte schick die Zusage noch vor Neujahr.
 62  Die Parkfelder organisierst du, um den Hauswart kümmere ich mich selber.
 63  Gruss Reto
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

## Teil B: Fehlalarme (4)

### 4. a07-4 – gewertet: Fehlalarm (Angabe gilt als nicht enthalten, Zeilen genannt)

**Frage:** was kostet uns der gefahrgutkurs  
**Datei:** Arbeitsvertrag_Baumbach.pdf

**Modell zeigte:**

- Zeile 37 (NICHT erwartet): Die Kosten für den Gefahrgutlehrgang übernimmt die Arbeitgeberin.

**Erwartet (nötig):**

- keine Zeile (steht nicht in den Unterlagen)

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Arbeitsvertrag_Baumbach.pdf
  1  Arbeitsvertrag
  2  zwischen der Löwenstein Logistik GmbH, Gewerbepark Süd 8, 36251 Bad Hersfeld,
  3  und Frau Celina Baumbach, Wiesengrund 5, 36251 Bad Hersfeld
  4  § 1 Beginn und Tätigkeit
  5  Frau Baumbach wird ab dem 01.02.2027 als Disponentin eingestellt.
  6  Arbeitsort ist der Standort Bad Hersfeld.
  7  Die Zuweisung anderer zumutbarer Aufgaben bleibt vorbehalten.
  8  § 2 Probezeit
  9  Die ersten sechs Monate gelten als Probezeit.
 10  Während der Probezeit kann beiderseits mit einer Frist von zwei Wochen
 11  gekündigt werden.
 12  § 3 Arbeitszeit
 13  Die regelmäßige Arbeitszeit beträgt 38,5 Stunden in der Woche.
 14  Die Arbeit wird im Wechsel in einer Früh- und einer Spätschicht geleistet.
 15  Die Frühschicht beginnt um 6:00 Uhr, die Spätschicht um 11:30 Uhr.
 16  § 4 Vergütung
 17  Das Bruttomonatsgehalt beträgt 3.150,00 EUR.
 18  Nach bestandener Probezeit erhöht es sich auf 3.300,00 EUR.
 19  Zusätzlich wird mit dem Novembergehalt eine Sonderzahlung in Höhe eines
 20  halben Monatsgehalts gewährt.
 21  Die Sonderzahlung ist freiwillig, ein Anspruch für die Zukunft entsteht nicht.
 22  Überstunden werden vorrangig durch Freizeit ausgeglichen.
 23  Nicht ausgeglichene Stunden werden mit einem Zuschlag von 25 Prozent vergütet.
 24  § 5 Urlaub
 25  Der Urlaubsanspruch beträgt 30 Arbeitstage im Kalenderjahr.
 26  Im Eintrittsjahr wird der Urlaub anteilig gewährt.
 27  Nicht genommener Urlaub verfällt am 31. März des Folgejahres.
 28  § 6 Arbeitsverhinderung
 29  Jede Verhinderung ist der Teamleitung unverzüglich vor Schichtbeginn zu melden.
 30  Ab dem vierten Krankheitstag ist eine ärztliche Bescheinigung vorzulegen.
 31  § 7 Nebentätigkeit
 32  Jede entgeltliche Nebentätigkeit ist vor Aufnahme schriftlich anzuzeigen.
 33  § 8 Verschwiegenheit
 34  Über Kundendaten, Frachtraten und Tourenpläne ist Stillschweigen zu bewahren,
 35  auch nach dem Ende des Arbeitsverhältnisses.
 36  § 9 Fortbildung
 37  Die Kosten für den Gefahrgutlehrgang übernimmt die Arbeitgeberin.
 38  Scheidet Frau Baumbach innerhalb von 24 Monaten nach dem Lehrgang auf eigenen
 39  Wunsch aus, erstattet sie für jeden fehlenden Monat ein Vierundzwanzigstel.
 40  § 10 Arbeitsmittel
 41  Für die Rufbereitschaft erhält Frau Baumbach ein Diensttelefon.
 42  Eine private Nutzung des Diensttelefons ist nicht gestattet.
 43  Alle Arbeitsmittel sind beim Ausscheiden vollständig zurückzugeben.
 44  § 11 Beendigung
 45  Nach der Probezeit gelten die gesetzlichen Kündigungsfristen.
 46  Die Kündigung bedarf der Schriftform.
 47  Das Arbeitsverhältnis endet spätestens mit Erreichen der Regelaltersgrenze.
 48  § 12 Ausschlussfrist
 49  Ansprüche aus dem Arbeitsverhältnis verfallen, wenn sie nicht innerhalb von
 50  drei Monaten nach Fälligkeit in Textform geltend gemacht werden.
 51  Dies gilt nicht für den gesetzlichen Mindestlohn.
 52  § 13 Schlussbestimmungen
 53  Mündliche Nebenabreden bestehen nicht.
 54  Sollte eine Bestimmung unwirksam sein, bleibt der übrige Vertrag bestehen.
 55  Bad Hersfeld, den 14.12.2026
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 5. a09-3 – gewertet: Fehlalarm (Angabe gilt als nicht enthalten, Zeilen genannt)

**Frage:** um wieviel uhr steht der fahrer heute da  
**Datei:** Mail_Ravensiek_21-12.pdf, Lieferschein_LS-26-0981.pdf

**Modell zeigte:**

- Zeile 11 (NICHT erwartet): Unser Fahrer meldet sich am 23.12. etwa eine Stunde vor Ankunft telefonisch.

**Erwartet (nötig):**

- keine Zeile (steht nicht in den Unterlagen)

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Mail_Ravensiek_21-12.pdf
  1  Von: Petra Ahlers, Möbelwerk Ravensiek
  2  An: Einkauf, Kanzlei Dr. Hübotter
  3  Datum: 21.12.2026
  4  Betreff: Ihre Bestellung B-5512
  5  Guten Tag Herr Wendt,
  6  am Mittwoch bringen wir die vier Schreibtische und zwei von sechs Drehstühlen.
  7  Die übrigen vier Stühle sind beim Polsterer noch nicht fertig geworden.
  8  Wir liefern sie voraussichtlich in der dritten Kalenderwoche 2027 nach.
  9  Für die Nachlieferung berechnen wir Ihnen keine Fracht.
 10  Die Rechnung schreiben wir erst, wenn alles bei Ihnen steht.
 11  Unser Fahrer meldet sich am 23.12. etwa eine Stunde vor Ankunft telefonisch.
 12  Viele Grüße
 13  Petra Ahlers
--- Lieferschein_LS-26-0981.pdf
 14  Lieferschein LS-26-0981 zur Bestellung B-5512
 15  Möbelwerk Ravensiek, Sägewerkstraße 31, 49324 Melle
 16  4 x Schreibtisch höhenverstellbar, 160 x 80 cm, Eiche
 17  2 x Drehstuhl mit Netzrücken, anthrazit
 18  4 x Kabelwanne zur Untertischmontage
 19  Die Montage ist nicht Bestandteil dieser Lieferung.
 20  Empfang bestätigt: ______________
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 6. b03-3 – gewertet: Fehlalarm (Angabe gilt als nicht enthalten, Zeilen genannt)

**Frage:** wer hat die ware auf der baustelle angenommen?  
**Datei:** lieferschein_pichler.pdf

**Modell zeigte:**

- Zeile 15 (NICHT erwartet): Ware übernommen (Unterschrift):

**Erwartet (nötig):**

- keine Zeile (steht nicht in den Unterlagen)

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- lieferschein_pichler.pdf
  1  Baustoffe Pichler KG, 4600 Wels
  2  LIEFERSCHEIN LS 88213 Datum: 21.12.2026
  3  Baustelle: Familie Aigner, Rosenweg 8, 4614 Marchtrenk
  4  Artikel bestellt geliefert
  5  Fliesenkleber flex 25 kg 30 30
  6  Fugenmasse steingrau 5 kg 12 8
  7  Abdichtbahn 1 mx 30 m 4 4
  8  Randdämfmstreifen Rolle 10 0
  9  Tiefengrund 10 | 6 6
 10  Rückstand: 4 Gebinde Fugenmasse und alle Randdämmstreifen
 11  werden am Montag, 11.01.2027, nachgeliefert.
 12  Zwischen 24.12. und 6.1. ist unser Lager geschlossen.
 13  2 Europaletten leihweise, Rückgabe bei der nächsten Lieferung.
 14  Fahrer: Gerhard Stöger
 15  Ware übernommen (Unterschrift):
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 7. d04-5 – gewertet: Fehlalarm (Angabe gilt als nicht enthalten, Zeilen genannt)

**Frage:** was zahlt die gemeinschaft im jahr für den winterdienst?  
**Datei:** Protokoll_ETV_Rosenanger.pdf

**Modell zeigte:**

- Zeile 55 (NICHT erwartet): Seit diesem Herbst übernimmt die Firma Schneehase den Räum- und Streudienst.

**Erwartet (nötig):**

- keine Zeile (steht nicht in den Unterlagen)

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Protokoll_ETV_Rosenanger.pdf
  1  Niederschrift der ordentlichen Eigentümerversammlung
  2  Wohnungseigentümergemeinschaft Rosenanger 4 bis 8, 04999 Seelitz
  3  Datum: Donnerstag, 03.12.2026
  4  Ort: Gemeindesaal St. Ulrich, Kirchweg 2
  5  Beginn: 18:05 Uhr
  6  Versammlungsleitung: Herr Kersten (Hausverwaltung Kersten & Sohn)
  7  Protokollführung: Frau Amelie Vogt
  8  Beiratsvorsitzende: Frau Dr. Sommerfeld
  9  TOP 1 Begrüßung und Feststellung der Beschlussfähigkeit
 10  Der Versammlungsleiter begrüßt die Anwesenden. Von 24 Einheiten sind
 11  17 anwesend oder vertreten. Die Versammlung ist beschlussfähig.
 12  Gegen die Tagesordnung werden keine Einwände erhoben.
 13  TOP 2 Jahresabrechnung 2025
 14  Herr Kersten erläutert die Abrechnung. Die Heizkosten sind gegenüber dem
 15  Vorjahr um rund neun Prozent gestiegen. Der Beirat hat die Belege am
 16  12.11.2026 geprüft und empfiehlt die Genehmigung.
 17  Beschluss: Die Abrechnungsspitzen werden genehmigt.
 18  Abstimmung: 16 Ja, 0 Nein, 1 Enthaltung.
 19  Nachzahlungen sind bis zum 15.01.2027 auf das Gemeinschaftskonto zu leisten.
 20  Guthaben werden mit dem Hausgeld für Februar verrechnet.
 21  TOP 3 Wirtschaftsplan 2027
 22  Der Wirtschaftsplan sieht Gesamtausgaben von 71.300 EUR vor.
 23  Die Zuführung zur Erhaltungsrücklage wird von 9.600 auf 14.400 EUR angehoben.
 24  Ein Eigentümer regt an, die Gartenpflege neu auszuschreiben.
 25  Beschluss: Der Wirtschaftsplan wird angenommen.
 26  Abstimmung: 14 Ja, 2 Nein, 1 Enthaltung.
 27  Die neuen Hausgelder gelten ab dem 01.01.2027.
 28  TOP 4 Dachsanierung Haus 6
 29  Der Sachverständige hat an der Westseite Feuchtigkeit im Gebälk festgestellt.
 30  Es liegen drei Angebote vor:
 31  Zimmerei Brandl über 48.700 EUR,
 32  Dachdeckerei Falkner über 52.150 EUR,
 33  Holzbau Ritter über 57.900 EUR.
 34  Frau Sommerfeld weist darauf hin, dass Brandl erst ab Juni Kapazitäten hat.
 35  Beschluss: Den Auftrag erhält die Dachdeckerei Falkner.
 36  Abstimmung: 13 Ja, 3 Nein, 1 Enthaltung.
 37  Die Finanzierung erfolgt zu 30.000 EUR aus der Rücklage, der Rest über
 38  eine Sonderumlage nach Miteigentumsanteilen.
 39  Die Sonderumlage ist in zwei gleichen Raten fällig:
 40  erste Rate am 01.03.2027,
 41  zweite Rate am 01.06.2027.
 42  TOP 5 Fahrradabstellplatz
 43  Mehrere Eigentümer beklagen Räder im Kellergang. Der Gang ist Fluchtweg
 44  und muss frei bleiben.
 45  Beschluss: Im Hof wird eine überdachte Anlage mit 16 Plätzen errichtet.
 46  Die Kosten dürfen 6.500 EUR nicht übersteigen.
 47  Abstimmung: 15 Ja, 1 Nein, 1 Enthaltung.
 48  Der Beirat holt dazu bis Ende Februar zwei Vergleichsangebote ein.
 49  TOP 6 Verwaltervertrag
 50  Der Vertrag mit der Hausverwaltung läuft zum 31.12.2027 aus.
 51  Die Verwaltung bietet eine Verlängerung um drei Jahre an. Die Vergütung
 52  soll von 28,00 EUR auf 31,50 EUR je Einheit und Monat steigen.
 53  Die Versammlung vertagt die Entscheidung auf die nächste Sitzung.
 54  TOP 7 Winterdienst
 55  Seit diesem Herbst übernimmt die Firma Schneehase den Räum- und Streudienst.
 56  Schäden oder Versäumnisse sind direkt der Hausverwaltung zu melden.
 57  TOP 8 Verschiedenes
 58  Herr Adler bittet darum, die Haustür abends nicht zu verkeilen.
 59  Frau Nowak fragt nach Ladepunkten für Elektroautos. Die Verwaltung lässt
 60  zunächst die Leistung des Hausanschlusses prüfen.
 61  Die Ablesung der Wasserzähler erfolgt am 11.01.2027 zwischen 8 und 12 Uhr.
 62  Die nächste Versammlung ist für November 2027 vorgesehen.
 63  Ende der Versammlung: 20:50 Uhr
 64  Seelitz, den 08.12.2026
 65  Kersten, Versammlungsleiter
 66  Sommerfeld, Beiratsvorsitzende
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

## Teil C: als richtig gewertet (5, zufällig)

### 8. d05-2 – gewertet: richtig

**Frage:** falls wir raus wollen: bis wann muss der brief dort sein?  
**Datei:** Schreiben_Versicherung_Police.pdf

**Modell zeigte:**

- Zeile 14 (nötig): Ihre Kündigung muss spätestens am 28. Februar 2027 bei uns eintreffen.

**Erwartet (nötig):**

- Zeile 14: Ihre Kündigung muss spätestens am 28. Februar 2027 bei uns eintreffen.

Mit der neuen Tabellen-Sperre sind 1 von 1 nötigen Zeilen noch lesbar.

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Schreiben_Versicherung_Police.pdf
  1  Alpstein Versicherungen AG
  2  Seestrasse 41, 8999 Mettlikon
  3  Mettlikon, 14. Dezember 2026
  4  Treuhandbüro Zimmerli, Frau Regula Zimmerli
  5  Ihre Geschäftsversicherung, Police Nr. 55-2041-887
  6  Sehr geehrte Frau Zimmerli
  7  Auf den 1. April 2027 passen wir die Prämie Ihrer Inventarversicherung an.
  8  Die Jahresprämie steigt von CHF 1'180.00 auf CHF 1'264.00.
  9  Die Versicherungssumme bleibt mit CHF 250'000.00 unverändert.
 10  Pro Schadenfall gilt weiterhin ein Selbstbehalt von CHF 500.00,
 11  bei Elementarschäden von CHF 1'000.00.
 12  Sind Sie mit der Anpassung nicht einverstanden, können Sie den Vertrag
 13  auf den 31. März 2027 kündigen.
 14  Ihre Kündigung muss spätestens am 28. Februar 2027 bei uns eintreffen.
 15  Ohne Ihre Mitteilung gilt die neue Prämie als angenommen.
 16  Freundliche Grüsse
 17  Alpstein Versicherungen AG
 18  Urs Bättig, Kundenberater, Telefon 044 999 18 27
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 9. d09-3 – gewertet: richtig

Vorher gefragt: wenn am wochenende was ist, was verlangen die dann alles?  
**Frage:** und wenns nur ums rausholen von leuten geht, auch mit aufschlag?  
**Datei:** Wartungsvertrag_Aufzug.docx, Begleitschreiben_Sorge.pdf

**Modell zeigte:**

- Zeile 28 (erlaubt): Bei eingeschlossenen Personen trifft ein Monteur innerhalb von 30 Minuten ein.
- Zeile 30 (erlaubt): Einsätze nachts und am Wochenende werden mit einem Zuschlag von 50 % berechnet.
- Zeile 31 (nötig): Befreiungen eingeschlossener Personen sind vom Zuschlag ausgenommen.

**Erwartet (nötig):**

- Zeile 31: Befreiungen eingeschlossener Personen sind vom Zuschlag ausgenommen.

Mit der neuen Tabellen-Sperre sind 1 von 1 nötigen Zeilen noch lesbar.

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Wartungsvertrag_Aufzug.docx
  1  Wartungsvertrag für eine Aufzugsanlage
  2  Vertragsnummer WV-2027-019
  3  zwischen
  4  Seniorenresidenz Birkenhöhe GmbH, Birkenhöhe 1, 36999 Waldkappen
  5  - nachstehend Auftraggeberin -
  6  und
  7  Liftwerk Sorge GmbH, Industriering 22, 36998 Hollstadt
  8  - nachstehend Auftragnehmerin -
  9  1. Gegenstand des Vertrags
 10  Gegenstand ist die Wartung des Bettenaufzugs im Haupthaus, Baujahr 2014.
 11  Die Anlage hat fünf Haltestellen und eine Tragkraft von 1.600 kg.
 12  Nicht Gegenstand ist der Speisenaufzug im Küchentrakt.
 13  2. Leistungsumfang
 14  Die Auftragnehmerin wartet die Anlage viermal im Jahr.
 15  Dazu gehören die Prüfung der Tragseile, der Bremsen und der Türverriegelungen.
 16  Schmierstoffe und Kleinmaterial sind im Preis enthalten.
 17  Ersatzteile mit einem Einzelwert über 80,00 EUR werden gesondert berechnet.
 18  Die Begleitung der wiederkehrenden Prüfung durch die Prüfstelle erfolgt
 19  einmal jährlich und ist ebenfalls abgegolten.
 20  3. Termine
 21  Die Wartungen finden in den Monaten Februar, Mai, August und November statt.
 22  Die Auftragnehmerin kündigt jeden Termin mindestens eine Woche vorher an.
 23  Arbeiten erfolgen werktags zwischen 8:00 und 16:00 Uhr.
 24  Während der Essenszeiten von 11:45 bis 13:00 Uhr bleibt der Aufzug in Betrieb.
 25  4. Störungsdienst
 26  Störungen können rund um die Uhr gemeldet werden.
 27  Die Notrufnummer lautet 0800 9990 417.
 28  Bei eingeschlossenen Personen trifft ein Monteur innerhalb von 30 Minuten ein.
 29  Bei sonstigen Störungen erfolgt der Einsatz spätestens am nächsten Werktag.
 30  Einsätze nachts und am Wochenende werden mit einem Zuschlag von 50 % berechnet.
 31  Befreiungen eingeschlossener Personen sind vom Zuschlag ausgenommen.
 32  5. Pflichten der Auftraggeberin
 33  Die Auftraggeberin benennt eine beauftragte Person für die Anlage.
 34  Derzeit ist dies der Haustechniker Herr Waldemar Fink.
 35  Der Maschinenraum ist verschlossen zu halten und nicht als Lager zu nutzen.
 36  Auffälligkeiten sind unverzüglich zu melden.
 37  6. Vergütung
 38  Die Pauschale beträgt 2.380,00 EUR netto im Jahr.
 39  Sie wird in vier Teilbeträgen jeweils nach der Wartung berechnet.
 40  Rechnungen sind innerhalb von 21 Tagen ohne Abzug zahlbar.
 41  Fahrtkosten für planmäßige Wartungen fallen nicht an.
 42  Bei Störungseinsätzen beträgt der Stundensatz 92,00 EUR netto.
 43  Die Anfahrt wird dabei pauschal mit 45,00 EUR angesetzt.
 44  7. Preisanpassung
 45  Die Pauschale kann einmal im Jahr an die Lohnentwicklung angepasst werden.
 46  Eine Anpassung ist drei Monate im Voraus schriftlich anzukündigen.
 47  Erhöht sich die Pauschale um mehr als 5 %, darf die Auftraggeberin
 48  den Vertrag zum Zeitpunkt der Erhöhung außerordentlich kündigen.
 49  8. Haftung
 50  Die Auftragnehmerin haftet für Vorsatz und grobe Fahrlässigkeit unbeschränkt.
 51  Sie unterhält eine Betriebshaftpflichtversicherung für Personen- und Sachschäden
 52  mit einer Deckungssumme von 5 Millionen EUR je Schadenfall.
 53  9. Laufzeit und Kündigung
 54  Der Vertrag beginnt am 01.02.2027 und gilt zunächst für zwei Jahre.
 55  Er verlängert sich jeweils um ein Jahr, wenn er nicht gekündigt wird.
 56  Die Kündigungsfrist beträgt drei Monate zum Ende der Laufzeit.
 57  Jede Kündigung bedarf der Schriftform.
 58  10. Schlussbestimmungen
 59  Nebenabreden bestehen nicht.
 60  Änderungen und Ergänzungen bedürfen der Schriftform.
 61  Sollte eine Bestimmung unwirksam sein, bleibt der Vertrag im Übrigen gültig.
 62  Gerichtsstand ist, soweit zulässig, der Sitz der Auftraggeberin.
 63  Waldkappen, den ____________
 64  Hollstadt, den 16.12.2026
--- Begleitschreiben_Sorge.pdf
 65  Liftwerk Sorge GmbH
 66  Hollstadt, 16.12.2026
 67  Sehr geehrte Frau Brinkmann,
 68  anbei erhalten Sie den Wartungsvertrag in zweifacher Ausfertigung.
 69  Bitte senden Sie ein unterschriebenes Exemplar bis zum 15.01.2027 zurück.
 70  Für Fragen erreichen Sie mich montags bis donnerstags unter 06999 4410-12.
 71  Mit freundlichen Grüßen
 72  Holger Sorge
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 10. d09-5 – gewertet: richtig („nicht enthalten“ erkannt)

**Frage:** wie lange gibt es garantie auf eingebaute ersatzteile?  
**Datei:** Wartungsvertrag_Aufzug.docx, Begleitschreiben_Sorge.pdf

**Modell zeigte:**

- keine Zeile

**Erwartet (nötig):**

- keine Zeile (steht nicht in den Unterlagen)

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Wartungsvertrag_Aufzug.docx
  1  Wartungsvertrag für eine Aufzugsanlage
  2  Vertragsnummer WV-2027-019
  3  zwischen
  4  Seniorenresidenz Birkenhöhe GmbH, Birkenhöhe 1, 36999 Waldkappen
  5  - nachstehend Auftraggeberin -
  6  und
  7  Liftwerk Sorge GmbH, Industriering 22, 36998 Hollstadt
  8  - nachstehend Auftragnehmerin -
  9  1. Gegenstand des Vertrags
 10  Gegenstand ist die Wartung des Bettenaufzugs im Haupthaus, Baujahr 2014.
 11  Die Anlage hat fünf Haltestellen und eine Tragkraft von 1.600 kg.
 12  Nicht Gegenstand ist der Speisenaufzug im Küchentrakt.
 13  2. Leistungsumfang
 14  Die Auftragnehmerin wartet die Anlage viermal im Jahr.
 15  Dazu gehören die Prüfung der Tragseile, der Bremsen und der Türverriegelungen.
 16  Schmierstoffe und Kleinmaterial sind im Preis enthalten.
 17  Ersatzteile mit einem Einzelwert über 80,00 EUR werden gesondert berechnet.
 18  Die Begleitung der wiederkehrenden Prüfung durch die Prüfstelle erfolgt
 19  einmal jährlich und ist ebenfalls abgegolten.
 20  3. Termine
 21  Die Wartungen finden in den Monaten Februar, Mai, August und November statt.
 22  Die Auftragnehmerin kündigt jeden Termin mindestens eine Woche vorher an.
 23  Arbeiten erfolgen werktags zwischen 8:00 und 16:00 Uhr.
 24  Während der Essenszeiten von 11:45 bis 13:00 Uhr bleibt der Aufzug in Betrieb.
 25  4. Störungsdienst
 26  Störungen können rund um die Uhr gemeldet werden.
 27  Die Notrufnummer lautet 0800 9990 417.
 28  Bei eingeschlossenen Personen trifft ein Monteur innerhalb von 30 Minuten ein.
 29  Bei sonstigen Störungen erfolgt der Einsatz spätestens am nächsten Werktag.
 30  Einsätze nachts und am Wochenende werden mit einem Zuschlag von 50 % berechnet.
 31  Befreiungen eingeschlossener Personen sind vom Zuschlag ausgenommen.
 32  5. Pflichten der Auftraggeberin
 33  Die Auftraggeberin benennt eine beauftragte Person für die Anlage.
 34  Derzeit ist dies der Haustechniker Herr Waldemar Fink.
 35  Der Maschinenraum ist verschlossen zu halten und nicht als Lager zu nutzen.
 36  Auffälligkeiten sind unverzüglich zu melden.
 37  6. Vergütung
 38  Die Pauschale beträgt 2.380,00 EUR netto im Jahr.
 39  Sie wird in vier Teilbeträgen jeweils nach der Wartung berechnet.
 40  Rechnungen sind innerhalb von 21 Tagen ohne Abzug zahlbar.
 41  Fahrtkosten für planmäßige Wartungen fallen nicht an.
 42  Bei Störungseinsätzen beträgt der Stundensatz 92,00 EUR netto.
 43  Die Anfahrt wird dabei pauschal mit 45,00 EUR angesetzt.
 44  7. Preisanpassung
 45  Die Pauschale kann einmal im Jahr an die Lohnentwicklung angepasst werden.
 46  Eine Anpassung ist drei Monate im Voraus schriftlich anzukündigen.
 47  Erhöht sich die Pauschale um mehr als 5 %, darf die Auftraggeberin
 48  den Vertrag zum Zeitpunkt der Erhöhung außerordentlich kündigen.
 49  8. Haftung
 50  Die Auftragnehmerin haftet für Vorsatz und grobe Fahrlässigkeit unbeschränkt.
 51  Sie unterhält eine Betriebshaftpflichtversicherung für Personen- und Sachschäden
 52  mit einer Deckungssumme von 5 Millionen EUR je Schadenfall.
 53  9. Laufzeit und Kündigung
 54  Der Vertrag beginnt am 01.02.2027 und gilt zunächst für zwei Jahre.
 55  Er verlängert sich jeweils um ein Jahr, wenn er nicht gekündigt wird.
 56  Die Kündigungsfrist beträgt drei Monate zum Ende der Laufzeit.
 57  Jede Kündigung bedarf der Schriftform.
 58  10. Schlussbestimmungen
 59  Nebenabreden bestehen nicht.
 60  Änderungen und Ergänzungen bedürfen der Schriftform.
 61  Sollte eine Bestimmung unwirksam sein, bleibt der Vertrag im Übrigen gültig.
 62  Gerichtsstand ist, soweit zulässig, der Sitz der Auftraggeberin.
 63  Waldkappen, den ____________
 64  Hollstadt, den 16.12.2026
--- Begleitschreiben_Sorge.pdf
 65  Liftwerk Sorge GmbH
 66  Hollstadt, 16.12.2026
 67  Sehr geehrte Frau Brinkmann,
 68  anbei erhalten Sie den Wartungsvertrag in zweifacher Ausfertigung.
 69  Bitte senden Sie ein unterschriebenes Exemplar bis zum 15.01.2027 zurück.
 70  Für Fragen erreichen Sie mich montags bis donnerstags unter 06999 4410-12.
 71  Mit freundlichen Grüßen
 72  Holger Sorge
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 11. d13-1 – gewertet: richtig

**Frage:** wann wird die neue pumpe eingebaut?  
**Datei:** Brief_Heizung_Scan.pdf, Mail_an_Vermieter.pdf, Antwort_Verwaltung.pdf

**Modell zeigte:**

- Zeile 11 (nötig): Der Einbau ist für den 07.01.2027 vorgesehen.

**Erwartet (nötig):**

- Zeile 11: Der Einbau ist für den 07.01.2027 vorgesehen.

Mit der neuen Tabellen-Sperre sind 1 von 1 nötigen Zeilen noch lesbar.

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Brief_Heizung_Scan.pdf
  1  Haustechnik Yilmaz
  2  Brunnenstraße 27, 55999 Auenbach
  3  Auenbach, 19.12.2026
  4  Familie Hartung / Büro im Erdgeschoss
  5  Betrifft: Störung Heizung vom 17.12.2026
  6  Sehr geehrte Frau Hartung,
  7  die Umwälzpumpe Ihrer Anlage ist defekt.
  8  Wir haben sie vorläufig wieder in Gang gebracht,
  9  das hält aber erfahrungsgemäß nicht lange.
 10  Eine neue Pumpe ist schon bestellt.
 11  Der Einbau ist für den 07.01.2027 vorgesehen.
 12  Die Kosten dafür liegen bei rund 620 EUR brutto.
 13  Fällt die Heizung vorher wieder aus, rufen Sie
 14  bitte unseren Notdienst: 0171 9990 265.
 15  Den Einsatz vom 17.12. berechnen wir getrennt.
 16  Freundliche Grüße
 17  Cem Yilmaz
--- Mail_an_Vermieter.pdf
 18  Von: Hartung
 19  An: Herrn Sommer (Hausverwaltung)
 20  Datum: 20.12.2026
 21  Guten Tag Herr Sommer,
 22  ich habe Ihnen den Brief der Firma Yilmaz beigelegt.
 23  Bitte bestätigen Sie mir bis 04.01.2027, dass der Eigentümer die Kosten trägt.
 24  Im Büro hatten wir am 17.12. nur 13 Grad.
 25  Viele Grüße, Petra Hartung
--- Antwort_Verwaltung.pdf
 26  Hausverwaltung Sommer
 27  22.12.2026
 28  Liebe Frau Hartung,
 29  der Eigentümer übernimmt den Austausch der Pumpe vollständig.
 30  Die Rechnung soll die Firma bitte direkt an uns schicken.
 31  Über eine Mietminderung wegen der kalten Tage sprechen wir im Januar.
 32  Schöne Weihnachten
 33  M. Sommer
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

### 12. d14-1 – gewertet: richtig

**Frage:** kriegen wir für den ärger irgendwas gutgeschrieben?  
**Datei:** Antwort_Reklamation.pdf

**Modell zeigte:**

- Zeile 13 (nötig): Für die Unannehmlichkeiten schreiben wir Ihnen 75,00 EUR gut, die wir

**Erwartet (nötig):**

- Zeile 13: Für die Unannehmlichkeiten schreiben wir Ihnen 75,00 EUR gut, die wir

Mit der neuen Tabellen-Sperre sind 1 von 1 nötigen Zeilen noch lesbar.

<details><summary>Alle Zeilen der Unterlagen</summary>

```text
--- Antwort_Reklamation.pdf
  1  Möbelwerk Sandhofer AG
  2  Kundendienst
  3  17.12.2026
  4  An: Kanzlei Dr. Aydin
  5  Ihre Reklamation zu Auftrag 70-33915
  6  Sehr geehrte Frau Dr. Aydin,
  7  es tut uns leid, dass zwei der gelieferten Konferenzstühle Risse in der
  8  Sitzschale haben.
  9  Wir ersetzen beide Stühle kostenlos. Die Ersatzlieferung ist für die
 10  Kalenderwoche 3 geplant.
 11  Unser Fahrer nimmt die beschädigten Stühle dabei gleich wieder mit.
 12  Bitte halten Sie diese bereit; eine Originalverpackung ist nicht nötig.
 13  Für die Unannehmlichkeiten schreiben wir Ihnen 75,00 EUR gut, die wir
 14  mit Ihrer nächsten Bestellung verrechnen.
 15  Die Rechnung zum ursprünglichen Auftrag bleibt davon unberührt und ist
 16  wie vereinbart bis 30.12.2026 zu begleichen.
 17  Mit besten Grüßen
 18  Nadine Kurz
```

</details>

**Ihr Urteil:** ☐ Wertung stimmt ☐ Wertung stimmt nicht

