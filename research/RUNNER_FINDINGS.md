# Befunde zu Läufern und zum Nachbau der eingefrorenen Dateien (Stand 15.12.2026)

Nur Gemessenes und Belegtes steht als Befund; Vermutungen sind als solche gekennzeichnet.

## 1. Lauf 49501710148: Verbindung des Läufers verloren

- **Befund (belegt):** Der Edge-Nachbau (Schritt „Frozen model file“, `gguf-analysis.yml`) begann um 08:52:49 UTC und endete um 09:45:33 UTC mit `failure`. Das Protokoll des Auftrags ist nicht mehr abrufbar („log not found“). Die Fehlermeldung von GitHub lautet sinngemäß: der gehostete Läufer hat die Verbindung zum Server verloren. Die unabhängige Prüfung der Laufseite im Browser durch den Eigentümer bestätigt diese Meldung.
- **Was nicht belegt ist:** Eine Ursache. Arbeitsspeicher, Prozessor, Festplatte und Netzwerk sind als Ursache **weder belegt noch ausgeschlossen**. Gegen eine feste Eigenschaft der Eingaben spricht nur, dass derselbe Schritt mit denselben festen Paketen im Lauf 49511031308 normal durchlief (10 Minuten, Paketinstallation 54 Sekunden); das widerlegt keine Ursache auf dem einzelnen Läufer, es zeigt nur, dass der Ausfall nicht bei jedem Lauf eintritt.
- **Grenze der Aufklärung:** Fällt ein Läufer abrupt aus, gehen auch die Messwerte dieses Läufers verloren. Ein Überwachungswerkzeug kann deshalb nur in den Fällen helfen, in denen der Läufer weiterlebt, und über die Zusammenfassung am Schrittende.
- **Maßnahmen (umgesetzt):** begrenzte Zeiten je Schritt (`timeout`), Zeitausgaben, Ausgabe von Compiler und Läuferabbild, ein leichter Ressourcenmonitor (`tools/runner_monitor.py`, Aktion `.github/actions/runner-preflight`: freier Speicher, Swap, freie Platte, Last, CPU-Auslastung, größte Prozesse, Laufzeit, Fortschrittsmarke je Stufe; nur Zahlen und Prozessnamen, nie Gewichte oder Zugangsdaten), Fortschrittsmarke und Zwischenprüfsumme der BF16-Datei im Nachbau.
- **Regel:** keine Wiederholung ohne neue Erkenntnis. Tritt der Verlust erneut auf, wird zuerst die Zusammenfassung des Monitors gelesen; fehlt sie, gilt der Ausfall als Läuferverlust ohne bekannte Ursache und wird mit Datum hier eingetragen.

### Weitere Verluste und Messung des Speicherdrucks (15.12.2026, ergänzt 11:30 UTC)

- **Zweiter und dritter Verlust (belegt):** Die beiden parallel gestarteten Nachbauläufe 49516370913 (Edge, Ende 11:01:43 UTC nach 47 Minuten) und 49516364240 (Professional, Ende 11:03:41 UTC nach 49 Minuten) endeten ebenfalls mit `failure`, ohne abrufbares Protokoll, der Schritt „Frozen model file“ wurde nie abgeschlossen. In der Statushistorie von GitHub (Atom-Feed) steht für den 14. und 15.12.2026 kein Vorfall zu Actions oder gehosteten Läufern.
- **Neue Messung (belegt):** Lauf 49527896844 (Edge, allein, grün, 6 Minuten) hat dank der Herzschlagzeilen und des Monitors den Speicher während der Umwandlung gezeigt: der Python-Prozess belegte bis zu **14,5 GB** eines 16-GB-Läufers, der freie Speicher fiel auf **583 MB**, bis zu **6,3 GB Swap** waren belegt, und der Speicher des Läuferdienstes (`Runner.Listener`) wurde von 97 auf 41 MB ausgelagert. Platte (mindestens 48,8 GB frei) und Last (höchstens 2,3) waren unauffällig, der Läufer-Dienst lebte weiter.
- **Folgerung (Vermutung, nicht Beweis):** Die Umwandlung des Originals läuft am Rand des Speichers; ein Lauf mit etwas ungünstigerem Verlauf könnte den Läuferdienst so aushungern, dass der Server die Verbindung verliert. Der Professional-Lauf (Original etwa 16 GB) ist noch weiter am Rand. Dass dies die Ursache der drei Verluste ist, ist **nicht belegt**; dagegen spricht nichts Gemessenes, dafür spricht nur diese Messung.
- **Gegenmaßnahme (umgesetzt, Wirkung offen):** der Läuferdienst bekommt `oom_score_adj` -900, die Umwandlung läuft in einer Kernelgruppe mit Deckel (`MemoryHigh` 10 GB, `MemoryMax` 13 GB, Swap 14 GB), damit der Umwandler und nicht der Läufer auf Speicher wartet. Ob das die Verluste beendet, zeigen die nächsten Läufe; ein einzelner grüner Lauf beweist es nicht.

## 2. Nachbau der eingefrorenen Dateien: erste abweichende Stufe

| Stufe | Ergebnis | Lauf |
|---|---|---|
| Original (feste Revision, Prüfsummen jeder Gewichtsdatei) | gleich (Herkunftsprüfung bestanden) | 49500058828, 49511031308 |
| Umwandlung nach GGUF BF16 | **mit festen Paketständen byte-gleich** (SHA-256 `0b36ae91…`, erwartet `0b36ae91…`) | 49511031308 |
| Quantisierung `q40-ple-q3` | **weicht ab** auf `ubuntu-24.04`: SHA-256 `b2833660…` statt `eef9da96…`, gleiche Größe 2 432 011 808 Byte, in beiden Läufen derselbe Wert (also deterministisch, kein Zufall) | 49500058828 (ungepinnt), 49511031308 (gepinnt) |

- **Belegt:** Ohne feste Pakete war die BF16-Stufe nicht geprüft; mit festen Paketen ist sie gleich. Die Abweichung liegt in der Quantisierung (`llama-quantize` des Commits 8387d233, Argumente `--tensor-type per_layer_token_embd=q3_k … Q4_0`), identisch in beiden Läufen.
- **Belegt:** Die Läuferabbilder unterscheiden sich. Die Neuerzeugungen von E-084 (Läufe 48819976549 und 48827873996, Prüfsumme gleich Profil) liefen auf `ubuntu-26.04` mit gcc 15.2.0; die Nachbauläufe 49500058828 und 49511031308 liefen auf `ubuntu-24.04` (Image 20261129.29.1), da `gguf-analysis.yml` dort festgelegt ist.
- **Geprüft (15.12.2026, 10:09 UTC):** derselbe Nachbau auf `ubuntu-26.04` (Image 20261129.15.1, gcc 15.2.0-16ubuntu1) ergibt **IDENTICAL**: BF16 `0b36ae91…` gleich, Endprüfsumme `eef9da96…` und 2 432 011 808 Byte gleich dem Profil (Lauf 49513188879, Edge). Damit ist belegt, dass das Läuferabbild (Compiler und Systembibliotheken) zur Bauumgebung gehört. **Nicht** belegt, welcher der beiden Bestandteile (Compiler oder Bibliothek) die Abweichung auf `ubuntu-24.04` verursacht; die Pflicht gilt deshalb für das ganze Abbild.
- **Folgen (umgesetzt):** `core/rebuild_environment.json` hält Läuferabbild und Compiler fest; `tools/rebuild_frozen.py` bricht unter Linux mit `ENVIRONMENT_DRIFT` ab, wenn der Compiler nicht gcc 15.2.0 ist; die Vorabprüfung `frozen_source` verlangt für jeden Linux-Auftrag mit Nachbau `ubuntu-26.04`; die 13 betroffenen Aufträge sind darauf festgelegt (fünf frühere Messabläufe liefen auf `ubuntu-24.04`, ihre Ausgangswerte gelten für dieses Abbild nicht mehr ungeprüft). Windows, macOS und ARM sind nicht belegt; dort entscheidet allein die Prüfsumme.
- **Edge zweimal belegt (15.12.2026):** Lauf 49513188879 (09:57 UTC) und Lauf 49527896844 (11:19 UTC) ergeben beide IDENTICAL, zwei getrennte Läufe auf `ubuntu-26.04` (Image 20261129.15.1, gcc 15.2.0-16ubuntu1), BF16 `0b36ae91…` und Endprüfsumme `eef9da96…` jeweils gleich dem Profil.
- **Offen:** Professional (E4B): kein Lauf mit Ergebnis auf `ubuntu-26.04` (zwei Läufe als Läuferverlust beendet), zweiter Lauf je Klasse für Professional.
- **Regel:** Die erwarteten Prüfsummen werden nie angepasst. Eine Abweichung ist ein fehlgeschlagener Nachbau.
