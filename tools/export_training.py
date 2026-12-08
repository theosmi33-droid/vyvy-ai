#!/usr/bin/env python3
"""Model-independent training records (format `vyvy-sft-v1`): what the ENGINE already knows, written so that any language model can learn it, now or after a change of the base model.

One record = the exact messages the engine sends to the router (system part with the catalog, then the person's words) and the route the engine accepts for them. A record is written ONLY if it is VALIDATED:
the engine, given exactly this route, passes the case end to end (tools, authorisation, verification). No answer of any model is copied, no teacher output is trusted; the target is the validated route.

Separation (rules of the owner): training records come from generator seeds >= 3 only; seeds 1 (development) and 2 (final) are refused, and a request that is word for word also in the seed-1 or seed-2 suites is dropped; a record whose request contains a sentence of a protected group (tools/protect_guard.py)
is dropped; protected acceptance data is never read here. The records belong to development data: no statement about quality follows from training on them.

    python tools/export_training.py --seed 3 --out /tmp/vy/train.jsonl [--suites clean,human,dach,isolation] [--n 10]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
FORMAT = "vyvy-sft-v1"
SUITES = ("clean", "human", "dach", "isolation")


def route_messages(utterance: str, catalog: dict) -> list[dict]:
    """The messages of the router call in the default configuration (no context line, no parts line); a test holds this equal to what the engine really sends."""
    from vyvy_core.router import ROUTE_PROMPT

    listing = "\n".join(f"{k}: " + "; ".join(f"{i} ({t})" for i, t in v.items()) for k, v in catalog.items() if v)
    return [{"role": "system", "content": ROUTE_PROMPT + "\nVerfügbar für diese Person:\n" + listing}, {"role": "user", "content": utterance}]


def cases_of(suite: str, n: int, seed: int):
    from vyvy_core import cases, cases_dach, cases_human, cases_isolation

    return {"clean": cases.generate, "human": cases_human.generate, "dach": cases_dach.generate, "isolation": cases_isolation.generate}[suite](n, seed)


def validated(case_list):
    """The cases the engine passes with exactly their ideal route (the same check as the self-test of the suites)."""
    from test_vyvy_cases import perfect_router  # noqa: PLC0415

    from vyvy_core import cases

    res = cases.run(perfect_router(case_list), case_list)
    return [c for c in case_list if res[c.id][0]["ok"]]


def extraction_record(case, seed: int) -> dict | None:
    """The record of the note extraction of one VALIDATED case: the exact messages of the extraction call and the title, due phrase and person that the case's perfect extraction holds (task `extract`)."""
    from vyvy_core.acceptance import TODAY
    from vyvy_core.router import note_extraction_messages

    ex = {k: v for k, v in (case.extra or {}).items() if k in ("title", "due", "person")}
    note = (case.route or {}).get("text")
    if not ex.get("title") or not note:
        return None
    return {"format": FORMAT, "task": "extract", "id": f"{case.id}@{seed}", "family": case.task, "source": f"generator:{case.id.split('-')[0]}:seed{seed}", "messages": note_extraction_messages(note, TODAY),
            "target": {"title": ex["title"], "due": ex.get("due"), "person": ex.get("person")}, "validated": True}


def export(suites: list[str], n: int, seed: int, out: Path, task: str = "route") -> dict:
    if seed in (1, 2):
        raise SystemExit("seeds 1 (development) and 2 (final) are never used as training data")
    import protect_guard as pg

    idx = pg.Index(pg.load())
    counts: dict[str, int] = {}
    dropped = {"not_validated": 0, "protected": 0, "no_route": 0, "same_as_development_or_final": 0}
    held = {pg.normalise(c.utterance) for suite in suites for held_seed in (1, 2) for c in cases_of(suite, 10, held_seed)}  # a sentence that also stands in the development or the final suite is never training data
    lines = []
    for suite in suites:
        cs = cases_of(suite, n, seed)
        ok = validated(cs)
        dropped["not_validated"] += len(cs) - len(ok)
        for c in ok:
            if pg.normalise(c.utterance) in held:
                dropped["same_as_development_or_final"] += 1
                continue
            if idx.fragment_hits(c.utterance.encode("utf-8")):
                dropped["protected"] += 1
                continue
            if task == "extract":
                rec = extraction_record(c, seed)
                if rec is None:
                    dropped["no_route"] += 1
                    continue
                lines.append(json.dumps(rec, ensure_ascii=False))
                counts[c.task] = counts.get(c.task, 0) + 1
                continue
            route = {k: v for k, v in (c.route or {}).items() if v is not None and k not in ("rest",)}
            if not route.get("tool"):
                dropped["no_route"] += 1
                continue
            rec = {"format": FORMAT, "id": f"{c.id}@{seed}", "family": c.task, "source": f"generator:{suite}:seed{seed}", "messages": route_messages(c.utterance, c.catalog), "target": route, "validated_by": "engine end-to-end with this route"}
            lines.append(json.dumps(rec, ensure_ascii=False))
            counts[c.task] = counts.get(c.task, 0) + 1
    text = "\n".join(lines) + "\n"
    out.write_text(text, encoding="utf-8")
    return {"format": FORMAT, "seed": seed, "records": len(lines), "per_family": dict(sorted(counts.items())), "dropped": dropped, "sha256": hashlib.sha256(text.encode()).hexdigest()}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--seed", type=int, default=3)
    p.add_argument("--suites", default=",".join(SUITES))
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--task", choices=["route", "extract"], default="route", help="route: the router call (tool and arguments); extract: the note extraction (title, due phrase, person) of the dictated-task cases")
    a = p.parse_args(argv)
    sys.path.insert(0, str(ROOT / "tests"))
    print(json.dumps(export([s for s in a.suites.split(",") if s in SUITES], a.n, a.seed, a.out, a.task), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
