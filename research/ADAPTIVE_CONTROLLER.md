# Adaptive Pfadwahl, Teilerledigung und Zielvertrag (Stand 12.12.2026)

**Rahmen:** Modell-Freeze gilt (Edge E2B, Professional E4B, Rückfall Qwen3.5-4B). Keine Cloud-Inferenz beim Endanwender, kein zweites großes Modell im Speicher, keine ungeprüfte Eskalation. Alle Zahlen: Cloud-Messungen auf GitHub-Runnern (x86-64), ein Durchlauf je Modell, nicht auf Zielhardware.

## 1. Pfadwahl (`vyvy_core/path_choice.py`, Prototyp, nicht verdrahtet)
Eine reine Funktion der Wörter der Anfrage, der Maschine und der Qualifikation. Ergebnis: Pfad plus Gründe (lesbar, testbar). Reihenfolge: Zweckgrenze, bisheriger Pfad (Referenz und Rückfall), Zyklus nur bei Bedingung im Ziel **und** Schalter **und** Qualifikation **und** genug Speicher **und** kein zweites großes Modell. Der Zyklus ist in den Daten **nicht** qualifiziert (`QUALIFIED["cycle"] = False`); der Eigentümer setzt das nach den Freigabegates.

## 2. Modellwahl E2B gegen E4B (E-103)
Gepaart je Aufgabe: dev 64 Aufgaben, beide 57, nur E2B 5, nur E4B 2, Obergrenze 64; accept2 (verbraucht) 24 Aufgaben, beide 15, nur E2B 4, nur E4B 3, keines 2, Obergrenze 22. Eine Auswahl nach Laufzeitsignalen erreicht bei E2B zuerst keinen Gewinn (die Fehler von E2B enden still mit Status done). E4B zuerst mit E2B als Rückfall erreicht dev 64/64, rechnet aber 13 von 64 Aufgaben zweimal mit zwei großen Modellen nacheinander. **Entscheidung:** keine Auswahl zwischen den Modellen; die Qualitätsfrage E2B gegen E4B bleibt mit dem eingefrorenen Professional-Artefakt zu messen (nur die Upstream-Datei wurde verglichen).

## 3. Teilerledigung (`agent_loop.classify`, umgesetzt)
COMPLETED, PARTIAL, REPLAN, CLARIFY, UNSUPPORTED, BLOCKED aus dem, was der Code tat. Ein `run` kann Schritte **und** eine Rückfrage zu einem fehlenden Teil tragen: die unabhängigen Teile laufen, die Rückfrage geht an die Person (PARTIAL). Keine Erledigtmeldung bei offenen Teilen; Aktionen bleiben Vorschläge. Gemessen ist nur die Klassifikation mit Attrappenplanern; die Wirkung auf E2B und E4B (E4B fragte bei unsupported_mixed nach) ist **noch nicht gemessen**.

## 4. Zielvertrag (Task Contract), Entwurf ohne Messung
Struktur, die der Agent aus dem Ziel erzeugen könnte: erforderliche und optionale Teilziele, bedingte Aktionen, verbotene Aktionen, Abhängigkeiten, Erfolgskriterien, fehlende Voraussetzungen. **Nicht gebaut.** Begründung: Der Plan enthält die Bedingungen bereits (`branch`), der Code prüft sie am Ergebnis; ein zusätzlicher Modellaufruf für einen Vertrag, den dasselbe Modell schreibt, wäre kein unabhängiger Nachweis der Nutzerabsicht (Direktive) und kostet eine Latenz von rund 5 bis 14 s je Aufruf (gemessen: 4 bis 47 s je Aufgabe bei 1 bis 4 Modellaufrufen, E-099). Ein Nutzen wäre nur durch einen Vergleich Plan gegen Vertrag mit und ohne zusätzlichen Aufruf zu belegen; dafür fehlen neue, ungelesene Aufgabenfamilien. Eine **ohne Modell** prüfbare Teilmenge existiert schon: Bedingungswort im Ziel gegen Verzweigung im Plan (`branch` wird bei fehlendem Wort verworfen), Rückverweise, Operatoren, Zahl.

## 5. Offen
Reparaturversuch bei erkanntem Planfehler (höchstens einer), Constrained Decoding in der gepinnten LiteRT-LM-Version prüfen, neue zurückgehaltene Familien (mit Property-Based Testing), Zielhardware.
