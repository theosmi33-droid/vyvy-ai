# Archivierung der eigenen Artefakte: Stand 12.12.2026 (Frist 16.12.2026 02:29 UTC, intern 15.12. 12:00 UTC)

**Isolierter externer Blocker:** Der Archivort gehört dem Eigentümer (Entscheid 09.12.2026: privates Repository im eigenen Konto, nichts öffentlich). Dieses Repository ist öffentlich; ein privater Zielort ist nicht eingerichtet, und die Sitzung legt keinen an und überträgt nichts (keine Mehrfachkonten, keine Rechteerweiterung). Alles Weitere in der Direktive läuft unabhängig davon weiter.

**Gemessen am 12.12.2026 (Programmierschnittstelle der Läufe, nur lesend):**

| Artefakt | Lauf | Läuft ab | Größe |
|---|---|---|---|
| `vyvy-quant-files` (E2B `q40-ple-q3.gguf`) | 48203573862 | **16.12.2026 02:29 UTC** | 4 930 628 216 Byte (Artefakt) |
| `vyvy-quant-files` (E4B `q40-ple-q3.gguf`) | 48224502178 | **16.12.2026 05:46 UTC** | 4 053 936 176 Byte |
| `vyvy-quant-results` (beide) | 48203573862, 48224502178 | 08.01.2027 | 4,7 und 7,0 MB |

**Prüfsummen und Herkunft** (aus `core/operating_profiles.json`, `python tools/archive_artifacts.py plan`, ohne Netz und ohne Schreiben):

| Profil | Datei | Byte | SHA-256 |
|---|---|---|---|
| edge-4gb/main/gemma-4-e2b-q40-ple-q3 | `q40-ple-q3.gguf` | 2 432 011 808 | `eef9da96598c616ab545275160c86ecf62c50180cfb77fac9da5433eca3648d2` |
| professional-8gb/main/gemma-4-e4b-q40-ple-q3 | `q40-ple-q3.gguf` | 4 053 936 032 | `46257f3d51cb6e693328210e4ad68cb98efad2670a351cba7f978f836e40038b` |
| edge-4gb/fallback (unsloth/Qwen3.5-4B-GGUF, Revision `e87f176479d0855a907a41277aca2f8ee7a09523`) | `Qwen3.5-4B-Q4_K_M.gguf` | 2 740 937 888 | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` |
| professional-8gb/fallback (dieselbe Revision) | `Qwen3.5-4B-Q6_K.gguf` | 3 525 956 768 | `fdedd781c9ce676ab66b018ca247ff78e8a33c98098a822c1e2d5075e7718f66` |

**Wiederherstellung:** `python tools/archive_artifacts.py fetch --dest <Verzeichnis>` lädt die Dateien aus den Läufen, rechnet die SHA-256 und schreibt `ARCHIVE_MANIFEST.json`; `verify --dest <Verzeichnis>` prüft jede Datei gegen das Manifest und die Betriebsprofile. Der Eigentümer-Weg (privates Repository, Arbeitsablauf `docs/private-archive/private-archive.yml`) ist in `docs/private-archive/README.md` beschrieben und noch **nie gelaufen**; erst ein grüner Lauf dort zählt als Nachweis.

**Zeit:** Das erste Artefakt läuft in 3 Tagen und 2 Stunden ab. Was der Eigentümer tun muss (drei Handgriffe), steht in der README des Ordners; ohne seinen Zielort bleibt die Archivierung offen.

## Nachtrag 13.12.2026 (Stand 07:08 UTC): Verlustrisiko, gelesen aus `docs/private-archive/REPRODUCTION.md`
- Beide eigene Modelldateien sind aus den aufgezeichneten Eingaben **byte-genau neu erzeugbar** (Edge Lauf 48819976549 gegen Original 48203573862, Professional Lauf 48827873996 gegen 48224502178, SHA-256 in beiden Fällen gleich dem Betriebsprofil). Ein Ablauf der Artefakte am 16.12.2026 verliert damit keine einzigartige Arbeit, solange die Eingaben erreichbar bleiben (Original bei der aufgezeichneten Revision, llama.cpp-Commit `8387d233…`, die deutschen Kalibrierungstexte mit SHA-256 `dafbb440…`).
- **Grenzen:** je eine Wiederholung einige Tage nach dem ersten Lauf; Verhalten nach Wochen, mit anderem Runner-Abbild oder anderer `transformers`-Unterversion unbekannt; nicht neu erzeugbar sind Dateien, die nicht in dieser Liste stehen (die Messdaten unter `/private/tmp/vy` gehören nicht dazu und werden nicht angefasst).
- Die Artefakte sind am 13.12.2026 07:08 UTC weiterhin nicht abgelaufen (Ablauf 16.12.2026 02:29 UTC und 05:46 UTC, Größen 4 930 628 216 und 4 053 936 176 Byte).
- **Ein ausdrücklich autorisierter privater Zielort ist nicht verfügbar** (geprüft: kein privater Zielort in `docs/private-archive/`, keine Zusage in den Entscheidungen). Offene Entscheidung des Eigentümers: ein **privates** leeres Repository im eigenen Konto anlegen, `docs/private-archive/private-archive.yml` dort einstellen und den Arbeitsablauf einmal starten; erst dessen grüner Wiederherstellungslauf ist ein Nachweis der Sicherung. Bis dahin gilt: **nicht gesichert**, nur neu erzeugbar.


## Nachtrag 13.12.2026 (nachmittags): Sicherungspaket
- Das vollständige Sicherungspaket für den Eigentümer steht in `research/ARCHIVE_PACKAGE.md`: Artefakt-IDs (16241732110, 16253503331, 16241058037, 16252997458), Größen, Ablaufzeiten, von GitHub angegebene Prüfsummen der Archive, SHA-256 der Profildateien, Revisionen der Originale (E2B `6befbaca…`, E4B `476025a0…`), Laufzeit-Commit, Speicherbedarf (mindestens 9,0 GB für beide Archive), Befehle zur Sicherung und Wiederherstellung.
- Stand der Frist: Edge-Artefakt läuft am 16.12.2026 02:29 UTC ab, Professional am 05:46 UTC; beide sind am 13.12.2026 noch gültig (`expired: false`). Der Zielort des Eigentümers fehlt weiterhin; diese Sitzung legt keinen an und veröffentlicht nichts.


## Stand 14.12.2026, 08:00 UTC (Prüfung auf Anweisung vom 14.12.)

- **Das private Zielrepository des Eigentümers ist in dieser Session nicht nachweisbar.** Der Arbeitsablauf `docs/private-archive/private-archive.yml` ist nie gelaufen (er liegt unter `docs/`, nicht unter `.github/workflows/`, und gehört in das private Repository). Ein eigenes Anlegen ist ausgeschlossen (Direktive: kein privates Archiv selbst anlegen, keine Schlüssel des Eigentümers, keine Veröffentlichung der Gewichte).
- **Frist:** Edge-Artefakt (Lauf 48203573862) läuft am **16.12.2026 02:29 UTC (03:29 MEZ)** ab, Professional (Lauf 48224502178) um 05:46 UTC; verbleibend rund 42 Stunden (Edge).
- **Was bereits steht:** das Sicherungspaket (`ARCHIVE_PACKAGE.md`, Prüfsummen im Betriebsprofil), `tools/archive_artifacts.py plan|fetch|verify`, die byte-genaue Neuerzeugbarkeit beider Dateien (Läufe 48819976549 und 48827873996). **Reproduzierbarkeit ersetzt keine Sicherung**: sie hängt am Original auf der Modellplattform, am gepinnten Runtime-Commit und an der Pipeline; fällt eines davon weg, ist die Datei nicht mehr erzeugbar.
- **Eigentümerblocker, isoliert:** privates Ziel anlegen und den Ablauf dort starten (Schritte in `docs/private-archive/README.md`). Alle übrigen Arbeiten laufen weiter.

## Nachtrag 14.12.2026 (Stand 16:25 UTC, nur lesend)
- Beide Artefakte sind nicht abgelaufen (Programmierschnittstelle der Läufe): Edge `vyvy-quant-files` 4 930 628 216 Byte, Ablauf **16.12.2026 02:29:22 UTC** (03:29 MEZ), Professional 4 053 936 176 Byte, Ablauf **16.12.2026 05:46:48 UTC**; die Messergebnisse beider Läufe bis 08.01.2027. Verbleibend bis zum ersten Ablauf: rund 10 Stunden und 4 Minuten gerechnet ab dieser Abfrage.
- Ein ausdrücklich autorisierter privater Zielort besteht weiterhin nicht (dieses Repository ist öffentlich, `private: false`). Die Sitzung legt keinen an, überträgt nichts und nutzt keinen reservierten Rechner. **Eine Sicherung hat nicht stattgefunden und wird nicht behauptet.**
- Was bleibt, falls der Eigentümer nichts anlegt: beide Dateien sind aus den aufgezeichneten Eingaben byte-genau neu erzeugbar (Nachtrag 13.12.2026, je eine Wiederholung); ein neuer Erzeugungslauf mit `keep` wäre ein öffentliches Artefakt und ist untersagt. Wer den privaten Zielort anlegt, folgt `docs/private-archive/README.md` (drei Handgriffe).

## Nachtrag 14.12.2026 (Stand 18:50 UTC): privater Zielort angelegt, Sicherung noch nicht gelaufen
- Auf Wunsch des Eigentümers („alles auf GitHub und Forgejo, alles Cloud, nichts lokal“) wurde das **private** Repository `theosmi33-droid/vyvy-archive` im eigenen Konto angelegt (Sichtbarkeit privat, geprüft) und der Arbeitsablauf `private-archive.yml` aus `docs/private-archive/` als Commit eingestellt (88c6574). Nichts anderes wurde dort abgelegt, keine Gewichte, keine lokale Kopie.
- **Der Lauf ist nicht gestartet.** Der Start eines Arbeitsablaufs in einem Repository außer dem Projektrepository ist durch die Fernregel der Steuerung (einmalige Nutzerfreigabe) gesperrt; die Sitzung umgeht das nicht. Zum Starten: im privaten Repository unter „Actions“ den Ablauf „Private archive of the own model artifacts“ mit `tag=archiv-2026-12-14` starten (ein Klick) oder die einmalige Freigabe erteilen.
- **Eine Sicherung hat nicht stattgefunden und wird nicht behauptet.** Als Beleg zählt erst der grüne Lauf des Wiederherstellungsauftrags (zweiter Job, prüft die SHA-256 gegen die Betriebsprofile).
- **Forgejo:** für dieses Projekt ist kein Forgejo-Ziel hinterlegt (nur die Spiegelkonfiguration der Produktwerkzeuge, die hier nicht verwendet wird). Ohne Zieladresse und Zugang kein Upload dorthin; als Blocker geführt.
- Frist unverändert: Edge 16.12.2026 02:29:22 UTC, Professional 05:46:48 UTC.

## Nachtrag 15.12.2026 (Stand 08:25 UTC): Edge und Professional gesichert und wiederhergestellt

**Gesichert, mit Nachweis.** Lauf 49494475474 des Arbeitsablaufs `archive-to-private.yml` im öffentlichen Repository (keine Minuten des privaten Kontingents; Start 08:08 UTC, beide Jobs grün um 08:18 UTC) hat die eigenen Dateien in das **private** Repository `theosmi33-droid/vyvy-archive` gelegt: Release `archiv-2026-12-14`, 12 Anhänge, zusammen 9 064 425 718 Byte, in Teilen unter 2 GiB (Grenze eines Anhangs). Der Job `restore` hat das Release neu heruntergeladen, die Teile zusammengesetzt und gegen das Manifest und die eingefrorenen Betriebsprofile geprüft; Ergebnis der Prüfung: `{"problems": []}`, alle Anhänge `sha256sum -c` OK.

| Datei | Größe | SHA-256 (Manifest gleich Betriebsprofil) |
|---|---:|---|
| Edge `q40-ple-q3.gguf` (Artefakt des Laufs 48203573862) | 2 432 011 808 | `eef9da96598c616ab545275160c86ecf62c50180cfb77fac9da5433eca3648d2` |
| Professional `q40-ple-q3.gguf` (Artefakt des Laufs 48224502178) | 4 053 936 032 | `46257f3d51cb6e693328210e4ad68cb98efad2670a351cba7f978f836e40038b` |
| Quelltext PrismML-Eng/llama.cpp (Commit ba8becbe83fc) | 39 398 038 | `8102606e006d89aabc54d2ffcbe703cea89fadabbff46f21b9291548c6f180b6` |
| Quelltext ggml-org/llama.cpp (Commit 8387d233a5c1) | 40 460 896 | `7b48e465ea94ad2bca6f64f9b4e840b494e1eaf0292059066963ee3ef3af139b` |

Zusätzlich liegt eine weitere Ausgabedatei des Edge-Artefakts (`q4km-ple-q3.gguf`) im Release (in `SHA256SUMS.txt` geprüft, nicht im Manifest der Profile). Die Edge-Datei wurde vor dem Ablauf der Frist (16.12.2026 02:29 UTC) gesichert.

**Verfahren und Grenzen.** Die Prüfung des Wiederherstellungsjobs liest das Release aus dem privaten Repository mit dem eng begrenzten Token (nur `vyvy-archive`, Contents lesen und schreiben); sie ist unabhängig vom Hochladen, aber derselbe Weg. Eine zweite Sicherung außerhalb von GitHub (Forgejo im Heimnetz) existiert noch nicht (`docs/private-archive/FORGEJO.md`). Offen in dieser Reihenfolge: (1) die zwei öffentlichen Originalartefakte `vyvy-quant-files` löschen (Eigentümer 15.12., nach dieser Verifikation), (2) die offiziellen Rückfalldateien in einem eigenen Lauf mit eigenem Tag sichern (`with_official=only`), (3) danach das Geheimnis entfernen und das Token widerrufen.
- **Öffentliche Originale gelöscht (15.12.2026, 08:25 UTC, Lauf 49497205321):** die beiden Artefakte `vyvy-quant-files` der Läufe 48203573862 (Edge, Artefakt 16241732110) und 48224502178 (Professional, Artefakt 16253503331) sind gelöscht, nachdem derselbe Lauf das private Release erneut geprüft hatte (Teile beider Läufe vorhanden, Gesamtgröße über 6,5 GB). Nachprüfung über die Programmierschnittstelle: beide Läufe führen nur noch `vyvy-quant-results` (Zahlen, keine Gewichte). Der einmalige Löschablauf wurde danach wieder aus dem Repository entfernt. Verbleibend öffentlich: die älteren Gewichtsartefakte und Adapter-Releases laut `research/PUBLIC_WEIGHTS_INVENTORY.md` (Entscheidung des Eigentümers ausstehend).
- **Zweiter Archivlauf, offizielle Rückfalldateien (15.12.2026, Lauf 49497394150, Tag `archiv-2026-12-14-offiziell` im privaten Archiv):** beide Jobs grün (Archivieren 08:2x UTC, Wiederherstellung 08:32 UTC). Der Wiederherstellungsjob lud das Release erneut herunter, prüfte `SHA256SUMS.txt` (alle Teile OK), setzte die Dateien zusammen und verglich sie mit den eingefrorenen Werten der Betriebsprofile: Ergebnis `{"problems": []}`. Teilgrößen stimmen mit den Profilen überein (Edge 1 992 294 400 + 748 643 488 = 2 740 937 888 Byte; Professional 1 992 294 400 + 1 533 662 368 = 3 525 956 768 Byte).

| Datei (Unsloth, Revision `e87f176479d0`) | Größe | SHA-256 (Wiederherstellung gleich Betriebsprofil) |
|---|---:|---|
| Edge-Rückfall `Qwen3.5-4B-Q4_K_M.gguf` | 2 740 937 888 | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` |
| Professional-Rückfall `Qwen3.5-4B-Q6_K.gguf` | 3 525 956 768 | `fdedd781c9ce676ab66b018ca247ff78e8a33c98098a822c1e2d5075e7718f66` |

  Damit sind alle vier Dateien der eingefrorenen Linie (zwei eigene Gemma-Dateien, zwei offizielle Rückfalldateien) im privaten Archiv gesichert und gegen die Profile verifiziert. **Offen:** (1) Secret `VYVY_ARCHIVE_TOKEN` im öffentlichen Repository entfernen und das Token `vyvy-archive-upload` widerrufen (das Entfernen blockiert der Schreibschutz der Sitzung; es liegt beim Eigentümer); (2) unabhängige Zweitsicherung in Forgejo (Heimnetz) bleibt offene Aufgabe, bis das Ziel eingerichtet ist.
- **Folge der Löschung (15.12.2026), festgestellt nach dem Löschen:** neun Arbeitsabläufe holten die eingefrorenen Dateien bisher aus dem öffentlichen Artefakt `vyvy-quant-files` (`backend-ab`, `engine-pair`, `gguf-analysis`, `litert-export`, `loadmode-bench`, `product-check`, `product-real-platforms`, `spec-ab`, `tokenizer-parity`). Sie können die Dateien jetzt nicht mehr beziehen; ein neuer Bezugsweg ist eine offene Entscheidung des Eigentümers.
- **Secret entfernt und Token widerrufen (15.12.2026, durch den Eigentümer):** das Repository-Secret `VYVY_ARCHIVE_TOKEN` ist gelöscht (Nachprüfung über die Programmierschnittstelle: Liste der Repository-Secrets leer) und der Token `vyvy-archive-upload` ist unter den fine-grained Tokens des Kontos nicht mehr vorhanden. Folge: `archive-to-private.yml` bricht beim ersten Schritt ab (Geheimnis fehlt); ein weiteres Archivieren braucht ein neues, vom Eigentümer erzeugtes Token und eine neue Entscheidung. Das Archiv selbst (Tags `archiv-2026-12-14` und `archiv-2026-12-14-offiziell` im privaten Repository) bleibt unberührt. Offen: unabhängige Zweitsicherung in Forgejo (Heimnetz), noch nicht eingerichtet.
- **Entscheid: kein Forgejo (15.12.2026, Eigentümer):** „Forgejo ist suboptimal, so viel Speicher können wir nicht bieten, dann alles 100 % in GitHub belassen.“ Die Aufgabe „unabhängige Zweitsicherung in Forgejo“ entfällt. Dateien und Skript unter `docs/private-archive/FORGEJO.md` bleiben als Entwurf, ohne Einrichtung. Restrisiko dokumentiert: eine Kopie in einem GitHub-Konto; Gegenmaßnahme ist der byte-genaue Nachbau der beiden eigenen Dateien (`tools/rebuild_frozen.py`), sobald dessen Prüfsummengleichheit belegt ist (Stand: Lauf 49501710148 offen).
