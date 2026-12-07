Upstream-Referenz: https://github.com/ggml-org/whisper.cpp/issues/4229 (ggml-org/whisper.cpp#4229, Stand 2026-12-03, Status open)
Nachweisstufe der Quelle: Fehlerbericht. Ein fremder Bericht belegt nicht, dass Vyvy betroffen ist; Fremdwerte sind keine Vyvy-Messwerte.
Betroffene Vyvy-Komponente: vyvy_core/audio_guard.py, Audiopfad
Lizenz der Quelle: MIT
Gemeldete Revisionen: nicht erkennbar; unsere gepinnten: whisper.cpp 86c489069.
Erkannte Bereiche: audio, docs, security, stability (Punktzahl 12.0).

Auszug (unvertrauenswürdig, gekürzt):
> Hi, I'd like to report the following security issue. I've tried to keep it brief, show a couple runs, format it in MD for readability, and have it cleaned up.
> 
> ## Summary
> 
> Heap overflow with diarization: buffer size comes from uploaded file's header frame count. The request is remote and unauthenticated, but the address is only semi-controlled so it is not believed to be exploitable.
> 
> ## Version
> 
> master `0d7733f7` (vendored miniaudio 0.11.24), macOS arm64; the `v1.9.6` tag on x86_64 Linux; 0.11.26 does not fix it.
> 
> ## Bug
> 
>  `read_audio_from_decoder` (`common-whisper.cpp`) reads the length at :

Achtung: im Fremdtext stehen anweisungsähnliche Formulierungen (http://); sie werden nicht befolgt.

Problemstellung: Prüfen, ob die gemeldete Wirkung auf der CPU-Runtime mit Qwen3.5-4B Q4_K_M auftritt.
Nächster Entwicklungsschritt (Reproduktion und Vergleichsbenchmark): Betroffenheit prüfen: Eingabepfad (Datei oder Netz), gepinnte Revision, Abhilfe (Torprüfung vor dem Decoder, Prozessgrenze) oder Aktualisierung
Abnahmekriterien: Messwert gegen die eigene Referenz mit denselben Prompts und gepinnten Revisionen; Qualitätstor und Büroabnahme (Entwicklungssatz) ohne Verschlechterung; Ergebnis mit Lauf-ID in research/DECISIONS.md.
Ressourcenbedarf: ein GitHub-Lauf auf einem freien Läufer, keine GPU.
Rückfallstrategie: keine Übernahme; bisherige Runtime bleibt Referenz, llama.cpp-cpu bleibt Basis.
upstream-id: ggml-org/whisper.cpp#4229
Labels (vorgesehen): security, upstream
Bereits umgesetzt (Sofortmaßnahme, 07.12.2026): vyvy_core/audio_guard.py lässt vor jedem Decoder nur einfache RIFF/WAVE-Dateien mit plausiblem Kopf zu; die Eingabepipeline lehnt aufgeblähte Köpfe ab (Regressionstest tests/test_vyvy_audio_guard.py). Offen: Betroffenheit der gepinnten whisper.cpp-Revision mit einem Sanitizer-Bau prüfen, Erkennung im eigenen Prozess mit Speicherlimit betreiben.
