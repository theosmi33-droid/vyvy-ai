#!/usr/bin/env python3
"""Generate training sentences with two open teacher models (runs on a Kaggle GPU).

Teachers, both pinned and in 4 bits on one T4, one after the other:
- Qwen2.5-14B-Instruct (Apache License 2.0): writes sentences for every intent
  and style, and judges every sentence of both teachers.
- Phi-4 (14B, MIT): a different model family that writes only the hard cases,
  near misses between intents and "unknown" requests, so the data does not
  follow one teacher's phrasing.
(Qwen 72B is not Apache-licensed: its licence requires "Built with Qwen" on models
trained with its output. 32B needs 65 GB of downloads for 4-bit loading.)

1. Generate: requests an office or trade worker would say, with timeframe and
   named person or company; near misses are labelled with the intent they really
   belong to.
2. Verify: Qwen classifies every sentence without knowing what it was asked
   for (one letter per intent, scored by logits). Only sentences where that
   matches the requested intent with probability >= --min-agree are kept;
   disagreements are recorded in synth_dropped.jsonl and never trained on.

Requests come in four strata (STRATA): clean standard German, everyday office
German, dialect, and the hard cases (near misses, "unknown"). Each kept sentence
names its stratum, and the manifest counts generated and kept sentences per stratum.

The teacher never sees a holdout sentence. The GitHub runner filters the result
against all holdouts (tools/import_synth.py) before it enters data/train/.

    python training/synthesize.py --out /kaggle/working
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import patterns  # noqa: E402
from synth_journal import PACKAGE_REQUESTS, Journal, packages  # noqa: E402

TEACHER = "Qwen/Qwen2.5-14B-Instruct"
REVISION = "cf98f3b3bbb457ad9e2bb7baf9a0125b6b88caa8"
SECOND = "microsoft/phi-4"  # MIT
SECOND_REVISION = "2db69c1c3e91a05d2c64a3185acfbaf36f744e25"

# What each intent means, in the words the teacher gets (contract 2, 25 intents, in the order of
# grammars/slots_v2.gbnf). Mirrors runner/bench.py INTENT_HELP.
INTENTS = {
    "appointments_today": "fragt nach den eigenen Terminen von heute: Besprechungen, Besuche, feste Zeiten oder wo "
                          "man heute hin muss",
    "appointments_tomorrow": "fragt nach den eigenen Terminen von morgen",
    "appointments_search": "sucht eigene Termine nach Stichwort, Person oder einem Zeitraum außer heute und morgen",
    "daily_agenda": "fragt, was heute insgesamt ansteht: den ganzen Tag über Termine, Aufgaben und Mails, oder "
                    "allgemein nach heute, ohne es auf eine Art einzugrenzen",
    "tasks_open": "fragt nach eigenen Aufgaben, die noch nicht erledigt sind, egal wann sie fällig sind",
    "tasks_overdue": "fragt nach eigenen Aufgaben, deren Frist schon vorbei ist, oder nach Vergessenem und "
                     "Liegengebliebenem",
    "tasks_search": "sucht eine bestimmte eigene Aufgabe nach Stichwort oder Person",
    "emails_unread": "fragt nach neuen oder ungelesenen E-Mails im eigenen Postfach",
    "emails_search": "sucht eigene E-Mails nach Absender, Betreff oder Stichwort",
    "email_thread_summary": "will einen eigenen Mailverlauf zusammengefasst haben",
    "web_search": "will etwas im Internet nachschlagen, auch aktuelle Fakten von draußen wie Wetter, "
                  "Öffnungszeiten, Preise oder Verkehr",
    "help_lookup": "fragt, wie man diese Bürosoftware bedient oder was sie kann",
    "create_appointment": "will einen neuen Termin im eigenen Kalender anlegen",
    "create_task": "will eine neue Aufgabe oder To-do anlegen",
    "complete_task": "will eine eigene Aufgabe als erledigt abhaken",
    "reschedule_task": "will eine eigene Aufgabe auf einen anderen Tag oder eine andere Zeit verschieben",
    "delete_task": "will eine eigene Aufgabe löschen",
    "write_email": "will eine neue E-Mail schreiben",
    "draft_reply": "will eine Antwort auf eine erhaltene E-Mail entwerfen",
    "start_timer": "will die Erfassung der Arbeitszeit starten",
    "stop_timer": "will die Erfassung der Arbeitszeit stoppen",
    "create_project": "will ein neues Projekt anlegen",
    "create_goal": "will ein neues Ziel setzen",
    "complete_goal": "will ein Ziel als erreicht markieren",
    "unknown": "alles andere: feststehendes Allgemeinwissen, Rechnen, Smalltalk, Kalender oder Angelegenheiten "
               "anderer Personen oder Firmen, und Aktionen ohne eigene Funktion wie Mail senden, Ziel löschen, "
               "priorisieren, Terminkonflikte prüfen oder Überweisen",
}
# Sharper rules for the intents the 2026-W45 round got wrong most often (Qwen's blind
# check kept only 17 create_task, 28 tasks_open and 13 daily_agenda sentences):
# what makes the intent, what it must not be confused with, and two examples
# written for this file (no holdout sentence, no error case of a holdout).
RULES = {
    "create_task": (
        "Es geht um etwas, das die Person selbst erledigen muss und als Aufgabe oder To-do notiert haben will. "
        "Kein Treffen mit anderen, kein Kalendereintrag, keine Uhrzeit für ein Gespräch: das wäre ein Termin. "
        "Typisch: Aufgabe, To-do, notier, merk dir, schreib auf, setz auf die Liste. "
        "Kein Auftrag ist: eine Frage, wie man Aufgaben oder Listen führt, ein Bericht über schon Erledigtes "
        "oder ein Gedanke ohne Bitte, ihn festzuhalten: das wäre unbekannt.",
        ["Setz auf meine Liste, dass ich die Materialrechnung vom Großhandel prüfen muss.",
         "Notier mir als To-do: Bohrmaschine zur Reparatur bringen."]),
    "tasks_overdue": (
        "Die Person fragt nur nach dem, was schon hätte fertig sein sollen: verpasste Fristen, Liegengebliebenes, "
        "Vergessenes. Fragt sie nach allem, was noch offen ist, ohne auf Verspätung abzuzielen, ist es offen, "
        "nicht überfällig.",
        ["Wo hänge ich mit meinen Erledigungen schon hinterher?",
         "Bei welchen Erledigungen bin ich inzwischen in Verzug geraten?"]),
    "unknown": (
        "Der Satz klingt nach Büroarbeit, verlangt aber nichts, was der Assistent kann: feststehendes Wissen "
        "erklären, fremde Kalender oder Postfächer, Erledigtes erzählen, eine Mail senden, ein Ziel löschen, "
        "Aufgaben priorisieren, Terminkonflikte prüfen, etwas bezahlen. Er darf Wörter wie Aufgabe, Termin oder "
        "Mail enthalten.",
        ["Was ist eigentlich der Unterschied zwischen einer Aufgabe und einem Projekt?",
         "Die Angebotsmappe für den Neubau hab ich vorhin schon fertig gemacht."]),
    "tasks_open": (
        "Die Person will wissen, was insgesamt noch zu erledigen ist, unabhängig von Fristen. "
        "Nicht nach Verpasstem, Überfälligem oder Vergessenem fragen: das wäre überfällig. "
        "Nicht nach Terminen oder Treffen fragen.",
        ["Was steht auf meiner Liste noch alles aus?",
         "Zeig mir die Sachen, die ich noch abarbeiten muss, egal bis wann."]),
    "daily_agenda": (
        "Die Person fragt nach dem heutigen Tag als Ganzem: entweder nennt sie mehrere Bereiche zusammen "
        "(Termine, Aufgaben, Mails), oder sie fragt allgemein, was heute ansteht, ohne es auf Termine oder auf "
        "Aufgaben einzugrenzen. Fragt sie nur nach Terminen, sind es die Termine von heute; nur nach offener "
        "Arbeit, die offenen Aufgaben. Morgen ist nie ein Tagesüberblick.",
        ["Gib mir den kompletten Überblick für heute mit Kalender, offenen Aufgaben und neuer Post.",
         "Wie schaut mein Tag heute eigentlich aus?"]),
    "web_search": (
        "Die Person will etwas, das sich ändert oder draußen nachzusehen ist: Wetter, Öffnungszeiten, Preise, "
        "Verkehr, aktuelle Meldungen. Feststehendes Wissen (Geschichte, Rechnen, Begriffe) ist unbekannt.",
        ["Hat der Baustoffhandel in Kempten am Samstag offen?",
         "Wie teuer ist Kupferrohr grad im Netz?"]),
    "help_lookup": (
        "Die Person fragt, wie sie in dieser Bürosoftware etwas macht oder ob die Software etwas kann. "
        "Keine Frage zu anderer Software, keine Bitte, die Sache gleich selbst zu erledigen.",
        ["Wo stell ich hier ein, dass Aufgaben eine Erinnerung bekommen?",
         "Kann das Programm Termine auch als Serie anlegen?"]),
}
# These intents get twice as many requests per style. 2026-W46: the adapters of
# 07./08.11. were rejected for create_task, tasks_overdue and regressions on
# unknown (per-intent counts only, no holdout sentence); tasks_open and
# daily_agenda keep their rules but no longer double, so the round stays well
# inside the 240-minute kernel limit (W45: 228 requests in 108 min).
WEAK = {"create_task", "tasks_overdue", "unknown"}

STYLES = [
    "kurzes, sauberes Hochdeutsch",
    "lockere Umgangssprache mit Füllwörtern wie halt, mal, eigentlich",
    "Bairisch, so wie man es spricht",
    "Schwäbisch, so wie man es spricht",
    "Berlinerisch oder Ruhrpott-Deutsch",
    "Norddeutsch oder Plattdeutsch gefärbt",
    "Schweizerdeutsch",
    "hastig getippt: klein geschrieben, ohne Satzzeichen, mit ein, zwei Tippfehlern",
    "sehr knapp, nur Stichworte wie bei einer Sprachsuche",
    "lang und umständlich, mit einem Nebensatz über die eigene Arbeitssituation",
]
ROLES = ["Elektriker", "Malermeisterin", "Bauleiter", "Praxismanagerin", "Steuerfachangestellter",
         "Außendienstlerin", "Lagerleiter", "Büroleiterin", "Schreiner", "Einkäuferin", "Hausverwalter",
         "Projektleiterin", "Dachdecker", "Kanzleiassistentin", "Gärtnerin", "Installateur"]
# Pairs that are easy to confuse: (really meant, could be mistaken for).
NEAR = [
    ("daily_agenda", "appointments_today"), ("appointments_today", "daily_agenda"),
    ("tasks_overdue", "tasks_open"), ("tasks_open", "tasks_overdue"),
    ("create_task", "create_appointment"), ("create_appointment", "create_task"),
    ("unknown", "appointments_today"), ("unknown", "emails_unread"), ("unknown", "tasks_open"),
    ("unknown", "create_appointment"), ("appointments_tomorrow", "appointments_today"),
    ("emails_unread", "unknown"), ("unknown", "create_task"), ("unknown", "tasks_overdue"),
    # 2026-W46: the rejected 1.5B adapter of 08.11. turned "unknown" into these two.
    ("unknown", "appointments_tomorrow"), ("unknown", "daily_agenda"),
    # Contract 2: the new intents and the boundaries the decision of 23.11.2026 spelled out.
    ("web_search", "unknown"), ("unknown", "web_search"), ("help_lookup", "unknown"),
    ("appointments_search", "appointments_today"), ("tasks_search", "tasks_open"),
    ("emails_search", "emails_unread"), ("email_thread_summary", "emails_search"),
    ("complete_task", "tasks_open"), ("reschedule_task", "create_task"), ("delete_task", "complete_task"),
    ("write_email", "draft_reply"), ("draft_reply", "write_email"), ("stop_timer", "start_timer"),
    ("create_project", "create_task"), ("create_goal", "create_task"), ("complete_goal", "complete_task"),
    ("unknown", "write_email"), ("unknown", "delete_task"),
]
# Every request belongs to one of four strata, from the foundation to the hard cases;
# each kept sentence carries its stratum and the manifest counts them per stratum.
# 1 clean standard German, 2 everyday office German (loose, terse, typed), 3 dialect,
# 4 near misses and "unknown" in any style.
STRATA = {1: "foundation", 2: "everyday", 3: "dialect", 4: "hard cases"}
STYLE_STRATUM = {STYLES[0]: 1, STYLES[1]: 2, STYLES[7]: 2, STYLES[8]: 2, STYLES[9]: 2,
                 STYLES[2]: 3, STYLES[3]: 3, STYLES[4]: 3, STYLES[5]: 3, STYLES[6]: 3}
# Dialect as people type it: a phonetic spelling invented for one sentence splits into
# many rare tokens and teaches the small model spellings nobody uses.
DIALECT_SPELLING = (" Schreibe den Dialekt so, wie Leute ihn in Nachrichten tippen, mit gängigen Schreibweisen; "
                    "keine Lautschrift und keine für einen Satz erfundenen Schreibungen.")
TIMEFRAMES = ("today", "tomorrow", "week", None)
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXY"  # one per intent, in the order of INTENTS


def stratum(intent: str, style: str, near: str | None) -> int:
    return 4 if near or intent == "unknown" else STYLE_STRATUM[style]


def gen_prompt(intent: str, style: str, role: str, n: int, near: str | None) -> str:
    task = (f"Schreibe {n} verschiedene Sätze, die eine Person aus dem Beruf {role} zu ihrem digitalen Büro-Assistenten sagt. "
            f"Jeder Satz {INTENTS[intent]}. Sprachstil: {style}.")
    if STYLE_STRATUM[style] == 3:
        task += DIALECT_SPELLING
    if intent in RULES:
        rule, examples = RULES[intent]
        task += f" Regel: {rule} Beispiele für die Art (nicht wiederholen): " + " | ".join(examples)
    if near:
        task += (f" Wichtig: Jeder Satz soll auf den ersten Blick so klingen, als ob er {INTENTS[near]}, "
                 f"gehört aber eindeutig zur ersten Beschreibung.")
    return (task + " Erfinde Namen von Personen und Firmen frei, keine echten. Keine Nummerierung, keine "
            "Erklärung. Antworte nur mit einem JSON-Array von Objekten mit den Feldern \"text\" (der Satz), "
            "\"timeframe\" (\"today\", \"tomorrow\", \"week\" oder null), \"entity\" (genannte Person, Firma "
            "oder genanntes Projekt als Text, sonst null) und \"content\" (Titel, Betreff oder Suchbegriff genau in "
            "den Worten des Satzes, sonst null).")


def classify_prompt(text: str) -> str:
    options = "\n".join(f"{LETTERS[k]}: {desc}" for k, desc in enumerate(INTENTS.values()))
    return (f"Ein Mitarbeiter sagt zu seinem Büro-Assistenten: \"{text}\"\n\nWas will er? Wähle genau eine "
            f"Möglichkeit.\n{options}\n\nAntworte nur mit dem Buchstaben.")


def span(value, text: str, limit: int) -> str | None:
    """A slot is a piece of the sentence or null: a value not written in the sentence, or too long, is dropped."""
    v = value.strip() if isinstance(value, str) else ""
    return v if v and v in text and len(v) <= limit else None


def parse_items(reply: str) -> list[dict]:
    m = re.search(r"\[.*\]", reply, re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or not isinstance(it.get("text"), str):
            continue
        text = " ".join(it["text"].split())
        if not 3 <= len(text) <= 200:
            continue
        tf = it.get("timeframe")
        out.append({"text": text, "timeframe": tf if tf in TIMEFRAMES else None,
                    "entity": span(it.get("entity"), text, 80), "content": span(it.get("content"), text, 120)})
    return out


def load(name: str, revision: str):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    tok = AutoTokenizer.from_pretrained(name, revision=revision)
    tok.padding_side = "left"
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        name, revision=revision, device_map={"": 0}, dtype=torch.float16,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                               bnb_4bit_compute_dtype=torch.float16))
    model.eval()
    return model, tok


def unload(name: str) -> None:
    """Free the GPU and the downloaded weights before the next teacher is loaded.

    The caller must drop its own reference to the model first (del model); a
    reference left anywhere keeps all of its ~9 GB on the GPU.
    """
    import gc
    import os
    import shutil

    import torch

    gc.collect()
    torch.cuda.empty_cache()
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    shutil.rmtree(hub / ("models--" + name.replace("/", "--")), ignore_errors=True)
    print(f"unloaded {name}: GPU memory allocated {torch.cuda.memory_allocated() / 2**30:.2f} GiB, "
          f"reserved {torch.cuda.memory_reserved() / 2**30:.2f} GiB", flush=True)


def chat(tok, text: str) -> str:
    return tok.apply_chat_template([{"role": "user", "content": text}], tokenize=False, add_generation_prompt=True)


#: The Kaggle kernel of the synthesis is pushed with a 240-minute timeout (.github/workflows/synth.yml). The script wrote nothing before the end, so
#: a round that needed longer (2026-11-28 and 2026-12-03-c00: 492 and 528 of 736 Qwen requests after 14400 s, nothing kept, about 240 GPU minutes
#: lost each) delivered no sentence. The generation now stops by itself with this much of the budget left for the blind check and the writing.
DEFAULT_BUDGET_MIN = 215.0
CHECK_RESERVE_MIN = 25.0


def batches_within(requests: list, batch: int, until: float, clock=time.time):
    """(start, chunk) for every batch that may still start before `until` (epoch seconds); the generator ends at the first batch that may not."""
    for start in range(0, len(requests), batch):
        if clock() >= until:
            return
        yield start, requests[start:start + batch]


def answer_batch(model, tok, chunk: list[tuple], teacher: str, per_request: int) -> list[dict]:
    """One batch of requests to one teacher; the parsed sentences with their intent, near-miss partner and stratum."""
    import torch

    enc = tok([chat(tok, r[2]) for r in chunk], return_tensors="pt", padding=True).to(0)
    with torch.no_grad():
        gen = model.generate(**enc, max_new_tokens=60 * per_request, do_sample=True, temperature=0.9,
                             top_p=0.95, pad_token_id=tok.pad_token_id)
    out = []
    for (intent, near, _, layer), ids in zip(chunk, gen[:, enc["input_ids"].shape[1]:]):
        for it in parse_items(tok.decode(ids, skip_special_tokens=True)):
            out.append({**it, "intent": intent, "near": near, "stratum": layer, "teacher": teacher})
    return out


def judge(model, tok, chunk: list[dict], letter_ids: list[int], names: list[str], min_agree: float) -> tuple[list[dict], list[dict]]:
    """Blind check of up to 16 sentences by Qwen: (kept, dropped)."""
    import torch

    enc = tok([chat(tok, classify_prompt(c["text"])) for c in chunk], return_tensors="pt", padding=True).to(0)
    with torch.no_grad():
        # Only the last position is needed; full logits for 16 prompts need ~1.7 GB.
        logits = model(**enc, logits_to_keep=1).logits[:, -1, :][:, letter_ids].float()
    probs = torch.softmax(logits, dim=-1)
    kept, dropped = [], []
    for c, pr in zip(chunk, probs):
        k = int(pr.argmax())
        agree = float(pr[names.index(c["intent"])])
        row = {"text": c["text"], "intent": c["intent"], "timeframe": c["timeframe"], "entity": c["entity"],
               "content": c.get("content"), "stratum": c["stratum"]}
        if names[k] == c["intent"] and agree >= min_agree:
            kept.append({**row, "teacher": c["teacher"]})
        else:
            dropped.append({**row, "teacher": c["teacher"], "judge": names[k], "agree": round(agree, 3), "near": c["near"]})
    return kept, dropped


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Generate Vyvy training sentences with two teacher models")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--per-request", type=int, default=12)
    p.add_argument("--rounds", type=int, default=2, help="Qwen requests per intent and style")
    p.add_argument("--near-styles", type=int, default=4, help="styles per near-miss pair, per teacher")
    p.add_argument("--batch", type=int, default=12)
    p.add_argument("--min-agree", type=float, default=0.6)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--round", default="", help="synthesis round, e.g. 2026-W45; also sets the seed")
    p.add_argument("--no-phi", action="store_true", help="Qwen only")
    p.add_argument("--limit", type=int, default=0, help="only this many requests per teacher (smoke test)")
    p.add_argument("--budget-minutes", type=float, default=DEFAULT_BUDGET_MIN,
                   help="the whole run, models loading included; generation stops early enough to leave the blind check and the writing "
                        f"{CHECK_RESERVE_MIN:g} minutes (the kernel is killed at 240)")
    p.add_argument("--patterns", type=int, default=40,
                   help="Qwen requests from the error-category templates in training/patterns.py (0 = none)")
    args = p.parse_args(argv)

    import torch

    # Collect names failures after the round; each weekly round samples with its own seed.
    print(f"run vyvy-synth-{args.round or 'manual'}", flush=True)
    if args.round:
        args.seed = int(hashlib.sha256(args.round.encode()).hexdigest()[:8], 16)
    rng = random.Random(args.seed)
    torch.manual_seed(args.seed)
    started = time.time()
    deadline = started + args.budget_minutes * 60
    generate_until = deadline - CHECK_RESERVE_MIN * 60

    def request(intent: str, style: str, near: str | None) -> tuple:
        return (intent, near, gen_prompt(intent, style, rng.choice(ROLES), args.per_request, near),
                stratum(intent, style, near))

    qwen_requests = [request(intent, style, None) for intent in INTENTS for style in STYLES
                     for _ in range(args.rounds * (2 if intent in WEAK else 1))]
    qwen_requests += [request(intent, style, near)
                      for intent, near in NEAR for style in rng.sample(STYLES, args.near_styles)]
    # Error categories of rejected adapters (training/patterns.py): other people's calendars,
    # everyday questions and small talk with a time word, regional time words, "Morgen".
    qwen_requests += [(intent, None, patterns.pattern_prompt(key, region, rng.choice(ROLES), args.per_request,
                                                             INTENTS[intent]), layer)
                      for key, intent, region, layer in patterns.pattern_requests(rng, args.patterns)]
    # Phi-4 only writes the hard cases: near misses and "unknown" in every style.
    phi_requests = [request(intent, style, near)
                    for intent, near in NEAR for style in rng.sample(STYLES, args.near_styles)]
    phi_requests += [request("unknown", style, None) for style in STYLES]
    rng.shuffle(qwen_requests)
    rng.shuffle(phi_requests)
    if args.limit:
        qwen_requests, phi_requests = qwen_requests[:args.limit], phi_requests[:args.limit]
    if args.no_phi:
        phi_requests = []

    meta = {"round": args.round or "manual", "seed": args.seed, "planned": {"phi-4": len(phi_requests), "qwen2.5-14b": len(qwen_requests)},
            "per_request": args.per_request, "min_agree": args.min_agree}
    journal = Journal(args.out, meta)
    if journal.resumed:
        print(f"resuming: {journal.answered}, {len(journal.kept)} kept, {len(journal.pending())} waiting for the check", flush=True)
    names = list(INTENTS)

    def run_packages(model, tok, requests: list, teacher: str, until: float, check_now: bool, letter_ids: list[int]) -> None:
        first = journal.answered_requests(teacher)
        for index, chunk in packages(requests, PACKAGE_REQUESTS, first):
            if time.time() >= until:
                break
            got = []
            for start in range(0, len(chunk), args.batch):
                got += answer_batch(model, tok, chunk[start:start + args.batch], teacher, args.per_request)
            journal.add_candidates(got)
            if check_now:
                check_pending(model, tok, letter_ids)
            journal.package_done(teacher, index + len(chunk))
            print(f"{teacher}: {index + len(chunk)}/{len(requests)} requests, {len(journal.candidates)} candidates, {len(journal.kept)} kept, "
                  f"{time.time() - started:.0f} s", flush=True)
        if journal.answered_requests(teacher) < len(requests):
            print(f"{teacher}: time box reached, {journal.answered_requests(teacher)} of {len(requests)} requests answered; the rest is not asked", flush=True)

    def check_pending(model, tok, letter_ids: list[int]) -> None:
        """Blind check by Qwen for the sentences on disk that have none yet (its own and Phi-4's): kept only on agreement."""
        todo = journal.pending()
        for start in range(0, len(todo), 16):
            if time.time() >= deadline:
                print(f"time box reached in the blind check: {start} of {len(todo)} sentences checked, the rest waits", flush=True)
                return
            kept, dropped = judge(model, tok, todo[start:start + 16], letter_ids, names, args.min_agree)
            journal.add_checked(kept, dropped)

    if phi_requests and journal.answered_requests("phi-4") < len(phi_requests):
        model, tok = load(SECOND, SECOND_REVISION)
        print(f"{SECOND} loaded after {time.time() - started:.0f} s", flush=True)
        run_packages(model, tok, phi_requests, "phi-4", started + 0.4 * (generate_until - started), False, [])  # Qwen, the main source, keeps most of the time
        del model, tok
        unload(SECOND)
        if torch.cuda.memory_allocated() > 2**30:
            raise SystemExit("Phi-4 still holds GPU memory after unloading; Qwen would not fit")
    model, tok = load(TEACHER, REVISION)
    print(f"{TEACHER} loaded after {time.time() - started:.0f} s", flush=True)
    letter_ids = [tok.encode(L, add_special_tokens=False)[0] for L in LETTERS]
    check_pending(model, tok, letter_ids)  # Phi-4's sentences, and whatever an earlier session left unchecked
    run_packages(model, tok, qwen_requests, "qwen2.5-14b", generate_until, True, letter_ids)
    check_pending(model, tok, letter_ids)

    kept, dropped, candidates = journal.kept, journal.dropped, journal.candidates
    journal.write_final()  # synth_dropped.jsonl is written incrementally; disagreements stay on record but never enter training
    answered = journal.answered_requests("qwen2.5-14b") + journal.answered_requests("phi-4")
    unchecked = len(journal.pending())
    by_teacher = {t: {"generated": sum(c["teacher"] == t for c in candidates),
                      "kept": sum(r["teacher"] == t for r in kept),
                      "dropped": sum(r["teacher"] == t for r in dropped)} for t in ("qwen2.5-14b", "phi-4")}
    manifest = {"teacher": TEACHER, "teacher_revision": REVISION, "license": "Apache-2.0",
                "second_teacher": None if args.no_phi else SECOND,
                "second_teacher_revision": None if args.no_phi else SECOND_REVISION,
                "second_license": None if args.no_phi else "MIT",
                "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "round": args.round, "seed": args.seed, "requests": len(qwen_requests) + len(phi_requests),
                "requests_answered": answered, "budget_minutes": args.budget_minutes, "resumed": journal.resumed,
                "time_boxed": answered < len(qwen_requests) + len(phi_requests) or unchecked > 0, "unchecked": unchecked,
                "package_requests": PACKAGE_REQUESTS,
                "generated": len(candidates), "unique": len(candidates), "kept": len(kept),
                "dropped_by_verification": len(dropped), "by_teacher": by_teacher, "min_agree": args.min_agree,
                "per_intent": {i: sum(r["intent"] == i for r in kept) for i in INTENTS},
                "per_stratum": {f"{s} {name}": {"generated": sum(c["stratum"] == s for c in candidates),
                                                "kept": sum(r["stratum"] == s for r in kept)}
                                for s, name in STRATA.items()},
                "minutes": round((time.time() - started) / 60, 1)}
    (args.out / "synth_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=1))
    return 0 if kept else 1


if __name__ == "__main__":
    raise SystemExit(main())
