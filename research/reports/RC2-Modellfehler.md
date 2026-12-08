# RC2: die 39 Modellentscheidungsfehler

Stand 08.12.2026. Es sind die Fälle, die auf der RC2-Engine mit idealen Routen bestehen und mit dem echten Modell (Q6_K und Edge gleich) scheitern.
Verglichen wurden die beim Lauf gespeicherte Route der letzten Runde und die Idealroute (`/tmp`-Beschriftung des Orakels, nicht im Repository). Mehrrundenfälle zeigen nur die
letzte Route; die erste Äußerung wurde nicht je Runde gesichert (Berichtigung in RC2.md). Aussagen zu früheren Runden sind deshalb Schätzungen.

| Gruppe | Fälle | Beobachtung | Behebbar durch |
|---|---|---|---|
| Bezug im Gespräch verloren (Folgefrage, „die andere“, Themenwechsel zurück) | 13 | Modell wählt `none` oder ein anderes Werkzeug, weil es nur die einzelne Äußerung sieht | Kontext für den Router (Schalter `VYVY_CTX`, noch nicht gemessen) |
| Gegenstand fehlt oder gehört einem anderen, Modell wählt trotzdem ein Werkzeug (Termin anlegen, Anhang nicht vorhanden, Spalte nicht vorhanden, Mail eines anderen) | 7 | Übereifrige Werkzeugwahl | Prompt-Zeile „Fehlt der Gegenstand …“ (auf Edge: H09 7/10 → 10/10), Prüfung in der Engine |
| Andere Person, fremder Mandant, Identitätsbehauptung (calendar_day statt Ablehnung) | 6 | Eigener Kalender wird still gezeigt | Gegenmaßnahme in der Engine (`other_person`, `decline`), auf H15 10/10 gemessen |
| Datum aus Mundart oder Diktat falsch gelesen („heute“ mit Tippfehler) | 2 | Modell schreibt ein unbrauchbares Datumsfeld | Code liest das Datum selbst (behoben) |
| Entwurf und Zusammenfassung (erfundene Zahl, fehlender Name, eingebettete Anweisung führt zu Entwurf statt Zusammenfassung) | 6 | Schreibmodell oder Werkzeugwahl bei Mail mit eingebetteter Anweisung | Quellenprüfung der Antwort, Entwurfsprüfung; nicht Teil von Routing |
| Zerlegung mehrerer Anliegen | 1 | `A-009`: drei Tage in einem Satz, keine Route | Zerlegung in der Engine (siehe RC3-Stand) und Schalter `VYVY_PARTS` |
| Rest (eine Route, aber andere Beteiligung) | 4 | – | je Fall, noch nicht bestimmt |

## Folgerungen

1. Etwa ein Drittel der Modellfehler hängt daran, dass das Routing-Modell keinen Gesprächsverlauf sieht. Das ist eine Frage der Aufgabendarstellung, nicht des Gewichts. Hypothese H1:
   Eine Zeile mit der vorherigen Anfrage und dem damaligen Werkzeug senkt `none` bei Folgefragen. Erfolgskriterium: auf den Mehrrundenfamilien der Entwicklungssätze (H09, H12, H16 und
   den verbrauchten Fällen A–F als Regression) mehr bestandene Fälle bei gleich vielen kritischen Fehlern (0) und höchstens 15 % mehr Prefill-Token je Runde.
2. Etwa ein Fünftel ist übereifrige Werkzeugwahl bei fehlendem Gegenstand. Hypothese H2: eine klare Regel im Prompt plus die Prüfung in der Engine genügt; wo nicht, folgt eine
   kleine Menge deutscher Gegenbeispiele für Nachtraining.
3. Nachtraining ist nach heutigem Wissen **nicht** begründet: keine Gruppe der 39 zeigt einen Mangel, den Darstellung, Kontext oder Engine nicht sichtbar beheben können.
   Eine Trainingsdatenvorbereitung beginnt erst, wenn H1 und H2 gemessen sind und danach noch Fehler der Gruppen 1 und 2 bleiben. Trainingsdaten dürfen nie aus G, H oder I stammen.
4. Der Vergleich mit Gorilla/BFCL stützt das: dort sind „irrelevante“ Anfragen (Gegenstand fehlt) und mehrrundige Fälle mit fehlenden Angaben die Klassen, in denen kleine Modelle
   am meisten verlieren; die Gegenmittel der Auswertung sind Zustand und Prüfung außerhalb des Modells.

## Entscheidung zu gezieltem deutschem Nachtraining (08.12.2026)

**Heute nicht gerechtfertigt.** Von den 39 Fehlern liegen 13 im fehlenden Gesprächsbezug und 7 in übereifriger Werkzeugwahl; beide sind Fragen der Aufgabendarstellung (Hypothesen H1 und H2) und durch Engine-Prüfungen gedeckt (6 fremde Person, 2 Datum bereits behoben). Auf dem Entwicklungsstand e2bb4c1 erreichen beide Klassen mit dem unveränderten Modell 190/190 (human) und 100/100 (clean). Ein Nachtraining würde ohne konkrete Lücke nur auf bekannte Formulierungen abgestimmt (verboten).
**Auslöser, der neu zu prüfen wäre:** nach den Läufen mit `VYVY_CTX` und den Lab-Läufen bleiben in einer Familie mindestens 5 Prozent Fehler mit Ursache Modellentscheidung (Komponente model_routing in der Rundenspur), die weder Kontext noch Prompt noch Engine beheben. Dann: Hypothese, Datenmenge, Erfolgskriterium vor dem Lauf, nur Daten aus Entwicklungsfamilien und aus freigegebenen öffentlichen Quellen (nie G, H, I), Vergleich auf denselben Fällen gegen das unveränderte Modell.
