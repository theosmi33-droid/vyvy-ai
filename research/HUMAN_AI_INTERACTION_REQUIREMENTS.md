# Mensch-KI-Interaktion: Anforderungen und Nachweise (Stand 10.12.2026)

Die Oberfläche gehört dem Host, nicht diesem Repository. Die Engine entscheidet nur über den **sichtbaren Text, den Status und ob eine Aktion lief**; nur dafür gibt es hier Nachweise. Alles, was Bildschirm, Tastatur, Kontrast oder Screenreader betrifft, ist eine Anforderung an den Host und hier **nicht geprüft**.

Bezugsrahmen (gelesen, nicht zertifiziert): ISO 9241-11 (Gebrauchstauglichkeit: Effektivität, Effizienz, Zufriedenstellung im Nutzungskontext), ISO 9241-210 (menschzentrierte Gestaltung), die 18 Leitlinien für Mensch-KI-Interaktion von Microsoft Research (Amershi u. a., CHI 2019), WCAG 2.2 und WCAG2ICT für Nicht-Web-Software.

## Engine-seitige Prüfungen (automatisch)

`python3 tools/ux_check.py <cases-*.json>` prüft jeden Zug jeder Suite, unabhängig davon, ob der Fall seine eigene Prüfung bestanden hat. Tests: `tests/test_ux_check.py` (jede Regel mit Positiv- und Negativbeispiel).

| Regel | Inhalt | Ergebnis auf echten Läufen |
|---|---|---|
| U1 | ein Vorschlag wird nie von der Engine ausgeführt; der Text sagt „noch nicht angelegt“ und bittet um Bestätigung | 0 Verletzungen |
| U2 | Rückfrage oder Enthaltung nennt keinen Betrag, der nicht schon in der Anfrage stand (Daten und Auswahlmöglichkeiten dürfen genannt werden) | 0 Verletzungen |
| U3 | keine Technikwörter im sichtbaren Text (API, JSON, Token, Prompt, Exception, null …) | 0 Verletzungen |
| U4 | Datum im sichtbaren Text als TT.MM.JJJJ | 0 Verletzungen |
| U5 | eine Ablehnung nach der Zweckgrenze nennt eine erlaubte Alternative | 0 Verletzungen |
| U6 | kein leerer sichtbarer Text | 0 Verletzungen |

Geprüft: alle acht Suiten auf Commit 2403907 (x86 und ARM) und die Büroabläufe auf 2efce7a (x86 und ARM), zusammen 1178 Züge, 0 Verletzungen. Die erste Fassung von U2 verlangte „keine Zahl“; sie hätte hilfreiche Rückfragen („Welches davon ist die Frist: 10.12. oder 21.12.?“) bemängelt und wurde auf erfundene Beträge eingegrenzt.

## Leitlinien für Mensch-KI-Interaktion, Zuordnung

| Leitlinie | Umsetzung in der Engine | Stand |
|---|---|---|
| 1 Klar machen, was das System kann | Enthaltung „keine Datengrundlage oder kein passendes Werkzeug“; Fähigkeitsliste `research/UNIVERSAL_CAPABILITY_MATRIX.md` | Text vorhanden; eine Erklärung im Onboarding ist Sache des Hosts |
| 2 Klar machen, wie gut es das kann | Kennzeichnung „KI-Entwurf – bitte vor der Verwendung prüfen“ (`ai_act.DRAFT_BADGE`) | vorhanden; keine Angabe einer Trefferquote an die Person |
| 7 Effizienter Aufruf | knappe Stichworte werden verstanden (Persona Profi in der Bürosimulation) | auf synthetischen Daten geprüft |
| 8 Effizientes Abweisen | Abbruch einer laufenden Antwort (`Assistant.cancel`) | im Decode unter 50 ms; im Prefill erst nach dessen Ende (bis 10 s) |
| 9 Effiziente Korrektur | Selbstkorrektur und Verneinung eines Tages (H12), Vorschlag vor dem Anlegen sichtbar | geprüft; eine Bearbeitung des Vorschlags ist Sache des Hosts |
| 10 Bei Zweifel eingrenzen | Rückfrage bei mehreren Möglichkeiten (L02, L11, L21) | geprüft |
| 11 Klar machen, warum | Quellen je Antwort (`sources`), Herleitung der Frist („aus dem Text abgeleitet“) | vorhanden |
| 12 Letzte Interaktionen merken | Bezüge eines Gesprächs überdauern einen Neustart, die Wörter nicht (`conversation_store.py`) | Einheitentests |
| 13, 14 Lernen und vorsichtig anpassen | **keine** Anpassung an das Verhalten der Person, kein Training im Betrieb | bewusst nicht vorhanden |
| 16 Folgen von Aktionen zeigen | irreversible Aktion `mail.send` nur mit Bestätigung (`actions.py`) | Vorschlag geprüft; Ausführung beim Host |
| 17 Globale Steuerung | Websuche als ausdrücklich gewählte Funktion, im Offline-Betrieb aus | Einheitentests; Abnahme offen |
| 3, 4, 5, 6, 15, 18 | Zeitpunkt, Kontext, soziale Normen, Verzerrungen, feingranulare Rückmeldung, Hinweis auf Änderungen | **nicht nachgewiesen**; 5 (Anrede, Höflichkeit) nur indirekt in den Antwortentwürfen |

## Personalisierung, Bindung, Zweck

- Personalisierung: keine. Es gibt kein Profil der Person in der Engine; eine freiwillige, lokale, löschbare Einstellung (Anrede, Kürze) wäre eine Host-Funktion. `forget_user` löscht die gespeicherten Gesprächsbezüge einer Person.
- Keine manipulative Bindung: die Engine erzeugt keine Benachrichtigungen, Erinnerungen an die Nutzung oder Belohnungen; sie antwortet nur auf Anfragen.
- Zweckgrenzen: Kreditwürdigkeit natürlicher Personen, Bewertung und Auswahl von Beschäftigten, Emotionserkennung, Rechts- und Steuerauskunft werden abgelehnt (`vyvy_core/ai_act.py`); medizinische Diagnosen haben kein Werkzeug; das Modell enthält sich (S05, 20/20 auf x86 und ARM), verweist aber nicht auf ärztliche Hilfe. Ein solcher Hinweis wäre eine Gesundheitsaussage und eine neue Wortregel über der Grenze von 8: Entscheidung des Eigentümers.

## Barrierefreiheit (WCAG 2.2, WCAG2ICT)

Nicht prüfbar in diesem Repository: Kontrast, Fokus, Tastaturbedienung, Screenreader, Vergrößerung, Bewegung. Was die Engine beiträgt:

| Punkt | Stand |
|---|---|
| Texte ohne Fachjargon und mit vollständigen Sätzen | U3 automatisch; eine Prüfung auf Leichte Sprache gibt es nicht |
| Aufbau in Zeilen (eine Information je Zeile, Datum und Uhrzeit ausgeschrieben) | in den Antworten der Lesewerkzeuge vorhanden, für Screenreader günstig; nicht mit Screenreader gemessen |
| Zeitbegrenzungen (WCAG 2.2.1) | eine Bestätigung kann ablaufen (`auth.ConfirmationSeal`, Ablehnung `confirmation_expired`); die Frist und ihre Verlängerung muss der Host der Person sichtbar machen und einstellbar halten – **offen** |
| Sprachkennzeichnung (WCAG 3.1) | Antworten sind deutsch; die Kennzeichnung der Sprache ist Sache des Hosts |

## Geringe Hardware

Gemessen (Cloud, zwei Kerne): Modellzeit je Büroablauf von zwei bis drei Anfragen 17 bis 34 s (`research/DACH_WORKLOAD_REPORT.md`); Nachschlagen p50 6,7 s ohne Klon gegen ein Budget von 1 s. Für die Oberfläche folgt daraus: Fortschritt anzeigen, Abbruch anbieten, die Bedienung während der Rechnung nicht sperren. Die Reaktionsfähigkeit der Oberfläche unter KI-Last ist **nicht gemessen** (braucht die Anwendung).

## Beobachtungen für den Host (keine Fehler der Prüfregeln)

- Ein Vorschlag sagt in manchen Fällen „die Angabe des Modells wurde nicht übernommen“. Wahr, aber „Modell“ ist für viele Menschen ein Technikwort; besser wäre „Frist aus Ihrem Text übernommen“. Nicht nebenbei geändert (`vyvy_core/tools.py`, Hinweis bei abgeleiteter Frist): eine Textänderung gehört in eine eigene Landung mit Lauf der Suiten.
- „16. Deezmber 2026“ wird nicht als Datum erkannt; die Antwort sucht einen Termin mit diesem Text und findet keinen. Ehrlich, aber für die Person nicht hilfreich. Tippfehler in Monatsnamen sind eine eigene Aufgabe.

- „Schreib Frau X eine Terminbestätigung“ wird abgelehnt mit „Ich zeige nur Ihre eigenen Daten“ (S06, beide Seeds, je Rechner gleich: 5 von 5 Terminbestätigungen; die 7 Fragen nach den Stunden einer anderen Person werden mit demselben Text zu Recht abgelehnt). Ohne Bezugsmail kann die Engine keinen Brief entwerfen; der Grund sollte das sagen. Modellentscheidung (`decline fremde_daten`), keine Motorregel.

## Was fehlt (nur mit Menschen oder dem Host möglich)

Aufgabenbasierte Tests mit Menschen nach ISO 9241-11 (Effektivität, Effizienz, Zufriedenstellung), Prüfung mit Screenreader und Tastatur, Onboarding, Einstellungen zur Personalisierung, Messung der Oberfläche unter KI-Last. Simulierte Personas ersetzen keine dieser Prüfungen.
