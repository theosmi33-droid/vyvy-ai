# Externe Trainingsmischungen (klein, mit Herkunft)

| Datei | Quelle | Lizenz | Inhalt |
|---|---|---|---|
| `massive_de_train_mix_v1.jsonl` | AmazonScience/massive 1.1, de-DE, Train-Partition (Tar SHA-256 `4cba5faa11c71437928e17cb1b9b3d8b8e727e7ea363a3a9a8045e19c0491577`) | CC-BY-4.0 | 900 Zeilen: 500 nicht unterstützte Handlungen (je 125 aus calendar_remove, email_sendemail, social_post, weather_query), 400 außerhalb des Zwecks (gleichmäßig über 46 Absichten) |

Namensnennung: FitzGerald et al., MASSIVE: A 1M-Example Multilingual Natural Language Understanding Dataset with 51 Typologically-Diverse Languages, ACL 2023, Amazon Science (https://github.com/alexa/massive). Die Äußerungen sind unverändert; die Zielzeile (`decline|nicht_unterstuetzt` oder `none`) ist die Zuordnung aus `research/screening/massive_intent_map.json`.

Erzeugt mit `tools/router_train/massive_import.py --mix-out` (Cloud-Lauf `dataset-import.yml`, Lauf 48795517848). Nur die Train-Partition: die Test-Partition von MASSIVE bleibt externe Prüfmenge und kommt nie ins Training. Überschneidung mit den Abnahmesuiten: 0 (geprüft). Gedeckelt auf etwa 7,5 % eines Trainingslaufs mit 12000 Zeilen, damit das Modell nicht lernt, pauschal abzulehnen. Die Leseklassen (Kalender, E-Mail) und unsichere Klassen (weak) sind bewusst nicht enthalten.
