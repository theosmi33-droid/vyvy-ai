#!/usr/bin/env python3
"""Die RC-Entscheidung über alle 17 Kriterien aus `core/release_readiness.json`: BEREIT nur, wenn jedes Kriterium VERIFIED ist, sonst GESPERRT mit dem, was je Kriterium fehlt und wer es entsperrt.

    python tools/rc_entscheidung.py [--out research/reports/RC_ENTSCHEIDUNG.md]

Die Frist (31.12.2026) senkt keine Anforderung; eine Empfehlung ersetzt nicht die Freigabe, die beim Eigentümer bleibt. Die Lücke je Kriterium ist der Wortlaut des Registers (erste zwei Sätze), nichts wird hinzugedichtet.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def kurz(text: str, n: int = 2) -> str:
    sätze = re.split(r"(?<=[.;])\s+", (text or "").strip())
    return " ".join(sätze[:n])[:420]


def urteil(register: dict) -> tuple[str, Counter]:
    z = Counter(i["status"] for i in register["items"])
    return ("BEREIT" if z.get("VERIFIED", 0) == len(register["items"]) else "GESPERRT"), z


def erzeuge(register: dict) -> str:
    v, z = urteil(register)
    out = [f"# RC-Entscheidung (interne Release-Candidate-Entscheidung, Register-Stand {register['stand']})", "",
           f"**Empfehlung: {v}.** Stand der {len(register['items'])} Kriterien: " + ", ".join(f"{k} {z.get(k, 0)}" for k in ("VERIFIED", "PARTIAL", "BLOCKED", "OPEN")) + ".",
           "Die Frist senkt keine Anforderung. BEREIT verlangt für jedes Kriterium VERIFIED (Nachweis in der Datei, gemessene Läufe, keine offene Lücke). Die Freigabe selbst bleibt beim Eigentümer; die unabhängige Abnahme steht aus.", "",
           "| Nr. | Kriterium | Status | Was fehlt (Register) | Wer entsperrt |", "|---|---|---|---|---|"]
    for i in register["items"]:
        out.append(f"| {i['dod']} | {i['requirement']} | {i['status']} | {kurz(i.get('next') or i.get('gap'))} | {i.get('owner', '–')} |")
    nur_eigentuemer = [i for i in register["items"] if i["status"] != "VERIFIED" and re.search(r"Eigentümer|Qualitätsauditor|Partneranwendung", i.get("owner", "")) and not re.search(r"Session", i.get("owner", ""))]
    out += ["", f"Nur durch Eigentümer, Auditor oder Partneranwendung zu entsperren (keine Session-Arbeit möglich): {', '.join(str(i['dod']) for i in nur_eigentuemer) or '–'}.",
            f"Offene Umfänge laut Register: {len(register.get('rc_scope_open', []))} (`rc_scope_open`)."]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--register", type=Path, default=ROOT / "core" / "release_readiness.json")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    md = erzeuge(json.loads(a.register.read_text(encoding="utf-8")))
    if a.out:
        a.out.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
