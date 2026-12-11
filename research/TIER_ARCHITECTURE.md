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
| Lite | ab 4 GB | kleiner trainierter Router | ja | kompaktes Modell oder Vorlagen, wählbar | Entwurf; Router offen |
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
