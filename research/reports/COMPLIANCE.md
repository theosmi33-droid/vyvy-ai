# Compliance-Register

Stand 09.12.2026. Überprüfbare Anforderungen (Compliance by Design). Das Register ordnet Anforderungen technischen Nachweisen zu; es ist KEINE Rechtsberatung und KEIN Konformitätsnachweis. `legal_review` bleibt `offen`, bis der Owner oder qualifiziertes Fachpersonal bestätigt (dann `bestätigt` mit `confirmed_by` und `confirmed_on`). Nachweise werden von tools/compliance_check.py gegen die Dateien geprüft.

24 Anforderungen: 7 umgesetzt, 14 teilweise, 3 offen. Rechtsprüfung bestätigt: 0 von 24.

| Kennung | Bereich | Bezug | Status | Was fehlt |
|---|---|---|---|---|
| DS-01 | Datensouveränität | DSGVO Art. 25; DSG-CH Art. 7 | umgesetzt | - |
| DS-02 | Datensouveränität | DSGVO Art. 5 Abs. 1 lit. a und c; DSGVO Art. 25 | umgesetzt | - |
| DS-03 | Datensouveränität | DSGVO Art. 5 Abs. 1 lit. f; DSGVO Art. 32; DSG-CH Art. 8 | umgesetzt | - |
| DS-04 | Datensouveränität | DSGVO Art. 5 Abs. 1 lit. c; DSGVO Art. 25 | umgesetzt | - |
| DS-05 | Datensouveränität | DSGVO Art. 5 Abs. 1 lit. e; DSGVO Art. 17; DSG-CH Art. 32 | teilweise | Die Fristen sind ein Entwicklungsprofil, keine rechtlich festgelegten Zeiträume. Ob ein Löschverlangen einzelne Protokollzeilen entfernen muss (das bräche die Hash-Kette), ist ungeklärt (docs/ai-act-product-contract.md, „Offen“). Lösch- und Aufbewahrungskonzept je Datenart fehlt als Dokument. |
| DS-06 | Datensouveränität | DSGVO Art. 22; DSG-CH Art. 21; KI-VO Art. 14 (sinngemäß) | umgesetzt | - |
| DS-07 | Datensouveränität | DSGVO Art. 22; BDSG § 31; DSG-CH Art. 21 | teilweise | Zweckwächter ist eine Musterliste und lässt sich durch Umformulierung umgehen; bindend sind die menschliche Bestätigung und das Fehlen jedes Werkzeugs, das eine Bewertung einer Person speichert oder auslöst. Für Hochrisiko-Funktionen braucht es vor einer Aufnahme eine gesonderte rechtliche und technische Prüfung. |
| DS-08 | Datensouveränität | DSGVO Art. 6; DSGVO Art. 28; KI-VO Art. 10 (sinngemäß) | teilweise | Der Schutz der Abnahmedaten ist technisch erzwungen (Trefferprüfung im Vorlauf). Eine Prüfung der Rechtsgrundlage für Kundendaten gibt es nicht, weil bisher keine Kundendaten für Training vorgesehen sind: vor einer ersten Verwendung Rechtsgrundlage und Auftragsverarbeitung schriftlich klären. |
| KI-01 | KI-Verordnung | KI-VO Art. 50 Abs. 1 und 5 | teilweise | Der Hinweistext liegt im Kern; die sichtbare Darstellung gehört zur Oberfläche der Partneranwendung und ist dort nachzuweisen. |
| KI-02 | KI-Verordnung | KI-VO Art. 50 Abs. 2 | teilweise | Ob Metadaten eine wirksame Technik im Sinn des Verhaltenskodex zur Kennzeichnung sind, ist nicht entschieden; Metadaten lassen sich entfernen (Fachprüfung). |
| KI-03 | KI-Verordnung | KI-VO Art. 5; KI-VO Art. 6 und Anhang III | teilweise | Siehe DS-07: Musterliste ist eine Schicht, keine Garantie. Rechtliche Einstufung bleibt der qualifizierten Prüfung vorbehalten. |
| KI-04 | KI-Verordnung | KI-VO Art. 6; KI-VO Anhang III | teilweise | Einordnung ist eine technische Festlegung, keine rechtliche Bewertung; Bestätigung durch Fachpersonal offen. |
| KI-05 | KI-Verordnung | KI-VO Art. 3 (Begriffe Anbieter und Betreiber); KI-VO Art. 26 | teilweise | Rollenzuordnung offen bis zur Prüfung durch Fachpersonal, insbesondere ob eine Änderung der Gewichte die Anbieterrolle für das Modell selbst auslöst (bisher nur Quantisierung, kein Nachtraining). |
| KI-06 | KI-Verordnung | KI-VO Art. 4 | offen | Kein Nutzerhinweis- oder Schulungsmaterial im Repository; in der Oberfläche der Partneranwendung zu liefern. |
| KI-07 | KI-Verordnung | KI-VO Art. 53 (Pflichten der Modellanbieter, hier als Eingangsprüfung) | teilweise | Die Zusammenfassung der Trainingsdaten des Modellanbieters wird bisher nicht je Paket erfasst (Manifest führt sie als UNBELEGT). |
| LI-01 | Lizenzen | Apache-2.0; MIT; Urheberrecht | umgesetzt | - |
| LI-02 | Lizenzen | Apache-2.0 (Lizenztext, NOTICE, Änderungskennzeichnung) | offen | Das Paketformat des signierten Updates enthält noch keine Lizenzdateien; vor der ersten Auslieferung nachrüsten und prüfen. |
| UR-01 | Urheberrecht | UrhG § 44b (Text und Data Mining); KI-VO Art. 53 Abs. 1 lit. c | teilweise | Für die deutsche Wichtungsmatrix werden öffentliche Texte und synthetische Büroaufgaben verwendet; die Lizenz je Textquelle ist nicht je Datei im Manifest erfasst. |
| DA-01 | DACH | Rechtsauskunft; Steuerauskunft | teilweise | Rechts- und Steuerauskünfte werden kontrolliert abgelehnt (Musterliste, durch Umformulierung umgehbar). Eine Antwort aus geprüften, datierten Quellen gibt es noch nicht: dafür fehlt eine gepflegte Wissensbasis im lokalen RAG mit Quelle und Stand in der Antwort. |
| DA-02 | DACH | BDSG § 26; DSG (AT); DSG (CH) | teilweise | Die vorhandene DACH-Suite deckt Deutschland breit ab; Österreich- und Schweiz-Fälle (Zahlenformate, Steuerkennungen, Rechnungsformate, Terminologie) sind Ausbau. Zuordnung der nationalen Datenschutzregeln durch Fachpersonal offen. |
| DA-03 | DACH | DSGVO Art. 30; DSGVO Art. 35; DSG-CH Art. 12 und 22 | offen | Keine Vorlagen im Repository. |
| SO-01 | Souveränität | Eigentum; Urheberrecht | umgesetzt | - |
| SO-02 | Souveränität | Owner-Entscheid 09.12.2026 | teilweise | Repository ist öffentlich; Lauf-Artefakte (vyvy-quant-files, sieben Tage, Ablauf 16.12.2026) sind für angemeldete GitHub-Konten abrufbar, das ist faktisch eine Veröffentlichung auf Zeit. Owner-Entscheid 09.12.2026: Sicherung in der GitHub-Cloud, privat (privates Repository, Release; Arbeitsablauf docs/private-archive/ bereit, noch nicht gelaufen). Keine weiteren keep-Läufe im öffentlichen Repository; EU-Datenresidenz bei GitHub nicht zugesagt. |
| CR-01 | Cyber Resilience Act | Verordnung (EU) 2024/2847 (Cyber Resilience Act) | teilweise | Kein Prozess für die Meldung von Schwachstellen, keine maschinenlesbare Software-Stückliste (SBOM) für Kern und Laufzeit, keine Zusage von Sicherheitsupdates und Dauer; ob und in welcher Rolle Vyvy AI als Hersteller erfasst ist, ist Fachprüfung. |
