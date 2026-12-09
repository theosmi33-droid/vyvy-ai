# Null-Euro-Regel für Entwicklung, Benchmarks und Qualifikation

Stand 09.12.2026. Verbindlich für alles, was Rechenzeit, Speicher oder Dienste außerhalb des eigenen Rechners nutzt. Die Regel ist als Code durchgesetzt (`tools/free_compute/cost_guard.py`, `quota_manager.py`) und getestet (`tests/test_free_compute.py`); das Verzeichnis der Anbieter steht in `research/FREE_COMPUTE_REGISTRY.md`.

## Was gilt

1. Gesamtbudget 0 EUR. Kein Billing, keine Kreditkarte, kein hinterlegtes Zahlungsmittel, keine kostenpflichtigen Instanzen, Runner, Schnittstellen, Speichererweiterungen oder Datenübertragungen, auch nicht vorübergehend, keine Testabonnements, keine automatische Umstellung auf einen Bezahlplan.
2. **Ein Anbieter wird nur genutzt**, wenn im Verzeichnis `billing_required` und `credit_card_required` beide `false` sind (nicht „unbekannt“), eine Verifizierung mit Datum und Quelle vorliegt und der Status `verfügbar` lautet. Alles andere weist der Kostenwächter ab. „UNBELEGT“ heißt: nicht nutzen.
3. **GitHub-Runner**: nur die Standard-Runner öffentlicher Repositories (Liste in `cost_guard.GITHUB_FREE_LABELS`). Jede Bezeichnung mit Kernzahl, `large`, `xlarge`, `gpu`, `group:` oder `self-hosted` wird abgewiesen; solche Runner werden auch in öffentlichen Repositories berechnet. Der Arbeitsablauf `compute-matrix.yml` prüft seine Runner-Liste in einem eigenen Schritt, bevor ein Lauf startet.
4. **Erschöpftes Kontingent** stoppt die Nutzung dieses Anbieters für den Rest der Periode. Keine Mehrfachkonten, kein Umgehen von Quoten, keine künstlichen Keep-Alive-Mechanismen, keine Fernsteuerung kostenloser Notebooks (Colab) und keine zweckwidrige Nutzung.
5. **Nur notwendige Arbeit.** Jobs in der Warteschlange sind Entwicklungs- oder Messaufgaben mit Zweck; ein Job mit gleichem Inhalt wird nicht wiederholt (Inhaltsschlüssel), Wiederholungen sind begrenzt (`max_attempts`), und es gibt keine Füllaufträge, die freie Ressourcen nur verbrauchen. Die Nutzungsbedingungen von GitHub erlauben auf gehosteten Runnern Arbeit für Bau, Test und Bereitstellung des zugehörigen Projekts: die Benchmarks messen die Software dieses Projekts und bleiben dabei.
6. **Keine Geheimnisse und keine Geschäftsdaten in Notebooks oder Läufen.** Zugangsdaten nur als Secrets des Anbieters (GitHub-Secrets, Kaggle-Secrets), nie im Quelltext, in Notebooks oder Ergebnissen. Modelldateien werden nicht öffentlich abgelegt; ein privates Dataset bei einem Dritten (Kaggle) ist ein Abfluss der Dateien und braucht die ausdrückliche Freigabe des Eigentümers (siehe unten).
7. **Eigene Lizenz.** Dieses Repository steht unter PolyForm Noncommercial 1.0.0, einer Lizenz mit Einschränkung der kommerziellen Nutzung, nicht unter einer von OSI oder FSF anerkannten freien Lizenz. Programme, die „Open Source“ oder „freie Software“ verlangen (CircleCI-Open-Source-Credits, Compile Farm, Codeberg, Works on Arm, OSU Open Source Lab, OpenPOWER-Hub), stehen dem Gesamtprojekt **nicht** offen. Es wird nichts anderes behauptet, auch nicht in Bewerbungen. Ein eigenständiges, frei lizenziertes Performance-Teilprojekt (zum Beispiel die Benchmark-Werkzeuge `tools/benchmark/` oder Kernel-Patches für llama.cpp unter dessen MIT-Lizenz) wäre antragsfähig; seine Veröffentlichung und jede Bewerbung entscheidet der Eigentümer.

## Anbieterstand auf einen Blick (Einzelheiten und Quellen: Verzeichnis)

| Status | Anbieter |
|---|---|
| verfügbar | GitHub Actions (Standard-Runner öffentlicher Repositories), Kaggle (CPU-Sitzung, Konto vorhanden), Google Colab (nur manuell, interaktiv) |
| Anmeldung erforderlich | CircleCI Free Plan, GitHub Codespaces (Zahlungsmittel und Ausgabenlimit vorher prüfen), Lightning AI (Telefonnummer), Works on Arm, GCC Compile Farm |
| blockiert | Deepnote, Datalore, Paperspace, Saturn, Ona, Replicate, Intel und andere Herstellerprogramme (nicht belegt) |
| ausgeschlossen | Blacksmith (Zahlungsmittel nötig, Überziehung wird berechnet), Travis CI, Hugging Face Spaces, Modal, Codeberg CI, OpenPOWER, LinuxONE, Equinix Metal, Codeanywhere, Glitch, alle Anbieter mit Kreditkartenpflicht (Google Cloud, Oracle, AMD Developer Cloud u. a.) |

## Handlungen des Eigentümers (nichts davon wurde ausgeführt)

- **CircleCI**: Konto anlegen und das Repository verbinden (ohne Kreditkarte; der Free Plan stoppt bei erschöpften Credits). Die Open-Source-Credits nur mit einem frei lizenzierten Teilprojekt.
- **Kaggle**: nichts nötig für CPU-Läufe mit vorhandenem Konto. Privates Dataset mit den eigenen Modelldateien (Voraussetzung für die Kaggle-Läufe mit `tools/free_compute/providers/kaggle.py`): nur nach ausdrücklicher Freigabe des Eigentümers; der Arbeitsablauf dafür wird erst nach dieser Freigabe angelegt, denn die Dateien gingen an einen Dritten.
- **Colab**: Notebook `research/notebooks/colab_cpu_benchmark.ipynb` im Browser öffnen, Laufzeit CPU, alle Zellen ausführen, `results.zip` ablegen.
- **GitHub Codespaces**: erst nutzen, wenn im Konto kein Zahlungsmittel hinterlegt und das Ausgabenlimit 0 ist.
- **Bewerbungen** (Works on Arm, Compile Farm): erst nach Entscheidung über ein frei lizenziertes Teilprojekt; Entwurf in `research/free_compute_applications.md`.

## Prüfung

`python tools/free_compute/registry.py check` (Verzeichnis und Markdown stimmig, kein Anbieter mit Billing als „verfügbar“) und `tests/test_free_compute.py`.
