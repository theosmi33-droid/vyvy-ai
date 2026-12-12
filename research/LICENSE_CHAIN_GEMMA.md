# Lizenzkette der Gemma-4-Artefakte (Stand 12.12.2026)

**Herkunft und Verlässlichkeit:** Alle Angaben stammen aus öffentlichen Metadaten und Texten, die ich am 12.12.2026 selbst abgerufen habe (Hugging-Face-Programmierschnittstelle, Modellbeschreibungen, die Lizenzseite von Google, die Paketangaben von PyPI). **Das ist keine Rechtsberatung und keine rechtliche Produktfreigabe.** Ob die Weitergabe im Produkt zulässig ist, entscheidet der Eigentümer (offene Frage 1 bis 4 unten).

## Gemessen (selbst gelesen)

| Glied | Angabe | Beleg |
|---|---|---|
| Ausgangsmodell `google/gemma-4-E4B-it` | Lizenz `apache-2.0`; Lizenzverweis der Karte: `https://ai.google.dev/gemma/docs/gemma_4_license`; nicht gesperrt; Stand der Ablage 03.11.2026, Revision `4ecc2ba63bcac23ba4a767fc87025b1450f84c9c` | Hugging-Face-Programmierschnittstelle (Metadaten) |
| Lizenzseite von Google | Die Seite trägt den Titel „Apache License 2.0“; Begriffe wie „Prohibited Use“, „Terms of Use“, „Additional Terms“ kommen im abgerufenen Seitentext nicht vor; ein Abschnitt zu NOTICE ist der Standardtext der Apache-Lizenz | abgerufener Seitentext, Zeichenzählung (12427 Zeichen nach Entfernen des Seitenrahmens) |
| LiteRT-Ablage `litert-community/gemma-4-E4B-it-litert-lm` | Karte: `license: apache-2.0`, `base_model_relation: quantized`, Ausgangsmodell `google/gemma-4-E4B-it`; Revision `f254b5ba6e36f7d89cc7892e268e9877bc20f0a0` (11.11.2026); Datei `gemma-4-E4B-it.litertlm`, 3 659 530 240 Byte, SHA-256 `0b2a8980ce155fd97673d8e820b4d29d9c7d99b8fa6806f425d969b145bd52e0`; mitgeliefert `chat_template.jinja`, `README.md`, `notebook.ipynb`; keine NOTICE-Datei in der Dateiliste | Hugging-Face-Programmierschnittstelle, Modellbeschreibung |
| LiteRT-Ablage E2B (eingefrorene Referenz) | Revision `2e12bfd869b2962984f97a1f2a26807316d534cc` im Workflow gepinnt; Karte `apache-2.0` (Stand der Ablage 10.12.2026) | `composed-bench.yml`, Programmierschnittstelle |
| Laufzeit `litert-lm-api` 0.20.1 | `Apache-2.0` (PyPI-Metadaten, Klassifikator „Apache Software License“) | PyPI |

## Was daraus folgt (abgeleitet)

1. Der frühere Eintrag „Lizenzwiderspruch (Hugging Face Apache-2.0 gegen Bedingungen in der Karte)“ ist durch diese Abfrage **nicht bestätigt**: Ausgangsmodell, Quantisierung und Laufzeit nennen an den abgerufenen Stellen dieselbe Lizenz, und der Lizenzverweis zeigt auf den Apache-Text. Ob die frühere Lesart eine ältere Fassung der Karte betraf, ist **unbelegt**.
2. Apache-2.0 verlangt bei Weitergabe unter anderem den Lizenztext, Hinweise auf eigene Änderungen und die Übernahme vorhandener NOTICE-Dateien. Eigene Änderung ist hier die Quantisierung und Umwandlung (E2B und E4B `q40-ple-q3` des Edge- und Professional-Profils): sie ist als Änderung zu kennzeichnen; das Reife-Register führt dies als LI-02 (NOTICE-Inhalt je Modell) und bleibt offen.
3. Das eingefrorene Professional-Artefakt (`q40-ple-q3`, eigene Ableitung) ist **nicht** die Upstream-Datei, die E-102 gemessen hat; die Lizenzkette des Upstream-Artefakts überträgt sich auf die Ableitung nur, soweit Ableitung und Ausgangsdatei aus demselben Ausgangsmodell stammen (belegt über `base_model`), die Weitergabepflichten gelten für beide.

## Nicht belegt, vom Eigentümer oder von der Rechtsprüfung zu klären

1. Ob die Lizenzseite von Google und die Karten der Ablagen in allen Fassungen gleich lauten (nur der heutige Stand wurde gelesen; die Seite kann sich ändern; das Datum der Prüfung gehört in jede Freigabe).
2. Ob in den `.litertlm`-Paketen weitere Komponenten stecken (Tokenizer, Vorlagen, Beispieldaten), die eigene Lizenzen tragen; die Dateiliste nennt nur `chat_template.jinja` und `notebook.ipynb`, die Innenaufbau-Prüfung der Pakete steht aus.
3. Marken- und Namensregeln für „Gemma“ bei Weitergabe (Apache-2.0 gewährt kein Markenrecht).
4. Pflichten aus der Beschreibung der Trainingsdaten und Hinweise zum Einsatz (Gemma-Nutzungshinweise der Modellkarte); sie sind kein Teil der Lizenz, könnten aber für KI-Verordnung und Transparenzpflichten relevant sein.

**Folge für die Arbeit:** Keine Änderung am Modell-Freeze; kein produktiver Einsatz der Upstream-Datei; die Lizenzkette ist eine Grundlage für die Prüfung durch den Eigentümer, nicht deren Ersatz.
