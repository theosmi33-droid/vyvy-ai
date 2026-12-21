# Verzeichnis kostenloser Rechenressourcen

Stand der Verifizierung: 2026-12-09. Quelle der Daten: `research/free_compute_registry.json` (diese Datei wird daraus erzeugt: `python tools/free_compute/registry.py render`). Regeln und Grenzen: `research/ZERO_COST_POLICY.md`.

Maschinenlesbare Quelle des Verzeichnisses kostenloser Rechenressourcen; research/FREE_COMPUTE_REGISTRY.md wird daraus erzeugt (python tools/free_compute/registry.py render). Ein Anbieter wird nur genutzt, wenn billing_required und credit_card_required beide false sind (nicht null), verified_on gesetzt ist und status 'verfuegbar' lautet (tools/free_compute/cost_guard.py). Belegstufe: O = offizielle Seite oder Dokumentation gelesen, S = nur Suchauszug oder Drittquelle, nichts anderes zählt als belegt. Die Seiten wurden über ein Zusammenfassungswerkzeug gelesen, Zahlen wörtlich übernommen; Einzelwerte, die Entscheidungen tragen, sind vor der Nutzung im Browser gegenzuprüfen. Eigene Lizenz des Repositorys: seit 21.12.2026 AGPL-3.0-only (von OSI und FSF anerkannt), vorher PolyForm Noncommercial 1.0.0. Ob ein Programm für freie/Open-Source-Projekte das Gesamtprojekt annimmt, ist seither nicht neu geprüft; keine Bewerbung ohne Entscheidung des Eigentümers.

## Übersicht

| Anbieter | Status | Billing | Kreditkarte | Kerne | RAM | Beleg |
|---|---|---|---|---|---|---|
| [Google Colab (kostenlose CPU-Laufzeit)](#colab) | verfügbar | nein | nein | UNBELEGT | Standardprofil, Zahl UNBELEGT | O (FAQ) |
| [GitHub Actions, Standard-Runner öffentlicher Repositories](#github-actions) | verfügbar | nein | nein | ubuntu-24.04/windows-2025: 4; ubuntu-24.04-arm/windows-11-arm: 4; macos-26 (arm64): 3; macos-26-intel: 4; ubuntu-slim: 1 | 16 GB (Linux/Windows), 7 GB (macos-26), 14 GB (macos-26-intel), 5 GB (ubuntu-slim) | O |
| [Kaggle Notebooks (CPU-Sitzung)](#kaggle) | verfügbar | nein | nein | 4 | 30 GB (CPU-Sitzung), 29 GB (GPU-Sitzung) | S (Plattform) / O (CLI) |
| [CircleCI Free Plan mit Open-Source-Credits](#circleci) | Anmeldung erforderlich | nein | nein | Arm Docker Medium 2 vCPU, Large 4 vCPU; Linux VM Arm Medium 2, Large 4; Docker Large 4; Windows Medium 4, Large 8; macOS M4 Pro Medium 6 | Arm Medium 8 GB, Arm Large 16 GB, Docker Large 8 GB | O |
| [GCC Compile Farm](#gcc-compile-farm) | Anmeldung erforderlich | nein | nein | u. a. aarch64 Neoverse-N1 64 Kerne (cfarm424-426), Apple M1 8 Kerne (cfarm103), GB10 20 Kerne (cfarm107/108), x86_64 EPYC 7773X 128 Kerne (cfarm420-422) | bis über 120 GB | O (Portal) / S (Regeln) |
| [GitHub Codespaces (Free-Plan)](#github-codespaces) | Anmeldung erforderlich | UNBELEGT | UNBELEGT | 2 bis 32 (der Verbrauch wächst mit der Kernzahl) | 8 bis 128 GB | O |
| [Lightning AI Studios (Free)](#lightning-ai) | Anmeldung erforderlich | nein | nein | bis 32 | 16 GB (Standard-CPU-Studio) | S/O gemischt |
| [Works on Arm (Arm-Entwicklerplattformen, OSU OSL aarch64, GitHub-Runner-Credits)](#works-on-arm) | Anmeldung erforderlich | nein | UNBELEGT | je Anbieter, UNBELEGT | UNBELEGT | O |
| [JetBrains Datalore Cloud Free](#datalore) | blockiert | UNBELEGT | UNBELEGT | UNBELEGT (CPU S) | UNBELEGT | O |
| [Deepnote Free](#deepnote) | blockiert | UNBELEGT | UNBELEGT | 2 vCPU | 5 GB | O |
| [Intel Tiber AI Cloud, Ampere, Qualcomm, NVIDIA Grace (Entwicklerprogramme)](#intel-amd-ampere-qualcomm-nvidia) | blockiert | UNBELEGT | UNBELEGT | - | - | S |
| [Paperspace Gradient, Saturn Cloud, Ona (Gitpod), Replicate](#paperspace-saturn-ona) | blockiert | UNBELEGT | UNBELEGT | UNBELEGT | UNBELEGT | S |
| [Blacksmith](#blacksmith) | ausgeschlossen | ja | ja | 2 bis 32 (Linux), 6 und 12 (macOS) | UNBELEGT | O (Preise, Bedingungen) / S (Überziehung) |
| [Codeanywhere, Glitch](#codeanywhere-glitch) | ausgeschlossen | UNBELEGT | UNBELEGT | - | - | O/S |
| [Codeberg CI (Woodpecker, Forgejo Actions)](#codeberg-ci) | ausgeschlossen | nein | nein | UNBELEGT | UNBELEGT | O |
| [Equinix Metal (Open-Source-Programm)](#equinix-metal) | ausgeschlossen | UNBELEGT | UNBELEGT | - | - | O |
| [Hugging Face Spaces (CPU Basic)](#huggingface-spaces) | ausgeschlossen | ja | UNBELEGT | 2 | 16 GB | O |
| [IBM LinuxONE Community Cloud](#ibm-linuxone) | ausgeschlossen | nein | nein | UNBELEGT | UNBELEGT | O/S |
| [Modal Starter](#modal) | ausgeschlossen | ja | ja | nach Verbrauch | nach Verbrauch | O |
| [OpenPOWER Foundation Hub, OSU Open Source Lab POWER](#openpower-hub) | ausgeschlossen | nein | nein | VM bis 32 vCPU / 64 GB | bis 64 GB (VM) | O |
| [Travis CI](#travis-ci) | ausgeschlossen | UNBELEGT | ja | UNBELEGT | UNBELEGT | O (Docs) / Plans-Seite unlesbar |
| [AWS Free Plan, Azure Free, Google Cloud, Oracle Cloud Always Free, Hetzner, Scaleway, AMD Developer Cloud](#vendor-clouds-with-card) | ausgeschlossen | ja | ja | klein | klein | O/S |

## <a id="colab"></a>Google Colab (kostenlose CPU-Laufzeit)

- Offizielle URL: https://research.google.com/colaboratory/faq.html
- Status: **verfügbar**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe O (FAQ))
- Kostenloses Kontingent: kostenlos, Limits schwanken und werden nicht veröffentlicht (O)
- CPU-Architektur: UNBELEGT
- Kerne: UNBELEGT
- RAM: Standardprofil, Zahl UNBELEGT
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: höchstens 12 Stunden, Leerlauf beendet die Laufzeit
- Parallelität: UNBELEGT
- Automatisierung (CLI/API): nur manuell: ein vorbereitetes Notebook wird von einer Person gestartet. Das offizielle Colab-CLI und colab-mcp existieren, ihre Eignung für kostenlose Laufzeiten ist UNBELEGT und bleibt ungenutzt
- Persistenz: nein
- Netzwerkzugang: Internet, keine Proxys
- Nutzungsbeschränkungen: Verboten: Fernsteuerung (SSH, Remote Desktop) und Umgehung der Notebook-Oberfläche auf kostenlosen Laufzeiten, Mehrfachkonten, verteilte Rechenarbeiter, Mining, Proxys. Kein Keep-Alive, keine künstliche Verlängerung (research/cloud/colab-terms.md).
- Berechtigung unseres Projekts: ja, eigenes Google-Konto, interaktive Nutzung
- Quellen: https://research.google.com/colaboratory/faq.html; https://github.com/googlecolab/google-colab-cli

## <a id="github-actions"></a>GitHub Actions, Standard-Runner öffentlicher Repositories

- Offizielle URL: https://docs.github.com/en/actions/reference/runners/github-hosted-runners
- Status: **verfügbar**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: kostenlos und unbegrenzt für Standard-Runner in öffentlichen Repositories (O)
- CPU-Architektur: x86_64, arm64
- Kerne: ubuntu-24.04/windows-2025: 4; ubuntu-24.04-arm/windows-11-arm: 4; macos-26 (arm64): 3; macos-26-intel: 4; ubuntu-slim: 1
- RAM: 16 GB (Linux/Windows), 7 GB (macos-26), 14 GB (macos-26-intel), 5 GB (ubuntu-slim)
- Speicherplatz: 14 GB SSD je Runner; Cache 10 GB je Repository, Artefakte 90 Tage
- Maximale Laufzeit: Job 6 Stunden; ubuntu-slim 15 Minuten
- Parallelität: Plan Free: 20 Jobs gesamt, davon 5 macOS; Matrix 256 Jobs je Lauf
- Automatisierung (CLI/API): workflow_dispatch über API/CLI
- Persistenz: nein (ephemer), Artefakte und Cache
- Netzwerkzugang: Internet
- Nutzungsbeschränkungen: Larger Runner werden auch in öffentlichen Repositories berechnet. Nutzungsbedingungen: kein Mining, kein Dienstbetrieb, auf GitHub-gehosteten Runnern nur Arbeit für Bau, Test, Bereitstellung und Veröffentlichung des zugehörigen Projekts. macOS startet bei Nachfrage verzögert (am 09.12.2026 wurde ein macos-latest-Job nach 15 Minuten ohne Runner abgebrochen). Öffentliche Repositories: Speicherlimit für Artefakte nicht belegt.
- Berechtigung unseres Projekts: ja, öffentliches Repository (keine Lizenzbedingung genannt)
- Quellen: https://docs.github.com/en/actions/reference/runners/github-hosted-runners; https://docs.github.com/en/actions/reference/limits; https://docs.github.com/en/billing/concepts/product-billing/github-actions; https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features

## <a id="kaggle"></a>Kaggle Notebooks (CPU-Sitzung)

- Offizielle URL: https://www.kaggle.com/docs/notebooks
- Status: **verfügbar**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe S (Plattform) / O (CLI))
- Kostenloses Kontingent: GPU-Wochenkontingent 30 Stunden (schwankend); ob eine reine CPU-Sitzung gezählt wird, ist nicht belegt (S)
- CPU-Architektur: UNBELEGT (vermutlich x86_64; beim Start mit hardware_probe festhalten)
- Kerne: 4
- RAM: 30 GB (CPU-Sitzung), 29 GB (GPU-Sitzung)
- Speicherplatz: 20 GB /kaggle/working (bleibt nach 'Save version'), Datasets bis 200 GB, 50 Dateien je Dataset (S)
- Maximale Laufzeit: 12 Stunden
- Parallelität: offiziell UNBELEGT (Forum: 1 interaktiv + 2 Commit-Sitzungen)
- Automatisierung (CLI/API): kaggle-cli: kernels push, status, output, logs (logs nur im Changelog belegt); Authentifizierung über KAGGLE_API_TOKEN oder KAGGLE_USERNAME/KAGGLE_KEY
- Persistenz: Output-Ordner, Datasets, Models
- Netzwerkzugang: Internet je Sitzung zuschaltbar (Standard der CLI: aus)
- Nutzungsbeschränkungen: Plattformzahlen stammen aus Suchauszügen (Seite nur mit JavaScript lesbar). Idle-Timeout widersprüchlich (20 oder 60 Minuten). Missbrauchsregeln (Terms) nicht gelesen. Konto vorhanden, Zugang als Secrets KAGGLE_USERNAME und KAGGLE_API_TOKEN im Repository (nur Namen bekannt).
- Berechtigung unseres Projekts: ja, eigenes Konto; keine Lizenzbedingung genannt
- Quellen: https://www.kaggle.com/docs/notebooks; https://github.com/Kaggle/kaggle-cli; https://raw.githubusercontent.com/Kaggle/kaggle-cli/main/docs/kernels.md; https://raw.githubusercontent.com/Kaggle/kaggle-cli/main/docs/kernels_metadata.md

## <a id="circleci"></a>CircleCI Free Plan mit Open-Source-Credits

- Offizielle URL: https://circleci.com/pricing/
- Status: **Anmeldung erforderlich**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: 30.000 Credits im Monat (bis 6.000 Minuten Docker Small); Open-Source-Projekte bis 400.000 Credits im Monat auf Linux (Preisseite: Linux, Arm, Docker; Dokumentation: Linux) (O)
- CPU-Architektur: x86_64, arm64
- Kerne: Arm Docker Medium 2 vCPU, Large 4 vCPU; Linux VM Arm Medium 2, Large 4; Docker Large 4; Windows Medium 4, Large 8; macOS M4 Pro Medium 6
- RAM: Arm Medium 8 GB, Arm Large 16 GB, Docker Large 8 GB
- Speicherplatz: Arm VM 100 GB, Linux VM 150 GB (Konfigurationsreferenz)
- Maximale Laufzeit: UNBELEGT
- Parallelität: 30-fach (Preisseite)
- Automatisierung (CLI/API): API und CLI
- Persistenz: Caches, Artefakte
- Netzwerkzugang: Internet
- Nutzungsbeschränkungen: Auf dem Free Plan stoppen Jobs bei erschöpften Credits (Dokumentation), Open-Source-Builds laufen weiter. Konto und Projektverbindung legt der Eigentümer an. Die 400.000 Credits gelten für ein Open-Source-Projekt: dieses Repository steht seit 21.12.2026 unter AGPL-3.0-only; die Berechtigung ist seither nicht neu geprüft.
- Berechtigung unseres Projekts: Free Plan ja (nach Anmeldung); Open-Source-Credits nein, solange kein frei lizenziertes Teilprojekt veröffentlicht ist
- Quellen: https://circleci.com/pricing/; https://circleci.com/docs/guides/plans-pricing/credits/; https://circleci.com/docs/reference/configuration-reference/

## <a id="gcc-compile-farm"></a>GCC Compile Farm

- Offizielle URL: https://portal.cfarm.net/
- Status: **Anmeldung erforderlich**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe O (Portal) / S (Regeln))
- Kostenloses Kontingent: SSH-Zugang zu allen Maschinen der Farm (O)
- CPU-Architektur: x86_64, aarch64, ppc64le, s390x, riscv64, loongarch64 u. a.
- Kerne: u. a. aarch64 Neoverse-N1 64 Kerne (cfarm424-426), Apple M1 8 Kerne (cfarm103), GB10 20 Kerne (cfarm107/108), x86_64 EPYC 7773X 128 Kerne (cfarm420-422)
- RAM: bis über 120 GB
- Speicherplatz: Home-Verzeichnisse, nicht gesichert
- Maximale Laufzeit: nicht genannt
- Parallelität: geteilte Maschinen
- Automatisierung (CLI/API): SSH, cron (Regeln laut Mailingliste, S)
- Persistenz: Home-Verzeichnis
- Netzwerkzugang: SSH
- Nutzungsbeschränkungen: Geteilte Maschinen, Messwerte schwanken; ausgelastete Maschinen meiden; Wiki mit den Nutzungsregeln war nicht lesbar.
- Berechtigung unseres Projekts: nicht neu geprüft seit dem Wechsel auf AGPL-3.0-only am 21.12.2026 ('free software developers'; GPL, BSD, MIT); ein Beitrag zu llama.cpp (MIT) über einen eigenen Antrag ist denkbar, Entscheidung des Eigentümers
- Quellen: https://portal.cfarm.net/; https://portal.cfarm.net/machines/list/

## <a id="github-codespaces"></a>GitHub Codespaces (Free-Plan)

- Offizielle URL: https://docs.github.com/en/billing/concepts/product-billing/github-codespaces
- Status: **Anmeldung erforderlich**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: 120 Stunden Compute und 15 GB-Monat Speicher im Monat (O)
- CPU-Architektur: x86_64
- Kerne: 2 bis 32 (der Verbrauch wächst mit der Kernzahl)
- RAM: 8 bis 128 GB
- Speicherplatz: 32 bis 128 GB
- Maximale Laufzeit: UNBELEGT
- Parallelität: UNBELEGT
- Automatisierung (CLI/API): interaktiv, gh codespace
- Persistenz: ja
- Netzwerkzugang: Internet
- Nutzungsbeschränkungen: Ohne hinterlegtes Zahlungsmittel wird die Nutzung nach dem Kontingent gesperrt (O); ob das Ausgabenlimit standardmäßig 0 USD ist, steht nicht dort. Der Eigentümer muss im Konto Zahlungsmittel und Ausgabenlimit prüfen, bevor es genutzt wird.
- Berechtigung unseres Projekts: ja, eigenes Konto
- Quellen: https://docs.github.com/en/billing/concepts/product-billing/github-codespaces; https://docs.github.com/en/codespaces/overview

## <a id="lightning-ai"></a>Lightning AI Studios (Free)

- Offizielle URL: https://lightning.ai/pricing
- Status: **Anmeldung erforderlich**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe S/O gemischt)
- Kostenloses Kontingent: 40 Credits im Monat, ein kostenloses Studio mit 4-Stunden-Neustarts (O)
- CPU-Architektur: UNBELEGT
- Kerne: bis 32
- RAM: 16 GB (Standard-CPU-Studio)
- Speicherplatz: 10 GB frei, 50 GB persistent
- Maximale Laufzeit: 4 Stunden je CPU-Sitzung
- Parallelität: UNBELEGT
- Automatisierung (CLI/API): lightning-sdk und CLI
- Persistenz: ja
- Netzwerkzugang: Internet
- Nutzungsbeschränkungen: Verlangt eine Telefonnummer gegen Missbrauch (persönliche Angabe: Entscheidung des Eigentümers); Zusatznutzung wird abgerechnet.
- Berechtigung unseres Projekts: ja
- Quellen: https://lightning.ai/pricing; https://lightning.ai/docs/cli/stable/command-details/studio

## <a id="works-on-arm"></a>Works on Arm (Arm-Entwicklerplattformen, OSU OSL aarch64, GitHub-Runner-Credits)

- Offizielle URL: https://www.arm.com/markets/computing-infrastructure/works-on-arm
- Status: **Anmeldung erforderlich**; Billing erforderlich: nein; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: 'free-of-cost access to Arm based developer platforms, cloud instances, and CI/CD environments' (O); die Seite führt teils veraltete Angebote (Equinix Metal eingestellt am 30.06.2026)
- CPU-Architektur: aarch64
- Kerne: je Anbieter, UNBELEGT
- RAM: UNBELEGT
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: nicht genannt
- Parallelität: Quota-basiert
- Automatisierung (CLI/API): OpenStack beim OSU Open Source Lab
- Persistenz: UNBELEGT
- Netzwerkzugang: UNBELEGT
- Nutzungsbeschränkungen: Das OSU Open Source Lab nennt die aarch64-VMs 'for functional development and continuous integration', nicht für Leistungsmessungen. Aktuelle Antragsbedingungen nach dem Wegfall von Equinix UNBELEGT.
- Berechtigung unseres Projekts: nein als Gesamtprojekt (Open-Source-Bezug nötig); ein frei lizenziertes Teilprojekt wäre antragsfähig, Bewerbung nur nach Freigabe
- Quellen: https://www.arm.com/markets/computing-infrastructure/works-on-arm; https://osuosl.org/services/aarch64/; https://docs.equinix.com/goodbye-metal/

## <a id="datalore"></a>JetBrains Datalore Cloud Free

- Offizielle URL: https://www.jetbrains.com/help/datalore/datalore-plans.html
- Status: **blockiert**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: 120 CPU-S-Maschinenstunden und 10 GB Speicher (O)
- CPU-Architektur: UNBELEGT
- Kerne: UNBELEGT (CPU S)
- RAM: UNBELEGT
- Speicherplatz: 10 GB
- Maximale Laufzeit: UNBELEGT
- Parallelität: zwei Notebooks parallel
- Automatisierung (CLI/API): Notebook-API laut Plan-Seite
- Persistenz: ja
- Netzwerkzugang: UNBELEGT
- Nutzungsbeschränkungen: Maschinendaten der Klasse CPU S nicht lesbar (Seite 404).
- Berechtigung unseres Projekts: ja
- Quellen: https://www.jetbrains.com/help/datalore/datalore-plans.html

## <a id="deepnote"></a>Deepnote Free

- Offizielle URL: https://deepnote.com/pricing
- Status: **blockiert**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: unbegrenzt Basic-Maschinen, Free 'forever', 3 Editoren und 5 Projekte (O)
- CPU-Architektur: UNBELEGT
- Kerne: 2 vCPU
- RAM: 5 GB
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: Hibernation nach 15 Minuten Leerlauf
- Parallelität: UNBELEGT
- Automatisierung (CLI/API): Notebook-API nicht im Free-Plan; CLI-Cloud-Läufe UNBELEGT
- Persistenz: UNBELEGT
- Netzwerkzugang: UNBELEGT
- Nutzungsbeschränkungen: 2 vCPU und 5 GB sind für Benchmarks von 4 bis 6 Kernen nicht aussagekräftig; keine Automatisierung im Free-Plan.
- Berechtigung unseres Projekts: ja, aber ohne Nutzen
- Quellen: https://deepnote.com/pricing

## <a id="intel-amd-ampere-qualcomm-nvidia"></a>Intel Tiber AI Cloud, Ampere, Qualcomm, NVIDIA Grace (Entwicklerprogramme)

- Offizielle URL: https://cloud.intel.com/
- Status: **blockiert**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe S)
- Kostenloses Kontingent: kein belegtes kostenloses CPU-Inferenz-Entwicklerprogramm ohne Kreditkarte gefunden
- CPU-Architektur: -
- Kerne: -
- RAM: -
- Speicherplatz: -
- Maximale Laufzeit: -
- Parallelität: -
- Automatisierung (CLI/API): -
- Persistenz: -
- Netzwerkzugang: -
- Nutzungsbeschränkungen: Intel: Status 2026 offiziell nicht belegt (Seite nur mit Titel lesbar). Hinweis: GB10- und Thor-Maschinen mit Arm-CPUs stehen in der GCC Compile Farm.
- Berechtigung unseres Projekts: -
- Quellen: https://cloud.intel.com/

## <a id="paperspace-saturn-ona"></a>Paperspace Gradient, Saturn Cloud, Ona (Gitpod), Replicate

- Offizielle URL: https://docs.digitalocean.com/products/paperspace/pricing/index.html.md
- Status: **blockiert**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe S)
- Kostenloses Kontingent: Paperspace Free CPU (C4) mit 6 oder 12 Stunden Auto-Shutdown (widersprüchlich); Saturn Free 30, 100 oder 150 Stunden (widersprüchlich); Ona ohne Free-Plan; Replicate nur Nutzungsabrechnung
- CPU-Architektur: UNBELEGT
- Kerne: UNBELEGT
- RAM: UNBELEGT
- Speicherplatz: 5 GB (Paperspace)
- Maximale Laufzeit: UNBELEGT
- Parallelität: ein Notebook (Paperspace, S)
- Automatisierung (CLI/API): UNBELEGT
- Persistenz: UNBELEGT
- Netzwerkzugang: UNBELEGT
- Nutzungsbeschränkungen: Die Quellen widersprechen sich oder waren nicht lesbar; Saturn Hosted Pro belastet die Karte.
- Berechtigung unseres Projekts: nicht geprüft
- Quellen: https://docs.digitalocean.com/products/paperspace/pricing/index.html.md; https://saturncloud.io/plans/hosted/; https://ona.com/pricing; https://replicate.com/pricing

## <a id="blacksmith"></a>Blacksmith

- Offizielle URL: https://www.blacksmith.sh/pricing
- Status: **ausgeschlossen**; Billing erforderlich: ja; Kreditkarte erforderlich: ja; zuletzt verifiziert: 2026-12-09 (Belegstufe O (Preise, Bedingungen) / S (Überziehung))
- Kostenloses Kontingent: 3.000 x64-2vCPU-Minuten je Monat und Organisation (O); ARM-Minute zählt 0,625, macOS-6vCPU-Minute 20
- CPU-Architektur: x86_64, arm64, Apple M4
- Kerne: 2 bis 32 (Linux), 6 und 12 (macOS)
- RAM: UNBELEGT
- Speicherplatz: 25 GB Cache je Repository und Woche
- Maximale Laufzeit: UNBELEGT
- Parallelität: UNBELEGT
- Automatisierung (CLI/API): Label im GitHub-Workflow (keine eigene API)
- Persistenz: Cache
- Netzwerkzugang: Internet
- Nutzungsbeschränkungen: Die Nutzungsbedingungen verlangen bei der Einrichtung ein Zahlungsmittel (Widerspruch zur Preisseite 'No credit card required'). Nach einer Drittquelle mit Zitat des Supports laufen Jobs bei erschöpftem Kontingent weiter und werden zu Listenpreisen berechnet (offizielle Aussage fehlt). Nur GitHub-Organisationen (S). Beides verletzt die Null-Euro-Regel.
- Berechtigung unseres Projekts: Open-Source-Programm verlangt eine freizügige Lizenz: dieses Repository hat keine
- Quellen: https://www.blacksmith.sh/pricing; https://docs.blacksmith.sh/blacksmith-runners/overview; https://docs.blacksmith.sh/about/terms-of-service

## <a id="codeanywhere-glitch"></a>Codeanywhere, Glitch

- Offizielle URL: https://codeanywhere.com/pricing
- Status: **ausgeschlossen**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe O/S)
- Kostenloses Kontingent: eingestellt
- CPU-Architektur: -
- Kerne: -
- RAM: -
- Speicherplatz: -
- Maximale Laufzeit: -
- Parallelität: -
- Automatisierung (CLI/API): -
- Persistenz: -
- Netzwerkzugang: -
- Nutzungsbeschränkungen: Codeanywhere wird am 1. Juli 2026 abgeschaltet (Neuanmeldungen geschlossen); Glitch-Hosting endete am 8. Juli 2025.
- Berechtigung unseres Projekts: -
- Quellen: https://codeanywhere.com/pricing

## <a id="codeberg-ci"></a>Codeberg CI (Woodpecker, Forgejo Actions)

- Offizielle URL: https://docs.codeberg.org/ci/
- Status: **ausgeschlossen**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: gehostetes Woodpecker CI auf Antrag; Forgejo Actions eingeschränkt (O)
- CPU-Architektur: linux/amd64 als einziges Ziel
- Kerne: UNBELEGT
- RAM: UNBELEGT
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: UNBELEGT
- Parallelität: UNBELEGT
- Automatisierung (CLI/API): Woodpecker-Pipelines
- Persistenz: nein
- Netzwerkzugang: UNBELEGT
- Nutzungsbeschränkungen: Voraussetzung: frei lizenzierter, öffentlicher Quelltext auf Codeberg; 'as-is, might break at any time'; nur x86_64.
- Berechtigung unseres Projekts: nein (Lizenz)
- Quellen: https://docs.codeberg.org/ci/; https://docs.codeberg.org/ci/actions/

## <a id="equinix-metal"></a>Equinix Metal (Open-Source-Programm)

- Offizielle URL: https://docs.equinix.com/goodbye-metal/
- Status: **ausgeschlossen**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: eingestellt
- CPU-Architektur: -
- Kerne: -
- RAM: -
- Speicherplatz: -
- Maximale Laufzeit: -
- Parallelität: -
- Automatisierung (CLI/API): -
- Persistenz: -
- Netzwerkzugang: -
- Nutzungsbeschränkungen: Letzter Betriebstag 30.06.2026, Instanzen seit 01.07.2026 nicht mehr erreichbar.
- Berechtigung unseres Projekts: -
- Quellen: https://docs.equinix.com/goodbye-metal/

## <a id="huggingface-spaces"></a>Hugging Face Spaces (CPU Basic)

- Offizielle URL: https://huggingface.co/docs/hub/spaces-gpus
- Status: **ausgeschlossen**; Billing erforderlich: ja; Kreditkarte erforderlich: UNBELEGT; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: CPU Basic kostenlos: 2 vCPU, 16 GB RAM, 50 GB (nicht persistent)
- CPU-Architektur: x86_64
- Kerne: 2
- RAM: 16 GB
- Speicherplatz: 50 GB
- Maximale Laufzeit: Schlaf nach 48 Stunden Leerlauf
- Parallelität: UNBELEGT
- Automatisierung (CLI/API): git, huggingface_hub, Log-API
- Persistenz: nein
- Netzwerkzugang: nur Ports 80/443/8080 ausgehend
- Nutzungsbeschränkungen: Neue Gradio- und Docker-Spaces brauchen einen bezahlten Plan; nur statische Spaces sind frei. Außerdem ein Dienst für Anwendungen, kein Benchmark-Läufer.
- Berechtigung unseres Projekts: nein
- Quellen: https://huggingface.co/docs/hub/spaces-overview; https://huggingface.co/docs/hub/spaces-gpus

## <a id="ibm-linuxone"></a>IBM LinuxONE Community Cloud

- Offizielle URL: https://community.ibm.com/community/user/ibmz-and-linuxone/blogs/bruce-gilkes1/2023/03/28/get-access-to-linuxone
- Status: **ausgeschlossen**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe O/S)
- Kostenloses Kontingent: bis zu 120 Tage (IBM) bzw. 60 plus 60 Tage (Open Mainframe)
- CPU-Architektur: s390x
- Kerne: UNBELEGT
- RAM: UNBELEGT
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: -
- Parallelität: -
- Automatisierung (CLI/API): -
- Persistenz: -
- Netzwerkzugang: -
- Nutzungsbeschränkungen: Nach den Bedingungen (Fassung 2021, S) sind Last- und Leistungstests und die Veröffentlichung solcher Ergebnisse verboten; Zielarchitektur ist s390x nicht.
- Berechtigung unseres Projekts: nein
- Quellen: https://openmainframeproject.org/news/developer-resources-for-linux-on-s390x/

## <a id="modal"></a>Modal Starter

- Offizielle URL: https://modal.com/pricing
- Status: **ausgeschlossen**; Billing erforderlich: ja; Kreditkarte erforderlich: ja; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: 30 USD Guthaben im Monat
- CPU-Architektur: UNBELEGT
- Kerne: nach Verbrauch
- RAM: nach Verbrauch
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: UNBELEGT
- Parallelität: 250 Container
- Automatisierung (CLI/API): Python-SDK
- Persistenz: UNBELEGT
- Netzwerkzugang: Internet
- Nutzungsbeschränkungen: Die Abrechnungsdokumentation verlangt ein hinterlegtes Zahlungsmittel für die Nutzung.
- Berechtigung unseres Projekts: nein
- Quellen: https://modal.com/pricing; https://modal.com/docs/guide/billing

## <a id="openpower-hub"></a>OpenPOWER Foundation Hub, OSU Open Source Lab POWER

- Offizielle URL: https://openpowerfoundation.dev/hub/
- Status: **ausgeschlossen**; Billing erforderlich: nein; Kreditkarte erforderlich: nein; zuletzt verifiziert: 2026-12-09 (Belegstufe O)
- Kostenloses Kontingent: freier Zugang zu POWER-Hardware für qualifizierte Open-Source-Projekte (O)
- CPU-Architektur: ppc64le
- Kerne: VM bis 32 vCPU / 64 GB
- RAM: bis 64 GB (VM)
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: nicht genannt
- Parallelität: Quota
- Automatisierung (CLI/API): OpenStack, SSH
- Persistenz: UNBELEGT
- Netzwerkzugang: SSH
- Nutzungsbeschränkungen: POWER ist nicht die Zielarchitektur (x86_64 und arm64); 'not ideal for performance testing'.
- Berechtigung unseres Projekts: nein (Open-Source-Projekt nötig)
- Quellen: https://openpowerfoundation.dev/hub/; https://osuosl.org/services/powerdev/

## <a id="travis-ci"></a>Travis CI

- Offizielle URL: https://docs.travis-ci.com/user/billing-overview/
- Status: **ausgeschlossen**; Billing erforderlich: UNBELEGT; Kreditkarte erforderlich: ja; zuletzt verifiziert: 2026-12-09 (Belegstufe O (Docs) / Plans-Seite unlesbar)
- Kostenloses Kontingent: Free Plan mit 20 gleichzeitigen Jobs, Credits nicht beziffert; Free Trial derzeit nicht verfügbar; Open-Source-Credits nur auf Anfrage beim Support
- CPU-Architektur: UNBELEGT
- Kerne: UNBELEGT
- RAM: UNBELEGT
- Speicherplatz: UNBELEGT
- Maximale Laufzeit: UNBELEGT
- Parallelität: 20
- Automatisierung (CLI/API): UNBELEGT
- Persistenz: UNBELEGT
- Netzwerkzugang: UNBELEGT
- Nutzungsbeschränkungen: Builds nur mit positivem Credit-Saldo; der Testzeitraum verlangt Kartendaten. Die Plans-Seite war nicht lesbar.
- Berechtigung unseres Projekts: nur auf Anfrage, Anspruch nicht dokumentiert
- Quellen: https://docs.travis-ci.com/user/billing-overview/

## <a id="vendor-clouds-with-card"></a>AWS Free Plan, Azure Free, Google Cloud, Oracle Cloud Always Free, Hetzner, Scaleway, AMD Developer Cloud

- Offizielle URL: https://docs.cloud.google.com/free/docs/free-cloud-features
- Status: **ausgeschlossen**; Billing erforderlich: ja; Kreditkarte erforderlich: ja; zuletzt verifiziert: 2026-12-09 (Belegstufe O/S)
- Kostenloses Kontingent: Guthaben oder Kleinstinstanzen; Oracle Always Free: 2 OCPU Ampere A1 und 12 GB (O); Google: 300 USD für 90 Tage, e2-micro (O)
- CPU-Architektur: x86_64, aarch64
- Kerne: klein
- RAM: klein
- Speicherplatz: 30 bis 200 GB
- Maximale Laufzeit: -
- Parallelität: -
- Automatisierung (CLI/API): API
- Persistenz: ja
- Netzwerkzugang: Internet
- Nutzungsbeschränkungen: Google verlangt 'a credit card or other payment method' (O); Oracle verlangt meist Telefonnummer und Karte (O); AMD Developer Cloud verlangt eine Karte bei der Anmeldung (S) und ist ein GPU-Angebot; Hetzner kennt kein Gratisangebot; bei AWS und Azure ist die Kartenpflicht offiziell nicht eindeutig, die Konten werden berechnet-fähig angelegt.
- Berechtigung unseres Projekts: -
- Quellen: https://docs.cloud.google.com/free/docs/free-cloud-features; https://docs.oracle.com/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
