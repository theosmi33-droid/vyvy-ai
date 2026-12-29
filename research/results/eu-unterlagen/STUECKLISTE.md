# Stückliste des 100 % lokalen Stands

Stand 29.12.2026. Quelle: `core/lieferumfang.json` (geprüft von `tests/test_lieferumfang.py`); maschinenlesbar: `research/sbom/vyvy-core.cdx.json` (CycloneDX). Keine Rechtsberatung.

## Modelle

| Aufgabe | Datei | Lizenz | Größe in Bytes | SHA-256 |
|---|---|---|---|---|
| Zeilenauswahl | Qwen3.5-4B-Q4_K_M.gguf | Apache-2.0 | 2740937888 | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` |
| Ordnersuche | granite-embedding-97m-multilingual-r2-Q8_0.gguf | Apache-2.0 | 115060416 | `e4c84fa641e9f56ff3949441215ad5606af4248adc888024ed3fd46a39f56598` |

Herkunft: Qwen3.5-4B: Quantisierung eines Dritten (unsloth) vom offiziellen Modell, nicht vom Hersteller unterschrieben; unsloth/Qwen3.5-4B-GGUF, Revision `e87f176479d0855a907a41277aca2f8ee7a09523`. Granite Embedding 97M multilingual r2: selbst aus dem Original umgewandelt (tools/live/ordner_einbetter.py); ibm-granite/granite-embedding-97m-multilingual-r2, Revision `d0638e6c9b1f30388df3fd3187951b547c422883`.
Die Gewichte liegen nie in Git und in keinem Artefakt.

## Laufzeit und Systemprogramme

| Teil | Lizenz | Stand |
|---|---|---|
| llama.cpp (ggml-org/llama.cpp) | MIT | Commit `8387d233a5c1024f236c53ce6d9dea8087deb535` |
| tesseract | Apache-2.0 | nicht festgelegt |
| tesseract-ocr-deu (Sprachdaten) | Apache-2.0 | nicht festgelegt |

## Python-Pakete

| Paket | Lizenz | kommt über |
|---|---|---|
| annotated-types | MIT | pydantic |
| babel | BSD-3-Clause | selbst festgelegt |
| cffi | MIT-0 | cryptography |
| charset-normalizer | MIT | reportlab |
| cryptography | Apache-2.0 OR BSD-3-Clause | selbst festgelegt |
| drafthorse | Apache-2.0 | selbst festgelegt |
| et-xmlfile | MIT | openpyxl |
| flexcache | BSD-3-Clause | Pint |
| flexparser | BSD-3-Clause | Pint |
| holidays | MIT | selbst festgelegt |
| lxml | BSD-3-Clause | selbst festgelegt |
| openpyxl | MIT | selbst festgelegt |
| packaging | Apache-2.0 OR BSD-2-Clause | pytesseract |
| pillow | MIT-CMU | selbst festgelegt |
| pint | BSD-3-Clause | selbst festgelegt |
| platformdirs | MIT | Pint |
| pycparser | BSD-3-Clause | cffi |
| pydantic | MIT | selbst festgelegt |
| pydantic-core | MIT | pydantic |
| pypdf | BSD-3-Clause | selbst festgelegt |
| pypdfium2 | Apache-2.0 OR BSD-3-Clause | selbst festgelegt |
| pytesseract | Apache-2.0 | selbst festgelegt |
| python-dateutil | Apache-2.0 OR BSD-3-Clause | selbst festgelegt |
| python-docx | MIT | selbst festgelegt |
| reportlab | BSD-3-Clause | selbst festgelegt |
| simpleeval | MIT | selbst festgelegt |
| six | MIT | python-dateutil |
| typing-extensions | PSF-2.0 | Pint |
| typing-inspection | MIT | pydantic |

Versionen der selbst festgelegten Pakete: `requirements.txt`.

## Nicht ausgeliefert

- `llama-cpp-python`: Das Produkt startet llama-server als eigenes Programm und importiert dieses Paket nicht.
- `huggingface-hub`: Nur Werkzeug zum Herunterladen in der Entwicklung. Zieht certifi (MPL-2.0) und tqdm (MPL-2.0 AND MIT) nach und darf deshalb nicht ins Installationspaket.

## In Paketen mitgebracht

- pypdfium2: PDFium und eingebundene Bibliotheken, darunter FreeType – BSD-artig; FreeType unter der FreeType Project License mit Namensnennung (Eigentümer 21.12.2026)
- reportlab: Schrift Bitstream Vera, wird in erzeugte PDF eingebettet – Bitstream-Vera-Lizenz
- cryptography: OpenSSL – Apache-2.0

## Offen vor einer Auslieferung

| Teil | Befund | Weg |
|---|---|---|
| lxml | Die Lizenzdatei des Pakets nennt iconv (LGPL 2.1) als Bestandteil der fertigen Pakete. Im fertigen macOS-Paket ist GNU libiconv fest eingebunden (nachgeprüft 29.12.2026); Windows- und Linux-Paket nicht selbst nachgeprüft. Die Standardbibliothek oder defusedxml ersetzen es nicht: python-docx und drafthorse verlangen lxml. | lxml für das Installationspaket selbst bauen, libxml2 ohne iconv; oder das fertige Paket prüfen und belegen, dass iconv fehlt. |
| reportlab, Schrift DarkGarden | GPL-2.0 mit Schrift-Ausnahme, im Paket enthalten, vom Produkt nicht genutzt. | tools/schriften_beschneiden.py entfernt nach dem Installieren alle mitgelieferten Schriften außer Bitstream Vera, auch die ungeprüften Type-1-Schriften; der Container-Bau ruft es auf. Jeder weitere Installationsweg ruft dasselbe Werkzeug auf. |
| indirekte Pakete | Versionen nicht festgelegt. | Für das Installationspaket eine Liste mit Versionen und Prüfsummen erzeugen. |
| Windows-Paket von tesseract und Python | Noch nicht zusammengestellt. Verbreitete Windows-Pakete von tesseract bringen weitere Bibliotheken mit, deren Lizenzen zu prüfen sind. | Beim Bau des Installationspakets Bibliothek für Bibliothek prüfen. |
| Container-Abbild | Baut auf Ubuntu 24.04 auf; dessen Systempakete stehen unter anderem unter GPL und LGPL. | Eigentümerentscheid, ob das Abbild Teil der Auslieferung ist. |
| eigener Code | Das Repository steht unter AGPL-3.0-only. Eine geschlossene Auslieferung braucht die gesonderte kommerzielle Lizenz des Rechteinhabers. | Eigentümerentscheid. |

Lizenztexte: Sie liegen in den installierten Paketen (`*.dist-info`), bei llama.cpp neben dem Programm, die eigene in `LICENSE` und `NOTICE`. Ein Installationspaket, das sie gesammelt mitliefert, gibt es noch nicht.
