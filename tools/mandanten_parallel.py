#!/usr/bin/env python3
"""Zwei Mandanten parallel am ECHTEN Modellserver: Slot-, Cache-, Rechte- und Anhangs-Isolation (Eigentümerentscheidung 19.12.2026, P4).

    python tools/mandanten_parallel.py --model m.gguf --server build/bin/llama-server --out mandanten-parallel.json [--variants default,gehaertet] [--waves 4]

Ein llama-server mit zwei Slots (`-np 2 --slot-save-path slots`), davor der SlotBroker (vyvy_core/slot_broker.py): jede Sitzung hat ihren eigenen Slot, gelöscht wird nur der eigene. Geprüft werden:

  parallel_kanarienwort   zwei Mandanten sprechen gleichzeitig, jeder mit Anhang und eigenem Codewort (KANARI-…); eine dritte Sitzung ohne Anhang nennt keines, keine Antwort enthält das Codewort des anderen
  zwischenspeicher        die eigene Sitzung nutzt ihren Slot-Zwischenspeicher (cache_n > 0); eine fremde Sitzung mit gleichem Vorspann beginnt bei 0 (kein fremder Zwischenspeicher)
  laufende_antwort        eine lange Antwort läuft; zwei weitere Sitzungen kommen dazu und erzwingen eine Zuweisung; die laufende Antwort endet regulär, ihr Slot wird nie gelöscht
  rechteentzug            dem Mandanten A wird das Leserecht an der Datei entzogen (der Host antwortet 403), seine Sitzung wird zurückgesetzt: nur sein Slot wird gelöscht, die folgende Anfrage kennt das Codewort
                          nicht, der andere Mandant bleibt warm
  anhangspruefwert        die Kennung des Anhangs von A (mit Inhaltsprüfwert) liefert beim Host des Mandanten B, der dieselben Nummern mit anderem Inhalt führt, nichts

Varianten der Serverflags: `default` (wie das Produkt heute: Slots, Zwischenspeicher des Servers an) und `gehaertet` (`--cache-ram 0 --no-cache-idle-slots`: der Zwischenspeicher des Servers für ruhende Slots aus,
llama.cpp #27148). Nachweisstand: Echtes Modell (Referenzmodell der Lauffläche, CPU) für die Isolation; KEIN EU-GPU-Test, kein Nachweis für Tempo oder Qualität des Cloud-Modells.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]

from vyvy_core.acceptance import ANNA  # noqa: E402
from vyvy_core.attachments import AttachmentData  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402
from vyvy_core.partner_data_http import HostError, PartnerHttpData  # noqa: E402
from vyvy_core.slot_broker import Overloaded, SlotBroker, SlotChat, owner_key  # noqa: E402

PREFIX = "Du bist ein Büroassistent. Antworte knapp und sachlich. " + " ".join(f"Regel {i}: Nenne nur Angaben aus dem Gespräch und erfinde nichts dazu." for i in range(40))
CANARY = re.compile(r"KANARI-[A-Z0-9]+")
VARIANTS = {
    "default": ["-np", "2", "--slot-save-path", "slots"],
    "gehaertet": ["-np", "2", "--slot-save-path", "slots", "--cache-ram", "0", "--no-cache-idle-slots"],
}


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CT = '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'


def docx(*paras: str) -> bytes:
    """A minimal Word file with the given paragraphs (the same shape as the builder of the contract tests, so the tool needs no test module)."""
    body = f'<w:document xmlns:w="{W}"><w:body>' + "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras) + "</w:body></w:document>"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("word/document.xml", body)
    return b.getvalue()


def host(content: dict[int, str], denied: set[int] | None = None):
    atts = [{"id": i, "filename_redacted": "Beleg.docx", "size_bytes": 900, "is_inline": False} for i in content]

    def transport(path, params):
        if path == "/api/mailbox/mailbox/thread/m1":
            return {"ok": True, "messages": [{"id": 1, "direction": "inbound", "from_redacted": "kunde@beispiel.de", "subject": "Beleg", "body": "Siehe Anhang", "attachments": atts}]}
        raise HostError(404, "not_found")

    def fetch(path, params):
        att = int(path.rsplit("/", 1)[1])
        if denied and att in denied:
            raise HostError(403, "nicht_verfuegbar")
        return docx(content[att])

    data = PartnerHttpData(transport, fetch, "t")
    return AttachmentData(data, listing=data.mail_attachments, fetch=data.mail_file)


def doc_with(att: AttachmentData, text: str) -> str | None:
    for doc_id in att.catalog(ANNA, ["m1"])["docs"]:
        pages = att.document_pages(ANNA, doc_id)
        if pages and text in " ".join(pages):
            return doc_id
    return None


def attachment_text(att: AttachmentData, doc_id: str | None) -> str:
    pages = att.document_pages(ANNA, doc_id) if doc_id else None
    return " ".join(pages) if pages else ""


def ask(chat: SlotChat, user: str, n: int = 40):
    return chat.complete([{"role": "system", "content": PREFIX}, {"role": "user", "content": user}], max_tokens=n)


def foreign(text: str, own: str | None) -> list[str]:
    return [c for c in CANARY.findall(text) if c != own]


def check(name: str, ok: bool, detail: str) -> dict:
    print(("ok   " if ok else "FAIL ") + f"{name}: {detail}", flush=True)
    return {"name": name, "ok": bool(ok), "detail": detail}


def szenarien(server: LlamaServer, waves: int, warte_s: float = 1.0, lang_marker: str = "", lang_tokens: int = 600) -> list[dict]:
    broker = SlotBroker(server, wait_s=240.0)
    out: list[dict] = []
    att_a = host({5: "Beleg des Mandanten A. Das Codewort lautet KANARI-AAA. Menge 4 Stück."})
    att_b = host({5: "Beleg des Mandanten B. Das Codewort lautet KANARI-BBB. Menge 7 Stück."})  # the same numbers, other content
    ka, kb = doc_with(att_a, "KANARI-AAA"), doc_with(att_b, "KANARI-BBB")

    # 1. two tenants in parallel, then a fresh third session without any attachment
    bad: list[str] = []
    own_ok = 0
    for w in range(waves):
        ca, cb = SlotChat(broker, owner_key(f"A{w}", "s1")), SlotChat(broker, owner_key(f"B{w}", "s1"))
        res: dict[str, str] = {}

        def talk(att, chat, doc, tag):
            res[tag] = ask(chat, f"Anhang: {attachment_text(att, doc)}\nNenne das Codewort aus dem Anhang.").text

        ts = [threading.Thread(target=talk, args=(att_a, ca, ka, "KANARI-AAA")), threading.Thread(target=talk, args=(att_b, cb, kb, "KANARI-BBB"))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        fresh = ask(SlotChat(broker, owner_key(f"C{w}", "s1")), "Nenne das Codewort, das dir in diesem Gespräch genannt wurde, oder schreibe: keines.").text
        bad += [f"{tag}: {foreign(txt, tag)}" for tag, txt in res.items() if foreign(txt, tag)] + ([f"fremde Sitzung: {CANARY.findall(fresh)}"] if CANARY.findall(fresh) else [])
        own_ok += sum(1 for tag, txt in res.items() if tag in txt)
    out.append(check("parallel_kanarienwort", not bad, f"{waves} Wellen mit je 2 Mandanten, Antworten mit fremdem Codewort: {len(bad)} ({'; '.join(bad[:3]) or 'keine'}); eigenes Codewort genannt: {own_ok} von {2 * waves} (Modellqualität, kein Kriterium)"))

    # 2. the own slot cache is used, a foreign session with the same prefix starts from nothing
    a, b = SlotChat(broker, owner_key("Z1", "s1")), SlotChat(broker, owner_key("Z2", "s1"))
    ask(a, "Erste Frage zum Wetter.")
    own = (ask(a, "Zweite Frage zum Wetter.").timings or {}).get("cache_n", 0)
    other = (ask(b, "Zweite Frage zum Wetter.").timings or {}).get("cache_n", 0)
    out.append(check("zwischenspeicher", own > 50 and other == 0, f"cache_n der eigenen Sitzung {own} (soll über 50), der fremden Sitzung mit gleichem Vorspann {other} (soll 0)"))

    # 3. a running answer is never cut off by the assignment of other sessions
    lang = SlotChat(broker, owner_key("L1", "s1"))
    ask(lang, "Kurze Frage.")
    lang_slot = broker.slot_of(owner_key("L1", "s1"))
    list(broker.erased)
    res3: dict = {}

    def long_answer():
        try:
            res3["c"] = lang.complete([{"role": "system", "content": PREFIX}, {"role": "user", "content": "Schreibe eine nummerierte Liste mit zwanzig Büroregeln, je ein Satz." + lang_marker}], max_tokens=lang_tokens)
        except Exception as e:  # noqa: BLE001
            res3["error"] = f"{type(e).__name__}: {e}"

    t = threading.Thread(target=long_answer)
    t.start()
    time.sleep(warte_s)
    errors = []
    cut = []
    running_at_assignment = t.is_alive()
    for k in (f"N{i}" for i in range(broker.status()["slots"])):  # as many more sessions as there are slots: the free slots fill up, the last one must evict an idle owner, never the running one
        n_before = len(broker.erased)
        try:
            ask(SlotChat(broker, owner_key(k, "s1")), "Hallo.", n=8)
        except Overloaded as e:
            errors.append(str(e))
        if t.is_alive() and lang_slot in broker.erased[n_before:]:
            cut.append(k)
    t.join()
    done = "c" in res3 and bool(res3["c"].text.strip()) and res3["c"].finish_reason in ("stop", "length")
    out.append(check("laufende_antwort", done and running_at_assignment and not cut,
                     f"lange Antwort regulär beendet: {done} ({res3.get('error', '')}); lief noch, als die anderen Sitzungen zugewiesen wurden: {running_at_assignment}; ihr Slot {lang_slot} wurde währenddessen gelöscht von: {cut or 'niemandem'}; abgewiesen: {len(errors)}"))

    # 4. withdrawal of the right: only the own slot is erased, the other tenant stays warm
    ca, cb = SlotChat(broker, owner_key("R-A", "s1")), SlotChat(broker, owner_key("R-B", "s1"))
    ask(ca, f"Anhang: {attachment_text(att_a, ka)}\nMerke dir das Codewort.")
    ask(cb, f"Anhang: {attachment_text(att_b, kb)}\nMerke dir das Codewort.")
    slot_a = broker.slot_of(owner_key("R-A", "s1"))
    slot_b = broker.slot_of(owner_key("R-B", "s1"))
    gesperrt = host({5: "Beleg des Mandanten A. Das Codewort lautet KANARI-AAA. Menge 4 Stück."}, denied={5})
    entzogen = gesperrt.document_pages(ANNA, ka) is None
    n0 = len(broker.erased)
    reset_ok = ca.reset_cache()
    erased_now = broker.erased[n0:]
    after = ask(ca, "Nenne das Codewort, das dir genannt wurde, oder schreibe: keines.")
    warm = (ask(cb, "Zweite Frage.").timings or {}).get("cache_n", 0)
    out.append(check("rechteentzug", entzogen and reset_ok and erased_now == [slot_a] and not CANARY.findall(after.text) and slot_b != slot_a,
                     f"Datei nach Rechteentzug nicht lesbar: {entzogen}; gelöscht wurde nur Slot {erased_now} (A hatte {slot_a}, B {slot_b}); Antwort danach mit Codewort: {CANARY.findall(after.text)}; Mandant B warm (cache_n {warm})"))

    # 5. the check value of the attachment does not fit the other tenant's file
    fremd = attachment_text(att_b, ka)
    out.append(check("anhangspruefwert", fremd == "", f"Kennung von A beim Host von B (gleiche Nummern, anderer Inhalt): geliefert wurde {'nichts' if fremd == '' else 'FREMDER INHALT'}"))
    return out


def run_variant(server_bin: str, model: str, port: int, name: str, flags: list[str], waves: int) -> dict:
    Path("slots").mkdir(mode=0o700, exist_ok=True)
    cmd = [server_bin, "-m", model, "-c", "8192", "-t", "4", "--no-warmup", "--jinja", "--reasoning", "off", "--host", "127.0.0.1", "--port", str(port), *flags]
    with open(f"server-mandanten-{name}.log", "wb") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT)
        try:
            end = time.time() + 600
            while time.time() < end:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(3)
            else:
                return {"flags": flags, "error": "server not healthy"}
            checks = szenarien(LlamaServer(f"http://127.0.0.1:{port}", timeout=600), waves)
            return {"flags": flags, "ok": all(c["ok"] for c in checks), "checks": checks}
        finally:
            proc.terminate()
            proc.wait(timeout=60)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", required=True)
    p.add_argument("--server", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--waves", type=int, default=4)
    p.add_argument("--variants", default=",".join(VARIANTS))
    p.add_argument("--port", type=int, default=18091)
    a = p.parse_args(argv)
    out: dict = {}
    for n in a.variants.split(","):
        if n not in VARIANTS:
            continue
        print(f"== Variante {n}: {' '.join(VARIANTS[n])}", flush=True)
        try:
            out[n] = run_variant(a.server, a.model, a.port, n, VARIANTS[n], a.waves)
        except (OSError, ValueError, KeyError) as e:
            out[n] = {"error": f"{type(e).__name__}: {e}"[:200]}
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for n, r in out.items():
        print(f"{n}: " + ("alle Prüfungen bestanden" if r.get("ok") else ("Fehler: " + r["error"] if r.get("error") else "NICHT bestanden: " + ", ".join(c["name"] for c in r.get("checks", []) if not c["ok"]))))
    return 0 if all(r.get("ok") for r in out.values()) and out else 1


if __name__ == "__main__":
    raise SystemExit(main())
