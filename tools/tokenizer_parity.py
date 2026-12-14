#!/usr/bin/env python3
"""Does the same German text become the same token ids in both engines? (E-127, separation of tokenizer effects from engine and weight effects)

    python tools/tokenizer_parity.py --server build/bin/llama-server --gguf m.gguf --profile <id> --litert m.litertlm --out parity.json

The llama.cpp server tokenizes through its own `/tokenize` (no special tokens added); LiteRT-LM through `Engine.tokenize`. A leading begin-of-sequence id that only one side adds is removed and
named in the report, never silently ignored. Texts: business German with umlauts, numbers, dates, amounts, e-mail addresses, tables, line breaks, mixed case and rare words. The result is an equality
count and the first difference per text; a different tokenization is a finding about the containers, not a quality verdict.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

TEXTS = [
    "Sehr geehrte Frau Müller, vielen Dank für Ihre Nachricht vom 12.12.2026.",
    "Rechnung RE-2026-0042: Netto 1.234,56 €, USt 19 % = 234,57 €, Brutto 1.469,13 €.",
    "Die Lieferung erfolgt am Montag, den 21. Dezember, zwischen 8:00 und 12:30 Uhr.",
    "Bitte überweisen Sie den Betrag auf IBAN DE89 3704 0044 0532 0130 00 innerhalb von 14 Tagen.",
    "Straße, Maße, Größe, Bürostühle, Geschäftsführer, Rückfrage, Überstunden, Ärztin, Öffnungszeiten",
    "Zeile 1\nZeile 2\n\nZeile 4 mit\tTabulator",
    "kontakt@beispiel-firma.de, https://www.beispiel.de/pfad?x=1&y=2, +49 (0) 711 123456-0",
    "| Posten | Menge | Preis |\n|---|---:|---:|\n| Hubwagen | 12 | 365,00 |",
    "Gesellschaft mit beschränkter Haftung & Co. Kommanditgesellschaft (GmbH & Co. KG)",
    "Donaudampfschifffahrtsgesellschaftskapitän und Rindfleischetikettierungsüberwachungsaufgabenübertragungsgesetz",
    "ALLES GROSS GESCHRIEBEN und alles klein geschrieben und GeMiScHt",
    "Translate into English: Wir bestätigen den Auftrag über 12 Hubwagen.",
    "Aufgabe: Angebot an Herrn Bauer bis Freitag schicken. Priorität: hoch.",
    "„Anführungszeichen“, ‚einfach‘, Gedankenstrich – und Auslassung … sowie 5 × 3 ≤ 20",
]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--server", required=True)
    ap.add_argument("--gguf", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--litert", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from vyvy_core import operating_profile as op
    from vyvy_core import runtime_launcher as rl

    profile = rl.load_profile(a.profile)
    port = 18600 + os.getpid() % 300
    work = Path(tempfile.mkdtemp(prefix="tokparity-"))
    (work / profile["prompt_cache"]["slot_save_path"]).mkdir(parents=True, exist_ok=True)
    argv_srv = op.compose_argv(profile, {"threads": 4, "ubatch": profile["tuning"]["ubatch"]["default"]}, a.server, a.gguf, port)
    srv = subprocess.Popen(argv_srv, cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    llama: list[list[int]] = []
    try:
        for _ in range(300):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.5)
        for t in TEXTS:
            body = json.dumps({"content": t, "add_special": False}).encode()
            req = urllib.request.Request(f"http://127.0.0.1:{port}/tokenize", data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                llama.append(json.loads(r.read())["tokens"])
    finally:
        srv.send_signal(signal.SIGTERM)
        try:
            srv.wait(timeout=60)
        except subprocess.TimeoutExpired:
            srv.kill()
        shutil.rmtree(work, ignore_errors=True)
    import litert_lm as L

    eng = L.Engine(a.litert, backend=L.Backend.CPU(thread_count=2), cache_dir=tempfile.mkdtemp(prefix="tokparity-lc-"), max_num_tokens=1024)
    try:
        bos = eng.bos_token_id
        lite_raw = [list(eng.tokenize(t)) for t in TEXTS]
    finally:
        eng.__exit__(None, None, None)
    rows, same = [], 0
    for t, x, y in zip(TEXTS, llama, lite_raw):
        stripped = bool(y and bos is not None and y[0] == bos and (not x or x[0] != bos))
        y2 = y[1:] if stripped else y
        eq = x == y2
        same += eq
        first = next((i for i, (p, q) in enumerate(zip(x, y2)) if p != q), None if len(x) == len(y2) else min(len(x), len(y2)))
        rows.append({"text": t[:60], "llama_tokens": len(x), "litert_tokens": len(y2), "equal": eq, "litert_leading_bos_removed": stripped, "first_difference_at": first})
    rep = {"texts": len(TEXTS), "equal": same, "rows": rows}
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"texts": len(TEXTS), "equal": same, "different": [r["text"] for r in rows if not r["equal"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
