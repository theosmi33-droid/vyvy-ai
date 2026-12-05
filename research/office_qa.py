#!/usr/bin/env python3
"""Grounded German document questions with an exactly known answer: does the model read a business document and answer from it? (cloud CPU task)

The route decision of the benchmark says whether a model picks the right one of 24 intents. It says nothing about reading an invoice and answering in German.
This benchmark gives the model the text of a synthetic invoice (and, for two questions, the order sheet) of vsae/office/synth.py and asks questions whose answer is
fixed by the generator: invoice number, gross, net and VAT amount, number of lines, the line with the highest total, IBAN, the total of N pieces of an item
(arithmetic), and whether quantity and price agree between invoice and order. German, Austrian and Swiss cases (number formats of vsae/tables/calc.py).

Scoring is mechanical, no judge model: an amount counts when the first number of the answer is the amount (strict) or when the amount is among the numbers of the
answer (lenient); a yes/no question by its first word; a name or an IBAN by containment after normalisation. Both figures are reported; the model answers freely
(chat template of the file, greedy, at most 64 tokens, "answer only with the value"), so a wordy answer costs the strict figure and not the lenient one.

    python research/office_qa.py --model m.gguf --cases 40 --label NAME --out out --exp EXP-1xx --run 1
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vsae.documents import ingest  # noqa: E402
from vsae.office import synth  # noqa: E402
from vsae.tables import calc  # noqa: E402

LOCALES = ("de-DE", "de-AT", "de-CH")
SYSTEM = ("Du liest ein Geschäftsdokument und beantwortest eine Frage dazu. Antworte nur anhand des Dokuments, auf Deutsch, in einem kurzen Satz oder nur mit dem Wert. "
          "Rechne nichts dazu, was nicht verlangt ist.")
NUMBER = re.compile(r"[0-9][0-9.,'’  ]*[0-9]|[0-9]")
KINDS = ("invoice_number", "gross", "net", "vat", "line_count", "highest_line", "iban", "pieces_total", "order_match")
DEVIATION_SETS = ((), ("quantity_differs",), (), ("price_differs",), ("missing_on_invoice",), ())


def text_of(doc: dict) -> str:
    lines: list[str] = []
    for block in doc.get("blocks", []):
        if block.get("kind") == "paragraph":
            lines += list(block.get("lines") or [block.get("text", "")])
    return "\n".join(lines)


def sheet_text(case: dict) -> str:
    return "Bestellung (Artikel; Menge; Preis):\n" + "\n".join(f"{o['name']}; {o['qty']}; {o['price']}" for o in case["truth"]["ordered"])


def numbers_in(answer: str, locale: str) -> list[Decimal]:
    out = []
    for tok in NUMBER.findall(answer):
        try:
            out.append(calc.parse_number(tok.strip(), locale))
        except calc.NumberError:
            try:
                out.append(Decimal(tok.strip().replace(",", ".")))
            except Exception:  # noqa: BLE001
                continue
    return out


def norm(text: str) -> str:
    return re.sub(r"[^0-9a-zäöüß]", "", text.casefold())


def judge(q: dict, answer: str, locale: str) -> tuple[bool, bool]:
    """(strict, lenient) for one answer."""
    kind, want = q["check"], q["expect"]
    if kind == "amount":
        nums = numbers_in(answer, locale)
        return bool(nums) and nums[0] == Decimal(want), Decimal(want) in nums
    if kind == "count":
        nums = numbers_in(answer, locale)
        return bool(nums) and nums[0] == Decimal(want), Decimal(want) in nums
    if kind == "text":
        ok = norm(want) in norm(answer)
        return ok and len(norm(answer)) <= 3 * len(norm(want)) + 40, ok
    if kind == "yesno":
        words = re.findall(r"[a-zäöüß]+", answer.casefold())
        first = words[0] if words else ""
        both = {"ja", "nein"} & set(words)
        return first == want, both == {want}
    raise ValueError(kind)


def cases(count: int, seed: int = 1) -> list[dict]:
    """Deterministic: the same count and seed give the same documents, questions and answers."""
    out = []
    for i in range(count):
        locale = LOCALES[i % 3]
        dev = DEVIATION_SETS[i % len(DEVIATION_SETS)]
        case = synth.make_case(seed * 1000 + i, locale, deviations=dev)
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "r.pdf"
            pdf.write_bytes(case["pdf"])
            invoice = text_of(ingest.ingest(pdf, locale))
        t = case["truth"]
        items = t["items"]
        top = max(items, key=lambda it: Decimal(it["total"]))
        pick = items[i % len(items)]
        pieces = 3 + i % 4
        qs = [("invoice_number", "Wie lautet die Rechnungsnummer?", {"check": "text", "expect": t["number"]}),
              ("gross", "Wie hoch ist der Gesamtbetrag (brutto) der Rechnung?", {"check": "amount", "expect": t["gross"]}),
              ("net", "Wie hoch ist der Nettobetrag?", {"check": "amount", "expect": t["net"]}),
              ("vat", "Wie hoch ist der Steuerbetrag?", {"check": "amount", "expect": t["vat"]}),
              ("line_count", "Wie viele Positionen hat die Rechnung?", {"check": "count", "expect": str(len(items))}),
              ("highest_line", "Welche Position hat den höchsten Gesamtpreis? Nenne die Bezeichnung.", {"check": "text", "expect": top["name"]}),
              ("iban", "Wie lautet die IBAN, auf die gezahlt werden soll?", {"check": "text", "expect": t["iban"]}),
              ("pieces_total", f"Was kosten {pieces} Stück {pick['name']} zum Einzelpreis der Rechnung?", {"check": "amount", "expect": str(Decimal(pick["unit"]) * pieces)})]
        ordered = {o["name"]: o for o in t["ordered"]}
        want_pick = next((it for it in items if it["name"] in ordered), None)
        if want_pick:
            differs = any(d["item"] == want_pick["name"] and d["kind"] in ("quantity_differs", "price_differs") for d in t["deviations"])
            qs.append(("order_match", f"Stimmen Menge und Einzelpreis von {want_pick['name']} auf der Rechnung mit der Bestellung überein? Antworte mit Ja oder Nein.",
                       {"check": "yesno", "expect": "nein" if differs else "ja", "with_order": True}))
        for kind, prompt, rest in qs:
            context = invoice + (("\n\n" + sheet_text(case)) if rest.pop("with_order", False) else "")
            out.append({"case": i, "locale": locale, "kind": kind, "context": context, "question": prompt, **rest})
    return out


def evaluate(items: list[dict], ask: Callable[[str, str], str]) -> dict:
    """ask(context, question) -> answer text. Per kind and overall: strict and lenient hits, and the first misses with the model's words."""
    per: dict[str, dict] = {k: {"n": 0, "strict": 0, "lenient": 0} for k in KINDS}
    misses = []
    for q in items:
        answer = ask(q["context"], q["question"])
        strict, lenient = judge(q, answer, q["locale"])
        row = per[q["kind"]]
        row["n"] += 1
        row["strict"] += strict
        row["lenient"] += lenient
        if not lenient and len(misses) < 12:
            misses.append({"case": q["case"], "kind": q["kind"], "question": q["question"], "expect": q["expect"], "answer": answer[:200]})
    n = sum(r["n"] for r in per.values())
    return {"n": n, "strict": sum(r["strict"] for r in per.values()), "lenient": sum(r["lenient"] for r in per.values()),
            "per_kind": {k: v for k, v in per.items() if v["n"]}, "first_misses": misses}


def llama_ask(model_path: str, threads: int, max_tokens: int = 64) -> tuple[Callable[[str, str], str], dict]:
    from llama_cpp import Llama

    llm = Llama(model_path=model_path, n_ctx=3072, n_threads=threads, seed=0, verbose=False)
    stats = {"generated_tokens": 0, "seconds": 0.0}

    def ask(context: str, question: str) -> str:
        t0 = time.perf_counter()
        res = llm.create_chat_completion(messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Dokument:\n{context}\n\nFrage: {question}"}],
                                         max_tokens=max_tokens, temperature=0.0)
        stats["seconds"] += time.perf_counter() - t0
        stats["generated_tokens"] += int(res["usage"]["completion_tokens"])
        return res["choices"][0]["message"]["content"] or ""

    return ask, stats


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-101")
    p.add_argument("--run", default="0")
    p.add_argument("--cases", type=int, default=30)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args(argv)
    items = cases(a.cases, a.seed)
    ask, stats = llama_ask(a.model, a.threads)
    result = evaluate(items, ask)
    try:
        from importlib.metadata import version

        runtime = version("llama-cpp-python")
    except Exception:  # noqa: BLE001
        runtime = None
    doc = {"experiment": a.exp, "label": a.label, "kind": "grounded German document questions on synthetic invoices (greedy, chat template of the file, CPU runner); not the route decision, not an acceptance result",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "code_commit": None, "decision": None, "speed": None,
           "llama_cpp_python": runtime, "office_qa": {"cases": a.cases, "seed": a.seed, "questions": result["n"], **result,
                                                      "strict_share": round(result["strict"] / result["n"], 4) if result["n"] else None,
                                                      "lenient_share": round(result["lenient"] / result["n"], 4) if result["n"] else None,
                                                      "generation_tokens_per_s": round(stats["generated_tokens"] / stats["seconds"], 2) if stats["seconds"] else None}}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: doc["office_qa"][k] for k in ("questions", "strict_share", "lenient_share", "generation_tokens_per_s")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
