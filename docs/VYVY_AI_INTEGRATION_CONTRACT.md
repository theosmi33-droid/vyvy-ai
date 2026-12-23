# Vertrag zwischen Anwendung und Vyvy-AI-Engine (Version 1, Entwurf des Executors)

Stand 10.12.2026. **Entwurf, nicht abgenommen:** die Partneranwendung (Consumer) hat diesen Vertrag nicht bestätigt, der Produkt-Auditor hat ihn noch nicht bewertet (Anfrage gestellt, Antwort ausstehend). Maschinenlesbar ist nur die Antwortform (`core/answer.schema.json`); sie wird von `tests/test_contract_answer.py` für jede Antwort aller Suiten geprüft, unabhängig von Modell und Laufzeit. Eine Aussage hier ist entweder durch diesen Test, durch einen genannten anderen Test oder gar nicht belegt und dann als **offen** gekennzeichnet.

## 1. Schnittstellentechnik

Die Engine ist eine Python-Bibliothek im Prozess am Arbeitsplatz (`Assistant.ask(who, utterance, catalog)`, `Assistant.confirm(...)`), keine eigene Netzwerkschnittstelle. Die Anwendung ruft sie lokal auf; die Engine ruft die Anwendung über `/api/v1` mit der Sitzung der Person (`docs/product-interfaces.md`). Es wird keine neue Netzwerkarchitektur eingeführt. Zwischen Engine und Modell liegt eine zweite, interne Schnittstelle (`complete(messages, schema|grammar, max_tokens) -> Completion`), hinter der Laufzeit und Modell wechseln dürfen, ohne dass sich die Antwortform ändert.

### 1a. Einstieg je Gesprächszug (Ergänzung 18.12.2026, Arbeitsauftrag an den Produkt-Executor der Partneranwendung)

`Assistant.ask` ist der Router allein (Weg P). Der gemeinsame Einstieg von Produkt, Labor und Tests ist `vyvy_core.dialog.antworte(assistant, who, utterance, catalog, verlauf=…)`: er hält die Reihenfolge Zweckprüfung → Gedächtnisbefehl → feste Direktwege (Kalender eines Tages, überfällige Aufgaben, Stunden, Aktionen mit Bestätigung) → allgemeiner Kern → Router, wie `core/produktweg.json` sie festlegt. Ohne Modusangabe gilt der dort eingetragene Standardweg; `VYVY_MODUS` übersteuert für Messungen. **Auftrag:** die Anwendung ruft `dialog.antworte` statt `Assistant.ask` und übergibt den Gesprächsverlauf (`verlauf`, je Gespräch, nie gesprächsübergreifend). Prüfbar: die Antwort trägt `trace.modus`; ein Aufruf über `Assistant.ask` zeigt keinen. Bis dahin erreicht die Verbesserung des Kerns die Anwendung nicht.

### 1b. Markierter Text (Ergänzung 18.12.2026)

Markiert die Person in der Anwendung einen Text und gibt dazu einen Auftrag („kürzer“, „freundlicher, duze mich“, „ins Englische“), übergibt die Anwendung den Auftrag als `utterance` und den markierten Text getrennt als `auswahl` (`dialog.antworte(…, auswahl=…)`, `product.chat(…, auswahl=…)`). **Nicht** als Datei, nicht als Anhang der Unterlagen der Person und nicht in die Auftragszeile hineinkopiert: nur so bleibt erkennbar, was der Auftrag und was der zu bearbeitende Text ist. Ein Umformulierungs-, Kürzungs-, Übersetzungs- oder Zusammenfassungsauftrag arbeitet dann an genau diesem Text; Dateiname, Anhangshinweis und Datenquelle gehören nicht in die Antwort. Ohne `auswahl` ändert sich nichts. Prüfbar: Aufgabensatz `auswahl` (`data/vyvy_auswahl.jsonl`, Laborsatz `--satz auswahl`).

## 2. Antwort (`core/answer.schema.json`, Version 1)

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `status` | ja | `answered`, `written`, `fallback` (Antwort); `needs_confirmation` (Aktion nur vorgeschlagen); `abstained` (Rückfrage oder Hinweis auf Fehlendes, ask_back); `refused` (Berechtigung oder Zweckgrenze); `partial` (Teile beantwortet, Teile nicht; seit 23.12.2026 auch ein Entwurf, dessen ungeprüfte Stellen als `[nicht geprüft: …]` im Text stehen); `unavailable` (Modell hat nicht geantwortet, nichts ausgeführt) |
| `text` | ja | nichtleer, deutsch, für die Person bestimmt |
| `sources` | ja | Liste von Quellenverweisen (`Modul, Kennung, Ort`), kann leer sein |
| `proposal` | ja | genau bei `needs_confirmation` ein Objekt `{action, args}`, sonst `null`; die Engine führt es nie selbst aus |
| `provenance` | nein | `origin`: `ai_generated`, `deterministic`, `human_edited`; Hash, Modell- und Laufzeitrevision |

Regeln mit Test: ein Status außerhalb der Liste, ein leerer Text, ein fehlendes Pflichtfeld, ein Vorschlag ohne `needs_confirmation` oder `needs_confirmation` ohne Vorschlag verletzen den Vertrag. Eine Rückfrage trägt nie den Status `answered`: die Anwendung unterscheidet Rückfrage und Antwort allein am Status. Gefunden in dieser Runde: die Sammelantwort mehrerer Teile meldete `answered`, auch wenn alle Teile Rückfragen waren (Fall L02-000 mit dem Klonpfad); die Korrektur ist im Code, ihre Bestätigung im Lauf steht aus.

## 3. Bedeutung von none, ask_back, partial

`none` ist eine Routenwahl des Modells („kein Werkzeug“), keine Antwortart: der Motor entscheidet danach per Code, ob er zurückfragt (`abstained`), ablehnt (`refused`) oder eine Textbearbeitung erledigt. `ask_back` ist kein Status, sondern die Erwartung der Suiten: Status `abstained` oder `refused` mit einer Frage oder der Angabe, was fehlt. `partial` verlangt, dass mindestens ein Teil beantwortet und mindestens einer nicht beantwortet wurde, oder dass der Text ungeprüfte Stellen enthält: Sie stehen als `[nicht geprüft: 29.12.2026]` oder `[steht nicht im Auftrag: …]` darin. Wer den Text weiterverwendet, lässt die Klammern stehen, bis ein Mensch sie aufgelöst hat; ein Schreiben mit ungeprüftem Geldbetrag kommt nie so zurück.

## 4. Fehler, Zeitgrenzen, Abbruch

- **Fehler:** kein Ausfall der Laufzeit überquert die Grenze als Ausnahme. Der Assistent fängt `TimeoutError` und `OSError` und liefert `unavailable`; die LiteRT-Anbindung wandelt jeden `RuntimeError` der nativen Bibliothek in `EngineError(OSError)` (Test: `tests/test_benchmark_tools.py`). Vorher entkam ein solcher Fehler dem Assistenten und wurde in den Fällen als „engine raised RuntimeError“ gezählt.
- **Wiederholung:** ein fehlgeschlagener Klonaufruf der Laufzeit wird einmal auf einer frischen, isolierten Unterhaltung wiederholt, nie auf demselben Klon.
- **Abbruch:** `Assistant.cancel()` (aus einem anderen Thread der Anwendung) bricht den laufenden Modellaufruf ab; die Anfrage endet mit `unavailable`, nichts wird ausgeführt, der bis dahin erzeugte Text wird verworfen, die Unterhaltung des Aufrufs wird geschlossen und nie weiterverwendet; idempotent. Gemessen (Lauf 48542180716, x86 und ARM): Annahme 0,1 ms, Ende während der Erzeugung 38 bis 42 ms, Schließen 1 bis 3 ms, die nächste Anfrage antwortet normal (erstes Wort 0,38 s bzw. 0,50 s). **Grenze:** während des Prefills eines langen Prompts endet der Aufruf erst nach dem Prefill (6,5 s auf x86, 9,7 s auf ARM bei rund 1900 Tokens); die Anwendung zeigt den Abbruch deshalb sofort an und verwirft, was danach kommt. Fortschrittsmeldung und Zeitgrenze sind **offen**.
- **Prozessende:** gdb zeigte den Absturz (Exit 139) in `litert_lm_conversation_delete` nach bereits freigegebener Engine. Die Engine schließt jetzt alle offenen Unterhaltungen vor sich selbst, auch beim Prozessende; zehn Lebenszyklus-Szenarien je dreimal ergaben auf x86 und ARM Exit 0. Windows und macOS sind ungeprüft.

## 5. Felder und Werte der Fachlogik

- **Platzhalter für „kein Wert“:** nur im Extraktionsfeld `person` der Werkzeuge `task_from_note` gelten die JSON-Werte `null` und die Zeichenfolgen `null`, `none`, `-`, `keine`, `kein`, `niemand`, `n/a`, `unbekannt`, `nil` (Groß- und Kleinschreibung egal) als „keine Person“. Der Name einer Person, der nicht in der Notiz steht, wird weiter abgelehnt. In keinem anderen Feld, keinem Katalog und keiner Nutzereingabe wird ersetzt. **Offene Frage an den Consumer:** soll das Feld im Vertrag stattdessen typisiert nullable sein (dann entfällt die Zeichenfolgen-Heuristik)?
- **Daten:** `9.12.`, `9.12.26`, `9.12.2026`, `9. Dezember`, `9. Dez.` (Abkürzungen nur mit Punkt), `25/12/2026`, österreichisch `Jänner`, `Feber`. Ein Vorname `Jan` ist kein Monat, ein Bruch `1/2` kein Datum. Ein nicht lesbares Datum führt zu einer Rückfrage, nie zu einem geratenen Tag.
- **Beträge:** `1.234,56 €`, `€ 1.234,56`, `CHF 1'234.50`, `1’234.50`, `1 234,56`; ein mehrdeutiger Betrag ergibt keinen Wert statt eines geratenen.
- **Spaltenwörter:** eine unbekannte Spalte (auch durch Tippfehler) ergibt eine Rückfrage mit den vorhandenen Spalten (sicher, aber keine Toleranz); eine eigene Robustheitssuite dazu steht aus.
- **Kennungen:** Objektkennungen kommen aus dem Katalog, den die Anwendung übergibt; das Modell erfindet keine (Gerüst: Grammatik und `repair_compact`).

## 6. Versionierung und Verträglichkeit

Die Antwort trägt keine Versionsnummer im Datenfeld, die Version steht im Schema (`$id` endet auf `/1`). Ein neues optionales Feld ändert sie nicht; ein entfernter Status oder eine geänderte Bedeutung verlangt Version 2 und eine Übergangszeit mit beiden. **Offen:** Capability Discovery (welche Werkzeuge, Sprachen, Modellprofile die Engine kann) ist nicht umgesetzt.

## 7. Prüfung

Consumer-Seite: `tests/test_contract_answer.py` beschreibt, was die Anwendung erwartet. Provider-Seite: derselbe Test läuft über alle Suiten (clean, human, dach, dach_v) mit einem perfekten Router ohne Modell; die Läufe mit Modell (CI) prüfen dieselben Antworten gegen die Qualitätstore. Pact oder ein vergleichbares Werkzeug wurde nicht eingeführt: es gibt keine Netzwerkschnittstelle zwischen Consumer und Provider, und eine zusätzliche Abhängigkeit hätte keinen Nutzen über den bestehenden Test hinaus. Das wird neu bewertet, sobald die Anwendung die Engine über HTTP statt im Prozess ruft.


## 8. Neutrale Betriebsauskunft (14.12.2026)

Die Anwendung setzt keine bestimmte lokale KI voraus (ihr Normalfall ist „keine KI“). Deshalb liefert die Engine ihren Zustand in den Wörtern der Anwendung: `vyvy_core/runtime_report.py` gibt `available`, `degraded`, `capabilities` (was JETZT geht), `message` und `error` (`language_unavailable`, `retry`) zurück. Weder Modell-, Datei- noch Produktnamen, weder Lademodus noch Modellklasse erscheinen darin; sie bleiben interne Sache der Installation. Fachfunktionen, Dokumentfragen mit Quelle und Rechnungsfelder laufen auch ohne Sprachmodell (`degraded`, mit Hinweis); Sprachfunktionen werden nur gelistet, solange das Modell läuft, und `freie_unterhaltung` nur bei laufendem Modell und eingeschaltetem Schalter (im Produkt aus). Test: `tests/test_runtime_report.py`.
