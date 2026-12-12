# Externe Benchmarks als unabhängige Evaluation: Eignung und Lizenz (Stand 12.12.2026)

**Herkunft und Verlässlichkeit:** Bericht einer lesenden Websuche (Abruf 12.12.2026), vom Forschungsleiter nicht selbst nachgeprüft; der Abruf liefert gefilterte Auszüge, Wortlaute sind vor jeder Verwendung im Original zu prüfen. Klassen: BELEGT (Primärquelle), ABGELEITET, UNBELEGT. Es wurde nichts heruntergeladen, ausgeführt oder angenommen. **Nutzungsbedingungen werden vom Executor nicht angenommen** (Eigentümerentscheid); diese Datei ist eine Belegsammlung, keine Freigabe. Die Benchmarks dienen, wenn überhaupt, der **Bewertung**, nicht dem Training.

| | BFCL (Berkeley Function Calling Leaderboard) | τ-/τ²-Bench (sierra-research/tau2-bench) | GDPval (openai/gdpval) |
|---|---|---|---|
| Lizenz Daten | BELEGT: Apache-2.0 (Karte; „all the models, and data used to train the models are released under Apache 2.0“) | UNBELEGT: keine getrennte Datenlizenz, kein Lizenzabschnitt im README (ggf. gilt MIT) | BELEGT: keine Lizenzangabe im Dataset (Karte, Feld, Tag); das Paper steht unter CC BY 4.0 |
| Lizenz Code | BELEGT: Apache-2.0 (Repository und Paket `bfcl_eval`) | BELEGT: MIT, Copyright 2025 Sierra Research | BELEGT: kein Code-Repository; der automatische Grader ist ein Onlinedienst |
| Drittanteile | Live-Daten ohne genannte Quellen; Multi-Turn-Personas laut Blog aus Persona Hub (cc-by-nc-sa-4.0): Durchschlag auf BFCL UNBELEGT | nur im Voice-Modus (interne Sprach-IDs, externe Realtime-Schnittstellen) | Marken Dritter „nur für Forschung und Bewertung“, reale Personen in Bildern, Urheberrechte der Referenzdateien ungeklärt |
| Bewertung ohne bezahlten Judge | BELEGT: kein LLM-Judge; AST-Abgleich und Zustandsvergleich; lokale Modelle über vLLM oder sglang; Kategorie `web_search` braucht SerpAPI (ausgeschlossen) | Standard braucht Agent-Modell, Nutzersimulator und Judge über Anbieterschnittstellen (Beispiele mit kostenpflichtigen Modellen); deterministisch: `DB` (Hash des Endzustands) und `ACTION`; `COMMUNICATE` ersetzbar durch Substring-Abgleich; lokaler Betrieb UNBELEGT | Nein: Bewertung durch blinde Fachexperten oder einen experimentellen Onlinedienst (Übereinstimmung mit Experten laut Suche 66 %) |
| Sprache | BELEGT: Englisch; Deutsch UNBELEGT | BELEGT: Englisch, Spanisch, Portugiesisch, Hindi, Chinesisch, Koreanisch; kein Deutsch | UNBELEGT |
| Feste Revision | BELEGT: Dataset-SHA `61fc0608cfd831fcfbbaa676ebdfef0ed963eeda` (29.04.2026); Repository-Tag v1.3 = `ea13468e4423454d0c213704fb87cf7cb3990433` | BELEGT: v2.0.0 = `989d3285ae669e49503324bdb9981bf14fccedeb` | BELEGT: SHA `11e7900cdcac61bc4daf59e65feb238acda98fbf` (10.02.2026) |
| Größe | 11,7 MB, 52 Dateien (V3); neuere Kategorien im Repository | 50 Aufgaben je Domäne und Sprache (Text), Voice größer; Repositorygröße UNBELEGT | 220 Aufgaben, 2,29 GB |
| Lokal ohne Internet | teils UNBELEGT (Multi-Turn und Memory über Backends im Code; `web_search` nein) | Simulation mit lokalen Domänenwerkzeugen; Modelle nur über Schnittstellen belegt | Aufgaben sind Prompts plus Dateien, ohne Simulationsumgebung |
| Einschätzung des Berichts | geeignet als lokale Evaluation, nur englisch und ohne Web-Suche; Persona-Hub-Frage offen | nur methodisches Vorbild (DB-Hash des Endzustands); Deutsch fehlt, Standardlauf braucht kostenpflichtige Schnittstellen | nicht geeignet (keine Lizenz, kein Deutsch belegt, Bewertung nur durch Experten oder externen Dienst) |

## Folgerung für VYVY AI

1. **Das Prinzip übernehmen, nicht die Daten:** zustandsbasierte Bewertung (Endzustand statt Wortlaut, wie in τ²-Bench und BFCL Multi-Turn) steckt bereits im eigenen Kompositionsbenchmark (`vyvy_core/cases_composed.py`: berechnete Erwartung aus der Umgebung). Deutsche Büroaufgaben gibt es in keinem der drei.
2. **BFCL** wäre die einzige Option für eine lokale Fremdmessung der Werkzeugwahl (Englisch). Vor jeder Verwendung: Originalwortlaut lesen, Persona-Hub-Frage klären, feste Revision pinnen, in `research/data_sources.json` mit Rolle „nur Abnahme“ eintragen. Die Annahme von Bedingungen ist Sache des Eigentümers. Noch nicht eingetragen.
3. **τ²-Bench** und **GDPval** bleiben methodisches Vorbild (GDPval: Rubrikformat). Kein Lauf, keine Schnittstellenaufrufe, keine Kosten.

## Offene Fragen

1. BFCL: Vererbt Persona Hub (CC BY-NC-SA) auf die Multi-Turn-Daten? Welche Kategorien laufen vollständig ohne Netz?
2. τ²-Bench: Gilt MIT auch für die Daten? Ist ein Lauf ohne bezahlte Schnittstelle (lokaler Server über LiteLLM) belegt?
3. GDPval: Ausdrückliche Lizenz im Paper (Abschnitt A.1.3) oder in den Nutzungsbedingungen von OpenAI? (Die Paper-PDF war für den Abruf zu groß.)
