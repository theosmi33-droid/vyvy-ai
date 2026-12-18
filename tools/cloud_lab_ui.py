"""Mobile Chat-Oberfläche des Cloud-Labors (Gradio, Safari und Chrome auf dem Handy): Chatverlauf über die volle Höhe, Eingabe unten mit Anhängen und Mikrofon, Streaming, Abbrechen, Kopieren und Daumen je Antwort;
alles Weitere (Gespräche, Modell, Antwortweg, Websuche, Lernen, Messwerte, Bewertung, Diagnose, Löschen) hinter „Einstellungen“ in der Seitenleiste.

Experimentelle Entwicklungs- und Testumgebung. Der veröffentlichte Umfang (Release 1.0, Ablauf A11) bleibt unverändert; Anhänge, Audio, Modellvergleich und Streaming sind hier als experimentell gekennzeichnet.
Alles liegt im Arbeitsspeicher; hochgeladene Dateien werden sofort nach dem Lesen aus dem temporären Ordner von Gradio entfernt.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import gradio as gr

from cloud_lab import TAGS, Lab

CLASSES = {"Vyvy AI Edge · 4 GB": "edge", "Vyvy AI Professional · 8 GB": "professional"}
MODES = {"Vyvy AI (Produkt)": "A", "Ohne Produktkern (gleiche Datei)": "B", "Rohmodell (offizielle Gemma-Datei)": "C", "Vergleich A, B, C nacheinander": "ABC"}
LABEL = {"A": "Vyvy AI", "B": "Ohne Produktkern", "C": "Rohmodell"}
HEAD = ('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content"><meta name="theme-color" content="#14532d">'
        '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default">')
BRAND = "#1f6f50"  # the lab's one accent colour (a calm green); no gradients, no purple or indigo defaults
CSS = """
:root {--vy-accent: #1f6f50; --vy-muted: #5b6770;}
.gradio-container {max-width: 820px !important; margin: 0 auto !important; padding: 0 10px env(safe-area-inset-bottom) 10px !important;}
footer {display: none !important;}
textarea, input, select {font-size: 16px !important;}            /* iOS does not zoom into a field of 16 px */
button {min-height: 44px; border-radius: 6px !important;}       /* touch target, small fixed radius, no pill */
*:focus-visible {outline: 3px solid var(--vy-accent) !important; outline-offset: 2px;}
.gradio-container {overflow-x: hidden !important; width: 100% !important; max-width: min(820px, 100vw) !important; box-sizing: border-box;}
#vy-chat, #vy-input, #vy-head {width: 100% !important;}
main.fillable, main.app {padding-left: 0 !important; padding-right: 0 !important;}   /* the sidebar reserves 32 px on both sides; the header leaves room for its toggle instead */   /* the column keeps its width when the first message arrives */
.sidebar-parent {padding-left: 0 !important; margin-left: 0 !important; width: 100% !important; max-width: 100% !important; box-sizing: border-box; transform: none !important;}   /* the sidebar's toggle sits in the header, the page never gets wider than the screen */
#vy-head {display: flex; flex-wrap: nowrap !important; align-items: center; gap: 8px; position: sticky; top: 0; z-index: 5; background: var(--body-background-fill); padding: 8px 0 6px 36px;}
#vy-head > * {min-width: 0 !important; flex: 0 1 auto !important; width: auto !important;}
#vy-head > #vy-chip {flex: 1 1 auto !important;}
#vy-head > .vy-title {flex: 0 0 auto !important;}
#vy-head > #vy-settings-btn {flex: 0 0 auto !important; padding: 0 12px !important; margin-left: auto !important;}
#vy-head .vy-title, #vy-head .vy-title * {font-weight: 650; font-size: 18px; margin: 0; white-space: nowrap;}
#vy-chip, #vy-chip * {color: var(--vy-muted); font-size: 13px; margin: 0; min-width: 0 !important; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
#vy-settings-btn {flex: 0 0 auto; min-width: 44px; max-width: 140px;}
#vy-chat {height: calc(100dvh - 215px) !important; min-height: 320px; border: none !important;}
#vy-chat .message {font-size: 16px; line-height: 1.5;}
#vy-tools {gap: 10px; align-items: center; margin-top: -4px; flex-wrap: nowrap !important;}
#vy-tools > * {flex: 0 0 auto !important;}
#vy-tools label span {font-size: 14px;}
#vy-input {position: sticky; bottom: 0; z-index: 5; background: var(--body-background-fill); padding-bottom: calc(6px + env(safe-area-inset-bottom));}
.vy-note {color: var(--vy-muted); font-size: 13px;}
.warn {color: #b42318; font-weight: 600;}
@media (max-width: 640px) {
  .gradio-container {padding: 0 6px env(safe-area-inset-bottom) 6px !important;}
  #vy-head > #vy-chip {display: none !important;}          /* the status is in the settings on a phone */
  #vy-chat {height: calc(100dvh - 250px) !important;}
}
"""
EXAMPLES = ["Erkläre mir in zwei Sätzen, was Skonto ist.", "Ein Laptop kostet 849 Euro netto. Was kostet er brutto?", "Schreib eine kurze Terminbestätigung für Dienstag 10 Uhr.", "Welcher Wochentag ist der 24.12.2026?"]


def telemetry_markdown(results: list[dict]) -> str:
    if not results:
        return "Noch keine Antwort."
    rows = []
    for r in results:
        mem = f"{r['memory_pss_mb_peak']} / {r['budget_mb']} MB" if r.get("budget_mb") else f"{r['memory_pss_mb_peak']} MB"
        rows.append(f"- **{LABEL[r['mode']]}** ({r.get('modell', '?')}): {r['seconds']} s gesamt, erstes Token {r.get('ttft_s') or '–'} s, {r['tokens_per_second'] or '–'} Token/s, {r.get('tokens') or '–'} Token, Speicher {mem}"
                    f"{' **ÜBER BUDGET**' if r.get('budget_ueberschritten') else ''}, Werkzeug {r.get('werkzeug') or '–'}, Laden {r.get('lade_s', 0)} s" + (f", Kern: {r['kern']}" if r.get("kern") else ""))
    last = results[-1]
    extra = [f"Produktstand `{last.get('commit', '?')}`, Modell `{last.get('modell_sha256', '?')}`, Profil `{last.get('profil', '?')}`, Modus `{last.get('modus', '?')}`"]
    if last.get("quellen"):
        extra.append("Quellen: " + "; ".join(map(str, last["quellen"])))
    if last.get("zeiten_s"):
        extra.append("Zeiten im Produkt: " + json.dumps(last["zeiten_s"], ensure_ascii=False))
    lg = last.get("language") or {}
    extra.append(f"Sprachsignale: chinesische Zeichen {lg.get('cjk_zeichen', 0)}, englisch auffällig {lg.get('englisch_auffaellig')}, Floskeln {len(lg.get('floskeln', []))}, wiederholte Sätze {lg.get('wiederholte_saetze', 0)}")
    return "\n".join(rows) + "\n\n" + "\n\n".join(extra)


def build_ui(lab: Lab):
    state = {"last": [], "worker": None}

    def code_stand(laufend: str) -> str:
        """The code that really runs (the commit at the start of this process), the one on disk now and whether the last update (git pull --ff-only, errors ignored by lab_run.sh) left the lab behind origin/main."""
        import subprocess

        def git(*args):
            return subprocess.run(["git", *args], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent, timeout=10).stdout.strip()

        try:
            platte, zurueck = git("rev-parse", "--short", "HEAD"), git("rev-list", "--count", "HEAD..origin/main")
        except (OSError, subprocess.SubprocessError):
            return f"Code `{laufend or '?'}` (Stand auf der Platte nicht lesbar)"
        hinweis = ""
        if laufend and platte and laufend != platte:
            hinweis = " — **neuer Stand auf der Platte, Neustart des Labors nötig**"
        elif zurueck.isdigit() and int(zurueck) > 0:
            hinweis = f" — **{zurueck} Änderungen von origin/main fehlen (die Aktualisierung ist nicht durchgelaufen)**"
        return f"Code `{laufend or platte or '?'}`{hinweis}"

    def status_line():
        b = lab.backend
        web = ("Websuche **an**" if lab.web_search else "Websuche **aus**") + (", Lernen **an**" if lab.lernen else ", Lernen **aus**")
        data = f"{web}. " + "Demodaten (synthetisch) **an**" if lab.demo else f"{web}. Kalender, Aufgaben, Mail: **nicht verbunden** (persönlicher Modus, keine Testdaten)"
        if b is None:
            return f"Fester Modellserver (nur Entwicklung). {data}"
        loaded = {"frozen": "eingefrorene Datei", "official": "offizielle Gemma-Datei", "": "nichts geladen"}[b.active]
        weg = lab.antwortweg_wirksam()
        info = f", {code_stand(b.commit)}, Antwortweg `{'Produktstandard ' if getattr(lab, 'produktstandard', False) else 'Vergleich '}{weg[0]}{', mit Rückfall' if weg[1] else ', ohne Rückfall'}`, Profil `{b.meta.get('profil', '?')}`, Datei `{b.meta.get('modell', '?')}` ({b.meta.get('modell_sha256', 'ohne Prüfsumme')}), Modus `{b.meta.get('modus', '?')}`, Server `{b.url}`" if b.active else ""
        return f"Klasse **{b.klass}**, geladen: **{loaded}**{info}. Speicherbudget {b.budget_mb} MB, Spitze der Sitzung {round(lab.peak_mb)} MB" + (" — **ÜBER BUDGET**" if lab.peak_mb > b.budget_mb else "") + f". {data}"

    def session_choices():
        return [(f"{v['title']} ({k})", k) for k, v in lab.sessions.items()]

    def ingest(files, history):
        notes = []
        for p in files or []:
            f = Path(p if isinstance(p, str) else p.get("path", ""))
            try:
                info = lab.add_file(f.name, f.read_bytes())
            finally:
                f.unlink(missing_ok=True)  # Gradio keeps an upload in its own temporary folder: gone as soon as it is read
            notes.append(f"{info['name']}: {info.get('kind', '?')}, {info['status']}" + (f" ({info.get('via')})" if info.get("via") else "") + (f", {info['seconds']} s" if "seconds" in info else ""))
        return notes

    def on_send(message, class_label, mode_label, history):
        history = list(history or [])
        text, files = (message or {}).get("text", "").strip(), (message or {}).get("files") or []
        klass = CLASSES[class_label]
        if lab.backend is not None and klass != lab.backend.klass:
            lab.backend.select(klass)
        notes = ingest(files, history)
        if notes:
            history.append({"role": "assistant", "content": "Angehängt:\n" + "\n".join("- " + n for n in notes)})
        if not text:
            lab.sessions[lab.current]["messages"] = history
            yield gr.update(value=None), history, telemetry_markdown(state["last"]), status_line()
            return
        sess = lab.sessions[lab.current]
        if sess["title"] == "Neues Gespräch":
            sess["title"] = text[:32]
        history.append({"role": "user", "content": text})
        modes = list(MODES[mode_label])
        state["last"] = []
        state.setdefault("idx", {})
        head = (lambda m: f"**{LABEL[m]}**\n\n") if len(modes) > 1 else (lambda m: "")
        for m in modes:
            live = {"text": "", "done": False}
            out: dict = {}

            def work(m=m):
                try:
                    out["r"] = lab.ask(m, text, on_token=lambda t: live.update(text=t))
                except Exception as e:  # noqa: BLE001 - shown in the chat, never silent
                    out["error"] = f"{type(e).__name__}: {str(e)[:300]}"
                live["done"] = True

            th = threading.Thread(target=work, daemon=True)
            th.start()
            history.append({"role": "assistant", "content": head(m) + "_arbeitet …_"})
            while not live["done"]:
                time.sleep(0.2)
                if live["text"]:
                    history[-1] = {"role": "assistant", "content": head(m) + live["text"]}
                yield gr.update(value=None), history, telemetry_markdown(state["last"]), status_line()
            if "error" in out:
                history[-1] = {"role": "assistant", "content": head(m) + f"Fehler: {out['error']}"}
            else:
                r = out["r"]
                state["last"].append(r)
                warn = "\n\n<span class='warn'>Speicherbudget überschritten</span>" if r["budget_ueberschritten"] else ""
                history[-1] = {"role": "assistant", "content": head(m) + f"{r['answer']}{warn}" + ("\n\n_(abgebrochen)_" if r["status"] == "cancelled" else "")}
                state["idx"][len(history) - 1] = r
            sess["messages"] = history
            yield gr.update(value=None), history, telemetry_markdown(state["last"]), status_line()

    def on_stop():
        lab.cancel()

    def on_new():
        lab.new_session()
        return [], gr.update(choices=session_choices(), value=lab.current), telemetry_markdown([])

    def on_pick(sid):
        if sid in lab.sessions:
            lab.current = sid
            return lab.sessions[sid]["messages"]
        return []

    def on_rate(tags, expected, note, which):
        if not state["last"]:
            return "Noch keine Antwort zum Bewerten."
        if not tags:
            return "Bitte eine Kategorie wählen."
        lab.rate(state["last"][min(int(which), len(state["last"]) - 1)], tags, expected, note)
        return f"{len(lab.ratings)} Bewertung(en) gemerkt (nur im Arbeitsspeicher)."

    def on_report(confirmed):
        if not confirmed:
            return None, "Bitte zuerst bestätigen, dass Sie den Bericht gelesen haben und weitergeben wollen."
        rep = lab.report()
        p = Path(tempfile.mkdtemp(dir=os.environ.get("GRADIO_TEMP_DIR"))) / "vyvy-lab-bericht.json"
        p.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        return str(p), "Bericht erstellt" + (f"; entfernt wurden: {', '.join(rep['bereinigt'])}" if rep["bereinigt"] else "; keine sensiblen Muster gefunden") + ". Bitte vor der Weitergabe lesen."

    def on_clear_files():
        lab.clear_files()
        return [], gr.update(choices=session_choices(), value=lab.current), "Anhänge und Gespräche gelöscht."

    def on_learn(on):
        lab.set_lernen(on)
        return status_line()

    series = {"log": [], "thread": None, "report": None}

    def on_series_start():
        import threading
        from pathlib import Path

        import lab_messreihe

        if series["thread"] is not None and series["thread"].is_alive():
            return "Die Messreihe läuft bereits."
        series["log"] = []

        def work():
            try:
                out = Path.home() / "lab-data"
                out.mkdir(exist_ok=True)
                series["report"] = lab_messreihe.run(lab, out / "messreihe.json", log=lambda m: series["log"].append(m))
                series["log"].append("FERTIG: " + json.dumps(series["report"]["zusammenfassung"], ensure_ascii=False))
            except Exception as e:  # noqa: BLE001
                series["log"].append(f"ABGEBROCHEN: {type(e).__name__}: {str(e)[:200]}")

        series["thread"] = threading.Thread(target=work, daemon=True)
        series["thread"].start()
        return "Messreihe gestartet; Stand mit dem zweiten Knopf."

    def on_series_state():
        return "\n".join(series["log"][-40:]) or "Noch nichts gelaufen."

    def on_web(on):
        lab.set_web(on)
        return status_line()

    def on_demo(on):
        lab.set_demo(on)
        return [], gr.update(choices=session_choices(), value=lab.current), status_line(), ("Demodaten eingeschaltet (synthetischer Kalender, Aufgaben, Mail); Gespräche und Anhänge wurden zurückgesetzt." if on else "Demodaten aus: es sind keine Datenquellen verbunden; Gespräche und Anhänge wurden zurückgesetzt.")

    def model_files():
        import lab_models
        from vyvy_core import runtime_launcher as rl

        rows = []
        for klass, pid in (("edge", "edge-4gb/main/gemma-4-e2b-q40-ple-q3"), ("professional", "professional-8gb/main/gemma-4-e4b-q40-ple-q3")):
            m = rl.load_profile(pid)["model"]
            f = Path.home() / "lab-models" / klass / m["file"]
            rows.append(f"- **{klass}**: " + (f"vorhanden, {f.stat().st_size / 1e9:.2f} GB (Sollgröße {m['bytes'] / 1e9:.2f} GB), SHA-256 wird beim Start gegen das Profil geprüft" if f.is_file() else f"**fehlt** ({f})"))
        _ = lab_models
        return "\n".join(rows)

    def on_model_status():
        import lab_models

        try:
            tags = json.loads(lab_models.api_run(["release", "list", "--repo", lab_models.DEFAULT_REPO, "--limit", "3"]))
            access = "Zugriff auf das Archiv: **ja** (lesend), Releases: " + ", ".join(t["tagName"] for t in tags[:3])
        except SystemExit as e:
            access = "Zugriff auf das Archiv: **nein**: " + str(e)[:240]
        return model_files() + "\n\n" + access

    def on_restore(which):
        import subprocess

        pid = {"edge": "edge-4gb/main/gemma-4-e2b-q40-ple-q3", "professional": "professional-8gb/main/gemma-4-e4b-q40-ple-q3"}[which]
        p = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "lab_models.py"), "restore", "--profile", pid, "--dest", str(Path.home() / "lab-models" / which)], capture_output=True, text=True, timeout=3000)
        return (p.stdout.strip().splitlines() or [""])[-1] + ("\n" + p.stderr.strip()[-600:] if p.returncode else "")

    def on_update():
        import subprocess
        import threading

        p = subprocess.run(["git", "pull", "--ff-only"], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent, timeout=120)
        threading.Timer(2.0, lambda: os._exit(0)).start()  # the loop of tools/lab_run.sh starts the lab again with the new code
        return "Aktualisiert: " + (p.stdout.strip().splitlines() or ["keine Meldung"])[-1][:160] + (" | " + p.stderr.strip()[-200:] if p.returncode else "") + ". Das Labor startet in wenigen Sekunden neu; Seite danach neu laden."

    def on_wipe():
        lab.reset()
        return [], gr.update(choices=session_choices(), value=lab.current), telemetry_markdown([]), "Alles gelöscht: Gespräche, Anhänge, Bewertungen."

    theme = gr.themes.Base(primary_hue=gr.themes.Color(c50="#eef6f2", c100="#d5ebe0", c200="#acd6c2", c300="#7fbe9f", c400="#4f9f7b", c500="#1f6f50", c600="#1a5e44", c700="#154c37", c800="#103a2a", c900="#0b281d", c950="#071a13"),
                           neutral_hue="stone", radius_size=gr.themes.sizes.radius_sm, font=["system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"])

    def chip():
        b = lab.backend
        model = b.klass.capitalize() if b is not None else "Entwicklung"
        return model + (" · Websuche an" if lab.web_search else "") + (" · Gedächtnis an" if lab.lernen else "")

    def on_example(ev: gr.SelectData):
        return {"text": ev.value["text"] if isinstance(ev.value, dict) else str(ev.value), "files": []}

    def on_like(ev: gr.LikeData):
        r = state.get("idx", {}).get(ev.index[0] if isinstance(ev.index, (list, tuple)) else ev.index)
        if r is None:
            return "Zu dieser Nachricht gibt es keine Messung."
        lab.rate(r, ["Gut"] if ev.liked else ["Fehlerhaft"])
        return f"Danke, Bewertung gemerkt ({len(lab.ratings)} insgesamt)."

    with gr.Blocks(title="Vyvy AI", head=HEAD, css=CSS, analytics_enabled=False, delete_cache=(60, 300), theme=theme, fill_height=True) as demo:
        with gr.Sidebar(label="Einstellungen", open=False, position="left", width=340) as side:
            new = gr.Button("Neues Gespräch", variant="primary")
            sessions = gr.Dropdown(session_choices(), value=lab.current, label="Gespräche")
            learn_box = gr.Checkbox(label="Gedächtnis: merkt sich nur, was Sie bestätigen („Merke dir: …“, „Was weißt du über mich?“, „Vergiss alles“)", value=lab.lernen)
            demo_box = gr.Checkbox(label="Demodaten (synthetischer Kalender, Aufgaben, Mail)", value=lab.demo)
            with gr.Accordion("Löschen", open=False):
                clear = gr.Button("Anhänge und Gespräche löschen")
                wipe = gr.Button("Alles löschen (auch Bewertungen)", variant="stop")
            with gr.Accordion("Diagnose (für Entwicklung)", open=False):
                mode = gr.Dropdown(list(MODES), value=list(MODES)[0], label="Antwortweg (Vergleich mit dem Rohmodell)")
                status = gr.Markdown(status_line(), elem_classes="vy-note")
                with gr.Accordion("Messwerte", open=False):
                    tel = gr.Markdown(telemetry_markdown([]))
                with gr.Accordion("Bewerten und Bericht", open=False):
                    which_n = gr.Number(value=0, label="Antwort Nr. (Vergleich: 0 Vyvy, 1 ohne Kern, 2 Rohmodell)", precision=0)
                    tags = gr.CheckboxGroup(TAGS, label="Kategorie")
                    expected = gr.Textbox(label="Erwartet (optional)")
                    note = gr.Textbox(label="Anmerkung (optional)")
                    rate_btn = gr.Button("Bewertung merken")
                    ok = gr.Checkbox(label="Ich habe die Texte gelesen und gebe den Bericht weiter")
                    report_btn = gr.Button("Bereinigten Bericht erstellen")
                    report_file = gr.File(label="Bericht")
                with gr.Accordion("Modelle, Messreihe, Aktualisieren", open=False):
                    mstat = gr.Markdown("")
                    mcheck = gr.Button("Modelldateien und Archivzugriff prüfen")
                    which = gr.Radio(["edge", "professional"], value="edge", label="Klasse")
                    mrestore = gr.Button("Eingefrorene Datei aus dem privaten Archiv holen und prüfen")
                    mout = gr.Textbox(label="Ergebnis", lines=3)
                    sstart = gr.Button("Messreihe starten (dauert lange)")
                    sstate = gr.Button("Messreihe: Stand anzeigen")
                    sout = gr.Textbox(label="Messreihe", lines=8)
                    upd = gr.Button("Aktualisieren und neu starten (neuester Stand)")
                    uout = gr.Markdown("")
            msg = gr.Markdown("", elem_classes="vy-note")
        with gr.Row(elem_id="vy-head", equal_height=True):
            gr.Markdown("Vyvy AI", elem_classes="vy-title", container=False)
            head_chip = gr.Markdown(chip(), elem_id="vy-chip", container=False)
            settings_btn = gr.Button("Einstellungen", elem_id="vy-settings-btn", size="sm", scale=0, min_width=0)
        chat = gr.Chatbot(type="messages", elem_id="vy-chat", show_copy_button=True, show_label=False, render_markdown=True, layout="bubble", feedback_options=("Like", "Dislike"),
                          placeholder="**Wie kann ich helfen?**\n\nFragen, rechnen, schreiben, Dokumente auswerten.",
                          examples=[{"text": e} for e in EXAMPLES])
        box = gr.MultimodalTextbox(placeholder="Nachricht schreiben", file_count="multiple", sources=["upload", "microphone"], show_label=False, submit_btn=True, stop_btn=True, lines=1, max_lines=6, elem_id="vy-input")
        with gr.Row(elem_id="vy-tools", equal_height=True):
            web_box = gr.Checkbox(label="Websuche", value=lab.web_search, container=False, scale=0, min_width=110)
            klass = gr.Dropdown(list(CLASSES), value=list(CLASSES)[0], show_label=False, container=False, interactive=lab.backend is not None, scale=0, min_width=220)
        send = box.submit(on_send, [box, klass, mode, chat], [box, chat, tel, status]).then(chip, None, head_chip)
        box.stop(on_stop, None, None, cancels=[send])
        chat.example_select(on_example, None, box)
        chat.like(on_like, None, msg)
        settings_btn.click(lambda: gr.Sidebar(open=True), None, side)
        new.click(on_new, None, [chat, sessions, tel])
        sessions.input(on_pick, sessions, chat)
        rate_btn.click(on_rate, [tags, expected, note, which_n], msg)
        report_btn.click(on_report, ok, [report_file, msg])
        clear.click(on_clear_files, None, [chat, sessions, msg])
        upd.click(on_update, None, uout)
        mcheck.click(on_model_status, None, mstat)
        mrestore.click(on_restore, which, mout)
        sstart.click(on_series_start, None, sout)
        sstate.click(on_series_state, None, sout)
        web_box.input(on_web, web_box, status).then(chip, None, head_chip)
        learn_box.input(on_learn, learn_box, status).then(chip, None, head_chip)
        klass.input(lambda *_: None, None, None).then(chip, None, head_chip)
        demo_box.input(on_demo, demo_box, [chat, sessions, status, msg])
        wipe.click(on_wipe, None, [chat, sessions, tel, msg])
    return demo


def launch(lab: Lab, port: int, block: bool = True):
    """Private by construction: bound to the loopback address only (the authenticated port forwarding of the codespace is the way in), no share link, no analytics, uploads in a private temporary folder that is
    removed at the end, size limit per file, installable on the home screen (PWA). With `block=False` (acceptance probe) the interface runs in the background and (demo, temporary folder) is returned."""
    import shutil

    private = tempfile.mkdtemp(prefix="vyvy-lab-")
    os.chmod(private, 0o700)
    os.environ.update({"GRADIO_TEMP_DIR": private, "GRADIO_ANALYTICS_ENABLED": "False"})
    demo = build_ui(lab).queue()
    if not block:
        demo.launch(server_name="127.0.0.1", server_port=port, share=False, max_file_size="25mb", show_error=False, quiet=True, pwa=True, prevent_thread_lock=True)
        return demo, private
    try:
        demo.launch(server_name="127.0.0.1", server_port=port, share=False, max_file_size="25mb", show_error=False, quiet=True, pwa=True)
    finally:
        shutil.rmtree(private, ignore_errors=True)
