# Vyvy AI – Arbeitsregeln für jede Claude-Code-Session in diesem Repository

Zuerst lesen, nie aus dem Chatverlauf rekonstruieren. **Vor jeder Arbeit `docs/EXECUTOR_HANDOVER.md` lesen**: Ziel, verbindliche Entscheidungen, Qualitätstore, Stand, nächste Schritte und die Lehren aus früheren Fehlern.

## Wiederanlauf (nach Neustart, Komprimierung, neuer Session)
1. `git pull --ff-only origin main` (nie auf altem Stand arbeiten).
2. `research/reports/STATUS.md`, Abschnitt „Restart point“: aktive Leases mit Kernel, nächste drei startbare Aufgaben, offene Fehler, Kontingent, Abnahmekriterien.
3. `python3 tools/idle_audit.py`: warum jede Ressource arbeitet oder nicht.
4. `research/DECISIONS.md`: getroffene Entscheidungen mit Begründung und Ergebnis.
5. Tatsächliche Cloud-Zustände prüfen (Kaggle-Kernel, Colab, GitHub-Läufe), dann die nächste Aufgabe nach erwartetem Nutzen je Ressource wählen.
Eine Aufgabe mit Lease nie neu starten: der Controller (`tools/research_controller.py`, Heartbeat und Abholer auf GitHub Actions) folgt ihrem Kernel.

## Verbindliche Regeln
- Qwen4 ist archiviert und abgeschaltet (Nutzerentscheid 07.12.2026): keine Läufe, keine Workflows, keine Arbeit daran; Basismodell ist Qwen3.5-4B. Details und Wiederinbetriebnahme: `research/archive/qwen4/README.md`.
- Kein langes Training ohne geprüften persistenten Speicher. Ein Checkpoint unter `/content/ckpt` ist kein gesicherter Checkpoint; die Kernel-Ausgabe bei Kaggle ist es (sie bleibt auch bei abgebrochenen Versionen erhalten). Ohne persistenten Speicher: kurze, vollständig abschließbare Läufe.
- Vor jedem GPU-Lauf: `training/vram_check.py` (kalibriert), CUDA-Smoke-Test (`research/moe/cuda_smoke.py`), Zeitgrenze des Kernels = (Budget + 60) Minuten, also Budget so wählen, dass Training, Validierung und Export hineinpassen.
- Landen nur über den vorgeschriebenen Push-Wrapper nach grünen gezielten Tests; GitHub-Schreibzugriffe (Workflows starten, Läufe wiederholen, Issues) nur über dessen Befehle.
- Keine kostenpflichtigen Ressourcen, keine lokalen Trainingsläufe, kein SHIP, keine Kundendaten in der Cloud, keine Umgehung von Anbieterbedingungen, Kontingenten, Owner-Sperren oder Holdouts. Abbrüche von Kaggle-Kernels und Anmeldungen (Drive) nur mit ausdrücklicher Freigabe des Owners.
- Keine Behauptung absoluter Fehlerfreiheit: Fehlerrate mit oberer Konfidenzgrenze berichten. Messwerte von Schätzungen trennen; Fake-Quantisierung ist keine native Low-Bit-Inferenz.
- Entscheidungen kurz in `research/DECISIONS.md` festhalten (Entscheidung, Alternativen, erwarteter Nutzen, tatsächliches Ergebnis).

## Kreislauf
OBSERVE, ANALYZE, DECIDE, EXECUTE, VERIFY, LEARN. Fehler: DIAGNOSE, FIX, REGRESSIONSTEST, PREFLIGHT, RETRY. Erfolgreiches Training: CHECKPOINT, IMPORT, VERIFY, EXPORT, QUANTIZE, INFER, BENCHMARK, ABLATE, COMPARE (Folgeaufgaben T-333 bis T-364, T-410, T-411 hängen an den Gewichten).
