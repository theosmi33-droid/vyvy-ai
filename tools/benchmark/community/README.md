# VYVY Community-Benchmark: Ihr Rechner misst, nichts wird gesendet

Dieses kleine Paket misst, wie schnell die freigegebene Modelldatei auf **Ihrer CPU** Text erzeugt (nur CPU, kein Grafikchip). Es hilft, eine Messtabelle über verschiedene Büro-PCs, Mini-PCs, Notebooks, ARM-Rechner und Apple-Silicon-Geräte zu bekommen, ohne dass wir sie kaufen müssen. Die Teilnahme ist freiwillig.

## Was das Paket tut

- Es führt `llama-bench` mit synthetischen Prompts aus (die Zahl der Tokens ist fest, es gibt keinen Text von Ihnen und keine Chatverläufe).
- Es liest Hardwaredaten: Prozessortyp, Kernzahl, Arbeitsspeicher, Befehlssätze, Betriebssystem. **Nicht** gelesen oder gespeichert werden: Rechnername, Benutzername, Adressen, Seriennummern, Dateilisten.
- Es speichert das Ergebnis als Datei `result/summary.json` neben dem Skript. Das ist alles.

## Was das Paket nicht tut

Keine Verbindung ins Netz, keine automatische Übermittlung, keine Installation, kein Hintergrunddienst, keine Änderung an Ihrem System. Der Ordner `result/` ist das einzige, was entsteht; Sie können ihn jederzeit löschen. Sie entscheiden, ob und wie Sie die Datei weitergeben (Sie können sie vorher lesen, sie ist reiner Text).

## Voraussetzungen

1. Python 3.9 oder neuer.
2. Das Messprogramm `llama-bench` für Ihr System (Windows, Linux, macOS; aus den Veröffentlichungen von llama.cpp, Commit `8387d233a5c1024f236c53ce6d9dea8087deb535`, oder selbst gebaut). Wir verteilen es nicht.
3. Die Modelldatei, die Ihnen die Projektleitung freigegeben hat, und ihre SHA-256-Prüfsumme. Ohne passende Prüfsumme bricht das Skript ab.

## Aufruf

Linux und macOS:

```bash
./run.sh /pfad/zu/llama-bench /pfad/zur/modell.gguf <SHA-256-Prüfsumme> gemma-4-e2b q40-ple-q3
```

Windows (PowerShell):

```powershell
.\run.ps1 C:\pfad\llama-bench.exe C:\pfad\modell.gguf <SHA-256-Prüfsumme> gemma-4-e2b q40-ple-q3
```

Dauer: etwa 5 bis 15 Minuten. Schließen Sie währenddessen andere rechenintensive Programme; bei einem Notebook das Netzteil anstecken. Bitte nichts anderes tun, was den Rechner belastet, damit die Messung stimmt.

## Das Ergebnis

`result/summary.json` enthält je Thread-Zahl: Tokens pro Sekunde beim Erzeugen und beim Lesen des Prompts, Streuung, Prozessortyp, Kerne und Befehlssätze. Mit `python ../compare_results.py result/summary.json` bekommen Sie eine Tabelle.
