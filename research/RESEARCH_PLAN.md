# Forschungsplan bis zum internen Release Candidate (Stand 15.12.2026)

Grundlage: Eigentümerentscheid 15.12.2026 (Produkt vor Forschung, Modelle und Betriebsprofile eingefroren, keine Experimente ohne Produktnutzen, kein Training, keine Kosten). Jede Zeile unten schließt eine **Lücke im Freigaberegister** (`core/release_readiness.json`, Nummer des Punktes in Klammern) oder sie steht nicht im Plan. Der Forschungsregler `stop` in `research/control.json` bleibt unverändert (`true`); keine der Aufgaben unten braucht ihn, weil alle als GitHub-Arbeitsabläufe der Produktspur laufen (Büro-Auswertung, Produktprüfung), die der Regler nicht anhält.

## 1. Warteschlange des Forschungsreglers: Vorschlag zur Streichung (nichts geändert)

`research/queue.json` hat 97 Aufgaben; 59 sind erledigt, **38 stehen offen** (19 wartend, 14 gesperrt, 5 Wiederholung). Keine davon gehört zur eingefrorenen Gemma-Linie. **Ausgemustert am 15.12.2026 (Eigentümerentscheid): 37 der 38 Aufgaben** tragen in `research/queue.json` jetzt das Feld `disabled` mit Datum und Gruppe (der Regler startet sie nicht mehr). Aufgaben, Ergebnisse und Nachweise bleiben erhalten; der Regler `stop` bleibt `true`.

| Gruppe | Aufgaben | Grund | Vorschlag |
|---|---|---|---|
| A. MicroMoE und Qwen2.5-Linie | 24: T-205, T-306, T-333 bis T-338, T-345 bis T-347, T-355, T-360 bis T-364, T-410, T-411 (wartend); T-301, T-332 (gesperrt); T-302, T-202, T-203 (Wiederholung) | am 07.12.2026 per Eigentümerauftrag archiviert; hängen an T-301/T-360, die nicht laufen; Qwen2.5 ist nicht Produktbasis | streichen |
| B. Architektur in der alten Laufzeit nicht lesbar | 4: T-101 für Ministral, Qwen3.5-0.8B, SmolLM3, Apertus | am 04.12.2026 gemessen: nicht in llama-cpp-python 0.3.16; Ersatzläufe T-103 liefen | streichen |
| C. BitNet | 2: T-101-bitnet-2b, T-103-bitnet-2b-next | die Datei braucht bitnet.cpp-Kerne (T-322, T-328); Wiederholung ändert nichts | streichen |
| D. Erstläufe, später ersetzt | 6: T-340 bis T-343 (pypdf fehlte, behoben, neu als T-35x), T-382, T-383 (Entwurfsmodell, neu als T-384, T-385) | durch erledigte Nachfolger ersetzt | streichen |
| E. Bonsai | 1: T-431-bonsai2-4b-q2-0 (viermal gescheitert) | ternäres Fremdmodell ohne Bezug zur Produktlinie | streichen |
| F. Selbsttest des Reglers | 1: T-112-selftest-fail | prüft den Regler selbst | belassen |

## 2. Priorisierter Plan

Reihenfolge nach dem kritischen Pfad zum Release Candidate (31.12.2026). Ressource ist immer ein freier öffentlicher GitHub-Läufer (4 Kerne, 16 GB), außer wo anders vermerkt; Kaggle und Colab bringen für diese Aufgaben keinen Vorteil (CPU-Messungen, kein Training, GPU nicht nötig) und bleiben als Ausweichort für Speicher über 16 GB benannt.

| # | Hypothese | Schließt | Erfolgskriterium (vorab) | Ressourcen | Abbruch |
|---|---|---|---|---|---|
| 1 | Der Nachbau der eingefrorenen Dateien ergibt in jedem Lauf dieselben Bytes (feste Pakete, Zwischenprüfsumme) | 10, 9 | Prüfsumme des Profils erreicht, Edge und Professional, zweimal an getrennten Läufen | Edge 5 bis 10 min, Professional etwa 15 bis 25 min je Lauf | Abweichung nach festen Paketständen: Ursache an der BF16-Zwischenprüfsumme bestimmen, kein dritter Blindversuch |
| 2 | Edge und Professional halten das Qualitätstor (KLD, gleiches Top-Token, Bits je Zeichen) bei vielen Fenstern auf deutschem Text | 1, 2 | Tor wie im Profil (`safe` oder `usable`) mit mindestens 40 Fenstern zu 512 Token statt 3 bis 4; Konfidenzbreite mitgeführt | vyvy-quantize-Messteil, Professional-Referenz 16 GB (hat bei E-084 gereicht) | Läufer ohne Speicher: Kaggle-CPU-Sitzung (30 GB), dann gleiche Methode |
| 3 | Österreich- und Schweiz-Fälle (Zahlenformate, Steuerkennungen, Rechnungen, Terminologie) erreichen mit beiden Modellen die Büroqualität | 14 | neue Suite mit frischen Seeds: mindestens 98 %, 0 kritisch, E2B und E4B; Fehlfälle erst als Ursache (Daten, Regel, Modell) bestimmt, nie fallbezogen korrigiert | Produktprüfung (`product-check.yml`, Eingabe `suites`), je Lauf 60 bis 120 min plus Nachbau | unter 95 %: Ursachenanalyse statt Wiederholung |
| 4 | Der Gesamtstack (Server, Engine, Hilfsdienste OCR, Einbettung, Audio, Vision) bleibt unter 4000 MB (Edge) und 8000 MB (Professional) | 4 | PSS-Spitze des gleichzeitigen Stacks unter der Grenze, Swap 0 | Produktprüfung mit Kernelgruppe und `MemoryMax`, ein Lauf je Klasse (nie zwei Messungen auf demselben Läufer) | Spitze über der Grenze: Hilfsdienste nacheinander statt gleichzeitig ist eine Produktentscheidung, kein Messfehler |
| 5 | Zwei Stunden Dauerlast mit parallelen Büroprozessen ändern Tempo und Speicher nicht | 5, 8 | Tempoabfall unter 10 %, Speicherwachstum unter 50 MB, kein Absturz, Swap 0 | ein Lauf je Klasse bis 5 h (Grenze 6 h je Job) | Drift: Leck in der Laufzeit oder im Cache untersuchen |
| 6 | Windows-Schutz (Job-Objekt) und Hardwareerkennung funktionieren auf windows-latest | 13, 6 | Arbeitsmenge und Spitze des Job-Objekts im Echtlauf, Erkennung stimmt | `product-real-platforms.yml` (jetzt mit Nachbau, bis 4 h) | Windows-Nachbau weicht ab: Ergebnis dokumentieren, Dateiweg ändern |
| 7 | Auf realer Büro-Hardware erreichen beide Klassen 30 Tokens je Sekunde und halten den Speicher | 3, 6, 13 | Bericht von `tools/office_acceptance.py` je Gerät, alle Schritte bestanden | **Geräte des Eigentümers** (siehe `research/HARDWARE_TESTPLAN.md`) | – (offene Validierung) |

Nicht im Plan, weil ohne Produktnutzen oder ohne Freigabe: neue Modelle, Training, LoRA, MicroMoE, neue Router, weitere LiteRT-Versuche (E-131 abgeschlossen), neue Engines, alles Kostenpflichtige.

Pflege: nach jedem Ergebnis wird die Zeile mit Lauf-Kennung und Zahl aktualisiert; der Plan wird nicht um Experimente ohne Lücke im Register erweitert.
