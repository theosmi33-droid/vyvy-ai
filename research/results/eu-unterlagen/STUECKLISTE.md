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
| tesseract | Apache-2.0 | Windows-Prüfpaket: 5.5.3; sonst nicht festgelegt |
| tesseract-ocr-deu (Sprachdaten) | Apache-2.0 | Windows-Prüfpaket: tessdata_fast `88169441a5a6`; sonst nicht festgelegt |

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
| tzdata | Apache-2.0 | selbst festgelegt |

Versionen der selbst festgelegten Pakete: `requirements.txt`.

## Nicht ausgeliefert

- `llama-cpp-python`: Das Produkt startet llama-server als eigenes Programm und importiert dieses Paket nicht.
- `huggingface-hub`: Nur Werkzeug zum Herunterladen in der Entwicklung. Zieht certifi (MPL-2.0) und tqdm (MPL-2.0 AND MIT) nach und darf deshalb nicht ins Installationspaket.

## In Paketen mitgebracht

- pypdfium2: PDFium und eingebundene Bibliotheken, darunter FreeType – BSD-artig; FreeType unter der FreeType Project License mit Namensnennung (Eigentümer 21.12.2026)
- reportlab: Schrift Bitstream Vera, wird in erzeugte PDF eingebettet – Bitstream-Vera-Lizenz
- cryptography: OpenSSL – Apache-2.0

## lxml ohne GNU libiconv (30.12.2026, Cloud)

libxml2 2.15.4 und libxslt 1.1.45 statisch, ohne zlib, lxml 6.2.1 dagegen gebaut. Je Plattform liefen dieselben Testdateien zum Lesen von Word, Excel und PDF erst mit dem amtlichen Rad, dann mit dem Eigenbau; kein Test wurde durch den Eigenbau neu rot. Einzelheiten: `../lxml-eigenbau-2026-12-30.json`.

| Plattform | Variante | Aus dem Betriebssystem | Nicht mehr lesbar (von den geprüften Kodierungen) | Tests Eigenbau | Lauf |
|---|---|---|---|---|---|
| Linux | gegen iconv der glibc | libc, libm | nichts | 2522 bestanden, 0 rot | 52725255250 |
| Linux | ohne iconv | libc, libm | 18, siehe unten | 2522 bestanden, 0 rot | 52725255250 |
| macOS | gegen /usr/lib/libiconv.2.dylib | libSystem, libiconv | nichts | 2492 bestanden, 1 rot wie mit dem amtlichen Rad | 52725255250 |
| macOS | ohne iconv | libSystem | 18, siehe unten | 2492 bestanden, 1 rot wie mit dem amtlichen Rad | 52722968180 |
| Windows | gegen icu.dll | u. a. icu.dll, bcrypt.dll | nichts | 2248 bestanden, 48 rot wie mit dem amtlichen Rad | 52725255250 |
| Windows | ohne iconv | u. a. bcrypt.dll | 18, siehe unten | 2248 bestanden, 48 rot wie mit dem amtlichen Rad | 52725255250 |

Die roten Tests in der Tabelle traten mit dem amtlichen Rad genauso auf; die Ursachen sind behoben. Im Lauf 52776518545 ist in allen sechs Varianten kein Test rot (bestanden: Linux 2523, macOS 2523, Windows 2522).

Ohne iconv und ICU entfallen (lesend): UTF-32, windows-1250, -1251, -1253, -1254, IBM437, IBM850, IBM037, macintosh, KOI8-R, Shift_JIS, EUC-JP, GB2312, GBK, GB18030, Big5, EUC-KR, außerdem Python-Zeichenketten mit Zeichen jenseits der BMP (etwa Emoji) als Eingabe. Erhalten bleiben UTF-8, UTF-16, US-ASCII, ISO-8859-1, -2, -5, -7, -9, -15 und windows-1252. In jeder Eigenbau-Variante entfällt außerdem das Lesen komprimierter XML-Dateien (zlib).

## Pillow: nichts unter GPL oder LGPL im Paket (30.12.2026, Cloud)

Geprüft sind die installierten Räder von Pillow 11.3.0 je Plattform mit `tools/pillow_pruefen.py`: jede mitgelieferte Binärdatei nach eingebundenen Bibliotheken, nach Symbolen von libimagequant (GPL), FriBiDi und getopt_long (beide LGPL) und nach GPL- oder LGPL-Hinweisen im Dateiinhalt (Lauf 52764121648).

| Plattform | Binärdateien | libimagequant | FriBiDi | getopt_long | Hinweise in Dateien |
|---|---|---|---|---|---|
| Linux x86-64 | 25 | nicht eingebaut | nicht mitgeliefert | nicht enthalten | keine |
| macOS arm64 | 26 | nicht eingebaut | nicht mitgeliefert | nicht enthalten | keine |
| Windows x86-64 | 8 | nicht eingebaut | nicht mitgeliefert | nicht enthalten | keine |

Die Lizenzdatei des Pakets nennt GPL und LGPL trotzdem: FreeType steht wahlweise unter der FTL oder der GPL, und der Abschnitt zu XZ Utils beschreibt auch Skripte und Befehlszeilenprogramme, die nicht im Rad stecken. Das Linux-Rad enthält raqm (MIT), das FriBiDi (LGPL) erst zur Laufzeit vom Betriebssystem lädt, falls es dort vorhanden ist. Zu entfernen oder zu ersetzen ist nichts. Grenze der Prüfung: Unter Windows sind ohne Programmdatenbank nur die ausgeführten Symbole lesbar; dort stützt sich der Befund auf Merkmale, Abhängigkeiten, Dateinamen und Dateiinhalt.

## Offen vor einer Auslieferung

| Teil | Befund | Weg |
|---|---|---|
| lxml | Die amtlichen fertigen Pakete bringen GNU libiconv (LGPL 2.1) mit: unter Linux und macOS an den Symbolen nachgewiesen, unter Windows mit libiconv 1.19 gebaut (30.12.2026). Der Eigenbau ohne libiconv ist für alle drei Plattformen gelungen (tools/lxml_eigenbau.py, research/results/lxml-eigenbau-2026-12-30.json); es steckt im Windows-Prüfpaket, ein Installationspaket gibt es noch nicht. | Im Installationspaket das selbst gebaute Rad verwenden: Linux und macOS gegen die iconv-Funktion des Betriebssystems, Windows gegen die icu.dll des Betriebssystems (ab Windows 10 Version 1903); so fällt keine geprüfte Zeichenkodierung weg. Die Lizenzdatei des Quellpakets nennt iconv weiterhin. |
| reportlab, Schrift DarkGarden | GPL-2.0 mit Schrift-Ausnahme, im Paket enthalten, vom Produkt nicht genutzt. | tools/schriften_beschneiden.py entfernt nach dem Installieren alle mitgelieferten Schriften außer Bitstream Vera, auch die ungeprüften Type-1-Schriften; der Container-Bau ruft es auf. Jeder weitere Installationsweg ruft dasselbe Werkzeug auf. |
| Rust-Bausteine in cryptography und pydantic-core | Die Texte werden je Baustein aus den Quellen gesammelt; sie enthalten auch Bausteine, die nur zum Bauen oder auf anderen Plattformen gebraucht werden. Zwei Bausteine der Rust-Standardbibliothek für fremde Zielsysteme (fortanix-sgx-abi, vex-sdk) bringen keinen Lizenztext mit; sie stecken nicht in den Dateien für Linux, macOS und Windows. | Für das Installationspaket `LIZENZTEXTE.txt` aus demselben Lauf mitliefern; bei neuen Paketfassungen neu sammeln. |
| indirekte Pakete | Versionen nicht festgelegt. | Für das Installationspaket eine Liste mit Versionen und Prüfsummen erzeugen. |
| Windows-Paket von tesseract und Python | Ein Prüfpaket (tools/paket_windows.py) enthält Anwendung, Python-Pakete, tesseract mit den Sprachdaten `deu` und die Lizenztexte; darin ist die Texterkennung an einer selbst erzeugten Seite geprüft, nicht an echten Scans (Lauf 52753870971). Python selbst, Sprachmodell und llama-server gehören noch nicht dazu, ein Installationsprogramm gibt es nicht. In tesseract.exe ist die Microsoft-C-Laufzeit fest eingebunden (Microsoft-Lizenz). | Python (einbettbare Fassung) Bibliothek für Bibliothek prüfen und aufnehmen, dann das Installationsprogramm bauen. |
| Container-Abbild | Baut auf Ubuntu 24.04 auf; dessen Systempakete stehen unter anderem unter GPL und LGPL. | Eigentümerentscheid, ob das Abbild Teil der Auslieferung ist. |
| eigener Code | Das Repository steht unter AGPL-3.0-only. Eine geschlossene Auslieferung braucht die gesonderte kommerzielle Lizenz des Rechteinhabers. | Eigentümerentscheid. |

Lizenztexte: `tools/lizenztexte.py` sammelt sie aus der installierten Umgebung in einen Ordner samt `LIZENZTEXTE.txt` und `verzeichnis.json` (Arbeitsablauf `lizenztexte.yml` für Linux, macOS und Windows). Ein Installationspaket, das sie mitliefert, gibt es noch nicht.

### Rust-Bausteine (30.12.2026, Cloud)

cryptography 51.0.1 und pydantic-core 2.41.4 enthalten eingebaute Rust-Bausteine. Der Arbeitsablauf liest `Cargo.lock` aus dem Quellpaket der installierten Fassung, holt jeden Baustein von crates.io, prüft die Prüfsumme und übernimmt die Textdateien; für die Rust-Standardbibliothek gilt dasselbe mit der Fassung des Übersetzers, die in den fertigen Dateien steht. Nichts davon wird dabei ausgeführt. Gegenprobe: Jeder Baustein, dessen Name in den fertigen Dateien erkennbar ist, kommt in einer der Listen vor.

| Teil | Bausteine laut Cargo.lock | davon in der Linux-Datei erkennbar |
|---|---|---|
| cryptography | 33 | 9 |
| pydantic-core | 101 | 29 |
| Rust-Standardbibliothek (zwei Fassungen) | 31 und 35 | nicht einzeln ausgezählt |

Bausteine ohne eigene Textdatei, die wahlweise unter Apache-2.0 stehen, erhalten den Apache-Volltext (in `verzeichnis.json` unter `apache_gewaehlt_ohne_eigene_datei` genannt).

### tesseract für Windows (30.12.2026, Cloud)

Im Prüfpaket, noch in keinem Installationsprogramm: tesseract 5.5.3 mit vcpkg (fester Commit in `core/lieferumfang.json`) aus den Quellen als eine `tesseract.exe` gebaut; laut `dumpbin` lädt sie nur Bibliotheken von Windows. Die Microsoft-C-Laufzeit ist fest eingebunden (Microsoft-Lizenz, nicht in der Liste des Eigentümers).

| Bestandteil | Lizenz |
|---|---|
| tesseract | Apache-2.0 |
| leptonica | Leptonica (BSD-artig) |
| libarchive (ohne Zusätze) | BSD-2-Clause und weitere freizügige Hinweise |
| curl | curl (MIT-artig), BSD-3-Clause, ISC |
| giflib | MIT |
| libjpeg-turbo | BSD-3-Clause, IJG |
| libpng, libspng | libpng, BSD-2-Clause |
| libtiff | libtiff |
| libwebp | BSD-3-Clause |
| openjpeg | BSD-2-Clause |
| zlib | zlib |

Die Lizenzen von curl, ISC und zlib hat der Eigentümer am 30.12.2026 für diesen Bau zugelassen (`zugelassen_windows_tesseract` in `core/lieferumfang.json`); die Lizenztexte aller Bestandteile sammelt `tools/lizenztexte.py --vcpkg`. Noch nicht ausdrücklich zugelassen sind die Lizenzen von Leptonica, libjpeg-turbo (IJG), libpng und libtiff.

curl bringt die Fähigkeit zum Laden aus dem Netz mit; die Anwendung übergibt der Texterkennung nur lokale Dateien. Ein Bau ohne curl wäre möglich, verlangt aber eine eigene Bauvorschrift.

## Abweichende Lizenzen in den eingesammelten Texten

Ohne Copyleft, aber nicht namentlich auf der Liste des Eigentümers: FreeType License (pillow, pypdfium2), IJG (libjpeg), libtiff, libpng, zlib, Unicode (babel, ICU, Rust-Bausteine in cryptography und pydantic-core), Boost (ein Hinweis in einem Rust-Baustein von pydantic-core), curl, ISC und Leptonica (tesseract für Windows; curl, ISC und zlib hat der Eigentümer dafür am 30.12.2026 zugelassen), Bitstream Vera (reportlab), 0BSD oder gemeinfrei (liblzma, Teile von llama.cpp), PSF (typing-extensions, et-xmlfile), Apache-2.0 mit LLVM-Ausnahme (PDFium).

Nennungen von Copyleft-Lizenzen, je mit Erklärung in `core/lieferumfang.json`:

| Bestandteil | Genannt | Bedeutung |
|---|---|---|
| lxml | LGPL | LICENSES.txt nennt iconv (LGPL 2.1) als Bestandteil der amtlichen fertigen Pakete. Für die Auslieferung wird lxml ohne libiconv selbst gebaut (tools/lxml_eigenbau.py); der Lizenztext des Quellpakets bleibt gleich. |
| lxml | GPL | LICENSES.txt nennt das Testskript test.py des Quellbaums (GPL). Es ist nicht Teil des installierten Pakets. |
| pillow | GPL | FreeType steht unter der FTL oder der GPL nach Wahl, genutzt wird die FTL. Der Abschnitt zu XZ Utils zählt GPL-Texte für Skripte auf, die nicht in liblzma stecken. |
| pillow | LGPL | Der Abschnitt zu XZ Utils nennt LGPL nur für getopt_long in den Befehlszeilenwerkzeugen; liblzma selbst ist gemeinfrei. |
| pypdfium2 | GPL | Der ICU-Text nennt autoconf-Hilfsskripte des Quellbaums (GPL mit Ausnahme), die nicht in der Bibliothek stecken. Die LLVM-Ausnahme im Text zu llvm-libc erwähnt die GPLv2 nur zur Verträglichkeit. |
| pypdfium2 | CC-BY | CC-BY-4.0 gilt laut Paketbeschreibung für Dokumentation und Beispiele von pypdfium2, nicht für die ausgelieferte Bibliothek. |
| et-xmlfile | GPL | Der Text der PSF-Lizenz erklärt deren Verträglichkeit mit der GPL; kein GPL-Bestandteil. |
| typing-extensions | GPL | Der Text der PSF-Lizenz erklärt deren Verträglichkeit mit der GPL; kein GPL-Bestandteil. |
| reportlab | GPL, LGPL | Texte zur Schrift DarkGarden; nach `tools/schriften_beschneiden.py` sind Schrift und Texte entfernt. |
| Rust-Baustein self_cell (cryptography) | GPL, LGPL | Wahlweise Apache-2.0 oder GPL-2.0; gewählt ist Apache-2.0. |
| Rust-Baustein fortanix-sgx-abi (Standardbibliothek) | MPL | Nur für das Ziel Intel SGX; nicht in den Dateien für Linux, macOS und Windows. |
