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
