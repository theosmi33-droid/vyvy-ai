# Rechenressourcen ohne Kosten: Stand und Plan nach dem Kaggle-Kontingent

Stand 07.12.2026. Anlass: Der Eigentümer meldet für Kaggle „GPU 2 h 29 min verfügbar von 30 h“. Das deckt sich mit dem Controller (1650 von 1800 Minuten verbraucht, Erneuerung Samstag 12.12.2026 00:00 UTC). Regel bleibt: nur kostenlose, bereits autorisierte Ressourcen, keine Zahlungsmittel, keine neuen Konten ohne ausdrückliche Freigabe, keine Konten zur Umgehung von Anbietergrenzen.

## Was Vyvy überhaupt an GPU braucht

Der Auslieferungspfad ist CPU-Inferenz auf Bürorechnern. Alles Bisherige lief ohne GPU: Quantisierung, Importance-Matrix, KL-Messung, Sprachqualität, Geschwindigkeit, Büroabnahme, Kontextmessung, Spekulationsmessung. Keine aktivierte GPU-Aufgabe steht mehr in der Warteschlange (die archivierte MicroMoE-Linie ist gesperrt; Selbsttest und TPU-Rauchtest sind abgeschlossen). GPU hilft nur bei Nachtraining (Adapter oder quantisierungsbewusste Nachbesserung) und bei der Auswertung großer Vision- oder Audio-Modelle. Beides ist kein Teil des ersten Release Candidate.

## Verwendung der restlichen 149 Minuten

Reserviert für genau eine begründete Hypothese: eine Nachbesserung (Adapter auf dem quantisierten Modell), falls eine Quantisierung das Tor nur knapp verfehlt oder die Abnahme einen Fehler zeigt, der sich nicht in der Werkzeugschicht beheben lässt. Vorher Speicher-, Validierungs- und Prüfpunkt-Preflight. Ohne diese Hypothese bleibt die Minute ungenutzt; kein Training „auf Verdacht“.

## Kostenlose Optionen

| Ressource | Stand | Eignung | Status |
|---|---|---|---|
| GitHub Actions, Standard-Läufer (öffentliches Repository) | genutzt und belegt: 4 vCPU, 16 GB RAM, bis zu etwa 100 GB freie Platte nach Aufräumen, 6 Stunden je Auftrag; Läufer ist geteilt und verrauscht, CPU-Modelle wechseln (zuletzt ein Xeon 6975P-C) | alle CPU-Aufgaben, Quantisierung, Messung, Abnahme, Export | autorisiert, Hauptweg |
| Kaggle GPU | 30 h je Woche, Erneuerung Samstag 00:00 UTC, jetzt 2 h 29 min | Nachtraining, Vision-Auswertung | autorisiert, knapp |
| Kaggle TPU | eigenes Kontingent (1200 min laut Controller, ungenutzt); der Rauchtest vom 05.12.2026 lief laut Messdatei auf der CPU (`ran_on_tpu: false`): Kompatibilität nicht nachgewiesen | nur nach nachgewiesener Kompatibilität | zurückgestellt |
| Google Colab (kostenlos) | nur interaktiv, keine Zusage für eine GPU; kein unbeaufsichtigter Dauerlauf | kurze interaktive Ergänzung | autorisiert, nur auf Zuruf |
| Lightning AI | laut offizieller Preisseite nur 5 Startguthaben ohne Zahlungsmethode; weitere 25 erfordern eine hinterlegte Karte. Die beworbenen 50 GPU-Stunden sind nicht als kostenloses Kontingent planbar. Vor einer Nutzung zu prüfen: Speicherabrechnung, kommerzielle Nutzbarkeit, echte Kostengrenzen; verlangt ein neues Konto | dokumentierter optionaler Ausweichplatz, nicht eingeplant | nicht genutzt: neues Konto und jede Zahlungsmethode brauchen ausdrückliche Freigabe des Eigentümers |
| SageMaker Studio Lab | Seite nicht lesbar (HTTP 403), Zahlen ungeprüft; neues Konto mit Freigabeverfahren | – | nicht bewertet |
| Cloud-Testguthaben (Google, Azure, AWS, Oracle „immer kostenlos“) | verlangen Zahlungskarte | – | ausgeschlossen (NO BILLING) |
| Bezahlte GPU-Anbieter, bezahlte Läufer, Hugging Face PRO | kostenpflichtig | – | ausgeschlossen |

## Entscheidung

1. Der kritische Pfad bleibt auf GitHub-Läufern; er braucht kein GPU-Kontingent.
2. Die restlichen Kaggle-Minuten werden nur für eine vorab begründete Nachbesserung genutzt, danach wartet GPU-Arbeit bis zur Erneuerung am 12.12.2026.
3. Kaggle-TPU wird erst wieder angefasst, wenn ein neuer Rauchtest zeigt, dass JAX dort wirklich ein TPU-Gerät sieht.
4. Ein Ausweichplatz wie Lightning AI wäre nur mit einem neuen Konto möglich; das entscheidet der Eigentümer. Ohne seine Freigabe wird keines angelegt.
