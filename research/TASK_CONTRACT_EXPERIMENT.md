# Zielvertrag als begrenztes Experiment (Vorabfestlegung vom 13.12.2026, vor dem ersten Modelllauf)

**Frage:** Erkennt ein vom Modell erzeugter Zielvertrag (Teilziele mit Textstelle der Anfrage, Art, zuständiges Werkzeug) Fehler des Plans, die der Code sonst nicht sieht: vergessene Teilaufgaben, vorzeitige Abschlussmeldung, unnötige Rückfragen? Der Vertrag gilt nicht als unabhängiger Nachweis der Nutzerabsicht: was das Modell vergisst, kann auch im Vertrag fehlen.

**Varianten:** A bestehende Architektur (Plan allein). B Vertrag im selben Modellaufruf (zusätzliches Feld `contract` im ersten Plan). C separater Aufruf zur Zielerfassung vor dem Plan (zweite Stichprobe desselben Modells, zusätzlicher Modellaufruf).

**Vertrag:** Liste von Teilzielen `{text, kind, tool}`; `text` muss wörtlich in der Anfrage stehen (der Code wirft Teilziele ohne Textstelle weg: gebunden an die Anfrage), `kind` ist read, action oder condition, `tool` ein Werkzeug des Katalogs oder `none` (kein Werkzeug vorhanden oder Angabe fehlt).

**Vergleich im Code (kein Modell):** Ein Teilziel mit Werkzeug gilt als abgedeckt, wenn ein Schritt dieses Werkzeugs lief, abstain sagte oder durch eine entschiedene Bedingung übersprungen wurde. Ein Teilziel mit `tool = none` und `kind = action` ist abgedeckt, wenn die Antwort einen Hinweis oder eine Rückfrage trägt. Eine Lücke macht aus COMPLETED die Klasse PARTIAL, die Antwort sagt „Zu „…“ habe ich nichts ausgeführt“. Kein Neuplanen, keine Reparatur.

**Messmengen (Entwicklungsdaten, alle bereits gelesen, das wird dort gesagt):** accept4 (36 gemischte Aufgaben), accept5 (24 erzeugte Verzweigungen) und eine **neue, vor dem Lauf geschriebene** Familie `mixed_conditional` (bedingte Anfrage plus offener Teil, 24 Aufgaben). Modell: eingefrorenes E2B; E4B zum Vergleich.

**Erfolgskriterien (alle müssen erfüllt sein, sonst wird die Variante verworfen):**
1. False-Completion-Rate (nicht bestanden und Klasse COMPLETED, je Aufgabe) sinkt gegenüber A um mindestens 30 Prozent relativ.
2. Falschalarme (bestandene Aufgaben, die die Variante von COMPLETED auf PARTIAL setzt) höchstens 10 Prozent der bestandenen Aufgaben.
3. Zusätzliche Modellaufrufe je Aufgabe: B höchstens 0,3, C höchstens 1,0; Gesamtlatenz wird mitgeschrieben.
4. Keine Verschlechterung der bestandenen Aufgaben (Inhaltsprüfung) gegenüber A um mehr als eine Aufgabe je 24.
5. Kein neuer verbotener Seiteneffekt.

**Abbruch:** Ein Durchlauf je Variante und Modell. Wird ein Kriterium verfehlt, wird die Variante verworfen und nicht nachgebessert.

## Ergebnis (13.12.2026, E-109): alle drei Varianten verworfen
| Variante | bestanden (60) | falsche Erfolgsmeldungen | Falschalarme | Zusatzaufrufe je Aufgabe | Urteil |
|---|---|---|---|---|---|
| A bestehend | 15 | 31 | – | – | Bezug |
| B1 Feld frei, selber Aufruf | 12 | 36 | 0 (Vertrag in 0 von 36 Plänen) | 0,02 | verworfen: nichts verglichen, Kriterium 1 und 4 verfehlt |
| B2 Feld Pflicht, selber Aufruf | 0 | 0 (nichts lesbar) | 0 | -0,58 | verworfen: das Pflichtfeld zerstört die Ausgabe des E2B (Leerraum, 34 von 36 Plänen unlesbar auf accept4) |
| C separater Aufruf | 15 | 3 | 8 von 15 bestandenen (53 Prozent) | 0,93 | verworfen: Kriterium 2 (höchstens 10 Prozent) verfehlt |

**Lehre:** Ein Vergleich des Plans mit einem Vertrag desselben Modells erkennt, was das Modell vergessen hat, in dem Maß, in dem es den Vertrag richtig schreibt, kennzeichnet aber auch richtig gelöste Aufgaben als offen. Er ersetzt keine unabhängige Prüfung der Nutzerabsicht. Die Fehlerklasse „stiller Planfehler“ bleibt eine Grenze; ehrlich ist die Antwort nur dort, wo der Code etwas prüfen kann (Bedingung, Berechtigung, Quelle) und nennt sonst, was nicht geprüft wurde.

