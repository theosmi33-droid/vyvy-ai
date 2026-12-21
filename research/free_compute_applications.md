# Entwürfe für Hardware- und Infrastrukturprogramme (nicht gesendet)

Stand 09.12.2026. **Nichts davon ist beantragt.** Die Programme verlangen ein Open-Source- oder Freie-Software-Projekt. Bis zum 21.12.2026 stand dieses Repository unter der PolyForm Noncommercial License 1.0.0 und war keines; seither gilt AGPL-3.0-only. Die Entwürfe unten stammen aus der Zeit davor, ob ein Antrag für das Gesamtprojekt möglich ist, ist nicht neu geprüft. Voraussetzung nach damaligem Stand jeder Bewerbung ist eine Entscheidung des Eigentümers, ein **eigenständiges Teilprojekt unter einer frei anerkannten Lizenz** (zum Beispiel MIT oder Apache-2.0) zu veröffentlichen. Kandidaten, die ohne vertrauliche Bestandteile auskommen:

- `tools/benchmark/` (portable CPU-Messung, gemeinsames Ergebnisschema, Vergleich, Community-Paket),
- Verbesserungen am Rechenkern von llama.cpp (dessen Lizenz MIT ist), die als Beitrag an das Projekt gehen und nicht an dieses Repository.

Die Veröffentlichung eines Teilprojekts und jede Bewerbung bedürfen der Freigabe des Eigentümers. Keine falschen Angaben zu Gemeinnützigkeit, Lizenz oder Forschungszugehörigkeit.

## Entwurf A: GCC Compile Farm und Works on Arm / OSU Open Source Lab (aarch64)

Zweck laut Programm: Entwicklung und Test freier Software auf verschiedenen Architekturen. Das OSU Open Source Lab nennt die aarch64-VMs ausdrücklich für funktionale Entwicklung und CI, nicht für Leistungsmessungen; die Compile Farm teilt Maschinen, Messwerte schwanken. Der Antrag beschreibt deshalb **Portierung und Korrektheit**, nicht Benchmarks:

> Wir entwickeln unter [Lizenz des Teilprojekts] ein kleines Messwerkzeug für CPU-Inferenz (Token-Erzeugung quantisierter Sprachmodelle mit llama.cpp ohne Grafikchip) und möchten es auf aarch64 (Neoverse, Apple, Cortex) und weiteren Architekturen bauen und auf Korrektheit testen. Ziel: Ergebnisse auf Hardware verschiedener Speicherarchitekturen vergleichbar machen und gefundene Fehler und Verbesserungen an Kernen als Beitrag an llama.cpp (MIT) zurückgeben. Wir bitten um Zugang zu aarch64-Maschinen für Bau- und Funktionstests. Leistungsmessungen führen wir nicht auf geteilten Maschinen als Messwert an.

Zu klären vor dem Senden: Kontaktperson, Name des Teilprojekts und seine Lizenz, öffentliche Adresse des Quelltexts.

## Entwurf B: CircleCI Open-Source-Credits

Nur für das frei lizenzierte Teilprojekt, in einem eigenen öffentlichen Repository (Linux x86 und Arm, bis 400.000 Credits im Monat laut Preisseite). Das Konto und die Verbindung legt der Eigentümer an; keine Kreditkarte nötig.

## Nicht beantragt

Blacksmith (Zahlungsmittel, Überziehung wird berechnet), alle Anbieter mit Kreditkartenpflicht, Codeberg CI (nur freie Lizenz, nur x86-64), OpenPOWER und LinuxONE (andere Architekturen, Leistungstests untersagt).
