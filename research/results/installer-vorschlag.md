# Installationspaket für Windows – Vorschlag (01.01.2027, noch nicht gebaut)

## Empfehlung: NSIS, Installation je Benutzer
Eine `Vyvy-Setup.exe` statt eines Ordners mit tausenden Dateien. Keine Administratorrechte nötig.

| Was | Wo |
|---|---|
| Programm | `%LOCALAPPDATA%\Programs\Vyvy` (wird bei einem Update ersetzt) |
| Daten: Modelle, Gespräche, Protokolle, verknüpfter Ordner | `%LOCALAPPDATA%\Vyvy` (heute schon so, bleibt bei Updates) |
| Startmenü | „Vyvy“ und „Vyvy deinstallieren“ |
| Windows-Einstellungen, „Installierte Apps“ | Eintrag mit Deinstallation |

Deinstallation: entfernt genau die installierten Dateien und fragt, ob auch die Daten weg sollen (Vorgabe: behalten). Eigene Ordner der Person werden nie angefasst.

Lizenz: NSIS steht unter der zlib/libpng-Lizenz (kommerziell frei). Nur mit zlib-Kompression verwenden; die LZMA-Kompression bringt die CPL 1.0 mit. **Die zlib-Lizenz steht nicht in der Liste Apache/MIT/BSD und braucht die Zustimmung des Eigentümers.**
Quelle: https://nsis.sourceforge.io/License

## Verworfen
| Werkzeug | Grund |
|---|---|
| Inno Setup | Lizenz erlaubt kommerzielle Nutzung; der Anbieter bittet aber gewerbliche Nutzer ab 5.000 USD Jahresumsatz um eine Kauflizenz (laut Anbieter nicht zwingend). https://jrsoftware.org/inno-setup/purchase |
| WiX | Quelltext unter MS-RL; für die fertigen Programme ab v6 eine Wartungsgebühr für Nutzer mit Umsatz (Fremdangaben, Vertragstext nicht selbst gelesen) |
| MSIX | ohne Signaturzertifikat praktisch nicht installierbar |
| eigenes PowerShell-Skript | keine Fremdlizenz, wirkt aber nicht wie Bürosoftware und wird oft von Richtlinien gesperrt |

## Offen
- **Signatur:** Ohne Signatur warnt Windows (SmartScreen) beim ersten Start. Kostenlos ginge nur SignPath Foundation (für freie Software, Bedingungen nicht selbst geprüft; als Herausgeber erscheint die Stiftung, kommerzielle Doppellizenz ist laut Fremdangaben ausgeschlossen). Sonst ein gekauftes Zertifikat, also Kosten.
- **Fenster:** Heute bleibt beim Betrieb ein schwarzes Fenster offen. Für eine echte Bürosoftware: ohne Fenster starten und auf der Seite einen Knopf „Vyvy beenden“ anbieten. Das ist ein eigener Schritt.

## Bau und Prüfung (wenn freigegeben)
Ein Skript in `tools/`, gebaut in `paket-windows.yml`. Prüfung auf dem Cloud-Windows: still installieren, Selbsttest und Netznachweis aus dem Installationsordner, still deinstallieren, Rest prüfen.
