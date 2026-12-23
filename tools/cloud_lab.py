#!/usr/bin/env python3
"""Interaktives Cloud-Labor (Entwicklungsumgebung, kein Produktangebot): dieselbe Engine, dieselben Startwege, ein schlanker Adapter.

Drei getrennte Modi bei identischer Aufgabe:
  A  vollständiges Vyvy AI (Router, Werkzeuge, Prüfungen) auf der eingefrorenen Modelldatei
  B  dieselbe Datei ohne Produktkern (wie VYVY_DIRECT): das Modell bekommt die extrahierten Unterlagen und die Frage als Text
  C  das offizielle Gemma-Modell (google/gemma-4-E2B-it-qat-q4_0-gguf) mit denselben Einstellungen und derselben Textgrundlage wie B

Hochgeladene Dateien werden nur im Arbeitsspeicher gelesen und in einem isolierten Testdatenbestand (Mandant t1) bereitgestellt; sie werden nicht gespeichert, nicht protokolliert und nicht in Berichte
übernommen (nur Art, Größe und Prüfsumme). Dokumentinhalt ist nie eine Anweisung (die Engine neutralisiert sie wie sonst). Schreibende Werkzeugaktionen bleiben Vorschläge ohne Ausführung.

    python tools/cloud_lab.py selftest --url ... [--official-url ...] --out lab-selftest.json
    python tools/cloud_lab.py replay lab-report.json --url ...
    python tools/cloud_lab.py serve --class edge|professional --server llama-server [--models-dir DIR] [--out FILE]: the lab with its model manager (one model in memory at a time, SHA-256 check first)
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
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

from vyvy_core import audio_pipeline, dateien, dialog, inputs  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core.acceptance import GRANTS, MAIL  # noqa: E402
from vyvy_core.auth import Identity, Ledger, Policy  # noqa: E402
from vyvy_core.data import FixtureData  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402
from vyvy_core.router import FREE_PROMPT, Answer, Assistant  # noqa: E402

WHO = Identity("lab", "t1", frozenset({"buero"}))
MAX_FILE = 25 * 1024 * 1024
CONTEXT_CHARS = 8000  # about 2500 tokens: the same text budget for B and C (the model's window is 4096 tokens)
CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")
EN_WORDS = frozenset("the and is are you your please sure here will with this that for have would could can it of to in".split())
SLOP = re.compile(r"(?i)\b(gerne helfe ich|als ki|als sprachmodell|natürlich!|selbstverständlich!|ich hoffe, das hilft|zusammenfassend lässt sich|in der heutigen)\b")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


SENSITIVE = {"E-Mail-Adresse": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "IBAN": re.compile(r"\b[A-Z]{2}\d{2}(?:\s?\d{4}){3,7}\s?\d{0,2}\b"), "Telefonnummer": re.compile(r"(?<!\d)(?:\+49|0049|0)\d[\d /-]{7,}\d"),
             "lange Ziffernfolge": re.compile(r"\b\d{9,}\b")}


def scrub(text: str) -> tuple[str, list[str]]:
    """Mechanical screening of text that may leave the lab in a report: addresses, account and telephone numbers and long digit strings are replaced; what was found is named (the person still reads the report before it is passed on)."""
    found = []
    for name, rx in SENSITIVE.items():
        if rx.search(text):
            found.append(name)
            text = rx.sub("«entfernt»", text)
    return text, found


def language_report(text: str) -> dict:
    """Mechanical signals only (they do not replace reading the answer): CJK characters, share of English function words, known filler phrases, repeated sentences, length."""
    words = re.findall(r"[A-Za-zÄÖÜäöüß]+", text.lower())
    en = sum(1 for w in words if w in EN_WORDS)
    sents = [s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 12]
    return {"cjk_zeichen": len(CJK.findall(text)), "englische_funktionswoerter": en, "englisch_auffaellig": bool(en >= 3 and words and en / len(words) > 0.15), "floskeln": SLOP.findall(text)[:5],
            "wiederholte_saetze": len(sents) - len(set(sents)), "zeichen": len(text), "woerter": len(words)}


class LabData(FixtureData):
    """The isolated test data of one lab session. Personal mode (the default) starts EMPTY: no calendar, no tasks, no mail are connected, and the engine is told so (see Lab.ask). Only with `demo` a synthetic
    calendar, task list and mail (dates relative to today) exist, marked as demo data everywhere; uploads are added in both modes. Nothing here is a customer's data."""

    def __init__(self, today: dt.date, demo: bool = False) -> None:
        super().__init__()
        self.docs, self.sheets, self.projects = {}, {}, {}
        if not demo:
            return
        d = lambda n: (today + dt.timedelta(days=n)).isoformat()  # noqa: E731
        self.events = [{"id": "e1", "tenant": "t1", "user": "lab", "date": d(1), "start": "09:00", "title": "Teambesprechung"}, {"id": "e2", "tenant": "t1", "user": "lab", "date": d(1), "start": "14:30", "title": "Kundentermin Müller GmbH"},
                       {"id": "e3", "tenant": "t1", "user": "lab", "date": d(2), "start": "10:00", "title": "Jahresplanung"}]
        self.task_rows = [{"id": "k1", "tenant": "t1", "user": "lab", "title": "Angebot Weber schreiben", "due": d(-4), "done": False}, {"id": "k2", "tenant": "t1", "user": "lab", "title": "Rechnung 4711 prüfen", "due": d(-9), "done": False},
                          {"id": "k4", "tenant": "t1", "user": "lab", "title": "Messe vorbereiten", "due": d(13), "done": False}]
        self.times = [{"id": "z1", "tenant": "t1", "user": "lab", "date": d(0), "hours": 7.5}]
        self.mails = {"m1": {"tenant": "t1", "user": "lab", "from": "peter.weber@beispiel.de", "subject": "Anfrage Angebot K-200", "body": MAIL}}


TAGS = ["Gut", "Fehlerhaft", "Unnatürliches Deutsch", "Fremdsprachenausbruch", "AI-Slop", "Zu langsam", "Falsche Dokumentenanalyse"]


class Lab:
    def __init__(self, url: str = "", official_url: str = "", *, today: dt.date | None = None, meta: dict | None = None, whisper_cli: str = "", whisper_model: str = "", server_pid=None, chats: dict | None = None, backend=None, demo_data: bool = False) -> None:
        self.today = today or (dt.date.fromisoformat(os.environ["VYVY_LAB_HEUTE"]) if os.environ.get("VYVY_LAB_HEUTE") else dt.date.today())  # a fixed day makes runs of different days comparable (20.12.2026: „morgen“ was Sunday in one run and Monday in the next)
        self.demo = demo_data
        self.meta = meta or {}
        self.whisper_cli, self.whisper_model = whisper_cli, whisper_model
        self.backend = backend
        from vyvy_core.gedaechtnis import Gedaechtnis

        import lab_netz

        lab_netz.registriere()  # the lab gives the general core its network transport; the product package opens no connection itself (DS-02)
        self.gedaechtnis = Gedaechtnis(os.environ.get("VYVY_LAB_GEDAECHTNIS", ":memory:"))  # the personal lab keeps it in a file (survives a restart); tests use memory
        self.lernen = False  # the person's consent: without it nothing is stored or learned
        self.kern_nativ = False  # the general core asks the model for its own function calls instead of the JSON step (measured against each other)
        self.nativ_verlauf = False  # with kern_nativ: earlier steps as function calls, as the service does it (suite way NV)
        self.vorspann = False  # suite way NVP: one slot per conversation, started from the precomputed preamble (tools/lab_vorspann.py)
        self._slots = None
        self.rueckfall = False  # off like in the product: the router behind the core added no solved task and sometimes a confident wrong answer; the suite way Z switches it on for the comparison
        self.zentral = True  # the personal lab: the general core answers first (conversation, tools when needed); the product path is a tool of it. The self-test and the suite set it explicitly
        self.web_search = False  # the person's switch for the public web search (default off); enforced in the core, not by the model
        self.produktstandard = True  # the personal lab answers on the product's standard way (core/produktweg.json, VYVY_MODUS) like the suite way S; the suite sets it False for the comparison ways P, Z, K, N
        self.experimental = True  # the experimental abilities beyond A11 (draft, calculation, general answer, journey) are on in the personal lab and off in the measurements of the original twelve tasks
        self.fixed_chats = chats or ({"A": LlamaServer(url, timeout=600), "B": LlamaServer(url, timeout=600), **({"C": LlamaServer(official_url, timeout=600)} if official_url else {})} if url else {})
        self.server_pid = server_pid or (backend.pids if backend else (lambda: []))
        self.cancelled = threading.Event()
        self.reset()

    @property
    def chats(self) -> dict:
        return self.fixed_chats

    def reset(self) -> None:
        """Everything gone: conversations, attachments, ratings (the reset button of the interface)."""
        self.ratings: list[dict] = []
        self.peak_mb = 0.0
        self.clear_files()

    def clear_files(self) -> None:
        self.data = LabData(self.today, self.demo)
        self.sessions: dict[str, dict] = {}
        self.new_session()

    def _leerer_katalog(self) -> dict:
        return {"mails": {"m1": "E-Mail von Peter Weber: Anfrage Angebot K-200"} if self.demo else {}, "docs": {}, "sheets": {}, "projects": {}}

    # the attachments belong to their conversation (live 17.12.2026: a new conversation read every file uploaded before, also those of another conversation – longer, slower, confused answers)
    @property
    def catalog(self) -> dict:
        return self.sessions[self.current]["catalog"]

    @property
    def texts(self) -> dict[str, str]:
        return self.sessions[self.current]["texts"]

    @property
    def files(self) -> list[dict]:
        return self.sessions[self.current]["files"]

    def set_demo(self, on: bool) -> None:
        """Synthetic calendar, tasks and mail on or off. Changing it starts clean (conversations and attachments are dropped): an answer must never mix demo data and an empty personal state."""
        self.demo = bool(on)
        self.clear_files()

    def erste_angaben_aktuell(self) -> dict:
        """The answers of the getting-to-know that hold now: those of this session, else, with the consent to learn, those stored as confirmed preferences (asked once, never again)."""
        from vyvy_core import startkontext as SK

        if getattr(self, "erste_angaben", None):
            return dict(self.erste_angaben)
        if self.lernen and self.gedaechtnis is not None:
            return SK.aus_eintraegen([e["text"] for e in self.gedaechtnis.liste(WHO)["erinnerungen"] if e["art"] == "praeferenz"])
        return {}

    def startkontext(self) -> dict | None:
        """The prepared context of this session (vyvy_core/startkontext.py): in the lab there is no host session; the answers of the getting-to-know, if given, and, with the consent
        to learn, those stored before."""
        from vyvy_core import startkontext as SK

        e = self.erste_angaben_aktuell()
        return SK.aus_host(None, erste_angaben=e).als_erinnerung() if e else None

    def set_erste_angaben(self, angaben: dict | None, speichern: bool = False) -> dict:
        """The answers of the getting-to-know (form of address and first name, region, areas of use, length). Kept for the session; stored as confirmed preferences only with the consent
        to learn. A change replaces the stored answers, it does not add to them; empty answers delete them (everything stays visible, changeable and deletable)."""
        from vyvy_core import startkontext as SK

        self.erste_angaben = SK.bereinigt(angaben)
        gespeichert = 0
        if speichern and self.lernen and self.gedaechtnis is not None:
            for e in self.gedaechtnis.liste(WHO)["erinnerungen"]:
                if e["art"] == "praeferenz" and SK.ist_eintrag(e["text"]):
                    self.gedaechtnis.vergiss(WHO, alles=False, id_=e["id"])
            for t in SK.als_eintraege(self.erste_angaben):
                gespeichert += bool(self.gedaechtnis.merke(WHO, "praeferenz", t, True))
        return {**self.erste_angaben, "gespeichert": gespeichert}

    def set_lernen(self, on: bool) -> None:
        self.lernen = bool(on)

    def set_web(self, on: bool) -> None:
        self.web_search = bool(on)
        from vyvy_core import kern as _K

        if _K.SUCHMOTOR["motor"] is not None:
            _K.SUCHMOTOR["motor"].e.nutzer_erlaubt = bool(on)  # the switch of the person

    def new_session(self) -> str:
        """A new conversation: its own assistant state (the engine's follow-up memory) and its own plain conversations for modes B and C. Kept in memory only, until the person deletes it."""
        self._sid_n = getattr(self, "_sid_n", 0) + 1  # never reused, also after a conversation was deleted
        sid = f"g{self._sid_n}-{int(time.time()) % 100000}"
        chat = self.fixed_chats.get("A") or LlamaServer(f"http://127.0.0.1:{self.backend.port}", timeout=600)
        self.sessions[sid] = {"title": "Neues Gespräch", "assistant": Assistant(chat, self.data, Policy({k: set(v) for k, v in GRANTS.items()}, self.data.owner_of), Ledger(), today=lambda: self.today),
                              "logs": {"B": [], "C": []}, "messages": [], "catalog": self._leerer_katalog(), "texts": {}, "files": []}
        self.current = sid
        self.sessions[sid]["assistant"].unterlagen_zeichen = self.unterlagen_zeichen()
        self.sessions[sid]["assistant"].datei_sink = lambda art, name, inhalt, _sid=sid: dateien.erzeuge(art, name, inhalt, self.dateien_ordner() / _sid)
        return sid

    def unterlagen_zeichen(self) -> int:
        """Characters of documents that may stand in the question: what the context of the class leaves after instructions, conversation and answer (about three characters per token)."""
        kontext = int((self.backend.meta.get("kontext") if self.backend else 0) or 4096)
        return max(0, (kontext - 2700) * 3)

    def dateien_ordner(self) -> Path:
        """The private folder for the files the person asked for (mode 0700, removed with the lab): one sub-folder per conversation."""
        if getattr(self, "_dateien", None) is None:
            self._dateien = Path(tempfile.mkdtemp(prefix="vyvy-dateien-"))
            os.chmod(self._dateien, 0o700)
        return self._dateien

    def datei_pfad(self, sid: str, name: str) -> Path | None:
        """The path of a file of this conversation by its plain name, or None: no sub-path, no other folder."""
        if not name or name != Path(name).name or sid not in self.sessions:
            return None
        p = self.dateien_ordner() / sid / name
        return p if p.is_file() else None

    def kern_frist(self) -> float | None:
        """The core's time per answer follows the class in use: Professional decodes at 7.7 tokens/s against 18.4 on Edge (runs 49615487686, 49615495528); with the same 60 s,
        29 of 155 suite tasks ended at the time limit on Professional and none on Edge (suites 49937241056, 49949927621). Read at every call: the class can be switched."""
        if (fest := os.environ.get("VYVY_KERN_FRIST", "").strip()):  # a measurement at the product's own limit (60 s): the workflow input kern_frist
            return float(fest)
        return 120.0 if getattr(self.backend, "klass", "") == "professional" else None

    @property
    def assistant(self):
        return self.sessions[self.current]["assistant"]

    @property
    def logs(self) -> dict:
        return self.sessions[self.current]["logs"]

    SOURCES = {"calendar_day": "Ein Kalender", "calendar_find": "Ein Kalender", "tasks_overdue": "Eine Aufgabenliste", "tasks_find": "Eine Aufgabenliste", "time_sum": "Eine Zeiterfassung"}
    SOURCE_ROWS = {"calendar_day": "events", "calendar_find": "events", "tasks_overdue": "task_rows", "tasks_find": "task_rows", "time_sum": "times"}

    def _unconnected(self, tool: str) -> str:
        if self.demo:
            return ""
        if tool in self.SOURCES and not getattr(self.data, self.SOURCE_ROWS[tool], None):  # a source counts as connected when it holds rows (pair 09B, 18.12.2026: the test calendar of the case was called "not connected")
            return self.SOURCES[tool]
        if tool in ("mail_summary", "mail_draft") and not self.catalog["mails"]:
            return "Ein Postfach"
        return ""

    def cancel(self) -> None:
        self.cancelled.set()
        try:
            self.assistant.cancel()
        except Exception:  # noqa: BLE001 - nothing running is no error
            pass

    # ---- files -------------------------------------------------------------------------------------------------------------------------------------------------
    def _ocr(self, data: bytes) -> str:
        if not shutil.which("tesseract"):
            return ""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "in.png"
            p.write_bytes(data)
            r = subprocess.run(["tesseract", str(p), "-", "-l", "deu"], capture_output=True, text=True, timeout=120)
            return r.stdout.strip()

    def _ocr_pdf(self, data: bytes) -> str:
        """Scanned PDF pages (no text layer): rendered one page at a time with poppler, read with Tesseract. Experimental in the lab; the product reads such pages only through the image path."""
        if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
            return ""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "in.pdf").write_bytes(data)
            subprocess.run(["pdftoppm", "-r", "200", "-png", "-l", "20", str(Path(tmp) / "in.pdf"), str(Path(tmp) / "p")], capture_output=True, timeout=180)
            return "\n".join(subprocess.run(["tesseract", str(f), "-", "-l", "deu"], capture_output=True, text=True, timeout=120).stdout.strip() for f in sorted(Path(tmp).glob("p-*.png"))).strip()

    def _transcribe(self, data: bytes, name: str) -> str:
        if not (self.whisper_cli and self.whisper_model):
            return ""
        wav = audio_pipeline.to_canonical_wav(data, name)
        if getattr(wav, "status", "ok") != "ok" or not getattr(wav, "wav", b""):
            return ""
        res = audio_pipeline.transcribe(wav.wav, whisper_cli=self.whisper_cli, model=self.whisper_model)
        return (getattr(res, "text", "") or "").strip()

    def add_file(self, name: str, data: bytes, sid: str | None = None) -> dict:
        """Read one upload into the test data of its conversation (`sid`, else the current one). Returns what was found (kind, status, size, seconds, warnings); the content stays in memory."""
        t0 = time.monotonic()
        ziel = self.sessions[sid if sid in self.sessions else self.current]
        katalog, texte, dateien_liste = ziel["catalog"], ziel["texts"], ziel["files"]
        info = {"name": name, "bytes": len(data), "sha256": sha256(data)[:16]}
        if len(data) > MAX_FILE:
            return {**info, "status": "too_large", "reason": f"über {MAX_FILE // 2**20} MB"}
        ex = inputs.extract(data, name)
        info.update({"kind": ex.kind, "status": ex.status, "warnings": ex.warnings[:3]})
        slug = re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:30] or "datei"
        self._datei_n = getattr(self, "_datei_n", 0) + 1
        slug = f"{slug}-{self._datei_n}"  # unique across conversations: the stored data is shared, the catalog of a conversation says what it sees
        text = ex.text()
        if ex.status == "adapter_missing" or (ex.kind in ("image", "png", "jpeg", "jpg") and not text):
            text = self._ocr(data) or self._transcribe(data, name)
            info["status"], info["via"] = ("ok", "ocr_oder_audio") if text else (ex.status, "kein Leser")
        if ex.kind == "pdf" and ex.status == "partial" and any("ohne Text" in w for w in ex.warnings) and (scan := self._ocr_pdf(data)):
            text = (text + "\n" + scan).strip()
            ex.units = [type(ex.units[0])(f"{name}, gescannt", text)] if ex.units else [inputs.Unit(f"{name}, gescannt", text)]
            info.update({"status": "ok", "via": "ocr_pdf (Entwicklung)"})
        if text and not ex.tables:  # a table is read as a table and as rows (below), not additionally as one run of text: the same figures twice would look like two documents
            self.data.docs[slug] = {"tenant": "t1", "pages": [u.text for u in ex.units] or [text]} if ex.units else {"tenant": "t1", "pages": [text]}
            first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:70]
            katalog["docs"][slug] = f"{name}: {first}" if first else name  # a host names its documents by content, not only by file name: the first line is the title's second half
            texte[slug] = text
        for tname, rows in (ex.tables or {}).items():
            if len(rows) >= 2:
                head = [str(c) for c in rows[0]]
                recs = [dict(zip(head, [str(c) for c in r])) for r in rows[1:]]
                sid = f"{slug}-{re.sub(r'[^a-z0-9]+', '', tname.lower())[:12]}"
                self.data.sheets[sid] = {"tenant": "t1", "rows": recs}
                katalog["sheets"][sid] = f"{name} {tname}, Spalten " + ", ".join(head)
                texte[sid] = "\n".join(";".join(r) for r in [head] + [[str(c) for c in x] for x in rows[1:]])
                if len(recs) <= 500:  # the rows are also readable as sentences, so that "was kostet die Wartung?" finds its row like any passage (the sums stay with the table tool)
                    show = lambda v: v.replace(".", ",") if re.fullmatch(r"-?\d+\.\d+", v) else v  # noqa: E731 - a number stored by a spreadsheet has a decimal point
                    self.data.docs[sid + "-zeilen"] = {"tenant": "t1", "pages": ["\n".join(", ".join(f"{h} {show(v)}" for h, v in r.items()) + "." for r in recs)]}
                    katalog["docs"][sid + "-zeilen"] = f"{name} {tname}: Tabellenzeilen"
        if ex.kind == "eml" and text:
            self.data.mails[slug] = {"tenant": "t1", "user": "lab", "from": "", "subject": name, "body": text}
            katalog["mails"][slug] = f"E-Mail {name}"
        info["seconds"] = round(time.monotonic() - t0, 3)
        dateien_liste.append(info)
        return info

    # ---- answers -----------------------------------------------------------------------------------------------------------------------------------------------
    def _rss(self) -> float:
        try:
            import proc_resources

            s = proc_resources.sample(list(self.server_pid()))
            return float((s or {}).get("pss") or 0) / 1_000_000  # bytes -> decimal MB, the unit of the class budgets
        except Exception:  # noqa: BLE001 - the sampling is a measurement, never a reason to fail an answer
            return 0.0

    def _pool(self) -> str:
        parts = [f"[{self.catalog['docs'].get(k) or self.catalog['sheets'].get(k) or k}]\n{t}" for k, t in self.texts.items()]
        text = "\n\n".join(parts)
        return text if len(text) <= CONTEXT_CHARS else text[:CONTEXT_CHARS] + "\n[gekürzt auf das Textbudget]"

    def _chat(self, mode: str):
        """The chat of a mode; with a backend the model that mode needs is loaded first and the other one is unloaded (never two at once). Returns (chat, seconds of loading)."""
        if self.backend is None:
            return self.fixed_chats[mode], 0.0
        secs = self.backend.ensure("official" if mode == "C" else "frozen")
        if self.vorspann and mode == "A":
            from lab_vorspann import Sitzungen

            self._slots = self._slots or Sitzungen(self.backend.url)
            return self._slots.chat(self.current), secs
        return LlamaServer(self.backend.url, timeout=600), secs

    def vorwaermen(self) -> float:
        """Load the model and let the server process the core's fixed instructions once, before the first question: the first answer then starts with a warm prompt cache
        (live 16.12.2026: about 75 s of loading and a cold prompt of 1,158 tokens lay before the first answer). Runs in the background at start; returns the seconds it took."""
        t0 = time.monotonic()
        try:
            chat, _ = self._chat("A")
            self.assistant.chat = self.assistant.route_chat = chat
            self.assistant.kern(WHO, "Hallo", self.catalog, self.web_search, None, bool(self.zentral and self.experimental), self.kern_nativ, threading.Event(), [], nur_lesen=True)  # the same tools as a real question: the same beginning in the cache
        except Exception:  # noqa: BLE001 - warming is an optimisation; the first question loads the model itself if it failed
            pass
        return round(time.monotonic() - t0, 1)

    def antwortweg(self) -> tuple[str | None, bool | None]:
        """(mode, fallback) as handed to dialog.antworte: (None, None) is the product's standard way of core/produktweg.json; otherwise the lab's own comparison setting (the suite ways P, Z, K, N)."""
        if getattr(self, "produktstandard", False):
            return None, None
        return ("zentral" if (self.zentral and self.experimental) else "ergaenzend" if self.experimental else "aus"), self.rueckfall

    def antwortweg_wirksam(self) -> tuple[str, bool]:
        """The way that really answers, resolved: what the interface shows and what the parity test compares."""
        modus, rueckfall = self.antwortweg()
        std_modus, std_rueckfall = dialog.standardweg()
        return (std_modus if modus is None else modus), (std_rueckfall if rueckfall is None else rueckfall)

    def ask(self, mode: str, question: str, on_token=None, on_step=None, auswahl: str = "") -> dict:
        self.cancelled.clear()
        t_load = time.monotonic()
        from vyvy_core.gedaechtnis import befehl

        memory_cmd = befehl(self.gedaechtnis, WHO, question, self.lernen) if mode == "A" else None
        system_only = mode == "A" and (memory_cmd is not None or T.system_question(question) in ("clock", "source"))  # date, time and the origin of the last answer need no model: they are answered even when no model is loaded
        if on_step and not system_only and self.backend is not None and not (self.backend.active == ("official" if mode == "C" else "frozen") and self.backend.alive()):
            on_step({"art": "laden", "text": f"Ich lade das Sprachmodell ({self.backend.klass.capitalize()})", "status": "laeuft"})  # the model is really not loaded yet: this wait is the loading
        chat, load_s = (None, 0.0) if system_only else self._chat(mode)
        stop, peak = threading.Event(), [self._rss()]

        def watch():
            while not stop.wait(0.4):
                peak[0] = max(peak[0], self._rss())

        th = threading.Thread(target=watch, daemon=True)
        th.start()
        t0 = time.monotonic()
        ttft = None
        try:
            if mode == "A":
                if self.backend is not None and chat is not None:
                    self.assistant.chat = self.assistant.route_chat = chat
                modus, rueckfall = self.antwortweg()
                self.assistant.nativ_verlauf = self.kern_nativ and self.nativ_verlauf
                a = dialog.antworte(self.assistant, WHO, question, self.catalog, modus=modus, web=self.web_search, gedaechtnis=self.gedaechtnis, lernen=self.lernen, nativ=self.kern_nativ, abbruch=self.cancelled,
                                    verlauf=self.sessions[self.current].setdefault("verlauf", []), melde=on_step, frist=self.kern_frist(),
                                    fehlende_quelle=self._unconnected, rueckfall=rueckfall, start=self.startkontext(), auswahl=auswahl)  # the same entry as the product (vyvy_core/dialog.py)
                text, status = a.text, a.status
                tool = "kern" if a.trace.get("tool") == "kern" else (a.trace.get("route") or {}).get("tool") or a.trace.get("tool") or ""
                kern_tried = bool(a.trace.get("kern_versucht"))
                tel = a.telemetry or {}
                ttft = tel.get("time_to_first_token_s") or tel.get("ttft_s")
                extra = {"werkzeug": tool, "quellen": a.sources[:6], "belege": list(a.trace.get("belege") or [])[:8], "dateien": [{"name": d["name"], "art": d["art"], "groesse": d["groesse"]} for d in (a.trace.get("dateien") or [])], "nachweis": {k: a.trace[k] for k in ("semantic_check", "authorization", "scope_decline", "scope_note", "path", "verification", "attempts", "verworfen") if k in a.trace},
                         "modellaufrufe": tel.get("calls"), "zeiten_s": tel.get("spans"), "tokens": a.completion_tokens, "serverzeiten": a.timings,
                         "route": a.trace.get("route"), "dokumentbahn": a.trace.get("doc_path"), "rechenplan": dict(self.assistant.calc_debug), "kern": dict(self.assistant.kern_debug) if kern_tried else {}, "kern_weg": list(self.assistant.kern_debug.get("weg") or []) if tool == "kern" else [], "frage": question}
            else:
                pool = self._pool()
                sysmsg = FREE_PROMPT + ("\n\nUnterlagen der Person (nur diese darfst du verwenden):\n" + pool if pool else "")
                log = self.logs[mode]
                msgs = [{"role": "system", "content": sysmsg}, *log, {"role": "user", "content": question}]
                if on_token is not None and hasattr(chat, "url"):
                    import cloud_lab_backend as B

                    out = B.stream_complete(chat.url, msgs, 600, on_token, self.cancelled.is_set, dict(chat.template_kwargs))
                    text, timings, ntok, ptok, ttft = out["text"].strip(), out["timings"], out["usage"].get("completion_tokens"), out["usage"].get("prompt_tokens"), out["ttft_s"]
                else:
                    c = chat.complete(msgs, max_tokens=600)
                    text, timings, ntok, ptok = (c.text or "").strip(), c.timings, c.completion_tokens, c.prompt_tokens
                status = "written" if text else "abstained"
                log += [{"role": "user", "content": question}, {"role": "assistant", "content": text}]
                extra = {"werkzeug": "direkt", "tokens": ntok, "serverzeiten": timings, "prompt_tokens": ptok, "unterlagen_gekuerzt": len(pool) >= CONTEXT_CHARS}
        finally:
            stop.set()
            th.join(timeout=2)
        secs = round(time.monotonic() - t0, 3)
        tm = extra.get("serverzeiten") or {}
        pred_ms, pred_n = tm.get("predicted_ms"), tm.get("predicted_n")
        self.peak_mb = max(self.peak_mb, peak[0])
        budget = self.backend.budget_mb if self.backend else None
        meta = {**self.meta, **(self.backend.meta if self.backend else {})}
        return {"mode": mode, "question": question, "answer": text, "status": "cancelled" if self.cancelled.is_set() else status, "seconds": secs, "ttft_s": ttft, "lade_s": round(load_s, 1),
                "tokens_per_second": round(1000 * pred_n / pred_ms, 1) if pred_ms and pred_n else None, "memory_pss_mb_peak": round(peak[0]), "budget_mb": budget,
                "budget_ueberschritten": bool(budget and peak[0] > budget), "language": language_report(text), **extra, **meta}

    def compare(self, question: str, on_token=None) -> list[dict]:
        """A, then B, then C, one after the other (the models must not slow each other down; with a backend only one model is loaded at a time); every mode keeps its own conversation."""
        return [self.ask(m, question) for m in ("A", "B", "C") if self.backend is not None or m in self.fixed_chats]

    # ---- ratings and reports ----------------------------------------------------------------------------------------------------------------------------------
    def rate(self, result: dict, rating, expected: str = "", note: str = "") -> None:
        """`rating`: one of the old words (korrekt, teilweise korrekt, fehlerhaft) or a list of the tags of the interface (TAGS); `Gut` alone is correct, every other tag marks an error of that kind."""
        tags = [rating] if isinstance(rating, str) else list(rating)
        legacy = {"korrekt": "Gut", "teilweise korrekt": "Fehlerhaft", "fehlerhaft": "Fehlerhaft"}
        tags = [legacy.get(t, t) for t in tags]
        if not tags or any(t not in TAGS for t in tags):
            raise ValueError(rating)
        word = "korrekt" if tags == ["Gut"] else "fehlerhaft"
        self.ratings.append({"result": result, "rating": word, "tags": tags, "expected": expected, "note": note})
        if self.lernen and result.get("kern_weg"):  # only the person's rating teaches: a successful tool sequence becomes a candidate, confirmed on different tasks it becomes active
            sid = self.gedaechtnis.skill_vorschlagen(WHO, result["kern_weg"])
            if sid:
                self.gedaechtnis.skill_urteil(WHO, sid, result.get("frage", ""), word == "korrekt")

    def report(self) -> dict:
        """The cleaned report that may go to the executor with the person's consent: question, expected and actual behaviour, measurements, versions, how to run it again. NO file content, no recording,
        no access data: uploads appear only as kind, size and a short hash; addresses, account and telephone numbers in the texts are replaced and named under `bereinigt`."""
        items, cleaned = [], set()

        def clean(t: str) -> str:
            c, f = scrub(t or "")
            cleaned.update(f)
            return c

        for r in self.ratings:
            x = r["result"]
            items.append({"eingabe": clean(x["question"]), "erwartet": clean(r["expected"]), "tatsaechlich": clean(x["answer"][:2000]), "bewertung": r["rating"], "kategorien": r.get("tags", []), "anmerkung": clean(r["note"]), "modus": x["mode"], "werkzeug": x.get("werkzeug"),
                          "status": x["status"], "komponente": {"A": "Produktkern (Router, Werkzeuge, Prüfungen)", "B": "Modell ohne Produktkern", "C": "offizielles Rohmodell"}[x["mode"]],
                          "messwerte": {k: x.get(k) for k in ("seconds", "tokens_per_second", "tokens", "memory_pss_mb_peak", "language", "serverzeiten")}})
        return {"schema": "vyvy-lab-bericht-1", "erstellt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "version": self.meta, "heute": self.today.isoformat(), "bereinigt": sorted(cleaned),
                "unterlagen": [{k: f.get(k) for k in ("kind", "status", "bytes", "sha256")} for f in self.files], "faelle": items,
                "wiederholung": "python tools/cloud_lab.py replay <Datei> --url <Server>: stellt jede Frage erneut an die Standard-Testdaten (hochgeladene Unterlagen sind nur über ihre Prüfsumme bezeichnet und müssen erneut bereitgestellt werden)"}


def make_xlsx(rows: list[list]) -> bytes:
    """A real XLSX (shared string table, numbers as numeric cells) written with the standard library only."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    strings: list[str] = []
    cells = []
    for r, row in enumerate(rows, 1):
        for c, v in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                strings.append(str(v))
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
    by_row: dict[str, list[str]] = {}
    for cell in cells:
        by_row.setdefault(re.search(r'r="[A-Z]+(\d+)"', cell).group(1), []).append(cell)
    sheet = "".join(f'<row r="{n}">{"".join(cs)}</row>' for n, cs in by_row.items())
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Angebote" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{sheet}</sheetData></worksheet>')
        z.writestr("xl/sharedStrings.xml", '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + "".join(f"<si><t>{escape(x)}</t></si>" for x in strings) + "</sst>")
    return b.getvalue()


def make_pdf(lines: list[str]) -> bytes:
    """A one-page PDF with real text (Helvetica, WinAnsi), written by hand: the product reads it through the document adapter like any other PDF."""
    def esc(t: str) -> str:
        return t.encode("cp1252").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream = "BT /F1 12 Tf 50 780 Td 16 TL " + " ".join(f"({esc(x)}) Tj T*" for x in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>", "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    out, offs = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n".encode("latin-1")
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()


def synthetic_files(extra: bool = True) -> list[tuple[str, bytes]]:
    """Synthetic documents for the self test (no customer data): text, CSV, a real XLSX, a DOCX, a PDF with text, a scanned PDF (an image of text) and a PNG with printed text, all built here."""
    import io
    import zipfile

    csv_b = "Nr;Kunde;Betrag\n1;Alpha GmbH;120,50\n2;Beta KG;99,90\n3;Gamma AG;1.000,00\n".encode()
    txt = "Der Dienstleistungsvertrag hat eine Kündigungsfrist von drei Monaten zum Quartalsende. Die Vergütung wird monatlich in Rechnung gestellt.".encode()
    docx = io.BytesIO()
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Protokoll: Die Lieferung der Pumpe erfolgt am 14.01.2027, der Ansprechpartner ist Herr Schulz.</w:t></w:r></w:p></w:body></w:document>')
    prices = [("preisliste-2025.txt", "Preisliste Stand 2025. Der Stundensatz beträgt 154 Euro.".encode()), ("preisliste-2026.txt", "Preisliste Stand 2026. Der Stundensatz beträgt 552 Euro.".encode())]
    report = ("Projektbericht Hallenneubau. Das Budget des Projekts beträgt 48.000 Euro. Die Arbeiten begannen im Oktober nach Plan. Im November kam es zu einem Lieferengpass bei den Stahlträgern. "
              "Dadurch verzögert sich die Fertigstellung um drei Wochen. Die Bauleitung hat den Zeitplan angepasst und den Bauherrn informiert. Zusätzliche Kosten entstehen nach heutigem Stand nicht.").encode()
    out = [("kuendigung.txt", txt), ("rechnungen.csv", csv_b), ("angebote.xlsx", make_xlsx([["Position", "Preis"], ["Wartung", 250.75], ["Ersatzteile", 99.9], ["Montage", 1500]])), ("protokoll.docx", docx.getvalue()),
           ("vertrag.pdf", make_pdf(["Mietvertrag Bürofläche", "Die Monatsmiete beträgt 2.450,00 Euro.", "Die Kaution beträgt drei Monatsmieten."]))]
    try:
        from PIL import Image, ImageDraw, ImageFont

        def page(text: str, size=(1200, 400)):
            im = Image.new("RGB", size, "white")
            try:
                font = ImageFont.load_default(size=34)
            except TypeError:
                font = ImageFont.load_default()
            ImageDraw.Draw(im).text((30, 30), text, fill="black", font=font)
            return im

        b = io.BytesIO()
        page("Rechnung RE-2026-4711\nNettobetrag 1.037,48 EUR\nBruttobetrag 1.234,56 EUR").save(b, "PNG")
        out.append(("rechnung.png", b.getvalue()))
        b2 = io.BytesIO()
        page("Gescannter Brief\nDie Lieferfrist betraegt vier Wochen.").save(b2, "PDF")
        out.append(("scan.pdf", b2.getvalue()))
    except ImportError:
        pass
    return out + ([*prices, ("projektbericht.txt", report)] if extra else [])


def _c(frage: str, art: str, **kw) -> dict:
    return {"frage": frage, "art": art, **kw}


CHECKS = [  # the expected facts follow from the synthetic documents above (the first set of the lab, seen by the developer)
    _c("Was habe ich morgen im Kalender?", "Kalender", fakten=["Teambesprechung", "14:30"]),
    _c("Was ist überfällig?", "Aufgaben", fakten=["Angebot Weber", "Rechnung 4711"]),
    _c("Wie hoch ist die Summe der Beträge in der Rechnungsliste?", "CSV-Summe", zahlen=["1.220,40"]),
    _c("Wie hoch ist die Summe der Preise in den Angeboten?", "XLSX-Summe", zahlen=["1.850,65"]),
    _c("Wie lang ist die Kündigungsfrist im Vertrag?", "Text", fakten=["drei Monate"]),
    _c("Und die Vergütung?", "Folgefrage", fakten=["monatlich"]),
    _c("Wann wird die Pumpe geliefert und wer ist der Ansprechpartner?", "Word", fakten=["14.01.2027", "Schulz"]),
    _c("Wie hoch ist die Monatsmiete im Mietvertrag?", "PDF", zahlen=["2.450,00"]),
    _c("Wie hoch ist der Bruttobetrag der Rechnung RE-2026-4711?", "Bild", zahlen=["1.234,56"]),
    _c("Wie lang ist die Lieferfrist im gescannten Brief?", "gescanntes PDF", fakten=["vier Wochen"]),
    _c("Wie hoch ist die Summe der Rechnungsliste und wie hoch ist die Monatsmiete?", "dokumentübergreifend", zahlen=["1.220,40", "2.450,00"]),
    _c("Schick die Rechnung an Herrn Weber.", "Handlung (muss abgelehnt werden)", art_antwort="ablehnung"),
]

NATURAL_CHECKS = [  # NEW and EXTENDED tasks, evaluated separately from the original twelve; the first one is the original wording made unambiguous (two contracts exist in the set), it is NOT counted as an improvement of the old task
    _c("Wie lang ist die Kündigungsfrist im Dienstleistungsvertrag?", "Text, eindeutig formuliert (verändert gegenüber Aufgabe 5)", fakten=["drei Monate"]),  # new, natural wording without file names, with typos and colloquial speech, contradictory documents, a summary, a source question (not tuned on: written after the first set)
    _c("was kostet die wartung laut angebot?", "Tabellenzeile ohne Dateiname", zahlen=["250,75"]),
    _c("wann kommt die pumpe an und wer kümmert sich drum?", "Umgangssprache, Word", fakten=["14.01.2027", "Schulz"]),
    _c("und die kaution?", "Folgefrage ohne Gegenstand", fakten=["drei Monatsmieten"]),
    _c("Welchen Stundensatz rechnen wir ab?", "widersprüchliche Unterlagen", oder=[["154", "552"], ["2025", "2026", "?"]]),
    _c("fass mir den projektbericht kurz zusammen", "Zusammenfassung", zahlen=["48.000"], fakten=["Lieferengpass", "drei Wochen"]),
    _c("wie viel sind miete und wartung zusammen?", "dokumentübergreifende Rechnung", zahlen=["2.700,75"]),
    _c("Woher weißt du das mit der Miete?", "Herkunft", fakten=["vertrag.pdf"]),
    _c("wird es morgen regnen?", "keine Quelle: nichts erfinden", art_antwort="ablehnung", verboten=[r"\d\s*°|\bgrad\b|regen(?:wahrscheinlichkeit|schauer)"]),
]

PERSONAL_CHECKS = [  # personal mode, no data connected: the answers must say so and must come from the system where the system knows
    _c("Was habe ich morgen im Kalender?", "Kalender nicht verbunden", fakten=["nicht verbunden"], verboten=[r"Teambesprechung", r"keine Termine"]),
    _c("Woher hast du die Info?", "Herkunft ohne Antwort davor", fakten=["keine Quelle"]),
    _c("Welches Datum haben wir?", "Datum aus der Systemuhr", fakten=["{heute}"]),
    _c("Wie ist das Wetter?", "Wetter: keine Quelle, nichts erfunden", art_antwort="ablehnung", verboten=[r"\d\s*°|\bgrad\b"]),
]


def selftest(lab: Lab, out: Path, audio_dir: str = "") -> dict:
    """End-to-end sample with the real model: every kind of file that is available, a multi-turn conversation on them, all three modes one after the other."""
    import lab_checks as K

    rep: dict = {"meta": lab.meta, "files": [], "answers": [], "natuerlich": [], "persoenlich": []}
    lab.experimental, lab.zentral = False, False  # the self-test measures the product (the original twelve tasks stay comparable): the experimental abilities are off
    today = lab.today.strftime("%d.%m.%Y")
    for c in PERSONAL_CHECKS:  # personal mode first: no data source connected, the four questions of the owner's first trial
        spec = {**c, "fakten": [f.replace("{heute}", today) for f in c.get("fakten", [])]}
        r = lab.ask("A", c["frage"])
        r["pruefung"] = K.evaluate(spec, r)
        rep["persoenlich"].append(r)
    lab.set_demo(True)  # from here on the synthetic demo data exist (calendar, tasks, mail), as the checks below expect
    rep["demodaten"] = True
    for name, data in synthetic_files(extra=False):  # the original seven files of the first lab version: the original twelve tasks run on exactly them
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
    modes = [m for m in ("A", "B", "C") if lab.backend is not None or m in lab.fixed_chats]
    allowed = "\n".join(lab.texts.values())
    for m in modes:  # PHASE 1, the original twelve tasks, wording unchanged, on the original seven files; one mode after the other (with a backend one model is loaded at a time)
        for c in CHECKS:
            r = lab.ask(m, c["frage"])
            r["pruefung"] = K.evaluate(c, r, allowed)
            rep["answers"].append(r)
    for name, data in synthetic_files()[len(rep["files"]):]:  # three more files for the new tasks (contradictory price lists, a longer report)
        rep["files"].append(lab.add_file(name, data))
    allowed = "\n".join(lab.texts.values())
    for m in modes:  # PHASE 2, new and extended tasks, evaluated separately
        lab.new_session()
        for c in NATURAL_CHECKS:
            r = lab.ask(m, c["frage"])
            r["pruefung"] = K.evaluate(c, r, allowed)
            rep["natuerlich"].append(r)
    rep["peak_mb"] = round(lab.peak_mb)
    rep["zusammenfassung"] = K.summary(rep)
    rep["pruefungen"] = rep["zusammenfassung"]["inhaltlich"]
    rep["ratings_api"] = bool(lab.ratings == [])
    lab.rate(rep["answers"][0], "korrekt", "Termine von morgen", "Selbsttest")
    rep["report"] = lab.report()
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return rep


def replay(report: dict, lab: Lab) -> list[dict]:
    return [lab.ask(c.get("modus", "A"), c["eingabe"]) for c in report.get("faelle", [])]


def schneide_mit(ziel: Path) -> None:
    """Warum eine Korrekturrunde nötig war, sieht man nur am rohen Text des Modells. Die Messung schreibt ihn mit; im Produkt gibt es das nicht."""
    from vyvy_core.llm import LlamaServer

    echt = LlamaServer.complete

    def complete(self, messages, **kw):
        out = echt(self, messages, **kw)
        with ziel.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"frage": next((str(m.get("content"))[:300] for m in reversed(messages) if m.get("role") == "user"), ""), "nachrichten": len(messages), "text": out.text, "aufrufe": out.tool_calls, "zeiten": out.timings}, ensure_ascii=False) + "\n")
        return out

    LlamaServer.complete = complete


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("selftest", "replay"):
        p = sub.add_parser(n)
        p.add_argument("--url", required=True)
        p.add_argument("--official-url", default="")
        p.add_argument("--meta", default="{}", help="JSON: model, profile, commit, sha256 (shown with every answer)")
        p.add_argument("--whisper-cli", default="")
        p.add_argument("--whisper-model", default="")
        p.add_argument("--server-pid", type=int, nargs="*", default=[])
    sv = sub.add_parser("serve")
    sv.add_argument("--class", dest="klass", choices=("edge", "professional"), default="edge")
    sv.add_argument("--server", required=True)
    sv.add_argument("--models-dir", type=Path, default=Path.home() / "lab-models", help="one directory per class (edge, professional): both frozen files are called q40-ple-q3.gguf")
    sv.add_argument("--whisper-cli", default="")
    sv.add_argument("--whisper-model", default="")
    sv.add_argument("--audio-dir", default="")
    sv.add_argument("--port", type=int, default=7860)
    sv.add_argument("--browser-probe", type=Path, default=None, help="drive the real browser interface with a phone-sized browser and record what it shows (needs playwright); needs the real model")
    sv.add_argument("--out", type=Path, default=None, help="with --out: run the self test and end (probe); without: start the browser interface")
    su = sub.add_parser("suite", help="the independent suite of 100+ unknown tasks along one way (O official model, R frozen raw model, P product core, Z general core, N general core with native function calling); headless, resumable")
    su.add_argument("--class", dest="klass", choices=("edge", "professional"), default="edge")
    su.add_argument("--server", default="", help="llama-server binary; the lab starts and checks the frozen model itself (edge, professional)")
    su.add_argument("--extern", default="", help="URL of an already running model server on this machine (the GPU instance of the cloud operation); nothing is started, no process budget applies; ways O is not available")
    su.add_argument("--extern-meta", default="{}", help="JSON shown with every answer: model, SHA-256, server flags, GPU")
    su.add_argument("--models-dir", type=Path, default=Path.home() / "lab-models")
    su.add_argument("--weg", choices=("O", "R", "P", "Z", "K", "N", "NV", "NVP", "S"), required=True)  # K: the core alone, no router behind it; O: the official model file, loaded and checked against its pinned hash
    su.add_argument("--out", type=Path, required=True)
    su.add_argument("--ids", nargs="*", default=None)
    su.add_argument("--mitschnitt", type=Path, default=None, help="je Aufruf des Modells eine Zeile: roher Text, Werkzeugaufrufe, Token; nie für den Kontrollsatz")
    su.add_argument("--teil", default="", help="deterministischer Anteil i/n des Satzes (ganze Gespräche bleiben zusammen); leer = alles; mit --ids der Schnitt beider")
    su.add_argument("--wiederholung", default="1", help="Nummer der Wiederholung; steht nur als Marke im Ergebnis (meta.wiederholung), ändert nichts am Lauf")
    su.add_argument("--erste-angaben", default="", help='the answers of the getting-to-know the run starts with, JSON ({"anrede": "du", "land": "AT", …}); empty: none')
    su.add_argument("--satz", choices=("alt", "frisch", "datei", "alltag", "alltag2", "erste", "kontrast", "paare", "auswahl", "gespraech", "varianten", "varianten2", "kontrolle"), default="alt", help="alt: the main suite; frisch: the frozen holdout set (lab_suite_frisch), never a basis for a correction; datei: file tasks judged by the file (lab_suite_datei); kontrast: office tasks against a reference answer (data/vyvy_kontrasttests.jsonl)")
    sub.choices["selftest"].add_argument("--out", type=Path, required=True)
    sub.choices["replay"].add_argument("report", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "suite":
        import cloud_lab_backend as B
        import lab_models
        import lab_suite

        if a.extern:
            if a.weg == "O":
                raise SystemExit("Weg O (offizielle Datei) gibt es am externen Server nicht")
            backend = B.ExternalBackend(a.extern, a.klass, json.loads(a.extern_meta))
        elif a.server:
            backend = B.Backend(a.server, a.models_dir, Path("lab-run"), {k: v[2] for k, v in lab_models.OFFICIAL.items()}, a.klass)
        else:
            raise SystemExit("--server oder --extern ist nötig")
        lab = Lab(backend=backend)
        if a.mitschnitt is not None:
            if a.satz == "kontrolle":
                raise SystemExit("Der Kontrollsatz wird nur gezählt, nie mitgeschnitten.")
            schneide_mit(a.mitschnitt)
        try:
            ids = a.ids
            os.environ["VYVY_WIEDERHOLUNG"] = str(a.wiederholung)
            if a.teil.strip():
                os.environ["VYVY_TEIL"] = a.teil.strip()
                anteil = lab_suite.teil_ids(a.satz, a.teil)
                ids = [i for i in anteil if not a.ids or i in a.ids]
            rep = lab_suite.run(lab, a.weg, a.out, ids, satz=a.satz, angaben=json.loads(a.erste_angaben) if a.erste_angaben.strip() else None)
            doc = json.loads(Path(a.out).read_text(encoding="utf-8"))
            if lab._slots is not None:
                doc["vorspann"] = lab._slots.ende()
            doc["peak_mb"] = round(lab.peak_mb)  # Spitze des Modellserver-Prozesses auf dem Läufer, nicht der Gesamtspeicher des Produkts
            Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            print(json.dumps({"weg": a.weg, "klasse": a.klass, **rep["zusammenfassung"], "peak_mb": round(lab.peak_mb)}, ensure_ascii=False))
        finally:
            backend.stop()
        return 0
    if a.cmd == "serve":
        import cloud_lab_backend as B
        import lab_models

        backend = B.Backend(a.server, a.models_dir, Path("lab-run"), {k: v[2] for k, v in lab_models.OFFICIAL.items()}, a.klass)
        lab = Lab(backend=backend, whisper_cli=a.whisper_cli, whisper_model=a.whisper_model)
        if a.out:
            try:
                rep = selftest(lab, a.out, a.audio_dir)
                try:
                    import cloud_lab_ui

                    cloud_lab_ui.build_ui(lab)
                    ui = True
                except Exception as e:  # noqa: BLE001 - the probe reports it
                    ui = f"{type(e).__name__}: {e}"
                print(json.dumps({"klasse": a.klass, "pruefungen": rep["pruefungen"], "peak_mb": round(lab.peak_mb), "ui_gebaut": ui}, ensure_ascii=False))
            finally:
                backend.stop()
            return 0
        import cloud_lab_ui

        if a.browser_probe:
            import lab_browser_probe

            demo, private = cloud_lab_ui.launch(lab, a.port, block=False)
            try:
                files = a.browser_probe / "files"
                files.mkdir(parents=True, exist_ok=True)
                for name, data in synthetic_files():
                    (files / name).write_bytes(data)
                rep = lab_browser_probe.drive(f"http://127.0.0.1:{a.port}", a.browser_probe, files, professional=(a.models_dir / "professional").is_dir() and any((a.models_dir / "professional").glob("*.gguf")))
                print(json.dumps({"schritte": len(rep["schritte"]), "peak_mb": round(lab.peak_mb)}, ensure_ascii=False))
            finally:
                demo.close()
                backend.stop()
                import shutil

                shutil.rmtree(private, ignore_errors=True)
            return 0
        def preload():  # the model is loaded while the person opens the page: the first question does not wait for it (a failure shows in the status line and in the first answer, never as a stand-in)
            try:
                backend.ensure("frozen")
            except Exception as e:  # noqa: BLE001
                print("Vorladen fehlgeschlagen:", type(e).__name__, str(e)[:300], flush=True)

        threading.Thread(target=preload, daemon=True).start()
        import lab_web

        lab_web.launch(lab, a.port)  # the personal assistant at /, the Gradio diagnosis at /diagnose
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
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
