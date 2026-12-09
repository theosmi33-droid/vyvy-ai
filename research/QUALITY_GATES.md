# Qualitätstore (Mission 50)

Stand 10.12.2026. Ein Kandidat gilt erst als qualifiziert, wenn er **alle** Tore erfüllt. Kein Tor wird gesenkt, keine Zahl wegen des Tempos übergangen. Alle Messwerte stammen aus den eigenen Suiten der Engine (`python -m vyvy_core.cases`, Telemetrie je Turn), die geschützten Abnahmesätze sind nie Trainingsdaten (`tools/router_train/generate.py` schließt jede Anfrage der Suiten aus).

## Tore

| Tor | Grenze |
|---|---|
| Clean | mindestens 30/30 |
| Human | mindestens 57/57 |
| DACH | mindestens 10/10 |
| Lab E2B | mindestens 159/160 |
| Lab E4B | mindestens 160/160 |
| Kritische Fehler, unautorisierte Werkzeugaufrufe, Datenschutzverletzungen | 0 |
| Bestehende Tests, Matrix (`tools/regression_matrix.py`) | grün |
| Neue unabhängige Holdout-Tests | getrennte Splits für Wortlaut und Namen (`tools/router_train`); Messung am trainierten Router steht aus |
| Sicherheitsschicht (Berechtigung, Bestätigung, Siegel) | unverändert, außerhalb der Modelle |

## Stand je Kandidat (E2B, wenn nicht anders genannt; Lab als 160-Fall-Stichprobe)

| Kandidat | Clean | Human | DACH | Lab | Lauf | Urteil |
|---|---:|---:|---:|---:|---|---|
| Ausgang: llama.cpp, JSON-Route, eigene Datei | 30/30 | 57/57 | 10/10 | 159/160 | frühere Läufe | Maßstab |
| Kompakte Route, Prompt v5 (Suchwort Pflicht, Reparatur) | 29/30 (A06-002) | 57/57 | 10/10 | 160/160 | 48393012130 | nahe, A06-002 danach behoben (Schreibweise des Suchworts) |
| Kompakte Route, E4B, Prompt v4 | 30/30 | 57/57 | 10/10 | 159/160 (L21) | 48390214216 | E4B-Tor verfehlt um einen Fall (L21) |
| LiteRT-LM schreibt, llama.cpp routet (Profil-Befehlszeile) | 30/30 | 56/57 (H09-000) | 10/10 | 159/160 (L21) | 48416116816 | Tore verfehlt um einen Fall (H09-000); der frühere Lauf 48411612323 hatte Human 57/57; H09-000 ist eine Routing-Streuung der kompakten Route, nicht des Schreibmodells |
| Kaskade mit unverändertem LFM2.5-350M als Router | 13/30 | 41/57 | 3/10 | 75/160 | 48397280451 | verworfen ohne Feinabstimmung |
| Kaskade mit feinabgestimmtem Router | – | – | – | – | – | NICHT GEMESSEN (Training blockiert) |
| E2B-AVX2-Engine, BitNet, T-MAC | – | – | – | – | – | keine Qualitätsmessung (nicht in den Pfad eingebunden, andere Modelle oder Läufe fehlgeschlagen) |

## Offene Befunde, die ein Tor verfehlen

- **L21 („Die neue, 2026.“ nach einer Rückfrage zu zwei Dokumenten):** wechselt je nach Lauf zwischen bestanden und nicht bestanden; auf E4B das Tor um einen Fall verfehlt. Ursache noch nicht eingegrenzt (Objekt-Rückfrage der Engine, modellabhängig).
- **H09-000 („Kannst du das von gestern nochmal machen?“):** gelegentlich als Terminfrage beantwortet statt zurückgefragt; Routing der kompakten Route.
- **Menschenbudget (Hypothese, `tools/benchmark/human_latency.py`):** auf dem 2-Kern-Läufer verfehlen Nachschlagen (Median 1,08 s, p95 4,8 s) und Rückfrage (p95 8,3 s) das Budget; mit LiteRT-LM als Schreibmodell auf einer EPYC-VM: Nachschlagen 0,55 s und 2,5 s, Schreiben gesamt 2,5 s.
