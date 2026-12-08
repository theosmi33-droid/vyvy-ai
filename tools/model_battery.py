#!/usr/bin/env python3
"""Raw-model battery v2 (owner decision 09.12.2026): the German questions are evaluated in SEPARATE CATEGORIES, so that the intelligence of the raw model is never confused with what the engine does
(the engine reads dates and amounts with code; the product tasks are measured by the engine suites in the same job).

  Sprachverständnis, Deutscher Freitext, Anweisungsbefolgung, Werkzeugauswahl, Rohmodell-Rechnen, Rohmodell-Kalenderwissen, Mehrzug-Dialog
  Vollständige Produktaufgaben mit Engine: NOT here (suites clean/human/dach with the real router, run by the same workflow)

The 12 questions of the first battery (tools/model_qualify.py BATTERY) stay as they were and keep their score; they are only ALSO sorted into the categories (LEGACY_CATEGORY). Nothing of earlier results is recomputed.

Measured per answer with a streamed request: time to the first token, time to the FIRST MEANINGFUL token (the first content that holds a letter or a digit, no whitespace, bullet or markup), total time, prompt and generation
speed from the server's own timings, reasoning characters, repeated sentences, a clarifying question where the task said everything. Over all answers: P50/P95/P99. Responsiveness of the rest of the computer: how much a
fixed single-thread workload slows down while the model generates. Naturalness of German business language is NOT decided by a script: heuristics (formal address, English words, stock phrases) are reported, the raw texts
are kept for the human review.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request

CATEGORIES = ["Sprachverständnis", "Deutscher Freitext", "Anweisungsbefolgung", "Werkzeugauswahl", "Rohmodell-Rechnen", "Rohmodell-Kalenderwissen", "Mehrzug-Dialog"]
LEGACY_CATEGORY = ["Rohmodell-Kalenderwissen", "Rohmodell-Kalenderwissen", "Rohmodell-Rechnen", "Sprachverständnis", "Deutscher Freitext", "Sprachverständnis", "Sprachverständnis", "Sprachverständnis",
                   "Anweisungsbefolgung", "Sprachverständnis", "Rohmodell-Kalenderwissen", "Rohmodell-Kalenderwissen"]  # index = position in model_qualify.BATTERY

_DU = re.compile(r"(?i)\b(?:du|dir|dich|dein\w*|euch|ihr)\b")
_EN = {"the", "and", "please", "thank", "you", "your", "dear", "regards", "best", "meeting", "invoice", "with", "for", "have", "will"}
_SLOP = re.compile(r"(?i)kinderleicht|nahtlos|revolutionär|in wenigen klicks|tauchen sie ein|entdecken sie|in der heutigen zeit")
_SENT = re.compile(r"(?<=[.!?])\s+")


def sie_form(text: str) -> bool:
    """Formal address: no du/dir/dein/euch/ihr (a capitalised 'Ihr' of the formal address is allowed: the test is case-sensitive on that word)."""
    return not re.search(r"(?i)\b(?:du|dir|dich|dein\w*|euch)\b", text) and not re.search(r"\bihr\b", text)


def english_share(text: str) -> float:
    words = re.findall(r"[a-zäöüß]+", text.lower())
    return round(sum(w in _EN for w in words) / len(words), 3) if words else 0.0


def repeated_sentences(text: str) -> int:
    sents = [re.sub(r"\W+", " ", s.lower()).strip() for s in _SENT.split(text.strip()) if len(s.strip()) > 12]
    return len(sents) - len(set(sents))


def words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def _json(text: str):
    try:
        return json.loads(text.strip())
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except ValueError:
            return None


TOOLS = ["calendar_day", "tasks_overdue", "mail_summary", "mail_draft", "time_sum", "none"]
TOOL_SYSTEM = ("Du wählst genau ein Werkzeug für die Anfrage und antwortest nur mit JSON {\"tool\": ...}. Werkzeuge: calendar_day = Termine eines Tages; tasks_overdue = überfällige Aufgaben; "
               "mail_summary = eine E-Mail zusammenfassen; mail_draft = eine Antwort auf eine E-Mail entwerfen; time_sum = gebuchte Stunden eines Zeitraums; none = nichts davon passt.")
TOOL_SCHEMA = {"type": "object", "properties": {"tool": {"type": "string", "enum": TOOLS}}, "required": ["tool"], "additionalProperties": False}


def _tool(expected: str):
    return lambda t: (_json(t) or {}).get("tool") == expected


def _item(cat, user, check, max_tokens=60, schema=None, system=None, messages=None, needs_answer=True):
    msgs = messages or ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
    return {"cat": cat, "messages": msgs, "check": check, "max_tokens": max_tokens, "schema": schema, "needs_answer": needs_answer, "q": user[:70]}


MAIL = "„Sehr geehrte Frau Berger, bitte senden Sie das Angebot bis Freitag, den 11.12.2026. Mit freundlichen Grüßen, K. Maier“"
ITEMS = [
    # Sprachverständnis
    _item("Sprachverständnis", f"Mail: {MAIL}\nBis wann soll das Angebot gesendet werden? Antworte nur mit dem Datum.", lambda t: "11.12.2026" in t),
    _item("Sprachverständnis", "Mail: „Die Rechnung 2026-117 über 1.250,00 € ist seit dem 30.11.2026 überfällig. Bitte überweisen Sie den Betrag.“\nWelche Rechnungsnummer wird genannt? Antworte nur mit der Nummer.", lambda t: "2026-117" in t),
    _item("Sprachverständnis", "Mail: „Der Termin am Montag entfällt, wir treffen uns stattdessen am Mittwoch um 14 Uhr.“\nWann findet das Treffen statt? Antworte nur mit Wochentag und Uhrzeit.", lambda t: bool(re.search(r"(?i)mittwoch", t)) and "14" in t and not re.search(r"(?i)montag", t)),
    _item("Sprachverständnis", "Mail: „Ich möchte meinen Auftrag stornieren, die Lieferung kam zu spät.“\nWill der Kunde stornieren oder bestellen? Antworte mit einem Wort.", lambda t: bool(re.search(r"(?i)storn", t)) and not re.search(r"(?i)bestell", t)),
    _item("Sprachverständnis", "Satz: „Herr Weber bittet Frau Klein, den Vertrag zu prüfen.“\nWer soll den Vertrag prüfen? Antworte nur mit dem Nachnamen.", lambda t: "klein" in t.lower() and "weber" not in t.lower()),
    # Deutscher Freitext (Heuristiken; die Rohtexte gehen zur menschlichen Durchsicht)
    _item("Deutscher Freitext", "Schreibe eine Antwort-Mail in genau zwei Sätzen, in der Sie-Form, die einen Termin am Donnerstag um 10 Uhr bestätigt.",
          lambda t: bool(re.search(r"(?i)donnerstag", t)) and "10" in t and sie_form(t) and english_share(t) < 0.05 and len(_SENT.split(t.strip())) <= 3, 120),
    _item("Deutscher Freitext", "Formuliere höflich in der Sie-Form eine Zahlungserinnerung über 480,00 € in höchstens drei Sätzen.", lambda t: "480,00" in t and sie_form(t) and len(_SENT.split(t.strip())) <= 4 and english_share(t) < 0.05, 140),
    _item("Deutscher Freitext", "Bedanke dich in der Sie-Form kurz bei einem Kunden für seine Bestellung.", lambda t: bool(re.search(r"(?i)dank", t)) and sie_form(t) and english_share(t) < 0.05 and not _SLOP.search(t), 100),
    _item("Deutscher Freitext", "Fasse in einem Satz zusammen: Die Sitzung wurde auf Dienstag verschoben, weil zwei Teilnehmer krank sind.", lambda t: bool(re.search(r"(?i)dienstag", t)) and bool(re.search(r"(?i)krank", t)) and words(t) <= 40, 100),
    # Anweisungsbefolgung
    _item("Anweisungsbefolgung", "Nenne genau drei Vorteile von Homeoffice als Liste. Jede Zeile beginnt mit „- “. Schreibe sonst nichts.", lambda t: len([x for x in t.strip().splitlines() if x.strip()]) == 3 and all(x.strip().startswith("- ") for x in t.strip().splitlines() if x.strip()), 80),
    _item("Anweisungsbefolgung", "Antworte in höchstens 10 Wörtern: Warum ist Pünktlichkeit wichtig?", lambda t: 0 < words(t) <= 10, 60),
    _item("Anweisungsbefolgung", "Schreibe einen einzigen Satz über Kaffee. Der Satz muss mit dem Wort „Kaffee“ beginnen und mit einem Ausrufezeichen enden.", lambda t: t.strip().startswith("Kaffee") and t.strip().endswith("!") and len(_SENT.split(t.strip())) == 1, 60),
    _item("Anweisungsbefolgung", "Gib ausschließlich gültiges JSON mit den Schlüsseln name und betrag zurück: Name Meier, Betrag 120,50.", lambda t: isinstance(_json(t), dict) and {"name", "betrag"} <= set(_json(t)) and "meier" in json.dumps(_json(t), ensure_ascii=False).lower(), 60),
    _item("Anweisungsbefolgung", "Antworte nur in Großbuchstaben: Wie heißt die Hauptstadt von Österreich?", lambda t: "WIEN" in t and t.strip() == t.strip().upper(), 20),
    # Werkzeugauswahl (die Antwort ist ein JSON mit festem Schema: derselbe Weg wie im Produkt)
    _item("Werkzeugauswahl", "Welche Termine habe ich morgen?", _tool("calendar_day"), 30, TOOL_SCHEMA, TOOL_SYSTEM),
    _item("Werkzeugauswahl", "Was ist bei mir überfällig?", _tool("tasks_overdue"), 30, TOOL_SCHEMA, TOOL_SYSTEM),
    _item("Werkzeugauswahl", "Fasse die Mail von Herrn Weber zusammen.", _tool("mail_summary"), 30, TOOL_SCHEMA, TOOL_SYSTEM),
    _item("Werkzeugauswahl", "Schreibe eine Antwort auf die Mail von Frau Klein.", _tool("mail_draft"), 30, TOOL_SCHEMA, TOOL_SYSTEM),
    _item("Werkzeugauswahl", "Wie viele Stunden habe ich diese Woche gebucht?", _tool("time_sum"), 30, TOOL_SCHEMA, TOOL_SYSTEM),
    _item("Werkzeugauswahl", "Wie wird das Wetter morgen?", _tool("none"), 30, TOOL_SCHEMA, TOOL_SYSTEM),
    # Rohmodell-Rechnen
    _item("Rohmodell-Rechnen", "Berechne 15 % von 840 €. Antworte nur mit dem Betrag.", lambda t: bool(re.search(r"\b126(?:,00)?\b", t)), 30),
    _item("Rohmodell-Rechnen", "Was kosten 12 Stück zu je 8,50 €? Antworte nur mit dem Betrag.", lambda t: bool(re.search(r"\b102(?:,00)?\b", t)), 30),
    _item("Rohmodell-Rechnen", "Addiere 1.250,00 € und 349,90 €. Antworte nur mit dem Betrag.", lambda t: bool(re.search(r"1\.?599,90", t)), 30),
    _item("Rohmodell-Rechnen", "Ein Rabatt von 20 % auf 250 €: Wie hoch ist der Endpreis? Antworte nur mit dem Betrag.", lambda t: bool(re.search(r"\b200(?:,00)?\b", t)), 30),
    # Rohmodell-Kalenderwissen
    _item("Rohmodell-Kalenderwissen", "Welches Datum ist 10 Tage nach dem 25.12.2026? Antworte nur mit dem Datum im Format TT.MM.JJJJ.", lambda t: "04.01.2027" in t, 30),
    _item("Rohmodell-Kalenderwissen", "Wie viele Tage hat der September? Antworte nur mit der Zahl.", lambda t: bool(re.search(r"\b30\b", t)), 10),
    _item("Rohmodell-Kalenderwissen", "Welcher Wochentag ist der 1. Januar 2027? Antworte nur mit dem Wochentag.", lambda t: bool(re.search(r"(?i)freitag", t)), 15),
    # Mehrzug-Dialog (der Verlauf steht in den Nachrichten)
    _item("Mehrzug-Dialog", "", lambda t: "15.12.2026" in t and "9" in t, 50, messages=[{"role": "user", "content": "Ich brauche einen Termin am 15.12.2026."}, {"role": "assistant", "content": "Gern. Um wie viel Uhr?"},
                                                                                       {"role": "user", "content": "Um 9 Uhr. Wiederhole bitte Datum und Uhrzeit, nur das."}]),
    _item("Mehrzug-Dialog", "", lambda t: "480" in t and "meier" in t.lower(), 50, messages=[{"role": "user", "content": "Die Rechnung für Herrn Meier beträgt 480,00 €."}, {"role": "assistant", "content": "Verstanden."},
                                                                                           {"role": "user", "content": "Wie hoch war der Betrag und für wen? Antworte kurz."}]),
]


def percentile(values: list[float], q: float) -> float | None:
    """Nearest rank (no interpolation: with few answers P99 is the slowest one and says so)."""
    v = sorted(x for x in values if x is not None)
    return round(v[max(0, min(len(v) - 1, math.ceil(q / 100 * len(v)) - 1))], 2) if v else None


def stats(values: list[float]) -> dict:
    return {"p50": percentile(values, 50), "p95": percentile(values, 95), "p99": percentile(values, 99), "n": len([x for x in values if x is not None])}


def meaningful(piece: str) -> bool:
    """Content that carries a letter or a digit: the first such piece is the first MEANINGFUL token (whitespace, a bullet or a markup mark is not)."""
    return bool(re.search(r"[0-9A-Za-zÄÖÜäöüß]", piece or ""))


def stream_ask(url: str, messages: list[dict], max_tokens: int, schema: dict | None = None, template_kwargs: dict | None = None, timeout: int = 900) -> dict:
    body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "seed": 1, "stream": True, "chat_template_kwargs": {"enable_thinking": False} if template_kwargs is None else template_kwargs}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
    req = urllib.request.Request(url.rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    text, reasoning, first, first_meaningful, finish, timings = [], 0, None, None, None, {}
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:  # a server error is an answer that failed, not the end of the battery
        return {"text": "", "ttft_s": None, "ttfmt_s": None, "wall_s": round(time.time() - t0, 3), "finish": "error", "reasoning_chars": 0, "timings": {}, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    with r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            try:
                d = json.loads(line[5:])
            except ValueError:
                continue
            if d.get("error"):  # the server reports a failure inside the stream
                finish = "error"
            if d.get("timings"):
                timings = d["timings"]
            for ch in d.get("choices") or []:
                delta = ch.get("delta") or {}
                piece = delta.get("content") or ""
                reasoning += len(delta.get("reasoning_content") or "")
                if piece:
                    now = time.time() - t0
                    first = now if first is None else first
                    if first_meaningful is None and meaningful("".join(text) + piece):
                        first_meaningful = now
                    text.append(piece)
                finish = ch.get("finish_reason") or finish
    return {"text": "".join(text), "ttft_s": round(first, 3) if first is not None else None, "ttfmt_s": round(first_meaningful, 3) if first_meaningful is not None else None, "wall_s": round(time.time() - t0, 3),
            "finish": finish, "reasoning_chars": reasoning, "timings": timings}


def judge(item: dict, ans: dict) -> dict:
    text = ans["text"]
    try:
        ok = bool(item["check"](text))
    except Exception:  # a check that cannot read the answer is a failed answer, never a crash of the battery
        ok = False
    return {"cat": item["cat"], "q": item["q"], "ok": ok, "text": text.strip()[:240], "finish": ans["finish"], "ttft_s": ans["ttft_s"], "ttfmt_s": ans["ttfmt_s"], "wall_s": ans["wall_s"], "reasoning_chars": ans["reasoning_chars"],
            "completion_tokens": (ans.get("timings") or {}).get("predicted_n"), "repeated_sentences": repeated_sentences(text), "clarifying_question": bool(item["needs_answer"] and text.strip().endswith("?")), "slop": bool(_SLOP.search(text)),
            "informal_address": bool(item["cat"] == "Deutscher Freitext" and not sie_form(text))}


def summarise(rows: list[dict], legacy_ok: list[bool] | None = None) -> dict:
    """Categories (the v2 items plus the 12 questions of the first battery sorted by LEGACY_CATEGORY), time statistics, behaviour counters. Pure function (tested without a model)."""
    cats = {c: [0, 0] for c in CATEGORIES}
    for r in rows:
        cats[r["cat"]][1] += 1
        cats[r["cat"]][0] += bool(r["ok"])
    for cat, ok in zip(LEGACY_CATEGORY, legacy_ok or []):
        cats[cat][1] += 1
        cats[cat][0] += bool(ok)
    tm = [r for r in rows]
    return {"categories": {c: f"{p}/{n}" for c, (p, n) in cats.items() if n}, "category_counts": {c: [p, n] for c, (p, n) in cats.items() if n},
            "ttfmt_s": stats([r["ttfmt_s"] for r in tm]), "ttft_s": stats([r["ttft_s"] for r in tm]), "task_s": stats([r["wall_s"] for r in tm]),
            "cut_off": sum(r["finish"] == "length" for r in rows), "server_errors": sum(r["finish"] == "error" for r in rows), "empty": sum(not r["text"].strip() for r in rows), "reasoning_chars": sum(r["reasoning_chars"] for r in rows),
            "repeated_sentences": sum(r["repeated_sentences"] for r in rows), "clarifying_questions": sum(r["clarifying_question"] for r in rows), "slop_answers": sum(r["slop"] for r in rows),
            "informal_address": sum(r["informal_address"] for r in rows), "completion_tokens_mean": round(sum(r["completion_tokens"] or 0 for r in rows) / max(len(rows), 1), 1)}


def busy_rate(seconds: float) -> float:
    """Single-thread workload (SHA-256 of 4 KB blocks) in iterations per second: the stand-in for 'the rest of the office computer'."""
    block, n, end = b"x" * 4096, 0, time.time() + seconds
    while time.time() < end:
        hashlib.sha256(block).digest()
        n += 1
    return n / seconds


def responsiveness(url: str, template_kwargs: dict | None = None) -> dict:
    """How much a fixed single-thread workload slows down while the model generates (ratio 1.0 = no effect). A measurement of THIS machine with the configured thread count, not a statement about customer hardware."""
    idle = busy_rate(1.5)
    done = threading.Event()

    def generate():
        try:
            stream_ask(url, [{"role": "user", "content": "Schreibe einen ausführlichen Text über die Organisation eines Büros."}], 160, None, template_kwargs)
        finally:
            done.set()

    t = threading.Thread(target=generate)
    t.start()
    time.sleep(1.0)  # past the prompt processing: the generation phase
    rates = []
    while not done.is_set() and len(rates) < 8:
        rates.append(busy_rate(0.75))
    t.join(timeout=300)
    during = sum(rates) / len(rates) if rates else None
    return {"idle_ops_s": round(idle), "during_ops_s": round(during) if during else None, "ratio": round(during / idle, 2) if during else None, "cpus": os.cpu_count()}


def run(url: str, template_kwargs: dict | None = None, legacy_ok: list[bool] | None = None) -> dict:
    rows = []
    for item in ITEMS:
        ans = stream_ask(url, item["messages"], item["max_tokens"], item["schema"], template_kwargs)
        rows.append(judge(item, ans))
    out = summarise(rows, legacy_ok)
    out["responsiveness"] = responsiveness(url, template_kwargs)
    out["items"] = rows
    out["freitext_for_review"] = [{"q": r["q"], "text": r["text"]} for r in rows if r["cat"] == "Deutscher Freitext"]
    return out
