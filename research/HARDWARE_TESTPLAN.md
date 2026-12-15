# Hardware-Testplan (13.12.2026): was gemessen ist, was ein echtes Gerät braucht

Ein Paket, das jede Person ausführen kann: `python tools/hardware_testkit.py [--model DATEI.litertlm] --out bericht.json`. Es liest die Maschine (Betriebssystem, CPU, Befehlssätze, RAM, belegte Speicherplätze und Speed soweit das System sie ohne Verwaltungsrechte nennt, freier Platz), geht durch die Produktmechanik und misst mit Modell die ganze Aufgabenzeit vom Start bis zur Antwort, die Ladezeit und die Speicherspitze. Der Bericht trägt je Stufe ein Etikett und keine Aussage über andere Maschinen.

| Merkmal | Soll abgedeckt sein | Stand |
|---|---|---|
| RAM 2, 4, 8, 16 GB | je ein Gerät | NOT_EXERCISED auf echter Hardware. Cloud: E2B RSS-Spitze 3,6 GB, E4B Upstream 4,6 bis 4,7 GB (x86-64, 16 GB Runner) |
| CPU Intel, AMD, ARM, Legacy (ohne AVX2) | je ein Gerät | ARM: eine Entwicklungsmaschine (macOS, 8,6 GB, nur Erkennung und Mechanik); x86-64: Cloud-Läufe; Legacy: nicht |
| Windows, Linux, macOS | je ein Gerät | Linux: Cloud; macOS: Entwicklungsmaschine (nur Mechanik); Windows: nicht |
| Speicherbandbreite, ein- und zweikanalig | je ein Paar | UNBELEGT; das Paket liest die Bestückung nur, soweit das System es erlaubt, und nennt zwei belegte Module „vermutlich zweikanalig“ (abgeleitet, nie als Tatsache) |
| Aufgabenlaufzeit, Speicherspitze, Stabilität, Benutzererfahrung | je Gerät | nur mit echtem Gerät und Modelldatei |

**Externer Blocker:** Es gibt keine echten Testgeräte in dieser Sitzung. Alle Zeilen „NOT_EXERCISED“ brauchen Geräte des Eigentümers oder von Testpersonen. **Keine Geschwindigkeitszusage** für beliebige Low-Hardware: die Funktionsgrenzen je Klasse stehen in `core/operating_profiles.json` und werden aus Messungen gebildet, nicht angenommen.


## Gebündelte Abnahme auf einer echten Büro-Maschine (Stand 15.12.2026, Produktpfad llama.cpp)

Das Messpaket oben prüft den LiteRT-Weg; das Produkt läuft mit **llama.cpp und den eingefrorenen GGUF-Dateien**. Für diesen Weg gilt ein Befehl je Gerät, ohne Fachwissen außer dem Start:

```
python tools/office_acceptance.py --gguf q40-ple-q3.gguf --bench llama-bench --server llama-server --out vyvy-abnahme.json
```

Er liest die Maschine, wählt die Klasse nach dem Arbeitsspeicher (Edge unter etwa 10,8 GB, sonst Professional; `--class` erzwingt eine), prüft die Datei gegen die Prüfsumme des Profils, misst Erzeugung und Vorbefüllung mit `llama-bench` wie die Installationsprüfung und beurteilt sie gegen die Untergrenze von **30 Tokens je Sekunde**, startet danach den echten Server über den Produktstartweg (`tools/real_chat_check.py`, ohne die Startprüfung zu übergehen), beantwortet einen ersten Chat, beendet und startet neu und hält die Speichermessung fest. Kennzeichnung im Bericht: `REAL_HARDWARE_VERIFIED` auf einer physischen Maschine, nie `PRODUCT_QUALIFIED`.

Voraussetzungen je Gerät: Python 3.12, die beiden Programme `llama-server` und `llama-bench`, gebaut am Commit des Profils (Bauflags im Profil: `core/operating_profiles.json`, Feld `runtime.build`), und die Modelldatei der Klasse aus dem privaten Archiv des Eigentümers. Dauer: etwa 10 bis 20 Minuten. Die Berichte lassen sich auf einem Blatt vergleichen (Schritte mit Ja und Nein, gemessene Tokens je Sekunde, Spitze des Servers).

**Mindestumfang für die Freigabelücken 3, 6 und 13:** je Klasse zwei Geräte der Zielklasse (Intel und AMD mit AVX2, ein- und zweikanalig, wenn möglich), ein Windows-Gerät, ein Linux-Gerät. Ergebnisse werden in `core/release_readiness.json` nur mit Berichtsdatei und Gerätebeschreibung eingetragen, nie aus Cloud-Messungen hochgestuft.
