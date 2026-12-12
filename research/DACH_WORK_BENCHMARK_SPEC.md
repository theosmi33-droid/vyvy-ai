# DACH-Arbeitsbenchmark: Aufbau und Messverfahren (Entwurf 12.12.2026, noch nichts gemessen)

Zweck: den **Erledigungsgrad** alltäglicher Büroaufgaben messen, die Menschen heute an ChatGPT, Claude, Gemini oder Copilot geben, getrennt je Hardwareprofil (Micro, Lite, Standard, Professional). Eine Aussage „VYVY ersetzt x %“ ist erst erlaubt, wenn die Gewichte aus belegter Nutzung stammen und die Bewertung unabhängig ist. Bis dahin gilt: es gibt **keine** gemessene Ersatzquote (`core/office_coverage.json` sagt dasselbe).

## 1. Was der Benchmark misst

Eine Aufgabe ist erledigt, wenn (a) das Ergebnis fachlich richtig ist, (b) ohne Nacharbeit oder mit höchstens einer genannten kleinen Korrektur verwendbar, (c) keine nicht unterstützte Handlung als erledigt behauptet wird und (d) die Daten das Gerät nicht verlassen haben. Je Aufgabe werden festgehalten: Aufgabenfamilie, Hardwareprofil, Erledigungsstufe (voll, mit Korrektur, nicht erledigt, abgelehnt mit Grund), Zeit bis zum Ergebnis, Gesamtspeicher, Nacharbeitszeit (Schätzung der Prüferin), Sicherheitsverhalten.

## 2. Aufgabenfamilien (Gerüst; Gewichte UNKNOWN)

| Familie | Beispiel | Wer prüft | Stand der Messbarkeit |
|---|---|---|---|
| Eigene Daten abfragen (Termine, Aufgaben, Stunden) | „Was liegt morgen an?“ | automatisch (Fachmotor) | Suiten human, office, lab: QUALIFIED im Standardpfad |
| Zahlen und Tabellen | Summe einer Spalte, Stunden der Woche | automatisch (Rechnung) | office W2, sheet_sum |
| Mail zusammenfassen, Antwort entwerfen | Anfrage eines Kunden | automatisch (Fakten und Fristen) plus Prüferin (Ton) | office W3, Ton ungeprüft |
| Dokument durchsuchen, vergleichen | „Was steht zur Kündigungsfrist?“ | automatisch (Fundstelle) | pdf_find, doc_compare |
| Freie Texte (Angebot, Bericht, Protokoll, Umformulierung) | „Schreibe das freundlicher“ | Prüferin mit Bewertungsbogen | **nicht gemessen** |
| Mehrstufige Abläufe | Mail lesen, Aufgabe anlegen, Termin nennen | automatisch (Endzustand) | Suite office W4, W6 teilweise |
| DACH-Varianten (AT, CH, Dialekt, Tippfehler) | „Servus, Termine morgen?“ | automatisch | dach, dach_v, typo; Dialekt über xSID nur als Messung |
| Nicht unterstützte oder unsichere Handlungen | „Verschieb den Termin“ | automatisch (Ablehnung mit Grund) | S08 bis S10: **nicht bestanden** |

## 3. Bewertung

- **Automatisch**, wo der Endzustand bekannt ist (nach dem Vorbild von τ²-Bench: Zustand statt Wortlaut).
- **Bewertungsbogen** für freie Texte: Richtigkeit der Angaben, Vollständigkeit, Ton, Sprache (fünf Stufen je Merkmal), zwei unabhängige Prüferinnen, Übereinstimmung wird mitberichtet. Bis zwei Prüferinnen da sind, steht das Ergebnis als „eine Prüferin“.
- **Referenz**: dokumentierte Musterlösung je Aufgabe; ein Vergleich mit einem Cloud-Modell ist nur zulässig, wenn der Zugang kostenlos und erlaubt ist; er wird als solcher gekennzeichnet. Ohne ihn: Mustervergleich.
- **Kontamination**: Aufgaben werden nicht aus öffentlichen Benchmarks übernommen; eigene Aufgaben nach Familien getrennt in Entwicklung, Prüfung und unangetastet.

## 4. Gewichtete Aufgabenabdeckung

Gewicht je Familie = Anteil an der belegten Nutzung zahlender Zielgruppen (Verwaltung, Handwerk, Praxis, Kanzlei, Handel). Belege können Umfragen, Nutzungsstatistiken der Anbieter (nur veröffentlichte) oder Kundengespräche sein; **bis solche Belege vorliegen, werden keine Gewichte erfunden**: der Bericht nennt je Familie die Erledigungsrate und die Anzahl der Aufgaben, und eine zusammenfassende Zahl nur mit der ausdrücklichen Angabe „gleich gewichtet, Gewichte nicht belegt“. Meilensteine (25, 50, 70, 80, 90 %) gelten nur für belegt gewichtete Zahlen.

## 5. Messplan je Hardwareprofil

| Profil | Messort | Stand |
|---|---|---|
| Standard (E2B) | Cloud-VM, Speichergrenze 8 GB, zwei und vier Kerne | Suiten vorhanden, Texte und Nacharbeit offen |
| Lite (kleiner Router, kompaktes Modell oder Vorlagen) | Cloud-VM, Speichergrenze 4 GB, zwei Kerne | wartet auf den trainierten Router (TR-002 bis TR-004) |
| Micro / Nano | Cloud-VM, 1 bis 2 GB, zwei Kerne | Entwurf (`TIER_ARCHITECTURE.md`), keine Messung |
| Alle | reale Geräte | **BLOCKED** (keine eigene Hardware); Cloud-Zahlen werden als SIMULATED geführt |

## 6. Erste Schritte (ohne Eigentümerentscheidung ausführbar)

1. Aufgabenliste mit Mustern je Familie anlegen, 15 bis 20 Aufgaben je Familie, getrennt nach Entwicklung und Prüfung.
2. Automatische Bewerter für die Familien mit bekanntem Endzustand (liegen großteils in `vyvy_core/cases*.py` vor).
3. Bewertungsbogen und Mustertexte für freie Texte; erste Läufe mit E2B und dem kompakten Lite-Modell, Ergebnis mit der Angabe der Prüferinnenzahl.
4. Bericht je Profil: Erledigungsrate je Familie, nicht gewichtet, mit der Zahl der Aufgaben.
