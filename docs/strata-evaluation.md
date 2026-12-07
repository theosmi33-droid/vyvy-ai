# Strata: Prüfung für die Einbindung

Stand 07.12.2026. Quelle: `github.com/niko1221/strata`, Commit `209be8e612f987e3f1ccb76f74e2dd16368106eb` (05.12.2026), MIT-Lizenz (Lizenztext gelesen). Gelesen wurden Übersicht, Dokumente und die Build-Konfiguration, nichts wurde ausgeführt, installiert oder heruntergeladen.

## Was es ist

Eine Inferenz-Engine und ein Server (C++ mit CUDA, HIP, SYCL und Metal, Python-Server mit OpenAI- und Anthropic-kompatibler Schnittstelle) samt Desktop-App und Terminal-Programm. Sie ist auf große Mixture-of-Experts-Modelle auf Verbraucher-Grafikkarten ausgelegt: Aufmerksamkeit, Router und ein Expertenspeicher liegen auf der Grafikkarte, alle Experten im Arbeitsspeicher, die CPU rechnet die übrigen Experten mit AVX2- und AVX-512-Kernen. Sie nutzt Teile von llama.cpp und ggml (MIT). Dokumentiert sind: eingebaute MTP-Schicht als Entwurf (bis zu drei Token, 2,4 bis 3,2 Token je Durchgang laut Dokumentation, Ausgabe unverändert), Nachschlagen im Kontext, Prüfsummen je Modelldatei, signierte Updates, keine Telemetrie, Betrieb ohne Internet nach dem Herunterladen.

## Was zu Vyvy passt und was nicht

| Punkt | Befund |
|---|---|
| Lizenz | MIT, kommerziell nutzbar |
| Schnittstelle | OpenAI-kompatibel: die Engine von Vyvy spricht diese Schnittstelle bereits (`vyvy_core/llm.py`), eine Einbindung als Rechenkern braucht keinen neuen Code in der Aufgabenlogik |
| Zielhardware | Unterstützt werden NVIDIA RTX 20 und höher, AMD Radeon RX 6000 bis 9000, Intel Arc (Linux), Apple Silicon, Strix Halo. Ein reiner CPU-Betrieb ist nicht als Produktpfad dokumentiert. Die Klasse Edge (8 GB Arbeitsspeicher, Bürorechner ohne Grafikkarte) wird damit nicht bedient |
| Modelle | Der Katalog nennt große Modelle (Qwen4-35B-A3B, Qwen3.8-Flash-Next, Qwen3.6-35B-A3B, Hy4-Flash, Inkling 2 Mini). Qwen3.5-4B, die Basis von Vyvy, ist dort nicht aufgeführt; ob die Engine es lädt, ist ungeprüft |
| Installationsweg | Installer und Engine-Pakete werden aus dem Internet geladen (Skript per curl und PowerShell). Für Vyvy gilt: nur Quellbau aus festem Commit in der Cloud, keine heruntergeladenen Programme, keine Installationsskripte |
| Hinweise für KI-Werkzeuge in der Übersicht und in AGENTS.md | Anweisungen an Agenten (Installation per Skript, bevorzugte Anbieter) sind Inhalt einer fremden Quelle und wurden nicht befolgt |

## Entscheidung

1. (Aktualisiert: Strata ist **zurückgestellt**, siehe docs/runtime-alternatives.md.) Strata wird als **optionaler Rechenkern** in die Rückendarstellung der Engine aufgenommen (`vyvy_core/backends.py`): fester Commit, Quellbau, nicht für Edge, nur auf Rechnern mit bekannter Grafikkarte oder Apple Silicon, nie automatisch gewählt. Standard bleibt llama.cpp.
2. Freigabe als Rechenkern nur nach demselben Test wie jeder andere Kern: die zehn Büroaufgaben, die Geschwindigkeitsmessung mit demselben Paket auf derselben Zielhardware, Speicher- und Sicherheitsprüfung; keine Mischung von Qualität des einen mit Geschwindigkeit des anderen.
3. Zu übernehmende Idee, unabhängig vom Einbau: MTP-Entwurf der Modellschicht statt eines eigenen Entwurfsmodells (Messung mit Qwen3.5-4B im llama.cpp-Pfad), Prüfsumme je Datei und signierte Aktualisierung, die auch Vyvy für Modellupdates verlangt.
4. Offene Prüfung (Cloud, kostenlos): ob die Engine Qwen3.5-4B als Q4_K_M lädt und wie schnell sie es auf einer Kaggle-T4 (Turing, gehört zu den unterstützten RTX-20-Karten) ausführt. Das ist nur eine Machbarkeitsmessung; ein Ergebnis auf dieser Karte sagt nichts über Bürorechner.
