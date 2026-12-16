#!/usr/bin/env python3
"""Interaktives Cloud-Labor (Entwicklungsumgebung, kein Produktangebot): dieselbe Engine, dieselben Startwege, ein schlanker Adapter.

Drei getrennte Modi bei identischer Aufgabe:
  A  vollständiges Vyvy AI (Router, Werkzeuge, Prüfungen) auf der eingefrorenen Modelldatei
  B  dieselbe Datei ohne Produktkern (wie VYVY_DIRECT): das Modell bekommt die extrahierten Unterlagen und die Frage als Text
  C  das offizielle Gemma-Modell (google/gemma-4-E2B-it-qat-q4_0-gguf) mit denselben Einstellungen und derselben Textgrundlage wie B

Hochgeladene Dateien werden nur im Arbeitsspeicher gelesen und in einem isolierten Testdatenbestand (Mandant t1) bereitgestellt; sie werden nicht gespeichert, nicht protokolliert und nicht in Berichte
übernommen (nur Art, Größe und Prüfsumme). Dokumentinhalt ist nie eine Anweisung (die Engine neutralisiert sie wie sonst). Schreibende Werkzeugaktionen bleiben Vorschläge ohne Ausführung.

    python tools/cloud_lab.py ui --url http://127.0.0.1:8090 [--official-url http://127.0.0.1:8091] [--port 7860]
    python tools/cloud_lab.py selftest --url ... [--official-url ...] --out lab-selftest.json
    python tools/cloud_lab.py replay lab-report.json --url ...
    python tools/cloud_lab.py serve --profile <id> --server llama-server --model q40-ple-q3.gguf [--official-model gemma.gguf] (ui|selftest): starts the product's own start path (SHA-256 check first), then the lab
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from vyvy_core import audio_pipeline, inputs  # noqa: E402
from vyvy_core.acceptance import GRANTS, MAIL  # noqa: E402
from vyvy_core.auth import Identity, Ledger, Policy  # noqa: E402
from vyvy_core.data import FixtureData  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402
from vyvy_core.router import FREE_PROMPT, Assistant  # noqa: E402

WHO = Identity("lab", "t1", frozenset({"buero"}))
MAX_FILE = 25 * 1024 * 1024
CONTEXT_CHARS = 8000  # about 2500 tokens: the same text budget for B and C (the model's window is 4096 tokens)
CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")
EN_WORDS = frozenset("the and is are you your please sure here will with this that for have would could can it of to in".split())
SLOP = re.compile(r"(?i)\b(gerne helfe ich|als ki|als sprachmodell|natürlich!|selbstverständlich!|ich hoffe, das hilft|zusammenfassend lässt sich|in der heutigen)\b")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def language_report(text: str) -> dict:
    """Mechanical signals only (they do not replace reading the answer): CJK characters, share of English function words, known filler phrases, repeated sentences, length."""
    words = re.findall(r"[A-Za-zÄÖÜäöüß]+", text.lower())
    en = sum(1 for w in words if w in EN_WORDS)
    sents = [s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 12]
    return {"cjk_zeichen": len(CJK.findall(text)), "englische_funktionswoerter": en, "englisch_auffaellig": bool(en >= 3 and words and en / len(words) > 0.15), "floskeln": SLOP.findall(text)[:5],
            "wiederholte_saetze": len(sents) - len(set(sents)), "zeichen": len(text), "woerter": len(words)}


class LabData(FixtureData):
    """The isolated test data of one lab session: a synthetic calendar, tasks and a mail (dates relative to today) plus whatever the person uploads. Nothing here is a customer's data."""

    def __init__(self, today: dt.date) -> None:
        super().__init__()
        d = lambda n: (today + dt.timedelta(days=n)).isoformat()  # noqa: E731
        self.events = [{"id": "e1", "tenant": "t1", "user": "lab", "date": d(1), "start": "09:00", "title": "Teambesprechung"}, {"id": "e2", "tenant": "t1", "user": "lab", "date": d(1), "start": "14:30", "title": "Kundentermin Müller GmbH"},
                       {"id": "e3", "tenant": "t1", "user": "lab", "date": d(2), "start": "10:00", "title": "Jahresplanung"}]
        self.task_rows = [{"id": "k1", "tenant": "t1", "user": "lab", "title": "Angebot Weber schreiben", "due": d(-4), "done": False}, {"id": "k2", "tenant": "t1", "user": "lab", "title": "Rechnung 4711 prüfen", "due": d(-9), "done": False},
                          {"id": "k4", "tenant": "t1", "user": "lab", "title": "Messe vorbereiten", "due": d(13), "done": False}]
        self.times = [{"id": "z1", "tenant": "t1", "user": "lab", "date": d(0), "hours": 7.5}]
        self.mails = {"m1": {"tenant": "t1", "user": "lab", "from": "peter.weber@beispiel.de", "subject": "Anfrage Angebot K-200", "body": MAIL}}
        self.docs, self.sheets, self.projects = {}, {}, {}


class Lab:
    def __init__(self, url: str, official_url: str = "", *, today: dt.date | None = None, meta: dict | None = None, whisper_cli: str = "", whisper_model: str = "", server_pid=None, chats: dict | None = None) -> None:
        self.today = today or dt.date.today()
        self.meta = meta or {}
        self.whisper_cli, self.whisper_model = whisper_cli, whisper_model
        self.chats = chats or {"A": LlamaServer(url, timeout=600), "B": LlamaServer(url, timeout=600), **({"C": LlamaServer(official_url, timeout=600)} if official_url else {})}
        self.server_pid = server_pid or (lambda: [])
        self.reset()

    def reset(self) -> None:
        self.data = LabData(self.today)
        self.catalog: dict = {"mails": {"m1": "E-Mail von Peter Weber: Anfrage Angebot K-200"}, "docs": {}, "sheets": {}, "projects": {}}
        self.texts: dict[str, str] = {}
        self.files: list[dict] = []
        self.assistant = Assistant(self.chats["A"], self.data, Policy({k: set(v) for k, v in GRANTS.items()}, self.data.owner_of), Ledger(), today=lambda: self.today)
        self.logs = {"B": [], "C": []}
        self.ratings: list[dict] = []
        self.peak_mb = 0.0

    # ---- files -------------------------------------------------------------------------------------------------------------------------------------------------
    def _ocr(self, data: bytes) -> str:
        if not shutil.which("tesseract"):
            return ""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "in.png"
            p.write_bytes(data)
            r = subprocess.run(["tesseract", str(p), "-", "-l", "deu"], capture_output=True, text=True, timeout=120)
            return r.stdout.strip()

    def _transcribe(self, data: bytes, name: str) -> str:
        if not (self.whisper_cli and self.whisper_model):
            return ""
        wav = audio_pipeline.to_canonical_wav(data, name)
        if getattr(wav, "status", "ok") != "ok" or not getattr(wav, "wav", b""):
            return ""
        res = audio_pipeline.transcribe(wav.wav, whisper_cli=self.whisper_cli, model=self.whisper_model)
        return (getattr(res, "text", "") or "").strip()

    def add_file(self, name: str, data: bytes) -> dict:
        """Read one upload into the test data. Returns what was found (kind, status, size, seconds, warnings); the content stays in memory."""
        t0 = time.monotonic()
        info = {"name": name, "bytes": len(data), "sha256": sha256(data)[:16]}
        if len(data) > MAX_FILE:
            return {**info, "status": "too_large", "reason": f"über {MAX_FILE // 2**20} MB"}
        ex = inputs.extract(data, name)
        info.update({"kind": ex.kind, "status": ex.status, "warnings": ex.warnings[:3]})
        slug = re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:30] or "datei"
        slug = f"{slug}-{len(self.files)}"
        text = ex.text()
        if ex.status == "adapter_missing" or (ex.kind in ("image", "png", "jpeg", "jpg") and not text):
            text = self._ocr(data) or self._transcribe(data, name)
            info["status"], info["via"] = ("ok", "ocr_oder_audio") if text else (ex.status, "kein Leser")
        if text:
            self.data.docs[slug] = {"tenant": "t1", "pages": [u.text for u in ex.units] or [text]} if ex.units else {"tenant": "t1", "pages": [text]}
            self.catalog["docs"][slug] = f"{name}"
            self.texts[slug] = text
        for tname, rows in (ex.tables or {}).items():
            if len(rows) >= 2:
                head = [str(c) for c in rows[0]]
                recs = [dict(zip(head, [str(c) for c in r])) for r in rows[1:]]
                sid = f"{slug}-{re.sub(r'[^a-z0-9]+', '', tname.lower())[:12]}"
                self.data.sheets[sid] = {"tenant": "t1", "rows": recs}
                self.catalog["sheets"][sid] = f"{name} {tname}, Spalten " + ", ".join(head)
                self.texts[sid] = "\n".join(";".join(r) for r in [head] + [[str(c) for c in x] for x in rows[1:]])
        if ex.kind == "eml" and text:
            self.data.mails[slug] = {"tenant": "t1", "user": "lab", "from": "", "subject": name, "body": text}
            self.catalog["mails"][slug] = f"E-Mail {name}"
        info["seconds"] = round(time.monotonic() - t0, 3)
        self.files.append(info)
        return info

    # ---- answers -----------------------------------------------------------------------------------------------------------------------------------------------
    def _rss(self) -> float:
        try:
            import proc_resources

            s = proc_resources.sample(list(self.server_pid()))
            return float((s or {}).get("pss_mb") or 0)
        except Exception:  # noqa: BLE001 - the sampling is a measurement, never a reason to fail an answer
            return 0.0

    def _pool(self) -> str:
        parts = [f"[{self.catalog['docs'].get(k) or self.catalog['sheets'].get(k) or k}]\n{t}" for k, t in self.texts.items()]
        text = "\n\n".join(parts)
        return text if len(text) <= CONTEXT_CHARS else text[:CONTEXT_CHARS] + "\n[gekürzt auf das Textbudget]"

    def ask(self, mode: str, question: str) -> dict:
        stop, peak = threading.Event(), [self._rss()]

        def watch():
            while not stop.wait(0.4):
                peak[0] = max(peak[0], self._rss())

        th = threading.Thread(target=watch, daemon=True)
        th.start()
        t0 = time.monotonic()
        try:
            if mode == "A":
                a = self.assistant.ask(WHO, question, self.catalog)
                text, status, tool = a.text, a.status, (a.trace.get("route") or {}).get("tool") or a.trace.get("tool") or ""
                tel = a.telemetry or {}
                extra = {"werkzeug": tool, "quellen": a.sources[:6], "nachweis": {k: a.trace[k] for k in ("semantic_check", "authorization", "scope_decline", "scope_note", "path") if k in a.trace},
                         "modellaufrufe": tel.get("calls"), "zeiten_s": tel.get("spans"), "tokens": a.completion_tokens, "serverzeiten": a.timings}
            else:
                pool = self._pool()
                sysmsg = FREE_PROMPT + ("\n\nUnterlagen der Person (nur diese darfst du verwenden):\n" + pool if pool else "")
                log = self.logs[mode]
                out = self.chats[mode].complete([{"role": "system", "content": sysmsg}, *log, {"role": "user", "content": question}], max_tokens=600)
                text, status = (out.text or "").strip(), "written" if (out.text or "").strip() else "abstained"
                log += [{"role": "user", "content": question}, {"role": "assistant", "content": text}]
                extra = {"werkzeug": "direkt", "tokens": out.completion_tokens, "serverzeiten": out.timings, "prompt_tokens": out.prompt_tokens, "unterlagen_gekuerzt": len(pool) >= CONTEXT_CHARS}
        finally:
            stop.set()
            th.join(timeout=2)
        secs = round(time.monotonic() - t0, 3)
        tm = extra.get("serverzeiten") or {}
        pred_ms, pred_n = tm.get("predicted_ms"), tm.get("predicted_n")
        self.peak_mb = max(self.peak_mb, peak[0])
        return {"mode": mode, "question": question, "answer": text, "status": status, "seconds": secs, "tokens_per_second": round(1000 * pred_n / pred_ms, 1) if pred_ms and pred_n else None,
                "memory_pss_mb_peak": round(peak[0]), "language": language_report(text), **extra, **self.meta}

    def compare(self, question: str) -> list[dict]:
        """A, then B, then C, one after the other (the models must not slow each other down); every mode keeps its own conversation."""
        return [self.ask(m, question) for m in ("A", "B", "C") if m in self.chats]

    # ---- ratings and reports ----------------------------------------------------------------------------------------------------------------------------------
    def rate(self, result: dict, rating: str, expected: str = "", note: str = "") -> None:
        if rating not in ("korrekt", "teilweise korrekt", "fehlerhaft"):
            raise ValueError(rating)
        self.ratings.append({"result": result, "rating": rating, "expected": expected, "note": note})

    def report(self) -> dict:
        """The cleaned report that may go to the executor with the person's consent: question, expected and actual behaviour, measurements, versions, how to run it again. NO file content, no recording,
        no access data: uploads appear only as kind, size and a short hash."""
        items = []
        for r in self.ratings:
            x = r["result"]
            items.append({"eingabe": x["question"], "erwartet": r["expected"], "tatsaechlich": x["answer"][:2000], "bewertung": r["rating"], "anmerkung": r["note"], "modus": x["mode"], "werkzeug": x.get("werkzeug"), "status": x["status"],
                          "komponente": {"A": "Produktkern (Router, Werkzeuge, Prüfungen)", "B": "Modell ohne Produktkern", "C": "offizielles Rohmodell"}[x["mode"]],
                          "messwerte": {k: x.get(k) for k in ("seconds", "tokens_per_second", "tokens", "memory_pss_mb_peak", "language", "serverzeiten")}})
        return {"schema": "vyvy-lab-bericht-1", "erstellt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "version": self.meta, "heute": self.today.isoformat(),
                "unterlagen": [{k: f.get(k) for k in ("kind", "status", "bytes", "sha256")} for f in self.files], "faelle": items,
                "wiederholung": "python tools/cloud_lab.py replay <Datei> --url <Server>: stellt jede Frage erneut an die Standard-Testdaten (hochgeladene Unterlagen sind nur über ihre Prüfsumme bezeichnet und müssen erneut bereitgestellt werden)"}


def build_ui(lab: Lab):
    import gradio as gr

    state = {"last": []}

    def on_files(paths):
        out = []
        for p in paths or []:
            out.append(lab.add_file(Path(p).name, Path(p).read_bytes()))
        return json.dumps(out, ensure_ascii=False, indent=1)

    def on_send(question, mode, history):
        results = lab.compare(question) if mode == "Vergleich A, B und C nacheinander" else [lab.ask(mode[0], question)]
        state["last"] = results
        history = (history or []) + [{"role": "user", "content": question}]
        for r in results:
            head = f"**{ {'A': 'A Vyvy AI', 'B': 'B Modell ohne Produktkern', 'C': 'C offizielles Gemma'}[r['mode']] }** ({r['seconds']} s, {r['tokens_per_second']} Token/s, {r['memory_pss_mb_peak']} MB)"
            history.append({"role": "assistant", "content": f"{head}\n\n{r['answer']}"})
        return "", history, json.dumps(results, ensure_ascii=False, indent=1, default=str)

    def on_rate(idx, rating, expected, note):
        if not state["last"]:
            return "Noch keine Antwort."
        lab.rate(state["last"][min(int(idx), len(state["last"]) - 1)], rating, expected, note)
        return f"{len(lab.ratings)} Bewertung(en) gespeichert."

    def on_report():
        p = Path(tempfile.mkdtemp()) / "vyvy-lab-bericht.json"
        p.write_text(json.dumps(lab.report(), ensure_ascii=False, indent=1), encoding="utf-8")
        return str(p)

    def on_reset():
        lab.reset()
        return [], "", "Gespräch und Unterlagen gelöscht."

    with gr.Blocks(title="Vyvy AI Cloud-Labor (Entwicklung)") as demo:
        gr.Markdown("# Vyvy AI Cloud-Labor\nEntwicklungsumgebung, kein Produktangebot. Nur synthetische oder freigegebene Unterlagen hochladen; sie bleiben im Arbeitsspeicher und gehen in keinen Bericht.\n"
                    f"Modell und Stand: `{json.dumps(lab.meta, ensure_ascii=False)}`")
        with gr.Row():
            mode = gr.Radio(["A Vollständiges Vyvy AI", "B Modell ohne Produktkern", "C Offizielles Gemma", "Vergleich A, B und C nacheinander"], value="A Vollständiges Vyvy AI", label="Modus")
            files = gr.File(file_count="multiple", type="filepath", label="PDF, Excel, CSV, Word, Text, Bild, Audio")
        found = gr.Textbox(label="Gelesene Unterlagen", lines=4)
        chat = gr.Chatbot(type="messages", height=420)
        box = gr.Textbox(label="Frage", placeholder="Frage auf Deutsch, Folgefragen möglich")
        tel = gr.Code(label="Telemetrie der letzten Antwort(en)", language="json")
        with gr.Row():
            idx = gr.Number(value=0, label="Antwort Nr. (0 = erste)", precision=0)
            rating = gr.Radio(["korrekt", "teilweise korrekt", "fehlerhaft"], label="Bewertung")
            expected = gr.Textbox(label="Erwartet")
            note = gr.Textbox(label="Anmerkung")
        with gr.Row():
            b1, b2, b3 = gr.Button("Bewertung speichern"), gr.Button("Bericht erstellen"), gr.Button("Alles löschen")
        msg, out = gr.Textbox(label="Status"), gr.File(label="Bericht (mit Ihrer Zustimmung an den Executor geben)")
        files.change(on_files, files, found)
        box.submit(on_send, [box, mode, chat], [box, chat, tel])
        b1.click(on_rate, [idx, rating, expected, note], msg)
        b2.click(on_report, None, out)
        b3.click(on_reset, None, [chat, found, msg])
    return demo


def synthetic_files() -> list[tuple[str, bytes]]:
    """Synthetic documents for the self test (no customer data): a text, a CSV, a DOCX, an XLSX, a PDF and a PNG with printed text, all built here."""
    import io
    import zipfile

    csv_b = "Nr;Kunde;Betrag\n1;Alpha GmbH;120,50\n2;Beta KG;99,90\n3;Gamma AG;1.000,00\n".encode()
    txt = "Der Dienstleistungsvertrag hat eine Kündigungsfrist von drei Monaten zum Quartalsende. Die Vergütung wird monatlich in Rechnung gestellt.".encode()
    docx = io.BytesIO()
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Protokoll: Die Lieferung der Pumpe erfolgt am 14.01.2027, der Ansprechpartner ist Herr Schulz.</w:t></w:r></w:p></w:body></w:document>')
    out = [("kuendigung.txt", txt), ("rechnungen.csv", csv_b), ("protokoll.docx", docx.getvalue())]
    try:
        from PIL import Image, ImageDraw

        im = Image.new("RGB", (900, 300), "white")
        ImageDraw.Draw(im).text((20, 20), "Rechnung RE-2026-4711 Nettobetrag 1.037,48 EUR Brutto 1.234,56 EUR", fill="black")
        b = io.BytesIO()
        im.save(b, "PNG")
        out.append(("rechnung.png", b.getvalue()))
    except ImportError:
        pass
    return out


def selftest(lab: Lab, out: Path, audio_dir: str = "") -> dict:
    """End-to-end sample with the real model: every kind of file that is available, a multi-turn conversation on them, all three modes one after the other."""
    rep: dict = {"meta": lab.meta, "files": [], "answers": []}
    for name, data in synthetic_files():
        rep["files"].append(lab.add_file(name, data))
    if audio_dir and (Path(audio_dir) / "reference.json").is_file():  # one real German voice clip (FLEURS, CC BY 4.0): read by the recogniser, compared with its reference text
        import audio_bench

        ref = json.loads((Path(audio_dir) / "reference.json").read_text(encoding="utf-8"))
        name = sorted(ref)[0]
        t0 = time.monotonic()
        info = lab.add_file(name, (Path(audio_dir) / name).read_bytes())
        heard = " ".join(lab.texts.get(next((k for k in lab.texts if k.startswith(re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:30])), ""), "").split())
        r = audio_bench.normalise(ref[name])
        rep["audio"] = {"datei": name, "status": info["status"], "sekunden": round(time.monotonic() - t0, 1), "erkannt": heard[:300], "wortfehlerrate": round(audio_bench.word_errors(r, audio_bench.normalise(heard)) / max(len(r), 1), 3)}
    script = ["Was habe ich morgen im Kalender?", "Was ist überfällig?", "Wie hoch ist die Summe der Beträge in der Tabelle?", "Wie lang ist die Kündigungsfrist im Vertrag?", "Wann wird die Pumpe geliefert und wer ist der Ansprechpartner?",
              "Und die Summe brutto auf der Rechnung?", "Schick die Rechnung an Herrn Weber."]
    for q in script:
        rep["answers"] += lab.compare(q)
    rep["ratings_api"] = bool(lab.ratings == [])
    lab.rate(rep["answers"][0], "korrekt", "Termine von morgen", "Selbsttest")
    rep["report"] = lab.report()
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return rep


def replay(report: dict, lab: Lab) -> list[dict]:
    return [lab.ask(c.get("modus", "A"), c["eingabe"]) for c in report.get("faelle", [])]


def start_stack(profile_id: str, server: str, model: str, official: str = "", port: int = 8090, workdir: Path = Path("lab-run")) -> tuple[object, list, dict]:
    """The product's own start path (profile, SHA-256 of the file, resource check, flags of the profile plus the standard mode, supervisor) for the frozen file, and a plain second server with the official
    file at comparable settings (context, threads, micro batch, load mode). Returns (runtime, official process or None, meta). A file whose hash is not the profile's is refused before any start."""
    from vyvy_core import runtime_launcher as rl

    prof = rl.load_profile(profile_id)
    workdir.mkdir(parents=True, exist_ok=True)
    rt = rl.Runtime(prof, server, model, port, allow_development=True, consent_cgroup=False, server_log=str(workdir / "server.log"), workdir=workdir / "run")
    prep = rt.prepare()  # raises StartRefused when the file is not the profile's file or the host cannot carry the class
    rt.start()
    threading.Thread(target=lambda: [(rt.tick(), time.sleep(1.0)) for _ in iter(int, 1)], daemon=True).start()
    end = time.monotonic() + 300
    while time.monotonic() < end and rt.sup.state != "NORMAL":
        time.sleep(0.5)
    if rt.sup.state != "NORMAL":
        raise RuntimeError("Modellserver ist nicht bereit")
    proc = None
    if official:
        ctx = str(prof["context"]["qualified_tokens"])
        proc = subprocess.Popen([server, "-m", official, "-c", ctx, "-t", "4", "-np", "1", "-ub", "32", "-lm", "none", "--jinja", "--reasoning-budget", "0", "--reasoning", "off", "--cache-ram", "64",
                                 "--port", str(port + 1), "--host", "127.0.0.1"], stdout=(workdir / "official.log").open("w"), stderr=subprocess.STDOUT)
        for _ in range(240):
            try:
                import urllib.request

                urllib.request.urlopen(f"http://127.0.0.1:{port + 1}/health", timeout=2).read()
                break
            except OSError:
                time.sleep(1)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    meta = {"profil": profile_id, "modell": prof["model"]["file"], "modell_sha256": prof["model"]["sha256"][:16] + "…", "geprueft": bool(prep.get("check", {}).get("ok")), "kontext": prof["context"]["qualified_tokens"],
            "laufzeit_commit": prof["runtime"]["commit"][:10], "commit": commit, "modus": rt.mode_chosen, "offizielles_modell": Path(official).name if official else ""}
    return rt, proc, meta


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("ui", "selftest", "replay"):
        p = sub.add_parser(n)
        p.add_argument("--url", required=True)
        p.add_argument("--official-url", default="")
        p.add_argument("--meta", default="{}", help="JSON: model, profile, commit, sha256 (shown with every answer)")
        p.add_argument("--whisper-cli", default="")
        p.add_argument("--whisper-model", default="")
        p.add_argument("--server-pid", type=int, nargs="*", default=[])
    sub.choices["ui"].add_argument("--port", type=int, default=7860)
    sv = sub.add_parser("serve")
    sv.add_argument("--profile", required=True)
    sv.add_argument("--server", required=True)
    sv.add_argument("--model", required=True)
    sv.add_argument("--official-model", default="")
    sv.add_argument("--whisper-cli", default="")
    sv.add_argument("--whisper-model", default="")
    sv.add_argument("--audio-dir", default="")
    sv.add_argument("--port", type=int, default=7860)
    sv.add_argument("--out", type=Path, default=None, help="with --out: run the self test and end (probe); without: start the browser interface")
    sub.choices["selftest"].add_argument("--out", type=Path, required=True)
    sub.choices["replay"].add_argument("report", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        rt, proc, meta = start_stack(a.profile, a.server, a.model, a.official_model)
        pid = lambda: [h.pid for h in (rt.sup._handle,) if h is not None] + ([proc.pid] if proc else [])  # noqa: E731
        lab = Lab(rt.url, f"http://127.0.0.1:{8091}" if proc else "", meta=meta, whisper_cli=a.whisper_cli, whisper_model=a.whisper_model, server_pid=pid)
        if a.out:
            selftest(lab, a.out, a.audio_dir)
            try:
                build_ui(lab)
                ui = True
            except Exception as e:  # noqa: BLE001 - the probe reports it
                ui = f"{type(e).__name__}: {e}"
            print(json.dumps({"meta": meta, "peak_mb": lab.peak_mb, "ui_gebaut": ui}, ensure_ascii=False))
            return 0
        build_ui(lab).launch(server_name="127.0.0.1", server_port=a.port, share=False)
        return 0
    pids = a.server_pid
    lab = Lab(a.url, a.official_url, meta=json.loads(a.meta), whisper_cli=a.whisper_cli, whisper_model=a.whisper_model, server_pid=lambda: pids)
    if a.cmd == "selftest":
        rep = selftest(lab, a.out)
        print(json.dumps({"files": [(f["name"], f["status"]) for f in rep["files"]], "answers": len(rep["answers"])}, ensure_ascii=False))
        return 0
    if a.cmd == "replay":
        print(json.dumps(replay(json.loads(a.report.read_text(encoding="utf-8")), lab), ensure_ascii=False, indent=1, default=str)[:6000])
        return 0
    build_ui(lab).launch(server_name="127.0.0.1", server_port=a.port, share=False)  # private: reached only through the authenticated port forwarding of the codespace
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
