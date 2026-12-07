#!/usr/bin/env python3
"""Long-context recall on office-like records: a file list of similar German records (project, deadline, amount, contact), questions about records spread over the whole context.

The records are deliberately alike (only number, date, amount differ), so that a model that blurs details fails: this is closer to a real file list than a single odd sentence. The truth is
exact: an answer counts only if the amount and the deadline appear exactly as written (strict). The context is built to a target token count (measured by the server, not estimated), the
questions are asked one after the other (the prompt prefix is cached, so the long prefill is paid once).

    python tools/needle.py --url http://127.0.0.1:8080 --tokens 4000,8000,16000 --questions 6 --out needle.json
"""

from __future__ import annotations

import argparse
import json
import random
import re
import time
import urllib.request
from pathlib import Path

SYSTEM = "Du bist ein Büroassistent. Antworte knapp, nur anhand der Aktenliste. Nenne Betrag und Frist genau wie dort geschrieben."


def euro(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def records(n: int, seed: int = 11) -> list[dict]:
    rnd = random.Random(seed)
    out = []
    for i in range(1, n + 1):
        out.append({"id": i, "frist": f"{rnd.randint(1, 28):02d}.{rnd.randint(1, 12):02d}.2027", "betrag": euro(rnd.uniform(100, 99000)), "kontakt": f"Frau Beispiel{i}", "projekt": f"{chr(65 + i % 26)}{i}"})
    return out


def render(recs: list[dict]) -> str:
    return "\n".join(f"Akte {r['id']}: Projekt {r['projekt']}, Frist {r['frist']}, Betrag {r['betrag']} Euro, Ansprechpartner {r['kontakt']}." for r in recs)


def chat(url: str, messages: list[dict], n: int = 40) -> dict:
    body = json.dumps({"messages": messages, "max_tokens": n, "temperature": 0, "seed": 1, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}}).encode()
    t0 = time.time()
    with urllib.request.urlopen(urllib.request.Request(url.rstrip("/") + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"}), timeout=3600) as r:
        d = json.loads(r.read())
    return {"text": d["choices"][0]["message"].get("content") or "", "prompt_tokens": d["usage"]["prompt_tokens"], "wall_s": round(time.time() - t0, 1), "timings": d.get("timings", {})}


def count_tokens(url: str, text: str) -> int:
    """Token count by the server's own tokenizer (cheap, no evaluation of the prompt)."""
    req = urllib.request.Request(url.rstrip("/") + "/tokenize", data=json.dumps({"content": text}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return len(json.loads(r.read())["tokens"])


def judge(answer: str, rec: dict) -> dict:
    return {"betrag": rec["betrag"] in answer, "frist": rec["frist"] in answer}


def run(url: str, targets: list[int], questions: int, seed: int = 11) -> list[dict]:
    rows = []
    for target in targets:
        n = max(20, int(target / 36))
        for _ in range(5):  # adjust the record count until the measured length is within 3 % of the target (the chat wrapper adds about 40 tokens)
            recs = records(n, seed)
            length = count_tokens(url, SYSTEM + render(recs)) + 40
            ratio = length / target
            if 0.97 <= ratio <= 1.03:
                break
            n = max(20, int(n / ratio))
        rnd = random.Random(seed + target)
        ids = sorted(rnd.sample(range(1, len(recs) + 1), min(questions, len(recs))))
        results = []
        for i in ids:
            rec = recs[i - 1]
            a = chat(url, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": render(recs) + f"\n\nWelchen Betrag und welche Frist hat Akte {i}?"}])
            j = judge(a["text"], rec)
            results.append({"akte": i, "position": round(i / len(recs), 2), "answer": a["text"][:160], "wall_s": a["wall_s"], "prompt_tokens": a["prompt_tokens"], **j,
                            "prompt_eval_ms": a["timings"].get("prompt_ms"), "cache_n": a["timings"].get("cache_n")})
        rows.append({"target_tokens": target, "records": len(recs), "prompt_tokens": results[0]["prompt_tokens"], "exact_both": sum(r["betrag"] and r["frist"] for r in results), "asked": len(results),
                     "recall": round(sum(r["betrag"] and r["frist"] for r in results) / len(results), 3), "cold_wall_s": results[0]["wall_s"], "details": results})
        print(json.dumps({k: v for k, v in rows[-1].items() if k != "details"}), flush=True)
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", required=True)
    p.add_argument("--tokens", default="4000,8000,16000")
    p.add_argument("--questions", type=int, default=6)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args(argv)
    rows = run(a.url, [int(x) for x in a.tokens.split(",")], a.questions)
    a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
