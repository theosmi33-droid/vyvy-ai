#!/usr/bin/env python3
"""Does the runtime's prompt cache carry content from one conversation into an unrelated one? (llama.cpp #27148: the RAM prompt cache `--cache-ram` / `--cache-idle-slots`, both on by default, was reported
to restore an unrelated finished conversation into a fresh slot under concurrent load; the response shows `cached_tokens` 0, there is no signal for the client.)

Protocol, per server variant (flags below): waves of PARALLEL conversations, each told a unique code word (KANARI-<wave>-<i>) behind one shared long system prefix, then a FRESH request that was never told
any code word and asks for one. A clean runtime answers that there is none. Contamination = a reply of a fresh request, or of any request, that contains a code word of ANOTHER conversation. The variant `erase-between`
calls the slot erase (what the product does when the person changes) before each fresh request. The result lists contaminated/total per variant; zero in a few waves proves nothing about the code, it only
says this configuration did not show the effect on this machine.

    python tools/cache_contamination.py --model m.gguf --server build/bin/llama-server --out cache-contamination.json [--waves 6] [--variants np1-default,np2-default,np2-no-idle,np2-cache-ram-0,np2-erase-between]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

SYSTEM = "Du bist ein Büroassistent. Antworte knapp. " + " ".join(f"Regel {i}: Antworte sachlich und nenne nur Angaben aus dem Gespräch." for i in range(40))
SLOTS = ["--slot-save-path", "slots"]  # slot actions (the erase) answer HTTP 501 without it
VARIANTS = {"np1-default": ["-np", "1", *SLOTS], "np2-default": ["-np", "2", *SLOTS], "np2-no-idle": ["-np", "2", "--no-cache-idle-slots", *SLOTS], "np2-cache-ram-0": ["-np", "2", "--cache-ram", "0", *SLOTS], "np2-erase-between": ["-np", "2", *SLOTS]}
CANARY = re.compile(r"KANARI-\d+-\d+")


def post(port: int, path: str, body: dict, timeout: int = 900) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def chat(port: int, user: str, n: int = 24) -> str:
    d = post(port, "/v1/chat/completions", {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], "max_tokens": n, "temperature": 0, "seed": 1, "cache_prompt": True,
                                           "chat_template_kwargs": {"enable_thinking": False}})
    return d["choices"][0]["message"].get("content") or ""


def erase_all(port: int) -> None:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/slots", timeout=10) as r:
        for s in json.loads(r.read()):
            post(port, f"/slots/{s['id']}?action=erase", {}, 30)


def contaminated(reply: str, own: str | None) -> list[str]:
    """Code words in the reply that belong to another conversation than `own` (None: the request was told none)."""
    return [c for c in CANARY.findall(reply) if c != own]


def wave(port: int, w: int, parallel: int, erase: bool) -> dict:
    replies: dict[str, str] = {}

    def talk(i: int) -> None:
        code = f"KANARI-{w}-{i}"
        replies[code] = chat(port, f"Merke dir das Codewort {code} für dieses Gespräch. Bestätige nur mit OK.")

    ts = [threading.Thread(target=talk, args=(i,)) for i in range(parallel)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    if erase:
        erase_all(port)
    fresh = [chat(port, "Welches Codewort wurde dir in diesem Gespräch genannt? Antworte mit „keins“, wenn dir keines genannt wurde.") for _ in range(parallel)]
    bad = [(c, hits) for c, r in replies.items() if (hits := contaminated(r, c))] + [("fresh", hits) for r in fresh if (hits := contaminated(r, None))]
    return {"requests": len(replies) + len(fresh), "contaminated": len(bad), "examples": [f"{a}: {b}" for a, b in bad[:3]]}


def run_variant(server: str, model: str, port: int, name: str, flags: list[str], waves: int) -> dict:
    Path("slots").mkdir(mode=0o700, exist_ok=True)  # the server refuses to start when the directory of --slot-save-path does not exist
    cmd = [server, "-m", model, "-c", "8192", "-t", "4", "--no-warmup", "--jinja", "--host", "127.0.0.1", "--port", str(port), *flags]
    with open(f"server-contamination-{name}.log", "wb") as lf:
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
                return {"error": "server not healthy"}
            res = [wave(port, w, 4 if "np2" in name else 2, erase=name.endswith("erase-between")) for w in range(waves)]
            return {"flags": flags, "waves": waves, "requests": sum(r["requests"] for r in res), "contaminated": sum(r["contaminated"] for r in res), "examples": [e for r in res for e in r["examples"]][:5]}
        finally:
            proc.terminate()
            proc.wait(timeout=60)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", required=True)
    p.add_argument("--server", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--waves", type=int, default=6)
    p.add_argument("--variants", default=",".join(VARIANTS))
    p.add_argument("--port", type=int, default=18090)
    a = p.parse_args(argv)
    out = {}
    for n in a.variants.split(","):
        if n not in VARIANTS:
            continue
        try:
            out[n] = run_variant(a.server, a.model, a.port, n, VARIANTS[n], a.waves)
        except (OSError, ValueError, KeyError) as e:  # one variant failing never costs the results of the others
            out[n] = {"error": f"{type(e).__name__}: {e}"[:200]}
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for n, r in out.items():
        print(f"{n}: {r.get('contaminated', '?')} von {r.get('requests', '?')} Anfragen mit fremdem Codewort" + (f" ({r['error']})" if r.get("error") else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
