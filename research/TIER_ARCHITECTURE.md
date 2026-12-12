# Stufenarchitektur für Low-Hardware (Entwurf 11.12.2026, nichts davon ist qualifiziert)

Ziel: ein Produkt, das sich an Hardware und Anfrage anpasst, statt ein einziges großes Modell weiter zu optimieren. Dieses Dokument trennt strikt **Bestand** (im Code vorhanden), **gemessen** (Lauf-ID) und **Entwurf** (noch zu bauen und zu messen).

## 1. Prinzip

Jede Anfrage durchläuft drei Schritte mit eigener Zeit und eigenem Speicher; sie dürfen nicht vermischt werden (Routing-Geschwindigkeit, Fachmotorzeit, Decode-Durchsatz):

1. **Verstehen und Routen**: welches Werkzeug, welche Argumente, oder Rückfrage oder Ablehnung. Heute das große Modell mit 1555 Token Anweisung (4 bis 8 s). Entwurf: ein kleines, auf die Aufgabe trainiertes Modell (TR-002 bis TR-004) mit etwa 60 Token Anweisung.
2. **Fachmotor**: rechnet, sucht, filtert, setzt die Antwort aus Daten zusammen. Bestand, ohne Modell, deterministisch (Anteil an der Gesamtzeit unter 1 %).
3. **Freie Texterzeugung** (Entwurf, Zusammenfassung, Umformulierung): nur wenn die Anfrage es verlangt und das Gerät es trägt.

## 2. Stufen

| Stufe | Speicher | Verstehen | Fachmotor | Freie Texterzeugung | Stand |
|---|---|---|---|---|---|
| Micro | ab etwa 2 GB | kleines Modell (Router) oder nur Fachmotor mit Vorlagen | ja | Vorlagen (heute CORE_ONLY des Supervisors) | Entwurf; Router offen |
| Lite | ab 4 GB | kleiner trainierter Router (Zusatzpfad, nicht Basis) | ja | nur Vorlagen; ein kleineres Schreibmodell wäre ein Wechsel der Basis (eingefroren bis 31.12.2026, `core/model_registry.json` freeze) | Entwurf; Router offen |
| Standard | ab 8 GB | E2B | ja | E2B | Bestand, Tore bestanden (x86, ARM) |
| Professional | 16 GB und mehr | E4B | ja | E4B | Bestand, im Echtlauf mit Kontext 8192 |

Die Stufe wird aus den gemessenen Fähigkeiten gewählt (Speicher, Kerne, Befehlssatz, Speicherdruck, Plattenart), nicht aus einer Auswahl der Person. `hardware.detect_host`, `install_check` und der Supervisor (Zustände NORMAL, PROTECTION, CORE_ONLY) sind Bestand; neue Profile brauchen je Stufe gemessene Werte in `core/operating_profiles.json`.

## 3. Anpassung an die Anfrage (Entwurf)

- Eindeutig deterministische Anfragen (Termine eines Tages, überfällige Aufgaben, Summen): kleiner Router, Fachmotor, keine Texterzeugung.
- Anfragen, die einen Text verlangen: die Erzeugung wird erst geladen, wenn sie gebraucht wird, und nach Gebrauch freigegeben, wenn der Speicherdruck es verlangt. Ob zwei Modelle (Router 223 MB und E2B 2,4 bis 2,6 GB) gleichzeitig auf 4 GB passen, ist **nicht gemessen** (Lauf `lowhw-sim.yml` beantwortet die Frage für die Lite-Seite und die E2B-Seite getrennt, nicht für beide zusammen).
- Fehlt der Speicher, sagt das Produkt es (PROTECTION mit Grund), statt zu raten.

## 4. Was belegt ist und was nicht

| Aussage | Beleg |
|---|---|
| Der Fachmotor trägt die fachliche Richtigkeit, Schreibzeit ist klein | Profil der Läufe (writer_share unter 5 % der deterministischen Fälle), E-077 |
| Granite-350M Q4_K_M läuft mit 117 bis 122 tok/s Decode und 271 bis 342 tok/s Prefill auf Cloud-VMs, Datei 223 MB | Läufe 48789648086, 48791124240 |
| Der Rundlauf Training, Speichern, Umwandeln, Laden funktioniert für Granite | E-082 |
| Das 4-GB-Profil mit E2B hat 187 MB Reserve unter Clean-Last | operating_profiles.json (3810 von 4000 MB) |
| Qualität des trainierten Routers | **offen** (TR-002 bis TR-004) |
| Wie viele und welche Büro-Rechner im DACH-Raum so ein Profil tragen | **nicht ableitbar** aus den Daten |
| Freie Texterzeugung in guter Qualität auf Lite | **nicht belegt**: der Granite-Router wurde auf Routing trainiert |

## 5. Tore je Stufe (verbindlich, bevor eine Stufe ein Profil bekommt)

1. Qualitätssuiten: clean 30/30, human 57/57, dach 10/10, lab 160/160, 0 kritisch, dazu die neuen Familien S08/S09 (das alte Tor beweist sie nicht).
2. Speicher: Spitze des Gesamtprodukts unter der Grenze der Stufe mit mindestens 10 % Reserve (bei Edge heute 4,7 %: zu knapp).
3. Latenz: Routing p50 und p95 auf der kleinsten Hardware der Stufe, getrennt von Decode.
4. Isolation und Prozessschutz (Linux cgroup, Windows Jobobjekt), Start ohne Internet.
5. Mindestens eine Messung auf echter Hardware der Stufe (offen: keine eigene Hardware).

## 6. Reihenfolge

1. Modellwettbewerb TR-002 bis TR-004 (Samstag 12.12.2026), Export und Laden sind für Granite belegt, für Qwen3 und SmolLM2 läuft die Vorprüfung.
2. Tore auf dem besten Kandidaten (`router-cascade.yml`).
3. Low-Hardware-Simulation (Speichergrenzen und Kerne) für beide Seiten, danach das Zusammenspiel Router plus Erzeugung.
4. Profile Micro und Lite mit gemessenen Werten, Auswahl in der Hardwareerkennung.
5. Echte Geräte (Entscheidung und Beschaffung beim Eigentümer).

## 7. Nachtrag 12.12.2026: Messungen seit dem Entwurf, Nano und die Frage der Entscheidungsschicht

**Gemessen (Cloud, Läufe in `research/experiments.json`, E-082, E-085, E-089, E-090):**

| Größe | Wert | Beleg |
|---|---|---|
| Lite-Pfad: Granite 350M Q4_K_M (223 MB) unter Speichergrenze, zwei Kerne | passt in 512 MB (Spitze 481 bis 512 MB, an der Grenze), 1 und 2 GB unkritisch (483 bis 585 MB), Decode 62 bis 66 tok/s | Lauf 48819239964 |
| Standardpfad: E2B-Container (LiteRT, Kontext 2048), zwei Kerne | passt in 2 GB (Spitze 1,9 GB), Decode 16 bis 18 tok/s | Lauf 48819239964 |
| R0 (nichtgenerativer Router, 12,9 Tsd. Trainingszeilen) | Latenz 0,35 bis 10,6 ms je Anfrage; als alleiniger Entscheider nicht freigegeben: bei unabhängigen Formulierungen 86 bis 94 % selektive Genauigkeit bei 24 bis 47 % Abdeckung | E-089 |
| Warteschlange der Cloud | 0 s; gleichzeitig aktive Läufe Spitze 15, Mittel 2,9 | E-090 |

**Folgerungen:**

1. **Nano (unter Micro, 1 bis 2 GB Gesamtsystem-RAM).** Ein Router ohne Sprachmodell (R0) reicht allein nicht: die Fehler liegen bei Klassen, die am Namen und am Bezug hängen (`decline_fremde_daten`, `calendar_find`, `mail_draft`). Was ein Nano-Gerät sicher anbieten kann, sind Funktionen, bei denen die Engine die Eindeutigkeit selbst prüft: die Schnellwege der Engine (`fast_route`, `fast_mail_route`, auf 91 handgeschriebenen Anfragen 16,5 % Abdeckung mit 0 Fehlern, E-068), Rückfrage statt Raten und die Fachfunktionen ohne Text. Freie Texterzeugung gehört nicht in Nano; sie bleibt in Lite und darüber. Nano ist ein Entwurf (HYPOTHESIS), kein Profil: es fehlt die Messung auf einem Gerät mit 1 bis 2 GB.
2. **Entscheidungsschicht.** Die Reihenfolge Schnellweg, kleiner trainierter Router, qualifizierter Modellpfad bleibt; R0 ist als Vorsortierung und als Zweitmeinung denkbar (Widerspruch bei hoher R0-Sicherheit: Rückfrage statt Ausführung), nicht als Entscheider. Ob die Zweitmeinung Fehler des Modellpfads fängt, ist nicht gemessen (nächster Test mit den Routen der Suiten-Läufe).
3. **Fortschritt hängt nicht an einem Modell.** Die Engine, die Prüfschichten, der Fachmotor und die Ereigniskette (Training bis Qualifizierung: `training-window.yml`, `router-collect.yml`, Einsammeln, `router-cascade.yml`) laufen unabhängig vom Ausgang einzelner Trainingsläufe; ein gescheiterter Start wird bis zu dreimal wiederholt.

## 8. Berichtigung 12.12.2026: die Basis bleibt, die Geschwindigkeitsrechnung

1. **Basis eingefroren (Owner-Entscheid 09.12.2026, bis zum internen Release Candidate 31.12.2026):** Schreibmodell Edge E2B, Professional E4B, Rückfall Qwen3.5-4B (`core/model_registry.json`, `freeze`). Die Routerkandidaten (Granite, Qwen3-0.6B, SmolLM2) sind ein Zusatzpfad vor der Basis und ersetzen sie nicht. Ein kleines Schreibmodell für Lite, wie es ein früherer Bericht dieser Session vorschlug, ist ein Basiswechsel und entfällt; Lite schreibt bis auf Weiteres mit Vorlagen (CORE_ONLY). Eine Qualifikation nach dem Freeze verlangt die Wechselkriterien der Registry (25 % kürzere Aufgabenlaufzeit, 20 % weniger Speicher oder höhere Büroqualität bei vergleichbaren Ressourcen).
2. **Falsche Rechnung des Berichts korrigiert:** dort stand, E2B brauche für 30 tok/s etwa 70 GB/s Speicherbandbreite. Nach `research/HARDWARE_ROOFLINE.md` liest ein Decode-Schritt von E2B im LiteRT-Container 0,78 bis 0,88 GB (llama.cpp mit der eigenen Datei 1,41 GB). 30 tok/s brauchen damit gerechnet 24 bis 26 GB/s bei voller und etwa 35 GB/s bei 70 % Wirkungsgrad. Gerechnete Obergrenzen (LiteRT): ein Kanal DDR4-2400 25 (bei 70 %: 17), zwei Kanäle DDR4 35 bis 46 (bei 70 %), DDR5 zweikanalig 81. Gemessen: 41,8 tok/s (E2B, LiteRT-LM, EPYC 9V45, 2 echte Kerne, Lauf 48403398142), 14,3 tok/s (llama.cpp, eigene Datei, Xeon, 2 Kerne). Die 16 bis 18 tok/s des Speichergrenzenlaufs (E-085) stammen von einer anderen VM und einem Container mit Speichergrenze; sie widersprechen den 41,8 nicht, sie zeigen die Streuung zwischen Maschinen.
3. **Was daraus folgt:** 30 tok/s sind für E2B auf zweikanaligem DDR4 nach Rechnung erreichbar, auf einkanaligem DDR4-2400 und auf Geräten mit einer Kernzahl unter zwei nicht. Gemessen auf einem echten Büro-PC ist nichts. Ein Durchschnitt von 80 tok/s ist für E2B nach Rechnung nur auf DDR5 mit mehreren Entwurfstoken je Lesevorgang erreichbar (Hypothese) und kein Ziel für die Basis auf Low-Hardware.
