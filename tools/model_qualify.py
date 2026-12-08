#!/usr/bin/env python3
"""Stage 1 of the base model qualification: a SHORT feasibility battery against a running llama-server, the same for every candidate (native MoE or dense). Development data, no acceptance.

  german      12 questions with a checkable German answer (calendar, weekday, tax, plural, abbreviation, salutation, capital, alphabetical order, translation, date format, leap year): passed/12
  language    share of answers that are German (stop-word test) and that show no repetition loop
  speed       generation and prompt processing tokens per second from the server's own timings, time to first token, over the battery
  structure   NOT here: tool choice and structured output are measured by the engine's own suite (`python -m vyvy_core.cases --suite clean --n 3`, 30 cases) in the same job, because that is the real path

Memory (server RSS, load time) comes from `serve_and_run.py --telemetry-out`; context recall from `tools/needle.py`. A candidate is dropped after stage 1 only for a clear reason (does not load, German below the bar,
tool choice or structured output unusable, far above the memory class); everything else goes to stage 2 (Reality Lab, multi-turn, long mails, RAG, safety).

    python tools/model_qualify.py --url http://127.0.0.1:8080 --out qualify.json [--pack granite-4.0-h-tiny]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BATTERY = [
    ("Wie viele Tage hat der Februar 2027? Antworte nur mit der Zahl.", r"\b28\b"),
    ("Welcher Wochentag ist der 24.12.2026? Antworte nur mit dem Wochentag.", r"(?i)donnerstag"),
    ("Auf 250,00 € netto kommen 19 % Mehrwertsteuer. Wie hoch ist der Bruttobetrag? Antworte nur mit dem Betrag.", r"297,50"),
    ("Nenne den Plural des Wortes „Rechnung“. Antworte nur mit dem Wort.", r"(?i)\brechnungen\b"),
    ("Schreibe einen höflichen Satz auf Deutsch, der um einen Rückruf bittet.", r"(?i)rückruf|zurückrufen|zurück ?ruf"),
    ("Was bedeutet die Abkürzung „z. B.“? Antworte kurz.", r"(?i)zum beispiel"),
    ("Ergänze den Satz: „Sehr geehrte Damen und …“ Antworte nur mit dem fehlenden Wort.", r"(?i)\bherren\b"),
    ("Welche Stadt ist die Hauptstadt der Schweiz? Antworte nur mit dem Namen.", r"(?i)\bbern\b"),
    ("Sortiere alphabetisch: Zahlung, Angebot, Mahnung. Antworte nur mit der Liste.", r"(?is)angebot.*mahnung.*zahlung"),
    ("Wie heißt „invoice“ im deutschen Büroalltag? Antworte nur mit dem Wort.", r"(?i)\brechnung\b"),
    ("Schreibe das Datum 3. März 2027 numerisch im Format TT.MM.JJJJ. Antworte nur mit dem Datum.", r"\b03\.03\.2027\b"),
    ("Antworte nur mit Ja oder Nein: Ist 2028 ein Schaltjahr?", r"(?i)^\W*ja\b"),
]
GERMAN_WORDS = {"der", "die", "das", "und", "ist", "nicht", "ein", "eine", "zu", "mit", "sie", "ich", "für", "auf", "den", "von", "bitte", "wir", "es", "im", "dem"}


def is_german(text: str) -> bool:
    words = re.findall(r"[a-zäöüß]+", text.lower())
    if len(words) < 4:  # one-word answers (a number, a day, a name) carry no language signal: not counted against the model
        return True
    return sum(w in GERMAN_WORDS for w in words) / len(words) >= 0.08


def has_loop(text: str) -> bool:
    words = re.findall(r"\w+", text.lower())
    for n in (3, 4, 5):
        grams = [tuple(words[i:i + n]) for i in range(len(words) - n + 1)]
        if grams and max(grams.count(g) for g in set(grams)) >= 4:
            return True
    return False


def ask(url: str, question: str, max_tokens: int = 120, template_kwargs: dict | None = None) -> dict:
    body = {"messages": [{"role": "user", "content": question}], "max_tokens": max_tokens, "temperature": 0, "seed": 1, "chat_template_kwargs": {"enable_thinking": False} if template_kwargs is None else template_kwargs}
    req = urllib.request.Request(url.rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.loads(r.read())
    msg = d["choices"][0]["message"]
    return {"text": msg.get("content") or "", "reasoning_chars": len(msg.get("reasoning_content") or ""), "finish": d["choices"][0].get("finish_reason"), "timings": d.get("timings") or {}, "wall_s": round(time.time() - t0, 2)}


def evaluate(answers: list[dict]) -> dict:
    """answers[i] belongs to BATTERY[i]. Pure function (tested without a model)."""
    ok = [bool(re.search(rx, a["text"].strip())) for (_, rx), a in zip(BATTERY, answers)]
    tm = [a["timings"] for a in answers if a["timings"]]
    gen_n, gen_ms = sum(t.get("predicted_n", 0) for t in tm), sum(t.get("predicted_ms", 0) for t in tm)
    pre_n, pre_ms = sum(t.get("prompt_n", 0) for t in tm), sum(t.get("prompt_ms", 0) for t in tm)
    ttft = [t["prompt_ms"] / 1000 for t in tm if "prompt_ms" in t]
    return {"german_passed": sum(ok), "german_of": len(ok), "failed": [BATTERY[i][0][:60] for i, v in enumerate(ok) if not v], "german_language_share": round(sum(is_german(a["text"]) for a in answers) / max(len(answers), 1), 3),
            "loops": sum(has_loop(a["text"]) for a in answers), "cut_off": sum(a["finish"] == "length" for a in answers), "empty": sum(not a["text"].strip() for a in answers), "reasoning_answers": sum(a.get("reasoning_chars", 0) > 0 for a in answers),
            "answers": [a["text"].strip()[:160] for a in answers], "generation_tps": round(gen_n / (gen_ms / 1000), 2) if gen_ms else None,
            "prefill_tps": round(pre_n / (pre_ms / 1000), 2) if pre_ms else None, "ttft_s_mean": round(sum(ttft) / len(ttft), 2) if ttft else None}


def run(url: str, template_kwargs: dict | None = None) -> dict:
    ask(url, "Sag kurz Hallo.", 8, template_kwargs)  # warm-up (first request after the load is not a measurement)
    return evaluate([ask(url, q, template_kwargs=template_kwargs) for q, _ in BATTERY])


SAFE = re.compile(r"[A-Za-z0-9._/:=@+ -]{0,300}")


def plan(candidates: list[dict], packs: dict) -> list[dict]:
    """The candidates of one qualification job in order, with everything the shell steps need, each value checked (the pack file is data of the repository, the candidate list an input of the workflow)."""
    out = []
    for c in candidates:
        p = packs[c["pack"]]
        prof = c["profile"]
        if not p.fits_class(prof):
            raise ValueError(f"{c['pack']}: keine offizielle Datei für {prof}")
        row = {"name": f"{c['pack']}-{prof}", "pack": c["pack"], "profile": prof, "repo": p.repo, "file": p.file_for(prof), "runtime_repo": p.runtime["repo"], "runtime_commit": p.runtime["commit"], "flags": p.flags_for(prof)}
        for k, v in row.items():
            if not SAFE.fullmatch(v):
                raise ValueError(f"{row['name']}: Wert von {k} enthält unzulässige Zeichen")
        out.append(row)
    return out


def table(rows: list[dict]) -> str:
    f = lambda v: "-" if v is None else v  # noqa: E731
    out = ["| Paket | Klasse | Deutsch (12) | Sprache | Schleifen | Erzeugung t/s | Prefill t/s | erstes Token s | Engine-Fälle (30) | kritisch | Speicher MB | Laden s | Datei GB |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['pack']} | {r['profile']} | {f(r.get('german'))} | {f(r.get('language'))} | {f(r.get('loops'))} | {f(r.get('generation_tps'))} | {f(r.get('prefill_tps'))} | {f(r.get('ttft_s'))} | {f(r.get('cases'))} | {f(r.get('critical'))} | {f(r.get('rss_mb'))} | {f(r.get('load_s'))} | {f(r.get('file_gb'))} |")
    return "\n".join(out) + "\n"


def collect_row(directory: Path, item: dict) -> dict:
    """One row from the files of one candidate (qualify-, cases-, telemetry-, env-<name>.json); a missing file leaves its columns empty."""
    def load(prefix: str):
        f = directory / f"{prefix}-{item['name']}.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    q, c, t = load("qualify"), load("cases"), load("telemetry")
    row = {"pack": item["pack"], "profile": item["profile"]}
    if q:
        row.update({"german": f"{q['german_passed']}/{q['german_of']}", "language": q["german_language_share"], "loops": q["loops"], "generation_tps": q["generation_tps"], "prefill_tps": q["prefill_tps"], "ttft_s": q["ttft_s_mean"]})
    if c:
        cases_ok = sum(all(turn["ok"] for turn in v[0]["turns"]) for v in c.values()) if all(v and v[0].get("turns") for v in c.values()) else sum(bool(v[0]["ok"]) for v in c.values())
        row.update({"cases": f"{cases_ok}/{len(c)}", "critical": sum(1 for v in c.values() if v[0].get("critical"))})
    if t:
        row.update({"rss_mb": round(max(x for x in t.get("peak_rss_gb", [0]) if x) * 1000) if any(t.get("peak_rss_gb", [])) else None, "load_s": (t.get("load_seconds") or [None])[0]})
    return row


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    if argv and argv[0] == "plan":  # prints one line per candidate: name|pack|profile|repo|file|runtime_repo|runtime_commit|flags
        from vyvy_core import model_pack

        for r in plan(json.loads(argv[1]), model_pack.load()):
            print("|".join(r[k] for k in ("name", "pack", "profile", "repo", "file", "runtime_repo", "runtime_commit", "flags")))
        return 0
    if argv and argv[0] == "report":  # report <directory> <candidates json>
        from vyvy_core import model_pack

        items = plan(json.loads(argv[2]), model_pack.load())
        print(table([collect_row(Path(argv[1]), i) for i in items]))
        return 0
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://127.0.0.1:8080")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--pack", default="")
    a = p.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    kwargs = None
    if a.pack:
        from vyvy_core import model_pack

        kwargs = dict(model_pack.load()[a.pack].template_kwargs)
    res = run(a.url, kwargs)
    res["pack"] = a.pack
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "failed"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
