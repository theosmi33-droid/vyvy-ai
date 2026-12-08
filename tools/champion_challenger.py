#!/usr/bin/env python3
"""Champion-challenger comparison with the switch criteria of the owner decision (09.12.2026). The thresholds are OUR proposal to avoid needless migrations, not scientific limits.

A challenger replaces nothing automatically: this only says whether a full qualification and the independent acceptance are worth starting. Rules, in this order:

  hard      0 critical errors; quality NOT worse than the champion on the same suites and machine; German not worse; 98 % reported separately (a gate of the acceptance, not decided here)
  gain      at least 25 % shorter representative task time, OR at least 20 % less memory at equal quality, OR clearly better office quality (>= 2 points) at comparable resources (time and memory within 10 %)
  otherwise "kein ausreichender Mehrwert": archive, no migration (a challenger that is 5 % faster is no reason to move)

Inputs are the artefacts of tools/model_qualify.py (cases-*.json of the suites, telemetry-*.json for memory); everything is measured on the SAME machine and the SAME suites for both.

    python tools/champion_challenger.py <dir-of-qualify-artefacts> <champion-name> <challenger-name>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

TIME_GAIN = 0.25
MEMORY_GAIN = 0.20
QUALITY_GAIN = 0.02
COMPARABLE = 0.10


def profile_from_artefacts(directory: Path, name: str) -> dict:
    """Quality over all cases of cases-/cases-human-/cases-dach- of one candidate, critical errors, mean seconds per turn, peak memory."""
    ok = n = crit = 0
    seconds: list[float] = []
    for pre in ("cases-", "cases-human-", "cases-dach-"):
        f = directory / f"{pre}{name}.json"
        if not f.exists():
            continue
        for attempts in json.loads(f.read_text(encoding="utf-8")).values():
            a = attempts[0]
            n += 1
            ok += bool(a.get("ok"))
            crit += bool(a.get("critical"))
            seconds += [float(t["seconds"]) for t in a.get("turns", []) if isinstance(t.get("seconds"), (int, float))]
    mem = None
    t = directory / f"telemetry-{name}.json"
    if t.exists():
        d = json.loads(t.read_text(encoding="utf-8"))
        res = d.get("resources") or {}
        mem = res.get("peak_rss_mb") or (round(max(x for x in d.get("peak_rss_gb", [0]) if x) * 1000) if any(d.get("peak_rss_gb", [])) else None)
    return {"name": name, "cases": n, "quality": round(ok / n, 4) if n else None, "critical": crit, "seconds_per_turn": round(sum(seconds) / len(seconds), 2) if seconds else None, "memory_mb": mem}


def compare(champion: dict, challenger: dict, german: tuple[float, float] | None = None) -> dict:
    """`german` = (champion score, challenger score) of a German benchmark where LOWER is better (EuroEval), optional. Returns the verdict and every reason."""
    reasons, hard = [], []
    for k in ("quality", "seconds_per_turn", "memory_mb"):
        if champion.get(k) is None or challenger.get(k) is None:
            hard.append(f"{k}: nicht für beide gemessen")
    if hard:
        return {"verdict": "nicht vergleichbar", "reasons": hard, "gates": {}}
    gates = {"kritische_fehler": challenger["critical"] == 0, "qualität_nicht_schlechter": challenger["quality"] >= champion["quality"], "deutsch_nicht_schlechter": (german is None) or (german[1] <= german[0] + 0.05),
             "98_prozent": challenger["quality"] >= 0.98}
    if not gates["kritische_fehler"]:
        hard.append(f"{challenger['critical']} kritische Fehler")
    if not gates["qualität_nicht_schlechter"]:
        hard.append(f"Qualität {challenger['quality']:.1%} unter dem Champion {champion['quality']:.1%}")
    if not gates["deutsch_nicht_schlechter"]:
        hard.append(f"deutsche Bewertung schlechter ({german[1]} gegen {german[0]}, niedriger ist besser)")
    if hard:
        return {"verdict": "kein Wechsel", "reasons": hard, "gates": gates}
    t_gain = 1 - challenger["seconds_per_turn"] / champion["seconds_per_turn"]
    m_gain = 1 - challenger["memory_mb"] / champion["memory_mb"]
    q_gain = challenger["quality"] - champion["quality"]
    comparable = challenger["seconds_per_turn"] <= champion["seconds_per_turn"] * (1 + COMPARABLE) and challenger["memory_mb"] <= champion["memory_mb"] * (1 + COMPARABLE)
    if t_gain >= TIME_GAIN:
        reasons.append(f"Aufgabenzeit {t_gain:.0%} kürzer (Schwelle {TIME_GAIN:.0%})")
    if m_gain >= MEMORY_GAIN:
        reasons.append(f"Speicher {m_gain:.0%} geringer (Schwelle {MEMORY_GAIN:.0%})")
    if q_gain >= QUALITY_GAIN and comparable:
        reasons.append(f"Büroqualität {q_gain * 100:.1f} Punkte besser bei vergleichbaren Ressourcen")
    if not reasons:
        return {"verdict": "kein ausreichender Mehrwert", "reasons": [f"Zeit {t_gain:+.0%}, Speicher {m_gain:+.0%}, Qualität {q_gain * 100:+.1f} Punkte: keine Schwelle erreicht"], "gates": gates}
    return {"verdict": "vollständige Qualifikation lohnt", "reasons": reasons, "gates": gates, "next": "vollständige Qualifikation, danach unabhängige Abnahme; keine automatische Freigabe"}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 3:
        print(__doc__)
        return 2
    d = Path(argv[0])
    res = compare(profile_from_artefacts(d, argv[1]), profile_from_artefacts(d, argv[2]))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
