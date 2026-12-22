> **ÜBERHOLT (19.12.2026, Abend).** Diese Vorlage rahmt Edge auf dem Windows-PC des Eigentümers und das 30-t/s-CPU-Kriterium; beides ist durch Cloud-v1 (`core/release_readiness_cloud_v1.json`) und den Entscheid „hostingneutral, 0 EUR“ ersetzt. Die Zahlen unten bleiben als Vergleichsbasis (E2B-Baseline) gültig; die Entscheidungen in Abschnitt 5 stehen nicht mehr an.

# Entscheidungsvorlage 01.01.2027 (eine Seite)

Stand: 19.12.2026, Code fa82f60a. Kennzeichnung je Aussage: **[G]** gemessen, **[R]** rechnerisch abgeleitet, **[E]** Einschätzung. Cloud-Läufer, keine Zielhardware, kein Windows-Nachweis, keine unabhängige Abnahme.

## 1. Was die Entscheidung klären soll
Welches der zwei Profile ist für den eigenen Windows-Gebrauch und für das Büro der erste Einsatz, und welche registrierten Modelle werden dafür auf derselben Suite verglichen. Kein neues Modell, keine neue Quantisierung, kein Training (Option A).

## 2. Edge (Gemma 4 E2B q40-ple-q3, eingefroren) – schmaler lokaler Aufgabenhelfer
- Leistung auf den Entwicklungssätzen, Produktweg S, ein Lauf (Antworten sind bei gleicher Eingabe byte-gleich) **[G]**: Paare 18/28, ganze Paare 7/14, Gespräche 20/24, Kontrast 21/24, Auswahl 13/18, Varianten 15/23, ungesehene Varianten2 16/23.
- Je Klasse (A1) **[G]**: Übersetzung 100 %, Dokumentenverständnis 100 %, Texterstellung 83 %, Berechnungen 81 %, Zusammenfassung 80 %, lokale Informationssuche 79 %, Gesprächskorrekturen 86 %, Textüberarbeitung 69 %, mehrstufige Büroabläufe 55 %; externe Recherche nicht gemessen.
- Per Software erreicht: Rechnen, Prozent, Datum, Steuersatz einmal, geschützte Beträge, Arbeitstag, Umschreibung mit Satzprüfung (Paar 08 jetzt bestanden) **[G]**.
- Harte Modellgrenze: auch mit richtiger Absicht, Quelle und Fakten (D0) scheitern 13A, 14B, 05B, c8c **[G]**; Antworten bleiben in diesen Aufgaben vom Modell abhängig.
- Speicher 3816 von 4000 MB, Reserve 184 MB **[G]** (Lauf 49672025267); Decode 13,9 t/s im Median auf der 2-Kern-VM **[G]**; Obergrenze nach Speicherbandbreite 29,5 t/s (100 %), 20,7 t/s (70 %) bei 41,6 GB/s **[R]**. Die 30 t/s sind auf einem i5-8500 damit knapp bis nicht erreichbar **[E]**.

## 3. Professional (Büro, Ersatz für private KI-Dienste) – Kandidaten auf derselben Suite
| | E2B (Basis) | E4B (Professional-Hauptweg) | Qwen3.5-4B (Rückfall) |
|---|---|---|---|
| Datei | 2,43 GB **[G]** | 4,05 GB **[G]** | 3,53 GB (Q6_K) **[G]** |
| Speicher | 3816/4000 MB **[G]** | 6972/8000 MB **[G]** | nicht gemessen |
| Decode (2-Kern-VM) | 13,9 t/s **[G]** | 10,6 t/s **[G]** | nicht gemessen |
| Qualität auf der Suite | oben **[G]** | nicht auf diesem Stand gemessen | nicht gemessen |

Der Vergleich ist ein Lauf je Modell mit derselben Suite (Paare, Gespräche, Kontrast, Auswahl, Varianten, Varianten2) und derselben Software. Ergebnis erst nach dem Lauf; bis dahin gilt keine Aussage zur Überlegenheit. Das Ladeproblem des Qwen3.5-4B (Roadmap) ist in dieser Session nicht belegt: UNBELEGT.

## 4. GPU und iGPU für Professional ab Januar
- Eine iGPU teilt Arbeitsspeicher und Bandbreite mit der CPU; der Decode-Gewinn ist deshalb klein, der Speicherbedarf bleibt **[R]**. Eine Entlastung der CPU ist möglich, ein Sprung Richtung 30 t/s auf E4B nicht **[E]**.
- 30 t/s und mehr auf E4B brauchen eine eigene Grafikkarte oder einen Server **[R]** (E4B 4,05 GB je Token gelesen; ab etwa 120 GB/s Bandbreite 30 t/s möglich).
- Im Repository gibt es keine GPU-Messung **[G]**. Das Windows-Messskript meldet Grafikkarte und Tempo; erst daraus entsteht eine Aussage. GPU zählt nie für das Kriterium 30 t/s auf der CPU-Zielhardware.

## 5. Entscheidungen für den 01.01.2027
1. **Persönlicher Gebrauch**: Edge auf dem Windows-PC des Eigentümers, mit dem Messergebnis dieses PCs (Skript „Vyvy messen.bat“). Empfehlung: ja, wenn die Messung Speicher und Tempo bestätigt.
2. **Professional**: E4B gegen Qwen3.5-4B auf derselben Suite messen; Empfehlung: ein Lauf je Modell, danach entscheiden.
3. **Hardware**: Ist die Professional-Zielhardware eine CPU-Maschine (Ziel 30 t/s fraglich) oder eine mit Grafikkarte? Eigentümerentscheid.

## 6. Nicht Teil dieser Entscheidung
Kategorie B bleibt eingefroren (kein E2B-Prompt-Workaround, kein Training, kein Adapter). Freigabe, STABLE, Rechtsprüfung und Abnahme liegen beim Eigentümer und beim Auditor; die RC-Entscheidung steht auf GESPERRT (`research/reports/RC_ENTSCHEIDUNG.md`, 0 von 17 Kriterien VERIFIED).
