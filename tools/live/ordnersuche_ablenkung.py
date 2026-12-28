"""Erfundene Büro-Dokumente (DE/AT/CH) als Ablenkungsmaterial, deterministisch je Samen."""
import random
import re

# ---------------------------------------------------------------- Namen (alle erfunden)
ORTE = {
    "DE": ["Drosselkamp", "Quendelrode", "Fuchsgrün", "Quittstedt", "Kranzheim", "Vogtsloh",
           "Ulmenroda", "Distelhorst", "Krähenbrink", "Erlenbüttel", "Nebelkoog", "Torfkuhlen",
           "Iltisdiek", "Hagebutten", "Kiebitzdamm", "Wermutshagen"],
    "AT": ["Zirbengrat", "Kaltenpöll", "Lärchkofel", "Gamskogl", "Föhrnitz", "Murmeljoch",
           "Enzianöd", "Kogelrast", "Hagedorn", "Arvenboden"],
    "CH": ["Chaltikon", "Grütschikon", "Tobelfluh", "Gümlikon", "Häglisbüren", "Rebhüsli",
           "Chrüzflue", "Ankenbüel"],
}
STRASSEN = ["Zinnkrug", "Brombeer", "Radmacher", "Hopfendarre", "Ysop", "Zimtgarten",
            "Kalkofen", "Sattler", "Holunder", "Zeughaus", "Akazien", "Drechsler", "Quitten",
            "Taubengrund", "Glockengießer", "Wacholder", "Webstuhl", "Küfer", "Heidekraut",
            "Ahorn", "Ofensetzer", "Karren"]
STRASSENART = {"DE": ["straße", "allee", "gasse"], "AT": ["straße", "gasse"], "CH": ["strasse", "gasse"]}
NACHNAMEN = ["Dreschke", "Vollrath", "Kettler", "Ostrowski", "Czerny", "Dobler", "Vukovic",
             "Jankovic", "Jellinek", "Lackner", "Nowotny", "Odoni", "Quaderer", "Rüedi",
             "Schildknecht", "Iten", "Uthoff", "Bosshard", "Wucherpfennig", "Affolter",
             "Caduff", "Dussex", "Stüdli", "Imboden", "Lüthi", "Mettler", "Steiger", "Oesch",
             "Vontobel", "Wyss", "Petzoldt", "Krasniqi", "Yavuz", "Thielke", "Hinz",
             "Kowalczyk", "Demirel", "Fürnkranz", "Gruschka", "Spörri", "Zurbriggen", "Boysen"]
VORNAMEN_F = ["Benita", "Cosima", "Edith", "Wencke", "Jutta", "Ludmila", "Marlies", "Ottilie",
              "Svenja", "Ulrike", "Wiebke", "Zeynep", "Britta", "Dagmar", "Helga", "Isabell",
              "Mirjam", "Paula", "Roswitha", "Waltraud", "Chantal", "Annatina", "Noemi"]
VORNAMEN_M = ["Bodo", "Detlef", "Falk", "Hartmut", "Ingo", "Knut", "Osman", "Piet", "Timo",
              "Thilo", "Volker", "Ferit", "Arno", "Cornelius", "Gregor", "Leopold", "Oskar",
              "Quirin", "Severin", "Valentin", "Beat", "Gian", "Dominik"]
FIRMENKERN = ["Kranich", "Polarfuchs", "Drehkreuz", "Bleilot", "Silberdistel", "Morgenrot",
              "Quittenhof", "Rotmilan", "Zahnrad", "Lotwaage", "Eisvogel", "Sextant", "Schwalbe",
              "Granitkontor", "Lichtkontor", "Pendel", "Amboss", "Libelle", "Dachsbau",
              "Ysopblüte", "Kurbelrad", "Habicht"]
FIRMENZWEIG = ["Haustechnik", "Metallbau", "Logistik", "Großhandel", "Ingenieurbüro", "Druckerei",
               "Gartenpflege", "Elektrotechnik", "Facility Service", "Systemhaus", "Spedition",
               "Malerbetrieb", "Sicherheitsdienst", "Catering", "Papierwaren", "Klimatechnik"]
RECHTSFORM = {"DE": ["GmbH", "GmbH & Co. KG", "AG", "OHG", "eG"], "AT": ["GesmbH", "KG", "OG", "AG"],
              "CH": ["AG", "GmbH", "Genossenschaft"]}
VERSICHERER = ["Polarkreis Versicherung", "Hansekogge Assekuranz", "Gletscherblick Versicherungs-AG",
               "Akazienschild Versicherung VVaG", "Ankerkette Gewerbeschutz AG"]

LEISTUNGEN = ["die Unterhaltsreinigung", "den Winterdienst", "die Grünpflege", "die Aktenvernichtung",
              "den Empfangsdienst", "die Wartung der Lüftung", "die Prüfung der Leitern",
              "den Kurierdienst", "die Pflege der Außenanlagen", "die Entsorgung der Wertstoffe",
              "die Betreuung der Kopiergeräte", "den Objektschutz", "die Kantinenbelieferung",
              "die Glasreinigung", "die Reinigung der Dachrinnen", "die Kontrolle der Regale"]
GEGENSTAND = ["eine Lagerhalle", "eine Büroetage", "eine Verkaufsfläche", "eine Werkstattbox",
              "ein Archivgeschoss", "eine Garagenzeile", "ein Schulungszimmer", "eine Kühlzelle",
              "eine Containerfläche", "eine Praxisfläche", "ein Ausstellungszimmer", "eine Freifläche"]
ANLAGEN = ["Lüftungsanlage", "Kälteanlage", "Schrankenanlage", "Sprinkleranlage", "Hebebühne",
           "Kranbahn", "Notstromanlage", "Videoanlage", "Zutrittskontrolle", "Enthärtungsanlage",
           "Telefonanlage", "Rampenüberladebrücke", "Kompaktierpresse", "Absauganlage"]
WAREN = ["Kartonagen", "Druckerpatronen", "Arbeitsleuchten", "Kabeltrommeln", "Rohrschellen",
         "Ordnerrücken", "Leuchtstoffröhren", "Europaletten", "Dichtscheiben", "Warnwesten",
         "Reinigungsbürsten", "Aktenmappen", "Netzwerkdosen", "Farbrollen", "Kaffeekapseln",
         "Schutzbrillen", "Klebebandrollen", "Versandetiketten", "Spannschrauben", "Pflanzschalen"]
ABTEILUNGEN = ["Einkauf", "Buchhaltung", "Disposition", "Kundendienst", "Personalstelle",
               "Lagerleitung", "Technik", "Vertrieb", "Empfang", "Projektbüro", "Poststelle"]
RAEUME = ["Konferenzraum Nord", "Besprechungszimmer 2", "Schulungsraum", "Kantine", "Lagerbüro",
          "Sitzungszimmer im Dachgeschoss", "Foyer", "Pausenbereich im Hof"]
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]
THEMEN = ["die Umstellung des Ablagesystems", "den Brandschutz im Lager", "die Inventur",
          "die Schichtplanung", "die neue Kassensoftware", "den Messeauftritt", "die Heizkosten",
          "die Schlüsselverwaltung", "den Fuhrpark", "die Lieferantenbewertung",
          "die Erste-Hilfe-Ausstattung", "das Reklamationswesen", "die Raumbelegung",
          "die Mülltrennung", "den Datenschutz", "die Ausbildungsplätze"]

# ---------------------------------------------------------------- Vorlagen
# {name} = Platzhalter, [[a|b]] = Wortlautvariante
def v(block):
    return [z.strip() for z in block.strip().split("\n")]


VERTRAG = v("""
Änderungen und Ergänzungen dieser Vereinbarung [[bedürfen der Schriftform|sind nur schriftlich wirksam|gelten erst mit beiderseitiger Unterschrift]].
Sollte eine Bestimmung unwirksam sein, [[bleibt der Vertrag im Übrigen bestehen|berührt dies die übrigen Regelungen nicht]].
Mündliche Nebenabreden [[wurden nicht getroffen|bestehen bei Vertragsschluss keine]].
Die Vertragsparteien [[behandeln|verwahren]] alle Konditionen [[vertraulich|als Geschäftsgeheimnis]].
Gerichtsstand für [[alle|sämtliche]] Streitigkeiten aus diesem Vertrag ist {ort}.
Eine Aufrechnung ist nur mit [[unbestrittenen|rechtskräftig festgestellten]] Forderungen zulässig.
Die Abtretung von Rechten aus diesem Vertrag [[setzt die Zustimmung der anderen Seite voraus|erfordert das Einverständnis der Gegenseite]].
Mitteilungen richtet die {gegen} [[ausschließlich|jeweils]] an die Abteilung {abteilung}.
Bei Zahlungsverzug von mehr als {tage} Tagen darf die Gegenseite ihre Leistung [[zurückhalten|vorläufig einstellen]].
Die Preise werden frühestens nach {monate} Monaten [[überprüft|neu verhandelt]].
Jede Partei benennt eine [[verantwortliche|bevollmächtigte]] Person, derzeit ist dies {kontakt}.
Die Haftung für leichte Fahrlässigkeit ist auf {betrag} je Schadensfall begrenzt.
Höhere Gewalt [[befreit|entbindet]] beide Seiten für ihre Dauer von den betroffenen Pflichten.
Wird der Betrieb an einen Nachfolger übergeben, gehen die Rechte und Pflichten [[auf diesen über|mit über]].
Der Vertrag tritt am {datum_x} in Kraft und läuft [[zunächst|vorerst]] {jahre} Jahre.
Er verlängert sich um zwölf Monate, sofern niemand {monate} Monate vor Ablauf [[widerspricht|kündigt]].
Das Recht zur außerordentlichen Kündigung bleibt [[unberührt|vorbehalten]].
Rechnungen sind innerhalb von {tage} Tagen ohne Abzug [[zu begleichen|zur Zahlung fällig]].
Alle genannten Beträge verstehen sich [[zuzüglich|ohne]] Umsatzsteuer.
Die Anlagen 1 bis {n} sind [[Bestandteil dieses Vertrags|verbindlich beigefügt]].
Abweichende Geschäftsbedingungen [[gelten nicht|werden nicht anerkannt]], auch wenn ihnen nicht ausdrücklich widersprochen wird.
Vor Einschaltung eines Gerichts [[suchen|führen]] die Parteien ein Einigungsgespräch[[ unter Leitung der Geschäftsführungen|]].
Unterauftragnehmer dürfen nur nach vorheriger Anzeige [[eingesetzt|beauftragt]] werden.
Personenbezogene Daten werden [[allein|nur]] zur Abwicklung dieses Vertrags verarbeitet.
Eine Verzögerung ist unverzüglich und unter Angabe der [[Ursache|Gründe]] mitzuteilen.
""")

BRIEF = v("""
[[Vielen Dank|Besten Dank]] für Ihr Schreiben vom {datum_x}.
Bei Rückfragen [[wenden Sie sich bitte|wenden Sie sich gern]] an {kontakt_akk} aus der Abteilung {abteilung}.
Bitte geben Sie bei jeder Antwort das Zeichen {nr} an.
Wir [[bitten um|erwarten]] Ihre Rückmeldung bis zum {datum_x}.
[[Gern|Auf Wunsch]] vereinbaren wir dazu einen Termin in {ort}.
Eine Kopie dieses Schreibens geht an unsere Abteilung {abteilung}.
Die erwähnten Unterlagen [[liegen bei|finden Sie in der Anlage|fügen wir bei]].
Sollten sich Ihre Angaben inzwischen geändert haben, [[teilen Sie uns dies bitte mit|informieren Sie uns kurz]].
Am {wochentag} sind wir [[nur|lediglich]] bis {uhr} Uhr besetzt.
Wir haben Ihr Anliegen unter dem Zeichen {nr} [[erfasst|vermerkt|angelegt]].
Für die entstandenen Umstände [[bitten wir um Nachsicht|bitten wir um Ihr Verständnis]].
Sollte sich dieses Schreiben mit Ihrer Nachricht gekreuzt haben, [[ist es gegenstandslos|betrachten Sie es bitte als erledigt]].
Wir prüfen den Vorgang und melden uns innerhalb von {tage} Tagen [[wieder|erneut]].
Ihre Zustimmung können Sie formlos, aber [[schriftlich|in Textform]] erklären.
[[Ohne Ihre Antwort bleibt es|Hören wir nichts von Ihnen, bleibt es]] [[beim bisherigen Stand|bei der jetzigen Regelung]].
Die zuständige Bearbeitung liegt seit dem {datum_x} bei {kontakt_dat}.
Wir [[schätzen|freuen uns über]] die [[verlässliche|angenehme]] Zusammenarbeit der vergangenen Jahre.
Bewahren Sie diese Mitteilung bitte [[bei Ihren Unterlagen|bis zum Jahresabschluss]] auf.
Telefonische Auskünfte sind [[unverbindlich|erst nach schriftlicher Bestätigung bindend]].
Mit diesem Schreiben ersetzen wir unsere Nachricht vom {datum_x}.
Bitte unterzeichnen Sie das beiliegende Blatt und senden Sie es [[an uns|unterschrieben]] zurück.
Wir wünschen Ihnen bis dahin [[eine gute Zeit|einen ruhigen Monat|weiterhin gutes Gelingen]].
""")

INTERN = v("""
[[Fragen|Anregungen]] dazu nimmt {kontakt} in der Abteilung {abteilung} entgegen.
Die Regelung [[gilt|ist anzuwenden]] ab dem {datum_x}.
Alle Teamleitungen [[informieren|unterrichten]] ihre Leute bis {wochentag}.
Ein Ausdruck [[hängt|liegt]] im Raum „{raum}“ [[aus|bereit]].
Wer verhindert ist, [[meldet sich|gibt Bescheid]] bis spätestens {datum_x}.
Nach {monate} Monaten wird geprüft, ob sich das Vorgehen [[bewährt hat|im Alltag trägt]].
[[Verbesserungsvorschläge|Hinweise aus der Belegschaft]] sind ausdrücklich erwünscht.
Frühere Aushänge zu diesem Punkt [[verlieren ihre Gültigkeit|sind damit überholt]].
Die Abteilung {abteilung} führt dazu eine [[kurze|fortlaufende]] Liste.
Neue Beschäftigte erhalten die Hinweise am ersten Arbeitstag von {kontakt_dat}.
Abweichungen sind nur mit Zustimmung der Geschäftsleitung [[möglich|zulässig]].
Bitte [[achtet|achten Sie]] darauf, dass auch Aushilfen davon erfahren.
Die Kosten von höchstens {klein} [[trägt der Betrieb|werden aus dem Abteilungsbudget bezahlt]].
Eine Unterweisung von etwa {stunden} Stunden findet [[vor Ort|im Haus]] statt.
Unklare Fälle werden in der Runde am {wochentag} [[besprochen|geklärt]].
Vertretungen sind vorab namentlich festzulegen.
Die Unterlagen liegen [[im gemeinsamen Laufwerk|in der Ablage der Abteilung]] unter dem Stichwort {nr}.
Wir danken allen, die [[mitgeholfen|Vorschläge eingebracht]] haben.
Der Betriebsrat wurde am {datum_x} [[angehört|einbezogen]].
Änderungen werden per Rundschreiben [[bekannt gegeben|mitgeteilt]].
Der Stand wird {kontakt_dat} einmal im Monat [[berichtet|kurz vorgetragen]].
[[Ausnahmen|Sonderfälle]] sind schriftlich zu begründen.
Ein Merkblatt mit {n} Punkten fasst [[das Wichtigste|die Schritte]] zusammen.
Die erste Auswertung ist für {monat} [[vorgesehen|angesetzt]].
Rückmeldungen dürfen auch ohne Namensnennung in den Kasten beim Empfang geworfen werden.
""")

TYPEN = {}


def typ(name, gruppe, titel, partei, body, schluss):
    TYPEN[name] = dict(gruppe=gruppe, titel=v(titel), partei=v(partei), body=v(body), schluss=v(schluss))


typ("mietvertrag", VERTRAG, """
Mietvertrag {nr} über {gegenstand} in der {strasse}, {plz} {ort}
Gewerbliche Überlassung: {gegenstand} am Standort {ort}, Vertrag {nr}
""", """
[[Zwischen|Geschlossen zwischen]] der {firma} als Vermieterin und der {gegen} als Mieterin.
Vermieterin ist die {firma}, die Räume übernimmt die {gegen}.
""", """
Die vermietete Fläche [[misst|umfasst|beträgt]] rund {menge} Quadratmeter.
Die Monatsmiete beläuft sich auf {betrag} und ist am [[ersten|dritten|fünften]] Werktag fällig.
Als Vorauszahlung auf die Nebenkosten werden {klein} pro Monat [[vereinbart|angesetzt]].
Die Mieterin stellt vor der Übergabe eine Sicherheit von {betrag}.
Die Schlüsselübergabe [[erfolgt|findet statt]] am {datum_x} um {uhr} Uhr.
Zum Objekt gehören {n} Parkplätze im Innenhof.
Die Nutzung als Wohnraum ist [[ausgeschlossen|nicht gestattet]].
Schönheitsreparaturen führt die Mieterin [[nach Bedarf|alle {jahre} Jahre]] auf eigene Kosten aus.
Die Vermieterin [[hält|wartet]] Dach, Außenwände und Versorgungsleitungen instand.
Werbeschilder an der Fassade sind vorab mit der Hausverwaltung [[abzustimmen|zu klären]].
Die Indexanpassung greift, sobald der Verbraucherpreisindex um {prozent} Prozent [[steigt|abweicht]].
Ein Umbau der Trennwände braucht eine Skizze und die Freigabe von {kontakt_dat}.
Die Heizkosten werden zu {prozent} Prozent nach Verbrauch [[verteilt|abgerechnet]].
Anlieferungen mit Lastwagen sind werktags bis {uhr} Uhr [[möglich|erlaubt]].
Die Mieterin versichert ihre Einrichtung selbst gegen Leitungswasser und Feuer.
Bei der Rückgabe sind sämtliche Dübellöcher [[fachgerecht zu verschließen|sauber zu verspachteln]].
Eine Weitergabe der Fläche an verbundene Unternehmen [[wird gestattet|ist nach Anzeige erlaubt]].
Die Betriebskostenabrechnung erhält die Mieterin bis zum {datum_x}.
Störungen am Aufzug meldet die Mieterin sofort der Hauswartung.
Für die Zeit von Bauarbeiten am Nachbarhaus [[mindert sich|sinkt]] die Miete um {prozent} Prozent.
Das Lagern von Gegenständen im Treppenhaus ist [[untersagt|aus Brandschutzgründen verboten]].
Die Vermieterin räumt der Mieterin ein Vormietrecht für die Nachbarfläche ein.
""", """
{ort}, am {datum}, unterzeichnet in {zwei} Ausfertigungen.
Ausgefertigt in {ort} am {datum} für {firma} und {gegen}.
""")

typ("wartungsvertrag", VERTRAG, """
Wartungsvertrag {nr} für die {anlage} am Standort {ort}
Instandhaltungsvereinbarung {anlage}, {strasse} in {ort}, Nr. {nr}
""", """
Auftragnehmerin ist die {firma}, Auftraggeberin die {gegen}.
Die {gegen} beauftragt die {firma} mit der laufenden Betreuung.
""", """
Die {anlage} wird {n}-mal im Jahr [[inspiziert|überprüft|gewartet]].
Der erste Termin ist für den {datum_x} [[vorgesehen|eingeplant]].
Die Pauschale je Einsatz beträgt {klein} einschließlich Fahrtzeit.
Verbrauchsmaterial bis {klein} ist [[abgegolten|im Preis enthalten]].
Bei einer Störung [[erscheint|kommt]] ein Techniker innerhalb von {stunden} Stunden.
Reparaturen oberhalb von {betrag} werden erst nach [[Kostenvoranschlag|Freigabe]] ausgeführt.
Jeder Besuch wird in einem Prüfblatt [[festgehalten|dokumentiert]], das beide Seiten abzeichnen.
Die Auftraggeberin sorgt für freien Zugang zum Technikraum.
Ausgebaute Altteile [[entsorgt|verwertet]] die Auftragnehmerin fachgerecht.
Gesetzlich vorgeschriebene Sachverständigenprüfungen sind nicht [[eingeschlossen|Teil des Auftrags]].
Die Funktionsprüfung umfasst Sensoren, Steuerung und alle [[beweglichen|sicherheitsrelevanten]] Teile.
Filtereinsätze werden spätestens alle {monate} Monate [[getauscht|erneuert]].
Außerhalb der Geschäftszeiten gilt ein Zuschlag von {prozent} Prozent.
Eingriffe durch Dritte lassen die Gewährleistung für die betroffenen Bauteile entfallen.
Die Auftraggeberin meldet ungewöhnliche Geräusche oder Fehleranzeigen [[sofort|ohne Aufschub]].
Ersatzteile werden noch {jahre} Jahre lang [[vorgehalten|beschafft]].
Vor Arbeitsbeginn meldet sich das Personal bei {kontakt_dat} an.
Die Termine werden {wochen} Wochen im Voraus [[abgestimmt|angekündigt]].
Für die Fernüberwachung stellt die Auftraggeberin einen Netzwerkanschluss bereit.
Ein Jahresbericht mit Empfehlungen geht bis zum {datum_x} an die Abteilung Technik.
Die Gewährleistung auf neu eingebaute Komponenten beträgt {monate} Monate.
Während der Arbeiten darf die Anlage höchstens {stunden} Stunden stillstehen.
""", """
{ort}, den {datum}, gezeichnet von beiden Seiten.
Für die Richtigkeit: {firma} und {gegen}, {ort}, {datum}.
""")

typ("liefervertrag", VERTRAG, """
Rahmenvertrag {nr} über die Belieferung mit {ware}
Liefervereinbarung {ware}, Standort {ort}, Nummer {nr}
""", """
Lieferantin ist die {firma}, Abnehmerin die {gegen} in {ort}.
Die {firma} beliefert die {gegen} nach den folgenden Bedingungen.
""", """
Abgerufen werden [[voraussichtlich|erfahrungsgemäß]] {menge} Stück im Jahr.
Eine feste Abnahmeverpflichtung besteht für {menge} Stück.
Jeder Abruf ist {tage} Tage vor dem Wunschtermin [[anzumelden|einzureichen]].
Geliefert wird [[frei Haus|frachtfrei]] an die Rampe in der {strasse}.
Als Liefertag wird in der Regel der {wochentag} [[eingeplant|festgelegt]].
Offensichtliche Schäden an der Verpackung vermerkt der Empfang direkt auf dem Frachtbrief.
Mängelrügen müssen binnen {tage} Tagen [[eingehen|vorliegen]].
Die Lieferantin hält einen Sicherheitsbestand von {menge} Stück vor.
Unterschreitet die Jahresmenge diesen Wert, entfällt der Mengenrabatt von {prozent} Prozent.
Teillieferungen sind [[zulässig|erlaubt]], sofern sie vorher angekündigt werden.
Leere Transportbehälter nimmt der Fahrer beim nächsten Besuch [[mit|zurück]].
Die Ware bleibt bis zum vollständigen Ausgleich Eigentum der {firma}.
Preiserhöhungen kündigt die Lieferantin {wochen} Wochen vorher an.
Bei Lieferausfall darf die Abnehmerin [[anderweitig einkaufen|Ersatz bei Dritten beschaffen]].
Ein Skonto von {prozent} Prozent gilt bei Zahlung innerhalb einer Woche.
Muster neuer Ausführungen werden {kontakt_dat} kostenlos [[zugesandt|überlassen]].
Jeder Sendung liegt ein Begleitblatt mit Chargenangabe bei.
Falschlieferungen holt die {firma} auf eigene Kosten ab.
Eilaufträge bis {uhr} Uhr verlassen das Lager noch am selben Tag.
Der Mindestbestellwert liegt bei {klein} je Abruf.
Einmal im Quartal [[erhält|bekommt]] die Abnehmerin eine Aufstellung aller Bezüge.
Die Verpackung ist so zu wählen, dass sie mit dem Hubwagen bewegt werden kann.
""", """
Unterzeichnet in {ort} am {datum}.
{ort}, {datum}, für beide Vertragspartner rechtsverbindlich gezeichnet.
""")

typ("dienstvertrag", VERTRAG, """
Dienstleistungsvertrag {nr} über {leistung}
Vereinbarung für {leistung} in {ort}, Zeichen {nr}
""", """
Die {firma} übernimmt für die {gegen} {leistung}.
Vertragspartner sind die {gegen} als Auftraggeberin und die {firma} als Dienstleisterin.
""", """
Die Einsätze finden [[in der Regel|grundsätzlich]] am {wochentag} statt.
Das monatliche Honorar beträgt {betrag}.
Zusatzleistungen werden mit {klein} je Stunde [[abgerechnet|verrechnet]].
Der wöchentliche Aufwand wird auf etwa {stunden} Stunden geschätzt.
Die Dienstleisterin stellt [[eigene Geräte|das nötige Werkzeug]] und Schutzkleidung.
Ein Wasser- und Stromanschluss wird unentgeltlich [[bereitgestellt|zur Verfügung gestellt]].
Das eingesetzte Personal [[trägt|führt]] sichtbar einen Ausweis mit sich.
Beschwerden sind innerhalb von {tage} Tagen [[vorzubringen|anzuzeigen]].
Die Auftraggeberin darf den Austausch einzelner Kräfte aus wichtigem Grund verlangen.
Ein Leistungsverzeichnis mit {n} Positionen beschreibt den Umfang.
Fällt ein Termin auf einen Feiertag, wird er am folgenden Werktag [[nachgeholt|ausgeführt]].
Die Objektleitung hat {kontakt} inne und ist erste Anlaufstelle.
Ausgehändigte Schlüssel werden in einem Verzeichnis [[quittiert|erfasst]].
Die Probezeit für die Zusammenarbeit endet am {datum_x}.
Bei wiederholter Schlechtleistung kann die Vergütung um {prozent} Prozent gekürzt werden.
Die Dienstleisterin weist eine Haftpflichtdeckung über {betrag} nach.
Über besondere Vorkommnisse wird noch am selben Tag [[berichtet|Meldung gemacht]].
Arbeiten vor {uhr} Uhr sind mit Rücksicht auf die Anwohner zu vermeiden.
Die Stundennachweise gehen monatlich an die Abteilung {abteilung}.
Umweltfreundliche Mittel sind [[vorzuziehen|zu bevorzugen]].
""", """
{ort}, {datum}, unterschrieben von beiden Parteien.
Bestätigt und unterzeichnet am {datum} in {ort}.
""")

typ("angebot", BRIEF, """
Angebot {nr}: {ware} und Montage für den Standort {ort}
Kostenvoranschlag {nr} über {leistung}
""", """
Die {firma} unterbreitet der {gegen} folgendes Angebot.
An die {gegen}, abgegeben von der {firma} aus {ort}.
""", """
Wir bieten Ihnen {menge} Stück zum Gesamtpreis von {betrag} an.
Die Grundposition [[beläuft sich auf|kostet]] {betrag}.
Für Anfahrt und Einrichtung setzen wir pauschal {klein} an.
Optional erhalten Sie eine erweiterte Betreuung für {klein} im Monat.
Die Ausführung kann [[ab dem {datum_x}|frühestens am {datum_x}]] beginnen.
Für die Arbeiten rechnen wir mit {tage} Arbeitstagen.
Unsere Preise halten wir {wochen} Wochen lang [[aufrecht|fest]].
Bei Bestellung bis zum {datum_x} gewähren wir {prozent} Prozent Nachlass.
Nicht [[eingerechnet|enthalten]] sind Stemm- und Malerarbeiten.
Eine Besichtigung am {wochentag} hat ergeben, dass die Zufahrt für Lieferwagen ausreicht.
Zahlbar ist ein Drittel bei Auftrag, der Rest nach [[Abnahme|Fertigstellung]].
Auf die gelieferten Teile geben wir {jahre} Jahre Garantie.
Alternativ können wir eine günstigere Variante ohne Zusatzausstattung [[kalkulieren|vorschlagen]].
Die Entsorgung des Altmaterials übernehmen wir für {klein}.
Referenzen aus vergleichbaren Projekten [[nennen|zeigen]] wir Ihnen gern.
Die Mengen beruhen auf Ihrer Liste und werden nach Aufmaß [[angepasst|berichtigt]].
Ihre Ansprechperson in der Planungsphase ist {kontakt}.
Der Aufbau erfolgt außerhalb Ihrer Öffnungszeiten ab {uhr} Uhr.
Eine Einweisung Ihres Personals ist ohne Aufpreis vorgesehen.
Wir empfehlen, den Auftrag wegen der Lieferzeiten [[frühzeitig|zeitnah]] zu erteilen.
Dieses Angebot ist freibleibend, solange keine schriftliche Annahme vorliegt.
""", """
Mit freundlichen Grüßen, {person}, {firma}.
{ort}, den {datum}, {firma}.
""")

typ("auftragsbestaetigung", BRIEF, """
Auftragsbestätigung {nr} über {ware}
Bestätigung Ihrer Bestellung vom {datum_x}, Vorgang {nr}
""", """
Die {firma} bestätigt der {gegen} den nachstehenden Auftrag.
Besteller ist die {gegen}, ausführender Betrieb die {firma}.
""", """
Bestellt wurden {menge} Einheiten zu insgesamt {betrag}.
Der [[zugesagte|geplante]] Liefertermin ist der {datum_x}.
Die Fertigung beginnt, sobald Ihre Anzahlung von {betrag} [[eingegangen|verbucht]] ist.
Änderungswünsche können wir bis zum {datum_x} [[berücksichtigen|einarbeiten]].
Danach berechnen wir Mehraufwand mit {klein} je Stunde.
Die Montage [[übernimmt|leitet]] {kontakt} mit zwei Helfern.
Bitte halten Sie am Liefertag eine Abladefläche von {menge} Quadratmetern frei.
Die Farbe wählen Sie anhand der Muster, die am {wochentag} bei Ihnen [[eintreffen|ankommen]].
Als Zahlungsziel sind {tage} Tage ab Rechnungsdatum [[hinterlegt|vereinbart]].
Die bauseitigen Anschlüsse müssen bis dahin [[hergestellt|geprüft]] sein.
Eine Stornierung ist nur gegen Ersatz der angefallenen Kosten möglich.
Wir liefern in {n} Teilsendungen, damit Ihr Lager nicht überfüllt wird.
Sollte sich der Termin verschieben, informieren wir Sie {tage} Tage vorher.
Die Gewährleistung läuft {jahre} Jahre ab der Übernahme.
Lagerkosten für nicht abgerufene Ware betragen {klein} je Woche.
Bitte prüfen Sie die Maße auf dem Beiblatt [[sorgfältig|vor der Freigabe]].
Das Abnahmeprotokoll unterzeichnen beide Seiten unmittelbar nach dem Einbau.
Die Anfahrt ist im genannten Betrag bereits berücksichtigt.
Für verdeckte Leitungen, die uns nicht gemeldet wurden, haften wir nicht.
Ohne Widerspruch innerhalb von {tage} Tagen gilt der Inhalt als anerkannt.
""", """
Wir freuen uns auf die Ausführung, {firma}.
{ort}, {datum}, mit besten Grüßen von {person_dat}.
""")

typ("versicherung", BRIEF, """
{versicherer}: Mitteilung zur Police {nr}
Nachtrag {nr} zu Ihrem Gewerbeschutz bei {versicherer}
""", """
Versicherungsnehmerin ist die {gegen} in der {strasse}, {plz} {ort}.
An die {gegen} als Versicherungsnehmerin, zu Händen der Geschäftsleitung.
""", """
Der Schutz [[beginnt|besteht]] ab dem {datum_x} um zwölf Uhr mittags.
Die Höchstentschädigung je Ereignis liegt bei {betrag}.
Ihr Selbstbehalt beträgt {klein} pro Schaden.
Die Jahresprämie ändert sich auf {betrag}.
Transportschäden an {ware} sind nun [[mitversichert|eingeschlossen]].
Glasbruch ist bis {klein} ohne gesonderten Nachweis gedeckt.
Schäden melden Sie bitte binnen {tage} Tagen [[mit Fotos|samt Belegen]].
Vor der Beseitigung größerer Schäden ist unsere [[Besichtigung|Zustimmung]] abzuwarten.
Rauchmelder sind halbjährlich zu prüfen und die Prüfung zu [[notieren|belegen]].
Bei grober Fahrlässigkeit kürzen wir die Leistung um bis zu {prozent} Prozent.
Die Unterversicherung wird nicht angerechnet, wenn die Summe jährlich angepasst wird.
Elementargefahren sind erst nach einer Wartezeit von {wochen} Wochen versichert.
Ein Betriebsausfall wird für höchstens {monate} Monate ersetzt.
Fremdes Eigentum in Ihrer Obhut ist bis {betrag} [[abgesichert|geschützt]].
Die Beiträge ziehen wir halbjährlich ein.
Nicht gedeckt sind Schäden durch Verschleiß und [[allmähliche Einwirkung|schrittweisen Verfall]].
Änderungen am Risiko, etwa eine neue Lagernutzung, sind anzuzeigen.
Ihre Betreuung [[übernimmt|führt]] künftig {kontakt}.
Sie können den Nachtrag innerhalb eines Monats ablehnen.
Für Arbeiten auf fremden Dächern gilt eine besondere Obliegenheit zur Absturzsicherung.
""", """
{ort}, den {datum}, {versicherer}.
Mit freundlichen Grüßen, Ihre {versicherer}.
""")

typ("behoerde", BRIEF, """
{amt} {ort}, Geschäftszeichen {nr}
Bescheid {nr} der Verwaltung {ort}, {amt}
""", """
An die {gegen}, {strasse}, {plz} {ort}.
Adressatin dieses Bescheids ist die {gegen}.
""", """
Ihr Antrag vom {datum_x} wird [[unter Auflagen bewilligt|teilweise genehmigt|antragsgemäß entschieden]].
Die Erlaubnis ist bis zum {datum_x} befristet.
Für die Bearbeitung wird eine Gebühr von {klein} erhoben.
Der Betrag ist innerhalb von {wochen} Wochen auf das Konto der Stadtkasse zu überweisen.
Die Fläche darf höchstens {menge} Quadratmeter [[beanspruchen|belegen]].
Lärm ist zwischen 22 und 6 Uhr zu vermeiden.
Der Gehweg muss in einer Breite von mindestens zwei Metern passierbar bleiben.
Beginn und Ende der Maßnahme sind der Dienststelle [[anzuzeigen|zu melden]].
Fehlende Nachweise reichen Sie bitte bis zum {datum_x} nach.
Bei Verstößen kann ein Zwangsgeld bis {betrag} festgesetzt werden.
Die Unterlagen sind vor Ort zur Einsicht [[bereitzuhalten|aufzubewahren]].
Eine Kontrolle durch unsere Bediensteten ist jederzeit zu ermöglichen.
Rechte Dritter werden durch diese Entscheidung nicht berührt.
Gegen den Bescheid ist binnen eines Monats ein Rechtsbehelf zulässig.
Die aufschiebende Wirkung entfällt, soweit Abgaben betroffen sind.
Verantwortliche Person auf Ihrer Seite ist bis auf Weiteres schriftlich zu benennen.
Abfälle sind getrennt zu sammeln und durch zugelassene Betriebe abzuholen.
Sprechstunden finden am {wochentag} von 8 bis {uhr} Uhr statt.
Die Entscheidung stützt sich auf die eingereichten Pläne und die Stellungnahme der Feuerwehr.
Ein Widerruf bleibt vorbehalten, falls sich die Verhältnisse wesentlich ändern.
""", """
{ort}, den {datum}, im Auftrag {person}.
Gezeichnet in {ort} am {datum}, {amt}.
""")

typ("protokoll", INTERN, """
Protokoll {nr}: Besprechung über {thema} am {datum}
Ergebnisniederschrift der Runde {abteilung}, Standort {ort}, {datum}
""", """
Anwesend waren {person}, {kontakt} und {kontakt} von der {firma}.
Leitung: {person}; Teilnehmende aus den Abteilungen {abteilung} und {abteilung}.
""", """
Zunächst wurde über {thema} [[gesprochen|beraten|diskutiert]].
{kontakt} stellt bis zum {datum_x} einen Entwurf vor.
Beschlossen wurde, {menge} {ware} [[nachzubestellen|zu beschaffen]].
Das Budget dafür ist auf {betrag} [[gedeckelt|begrenzt]].
Offen ist weiterhin, wer die Vertretung im {monat} übernimmt.
Die Abteilung {abteilung} meldet Engpässe in den Morgenstunden.
Ein Probelauf über {wochen} Wochen soll Klarheit bringen.
Die letzte Niederschrift wurde ohne Änderungen angenommen.
{kontakt} berichtet von {n} Reklamationen seit dem letzten Treffen.
Ein Gegenvorschlag zur Zuständigkeit fand keine Mehrheit.
Die Frage der Kosten wird an die Geschäftsleitung [[weitergereicht|verwiesen]].
Bis zur Klärung bleibt das bisherige Vorgehen bestehen.
Für {thema} wird eine kleine Arbeitsgruppe [[gebildet|eingesetzt]].
Der Termin mit dem Lieferanten wurde auf {wochentag} um {uhr} Uhr verlegt.
{kontakt} holt zwei Vergleichspreise ein.
Die Rückstände der Buchhaltung sollen bis Monatsende abgebaut sein.
Einstimmig wurde entschieden, die Liste künftig elektronisch zu führen.
Zwei Punkte mussten aus Zeitmangel vertagt werden.
Das nächste Treffen ist am {datum_x} im Raum „{raum}“.
Die Aufgabenliste wurde um {n} Einträge ergänzt.
""", """
Niedergeschrieben von {person} in {ort}.
Für das Protokoll: {person}, {datum}.
""")

typ("aushang", INTERN, """
Aushang: Hinweise über {thema}, gültig in {ort}
Bitte lesen: Neues zum Raum „{raum}“ ab {monat}
""", """
An alle, die am Standort {strasse} arbeiten.
Eine Information der Abteilung {abteilung} der {firma}.
""", """
Ab {wochentag} ist der Raum „{raum}“ wegen Malerarbeiten [[gesperrt|nicht nutzbar]].
Das Wasser wird am {datum_x} von {uhr} Uhr an für etwa {stunden} Stunden abgestellt.
Bitte schließt beim Gehen alle Fenster im Erdgeschoss.
Private Pakete sollen nicht mehr an die Firmenanschrift [[bestellt|geliefert]] werden.
Die Fahrradständer werden bis {monat} [[erneuert|versetzt]].
Am {datum_x} findet die Grippeimpfung im Haus statt.
Wer teilnehmen möchte, trägt sich in die Liste beim Empfang ein.
Leergut gehört in den Verschlag neben der Laderampe.
Die Aufzüge dürfen im Brandfall nicht benutzt werden.
Gefundene Gegenstände werden {wochen} Wochen lang am Empfang verwahrt.
Die Lüftung läuft an Wochenenden nur eingeschränkt.
Beim Sommerfest im {monat} werden noch helfende Hände gesucht.
Rauchen ist ausschließlich am markierten Unterstand erlaubt.
Der Getränkeautomat nimmt ab sofort nur noch Chipkarten.
Bitte räumt die Flure bis {datum_x} von Kartons frei.
Die Sammelaktion für das Tierheim hat bisher {klein} eingebracht.
Stühle aus dem Besprechungsraum bitte wieder zurückstellen.
Bei Glätte ist nur der gestreute Seiteneingang zu benutzen.
Die neuen Spinde werden am {wochentag} zugeteilt.
Verbandskästen befinden sich in jedem Stockwerk neben dem Treppenaufgang.
""", """
Die Geschäftsleitung, {ort}, {datum}.
Danke für eure Mithilfe, {person}.
""")

typ("richtlinie", INTERN, """
Richtlinie {nr} über {thema}
Arbeitsanweisung {nr} der {firma}: Umgang mit {ware}
""", """
Diese Vorgabe gilt für sämtliche Beschäftigten der {firma} in {ort}.
Geltungsbereich sind alle Standorte einschließlich der Außenstelle in {ort}.
""", """
Jede Entnahme von {ware} ist in der Liste zu [[erfassen|vermerken]].
Bestellungen über {betrag} benötigen zwei Unterschriften.
Belege sind spätestens nach {tage} Tagen [[einzureichen|abzugeben]].
Dienstfahrzeuge werden mit mindestens halbvollem Tank zurückgegeben.
Geschenke von Lieferanten über {klein} sind abzulehnen.
Vertrauliche Papiere gehören nach Dienstschluss in den verschlossenen Schrank.
Leitern sind vor jeder Benutzung auf Schäden zu prüfen.
Besucherinnen und Besucher werden am Empfang angemeldet und begleitet.
Das Vier-Augen-Prinzip gilt für jede Auszahlung.
Krankmeldungen erfolgen bis {uhr} Uhr bei der direkten Vorgesetzten oder dem direkten Vorgesetzten.
Schulungen im Umfang von {tage} Stunden je Jahr sind verpflichtend.
Defekte Geräte werden gekennzeichnet und aus dem Verkehr gezogen.
Akten werden {jahre} Jahre aufbewahrt und danach datenschutzgerecht vernichtet.
Schlüssel dürfen nicht an betriebsfremde Personen weitergegeben werden.
Für die Freigabe von Urlaub ist die Teamleitung zuständig.
Schutzausrüstung stellt der Betrieb und ersetzt sie bei Verschleiß.
Reisen mit Übernachtung sind {wochen} Wochen vorher zu beantragen.
Kassenbestände werden jeden {wochentag} gezählt.
Gefahrstoffe lagern ausschließlich im belüfteten Schrank.
Bei Zuwiderhandlung folgt zunächst ein klärendes Gespräch.
""", """
Erlassen in {ort} am {datum} von der Geschäftsleitung.
Freigegeben durch {person} am {datum}.
""")

typ("personal", BRIEF, """
Persönlich: Schreiben {nr} an {person_akk}
Vertrauliche Personalmitteilung {nr} der {firma}
""", """
Guten Tag {person}, wir schreiben Ihnen in Ihrer Personalsache.
Empfangen wird dieses Schreiben von {person_dat}, wohnhaft in {ort}.
""", """
Ihr monatliches Grundgehalt steigt zum {datum_x} auf {betrag}.
Wir übertragen Ihnen ab {monat} zusätzliche Aufgaben in der Abteilung {abteilung}.
Die vereinbarte Wochenarbeitszeit beträgt künftig {menge} Stunden.
Ihr Urlaubskonto weist derzeit {n} offene Tage aus.
Die Weiterbildung vom {datum_x} wird mit {betrag} gefördert.
Nach Abschluss Ihrer Probezeit [[übernehmen wir Sie unbefristet|führen wir das Verhältnis ohne Befristung weiter]].
Ihre unmittelbare Führung übernimmt ab diesem Tag {kontakt}.
Bitte reichen Sie die Bescheinigung Ihrer Krankenkasse bis zum {datum_x} ein.
Für Ihren Einsatz bei der Inventur erhalten Sie eine Prämie von {klein}.
Der Antrag auf Teilzeit wurde [[genehmigt|zunächst befristet bewilligt]].
Die Kündigungsfrist richtet sich weiterhin nach Ihrem bestehenden Vertrag.
Das Zwischenzeugnis erhalten Sie innerhalb von {wochen} Wochen.
Der Fahrtkostenzuschuss beträgt {klein} je Monat.
Arbeitsgeräte geben Sie bitte am letzten Arbeitstag bei der Abteilung {abteilung} ab.
Ein Gespräch zur Entwicklung findet am {wochentag} um {uhr} Uhr statt.
Ihre Überstunden werden im Verhältnis eins zu eins in Freizeit ausgeglichen.
Die betriebliche Altersvorsorge bezuschussen wir mit {prozent} Prozent.
Ihr Arbeitsort bleibt {ort}, gelegentliche Außentermine sind möglich.
Wir gratulieren herzlich zum Betriebsjubiläum nach {jahre} Jahren.
Über die Inhalte dieses Schreibens ist Stillschweigen zu bewahren.
""", """
Mit herzlichen Grüßen, {kontakt}, Personalstelle.
{ort}, {datum}, die Geschäftsleitung der {firma}.
""")

typ("kundenschreiben", BRIEF, """
Schreiben an unsere Kundschaft zum Vorgang {nr}
Ihre Anfrage zum Thema {ware}, unsere Antwort {nr}
""", """
Sehr geehrte Damen und Herren der {gegen}.
Die {firma} wendet sich an die {gegen} in {ort}.
""", """
Ihre Beanstandung zur Lieferung vom {datum_x} haben wir [[untersucht|nachvollzogen]].
Ein Teil der {ware} wies tatsächlich Kratzer auf.
Wir tauschen die betroffenen {menge} Stück kostenfrei aus.
Als Ausgleich schreiben wir Ihnen {klein} gut.
Die Ursache lag in einem Fehler beim Kommissionieren.
Einen weitergehenden Ersatzanspruch sehen wir dagegen nicht.
Ab dem {datum_x} gelten neue Öffnungszeiten in unserem Abholmarkt.
Unsere Stundensätze steigen zum {monat} um {prozent} Prozent.
Der offene Betrag von {betrag} ist seit {tage} Tagen überfällig.
Wir bieten Ihnen an, die Summe in {n} Raten zu begleichen.
Die Ersatzteile treffen voraussichtlich in {wochen} Wochen ein.
Bis dahin stellen wir Ihnen ein Leihgerät zur Verfügung.
Ihre langjährige Treue belohnen wir mit einem Nachlass auf die nächste Bestellung.
Am {datum_x} laden wir Sie zum Tag der offenen Tür ein.
Die Umstellung auf neue Artikelnummern betrifft auch Ihre Daueraufträge.
Während der Betriebsferien im {monat} erreicht Sie unser Notdienst.
Für die verspätete Ausführung entschuldigen wir uns ausdrücklich.
Ein Monteur sieht sich die Sache am {wochentag} persönlich an.
Die Schlussabrechnung folgt, sobald alle Nacharbeiten erledigt sind.
Bitte bestätigen Sie uns die Anschrift für künftige Lieferungen.
""", """
Freundliche Grüße, {person}, {firma}.
{ort}, {datum}, Ihre {firma}.
""")

typ("rechnung", BRIEF, """
Rechnung {nr} vom {datum}
Abschlagsrechnung {nr} der {firma}
""", """
Rechnungsempfängerin ist die {gegen}, {strasse}, {plz} {ort}.
Für die {gegen} berechnet die {firma} folgende Posten.
""", """
Position: {menge} Stück {ware} zu zusammen {betrag}.
Position: Arbeitszeit von {stunden} Stunden am {datum_x}, gesamt {betrag}.
Position: Anfahrtspauschale für den {datum_x} in Höhe von {klein}.
Position: Kleinmaterial laut Arbeitszettel, {klein}.
Position: Entsorgung von Verpackungen, pauschal {klein}.
Zwischensumme der Leistungen im {monat}: {betrag}.
Die ausgewiesene Umsatzsteuer beträgt {klein}.
Der zu zahlende Endbetrag lautet {betrag}.
Bereits geleistete Anzahlungen über {betrag} sind abgezogen.
Der Leistungszeitraum umfasst {wochen} Wochen und endete am {datum_x}.
Bitte zahlen Sie innerhalb von {tage} Tagen unter Angabe der Rechnungsnummer.
Bei Zahlung binnen einer Woche dürfen Sie {prozent} Prozent Skonto abziehen.
Die Ware wurde mit Lieferschein vom {datum_x} übergeben.
Grundlage ist Ihre Bestellung, unterzeichnet von {kontakt_dat}.
Der Nachlass laut Rahmenvereinbarung wurde bereits berücksichtigt.
Reklamationen zu einzelnen Posten erbitten wir innerhalb von {tage} Tagen.
Ein Sicherheitseinbehalt von {prozent} Prozent wird nach der Abnahme fällig.
Zuschlag für Arbeiten nach {uhr} Uhr: {klein}.
Leihgebühr für das Gerüst während {wochen} Wochen: {betrag}.
Diese Rechnung wurde maschinell erstellt und trägt keine Unterschrift.
""", """
{firma}, {ort}, Rechnungsstelle.
Vielen Dank für den Auftrag, {firma} in {ort}.
""")

typ("lieferschein", BRIEF, """
Lieferschein {nr} zur Sendung vom {datum}
Warenbegleitschein {nr}, Versand ab {ort}
""", """
Absenderin: {firma}. Empfängerin: {gegen}, {strasse}, {plz} {ort}.
Die {firma} übergibt der {gegen} die unten aufgeführte Ware.
""", """
Enthalten sind {menge} Stück {ware}.
Zusätzlich liegen {n} Kartons mit {ware} auf der zweiten Palette.
Die Sendung besteht aus {n} Packstücken mit insgesamt {menge} Kilogramm.
Fahrer des Transports ist {kontakt}.
Die Anlieferung erfolgte um {uhr} Uhr an der rückwärtigen Rampe.
Rückstände werden voraussichtlich am {datum_x} nachgeliefert.
Eine Verpackungseinheit war beim Entladen [[eingedrückt|feucht|aufgerissen]].
Die Vollzähligkeit wurde im Beisein des Fahrers geprüft.
Getauschte Leerpaletten: {n} Stück.
Bitte lagern Sie die Ware trocken und nicht höher als drei Lagen.
Die Preise entnehmen Sie der gesonderten Rechnung.
Bestellt wurde durch die Abteilung {abteilung} am {datum_x}.
Gefahrgut ist in dieser Lieferung nicht enthalten.
Ein Ersatzartikel wurde anstelle der vergriffenen Ausführung beigelegt.
Die Chargennummer beginnt mit {nr} und steht auf jedem Etikett.
Das Entladen dauerte länger, weil die Zufahrt zugeparkt war.
Teile der Sendung wurden direkt in den Raum „{raum}“ gebracht.
Mehrwegbehälter sind binnen {wochen} Wochen zurückzugeben.
Die Annahme erfolgte unter Vorbehalt einer genauen Sichtung.
Restmengen der {ware} stehen noch beim Spediteur.
""", """
Ware erhalten am {datum}, Unterschrift {person}.
Quittiert in {ort} durch {person_akk_durch}.
""")

typ("email", BRIEF, """
E-Mail vom {datum}, Betreff: Rückfrage zu {nr}
E-Mail-Verlauf {nr}: Abstimmung über {thema}
""", """
Von {person_dat} an das Team {abteilung} bei der {gegen}.
Nachricht von {person_dat}, {firma}, an {kontakt_akk}.
""", """
Hallo zusammen, kurz zum Stand bei dem Punkt, der uns seit {monat} beschäftigt.
Könnt ihr mir bis {wochentag} die Zahlen für {thema} schicken?
Ich habe die Liste mit den {ware} noch einmal durchgesehen.
Aus meiner Sicht fehlen ungefähr {menge} Stück.
Der Spediteur hat eben für den {datum_x} zugesagt.
Leider komme ich am {wochentag} erst gegen {uhr} Uhr ins Büro.
{kontakt} vertritt mich in der Zwischenzeit.
Die Freigabe über {betrag} liegt jetzt vor.
Bitte nicht wundern, die alte Tabelle ist nicht mehr aktuell.
Mir ist aufgefallen, dass zwei Positionen doppelt erfasst wurden.
Wollen wir das am Telefon klären oder lieber im Raum „{raum}“?
Der Kunde drängt, weil seine Eröffnung schon in {wochen} Wochen ist.
Ich hänge euch den Entwurf zur Durchsicht an.
Von meiner Seite spricht nichts gegen den Vorschlag.
Den Kostenrahmen von {betrag} sollten wir keinesfalls überschreiten.
Kann jemand den Schlüssel für den Lagerraum beim Empfang hinterlegen?
Ich melde mich, sobald die Antwort aus der Abteilung {abteilung} da ist.
Das Problem mit dem Drucker im Erdgeschoss ist übrigens behoben.
Nehmt bitte {kontakt_akk} künftig mit in den Verteiler.
Danke für die schnelle Hilfe von letzter Woche.
""", """
Viele Grüße, {person}.
Bis bald, {person} aus {ort}.
""")

AEMTER = ["Ordnungsamt", "Bauverwaltung", "Gewerbeamt", "Umweltamt", "Tiefbauamt", "Abgabenstelle"]
PLATZHALTER = re.compile(r"\{(\w+)\}")
VARIANTE = re.compile(r"\[\[([^\[\]]*)\]\]")


def anzahl_vorlagen():
    alle = {}
    for block in (VERTRAG, BRIEF, INTERN):
        alle.update(dict.fromkeys(block))
    for t in TYPEN.values():
        for feld in ("titel", "partei", "body", "schluss"):
            alle.update(dict.fromkeys(t[feld]))
    return len(alle)


def _zahl(n, land):
    return f"{n:,}".replace(",", "'" if land == "CH" else ".")


def _datum(r, land):
    m = r.randrange(12)
    monat = "Jänner" if land == "AT" and m == 0 else MONATE[m]
    tag, jahr = r.randint(1, 28), r.randint(2024, 2028)
    if r.random() < 0.4:
        return f"{tag:02d}.{m + 1:02d}.{jahr}"
    return f"{tag}. {monat} {jahr}"


def _person(r):
    frau = r.random() < 0.5
    vorname = r.choice(VORNAMEN_F if frau else VORNAMEN_M)
    name = r.choice(NACHNAMEN)
    voll = f"{vorname} {name}" if r.random() < 0.5 else name
    nom = ("Frau " if frau else "Herr ") + voll
    obl = ("Frau " if frau else "Herrn ") + voll
    return nom, obl


def _firma(r, land):
    if r.random() < 0.5:
        kern = f"{r.choice(FIRMENKERN)} {r.choice(FIRMENZWEIG)}"
    else:
        kern = f"{r.choice(NACHNAMEN)} {r.choice(FIRMENZWEIG)}"
    return f"{kern} {r.choice(RECHTSFORM[land])}"


def _wert(key, r, land, ctx):
    geld = "Franken" if land == "CH" else "Euro"
    if key in ctx:
        return ctx[key]
    if key in ("kontakt", "kontakt_dat", "kontakt_akk"):
        nom, obl = _person(r)
        return nom if key == "kontakt" else obl
    if key == "datum_x":
        return _datum(r, land)
    if key == "betrag":
        return f"{_zahl(r.randrange(600, 98000, 10), land)} {geld}"
    if key == "klein":
        return f"{_zahl(r.randrange(15, 590, 5), land)} {geld}"
    if key == "monat":
        m = r.choice(MONATE)
        return "Jänner" if land == "AT" and m == "Januar" else m
    bereiche = {"tage": (3, 45), "wochen": (2, 12), "monate": (3, 18), "jahre": (2, 10),
                "n": (2, 14), "menge": (12, 960), "prozent": (2, 25), "stunden": (2, 36),
                "uhr": (9, 19)}
    if key in bereiche:
        return str(r.randint(*bereiche[key]))
    listen = {"ware": WAREN, "abteilung": ABTEILUNGEN, "raum": RAEUME, "wochentag": WOCHENTAGE,
              "thema": THEMEN, "ort": ORTE[land]}
    return r.choice(listen[key])


def _fuellen(vorlage, r, land, ctx):
    text = VARIANTE.sub(lambda m: r.choice(m.group(1).split("|")), vorlage)
    text = PLATZHALTER.sub(lambda m: _wert(m.group(1), r, land, ctx), text)
    text = text[0].upper() + text[1:]
    return text.replace("ß", "ss") if land == "CH" else text


def _ascii(text):
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.lower().replace(a, b)
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _dokument(r, art, lauf):
    t = TYPEN[art]
    land = r.choices(["DE", "AT", "CH"], weights=[6, 2, 2])[0]
    nom, obl = _person(r)
    ort = r.choice(ORTE[land])
    ware = r.choice(WAREN)
    anlage = r.choice(ANLAGEN)
    leistung = r.choice(LEISTUNGEN)
    plz = r.randint(10000, 98999) if land == "DE" else r.randint(1200, 9699)
    art_str = r.choice(STRASSENART[land])
    stamm = r.choice(STRASSEN)
    strasse = f"{stamm}{art_str}"
    kurz = "".join(r.choice("BDFGHKLMNPRSTVWZ") for _ in range(2))
    nr = f"{kurz}-{r.randint(2024, 2028)}-{lauf:05d}"
    # Werte, die innerhalb eines Dokuments gleich bleiben
    fest = {"firma": _firma(r, land), "gegen": _firma(r, land), "ort": ort, "plz": str(plz),
            "strasse": f"{strasse} {r.randint(1, 140)}", "person": nom, "person_dat": obl,
            "person_akk": obl, "person_akk_durch": obl, "nr": nr, "datum": _datum(r, land),
            "anlage": anlage, "gegenstand": r.choice(GEGENSTAND), "leistung": leistung,
            "versicherer": r.choice(VERSICHERER), "amt": r.choice(AEMTER),
            "zwei": r.choice(["zwei", "drei"])}
    titelctx = dict(fest, ware=ware)

    zeilen_soll = r.randint(15, 45)
    kopf = [_fuellen(r.choice(t["titel"]), r, land, titelctx),
            _fuellen(r.choice(t["partei"]), r, land, fest)]
    fuss = [_fuellen(r.choice(t["schluss"]), r, land, fest)]
    rumpf = min(zeilen_soll - len(kopf) - len(fuss), len(t["body"]) + len(t["gruppe"]))
    eigene = min(len(t["body"]), max(round(rumpf * r.uniform(0.5, 0.7)), rumpf - len(t["gruppe"])))
    wahl = r.sample(t["body"], eigene) + r.sample(t["gruppe"], rumpf - eigene)
    r.shuffle(wahl)
    # Dokumentwerte bleiben gleich, Waren, Zahlen und weitere Personen wechseln je Satz
    mitte = [_fuellen(z, r, land, fest) for z in wahl]
    if t["gruppe"] is VERTRAG and r.random() < 0.5:
        mitte = [f"§ {i} {z}" for i, z in enumerate(mitte, 1)]
    elif art == "protokoll" and r.random() < 0.5:
        mitte = [f"TOP {i}: {z}" for i, z in enumerate(mitte, 1)]

    bezug = {"mietvertrag": fest["gegenstand"].split()[-1], "wartungsvertrag": anlage,
             "liefervertrag": ware, "dienstvertrag": leistung.split(" ", 1)[1]}.get(art, ware)
    datei = f"{art}_{_ascii(bezug)}_{_ascii(ort)}_{lauf:05d}.pdf"
    return {"datei": datei, "zeilen": kopf + mitte + fuss}


def erzeuge(zeichen: int = 1_500_000, samen: int = 1) -> list[dict]:
    r = random.Random(samen)
    arten = list(TYPEN)
    dokumente, stapel, summe = [], [], 0
    while summe < zeichen:
        if not stapel:
            stapel = arten[:]
            r.shuffle(stapel)
        dok = _dokument(r, stapel.pop(), len(dokumente) + 1)
        dokumente.append(dok)
        summe += sum(map(len, dok["zeilen"]))
    return dokumente


if __name__ == "__main__":
    docs = erzeuge()
    print(len(docs), sum(len(z) for d in docs for z in d["zeilen"]), anzahl_vorlagen())
