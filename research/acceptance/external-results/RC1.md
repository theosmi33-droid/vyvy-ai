# Externe Abnahme RC1 (Manifest-Commit 49482cd): Lauf abgebrochen, kein Ergebnis

Extern erzeugte KI-Testfälle (108 Fälle, 151 Runden, drei Autoren-Agenten); Unabhängigkeit nicht vollständig nachgewiesen; keine menschliche und keine vollständig unabhängige Produktabnahme.

| Klasse | Lauf | Ausgang |
|---|---|---|
| Professional (Q6_K) | 47952128359 | fehlgeschlagen nach dem Start der Fälle, **kein Ergebnis** |
| Edge (Q4_K_M mixed) | 47952134293 | fehlgeschlagen, **kein Ergebnis** |

**Ursache (Werkzeug, Engine):** `tasks_overdue` verglich die Frist `None` mit einem Text (`TypeError: '<' not supported between instances of 'NoneType' and 'str'`). Aufgaben ohne Frist (`due: null`) gibt es in den Daten der Autoren und im Aufgabenmodell der Partneranwendung. Der Fallläufer fing die Ausnahme nicht, der ganze Lauf endete ohne eine Ergebnisdatei; Fälle vor dem Absturz gingen verloren. **Es wurde kein Fall bewertet, kein erwartetes Ergebnis angesehen.**
**Folgen:** RC1 wird nicht erneut gefahren (die Konfiguration ist unverändert eingefroren und hat kein Ergebnis geliefert; das ist der Befund). Behoben in RC2: (1) Werkzeuge vertragen fehlende Felder (Aufgabe ohne Frist ist nie überfällig, Zeiteintrag ohne Stunden zählt nicht); (2) der Router fängt unerwartete Ausnahmen eines Werkzeugs und antwortet „Die Daten konnten nicht gelesen werden, es wurde nichts ausgeführt“ (Fehlerklasse `tool_error` im Audit); (3) der Fallläufer wertet eine Ausnahme als fehlgeschlagenen Fall und läuft weiter. Eine Absturzprobe über alle Datenformen der Autoren (nur Ausnahmen, ohne die erwarteten Ergebnisse) fand keinen weiteren Absturz.
**Offenlegung zur Unabhängigkeit:** Die einzige Information aus diesem Lauf ist die Datenform „Aufgabe ohne Frist“ und der Absturz. RC2 wird auf denselben 108 Fällen genau einmal gefahren; die Fälle und ihre Soll-Ergebnisse sind unverändert (Hashes im Manifest von RC1 und RC2).
