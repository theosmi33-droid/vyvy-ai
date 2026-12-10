# Hardwareabdeckung (Stand 10.12.2026)

Maßstab: nur was auf der Klasse tatsächlich gelaufen ist, steht als gemessen da. **Alle Messungen stammen von Cloud-VMs (GitHub-Läufer), keine von echter Büro-Hardware in einer Hand.** Daher ist keine Klasse als „qualifiziert unterstützt“ geführt. Das Community-Paket (`tools/benchmark/community/`) soll das ändern. Keine prozentuale Marktabdeckung: eine nachvollziehbare Datengrundlage für den DACH-Bürobestand liegt nicht vor, und Spiele-Hardwarestatistiken (z. B. Steam) sind keine Bürostichprobe.

Stufen: **Q** qualifiziert unterstützt (Qualitätssuiten und Isolation auf echter Hardware dieser Klasse bestanden) · **F** funktional gemessen (Modell läuft, Geschwindigkeit gemessen, Qualitätslauf nur auf einer anderen Klasse) · **E** experimentell (Pfad vorhanden, nicht gemessen) · **N** nicht getestet · **X** nicht unterstützt.

Zahlen sind Erzeugung E2B in tok/s mit der eingefrorenen Datei in llama.cpp (Spalte llama.cpp) und mit dem Google-Container in LiteRT-LM (Spalte LiteRT), 4 Threads, sofern nichts anderes steht. Quelle der Zahlen: `research/PERFORMANCE_MATRIX.md` und `research/EXTERNAL_INTELLIGENCE.md`, dort mit Lauf-Nummern.

| Klasse | Gemessen auf | llama.cpp | LiteRT | Stufe | Anmerkung |
|---|---|---:|---:|---|---|
| x86-64 AVX-512 VNNI, AMX (Server) | Xeon 6975P-C (Cloud) | 17,9 | 28,0 | F | Kernel-Effizienz dort nur 51 bis 66 % der Leseschleife |
| x86-64 AVX-512 VNNI (Zen 5) | EPYC 9V45 (Cloud) | 24,5 | 40,3 bis 41,8 | F | beide Laufzeiten an der Speichergrenze (Profil 48507063658) |
| x86-64 AVX-512 (Zen 4) | EPYC 9V74 (Cloud) | – | 28,6 bis 29,6 | F | Qualitätslauf Ein-Engine lief hier |
| x86-64 nur AVX2 (Zen 3) | EPYC 7763 (Cloud) | 18,9 | 28 | F | Kernel-Benchmark: AVX2-Kernel 75 bis 95 % der Leseschleife bei 2 Threads (int2 am niedrigsten) |
| x86-64 AVX-512 (Ice Lake) | Xeon 8370C (Cloud) | 14,1 | 17,5 | F | |
| Büro-Intel 2018 (Coffee Lake, 4 Kerne, AVX2) | Core i7-8700B (macOS-Intel-Läufer) | 7,9 (2 Threads) | nicht gemessen | F | echteste Büro-CPU der Messreihe; 4 Threads brechen ein |
| Apple Silicon | M1 virtuell, 3 Kerne (Cloud) | 27,1 (3 Threads) | nicht gemessen | F | Metal nicht gemessen |
| ARM64 Linux | Neoverse N2, V3 (Cloud) | 21,0 / 22,3 | 28,3 | F | ARM-Kernel rechengebunden |
| Windows x86-64 | Läufer `windows-latest` (`bench-windows.yml`) | siehe Workflow | nicht gemessen | E | Hardwareerkennung (AVX2, AVX-512) neu über `IsProcessorFeaturePresent`, ungetestet auf echter Hardware |
| x86-64 ohne AVX2 | – | – | – | N | Candidate-Gate lässt dort nur den Basispfad zu; kein Lauf |
| Atom, Celeron, N-Serie, Thin Client | – | – | – | N | |
| Intel iGPU, Arc, NPU (OpenVINO, SYCL) | – | – | – | N | OpenVINO-CPU gemessen: 9,7 bis 9,9 tok/s, GPU/NPU nicht |
| AMD iGPU, Ryzen AI | – | – | – | N | |
| NVIDIA, AMD, Intel GPU (Vulkan, CUDA, ROCm) | – | – | – | N | Kandidaten im Runtime-Manager, ohne Messung nie automatisch |
| Snapdragon, Windows on ARM | – | – | – | N | |
| Raspberry Pi | – | – | – | N | extern berichtet für LiteRT: 7,6 tok/s Decode (Modellkarte, nicht eigene Messung) |
| Android, iOS | – | – | – | N | andere Zielplattform |
| 2 GB RAM | – | – | – | X | die Modelldatei allein hat 2,4 bis 2,6 GB |
| 4 GB RAM (Edge) | Speichermessung im Produktstartweg | – | – | F | Profil Edge 4 GB: 3810 von 4000 MB bei Clean-Last (Bottleneck-Tabelle 8) |
| 8 GB RAM (Professional) | Speichermessung | – | – | F | siehe `core/operating_profiles.json` |

**Betriebssysteme:** Windows 10 darf technisch laufen, ist aber ohne Herstellerupdates (Support endete am 14.10.2025) kein sicherer Zielzustand und wird nur mit Hinweis geführt. Windows 11, Linux und macOS: Läufer vorhanden, Qualität nur auf Linux gemessen.

**Was fehlt für „Q“:** ein Lauf der Qualitätssuiten (human, lab, dach) und der Isolationsproben auf echter Hardware je Klasse. Dafür gibt es noch keine Messwerte. Blocker: keine eigene Hardware; Abhilfe: Community-Paket plus Einzelmessungen auf geliehenen Geräten.
