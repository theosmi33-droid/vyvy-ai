#!/usr/bin/env python3
"""No training run without a hypothesis and a measurable quality gap (owner decision 09.12.2026): the go/no-go check that stands in front of every training job.

    python tools/train_preflight.py research/training/hypotheses/<id>.json [--json]      exit 0 only for GO

Checks, all of which must hold: the method is known; the hypothesis names a quality gap with metric, suite, a measured baseline, a target above it and the run that measured the baseline; a control (the unchanged
model on the same suites) is named; the base package has its unquantised ORIGINAL weights recorded (research/provenance) and a licence that allows modification; the data file exists, is of the declared format, holds
no sentence of the protected acceptance data (tools/protect_guard.py) and, where a teacher produced answers, every record says how it was verified (code, engine_check or human: a teacher answer is never taken unchecked);
the estimated memory fits the free platform and the hours fit its quota (not for CPU-only jobs of models from one billion parameters). Nothing is started here.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def memory_gb(params_b: float, bytes_per_param: float, trainable_fraction: float | None, method: str) -> float:
    """Planning value: weights and training state per parameter, with a 30 % margin and 2 GB fixed for activations and the runtime. The selective and full methods scale with the trainable share."""
    per = bytes_per_param
    if method == "sft_selective":
        frac = trainable_fraction if trainable_fraction is not None else 0.25
        per = 2 + frac * 14
    return round(params_b * per * 1.3 + 2, 1)


def check(h: dict, methods: dict, packs: dict, root: Path = ROOT, protected_index=None, license_terms: dict | None = None) -> dict:
    """GO/NO-GO with every reason. Pure apart from reading the files that the hypothesis names."""
    problems, notes = [], []
    m = (methods["methods"]).get(h.get("method", ""))
    if not m:
        problems.append(f"Verfahren {h.get('method')!r} unbekannt")
    if not (h.get("hypothesis") or "").strip() or h.get("hypothesis", "").startswith("Ein Satz:"):
        problems.append("keine Hypothese formuliert")
    g = h.get("quality_gap") or {}
    if not all(g.get(k) not in (None, "") for k in ("metric", "suite", "baseline_value", "target_value", "evidence_run")) or str(g.get("evidence_run", "")).startswith("Lauf-ID oder"):
        problems.append("keine messbare Qualitätslücke: Messgröße, Suite, gemessener Ausgangswert, Zielwert und der Lauf der Messung sind Pflicht")
    elif not float(g["target_value"]) > float(g["baseline_value"]):
        problems.append("der Zielwert liegt nicht über dem gemessenen Ausgangswert")
    if not (h.get("control") or "").strip() or h.get("control", "").startswith("unverändertes Basismodell auf denselben Suiten und derselben Maschine (Lauf-ID)"):
        problems.append("keine Kontrolle benannt (das unveränderte Modell auf denselben Suiten und derselben Maschine)")
    if not (h.get("stop_rule") or "").strip():
        problems.append("keine Abbruchregel")
    pack = packs.get(h.get("base_pack", ""))
    if pack is None:
        problems.append(f"Paket {h.get('base_pack')!r} unbekannt")
    else:
        orig = pack.provenance.get("original")
        rec = json.loads((root / orig).read_text(encoding="utf-8")) if orig and (root / orig).exists() else None
        if m and m.get("needs_original_weights") and not rec:
            problems.append("keine unquantisierten Originalgewichte aufgenommen: Training und danach eigene Quantisierung brauchen sie")
        lic = ((license_terms or {}).get("licenses") or {}).get(str((rec or {}).get("license_name") or (rec or {}).get("license") or pack.license).lower())
        if not lic or not str(lic["modification"]).startswith("ja") or lic["commercial_use"] != "ja":
            problems.append(f"Lizenz {pack.license}: Änderung und kommerzielle Nutzung nicht belegt")
        c = h.get("compute") or {}
        plat = methods["platforms"].get(c.get("platform", ""))
        if m and plat:
            need = memory_gb(pack.total_b, m["bytes_per_param"], c.get("trainable_fraction"), h["method"])
            have = plat["vram_gb"]
            notes.append(f"Speicherbedarf grob {need} GB gegen {have} GB der Plattform")
            if plat["vram_gb"] == 0 and pack.total_b >= 1:
                problems.append(f"Plattform {c['platform']}: kein Training von Modellen ab 1 Mrd. Parametern ({pack.total_b} Mrd.)")
            elif need > have:
                problems.append(f"Speicherbedarf {need} GB übersteigt {have} GB der Plattform {c['platform']}")
            if float(c.get("hours", 0)) > plat["max_hours"]:
                problems.append(f"{c.get('hours')} Stunden übersteigen die Sitzung von {plat['max_hours']} Stunden")
        elif m:
            problems.append("keine bekannte Plattform angegeben (kostenlose Cloud)")
    d = h.get("data") or {}
    dp = root / d.get("path", "") if d.get("path") else None
    if not dp or not dp.exists():
        problems.append("Datendatei fehlt")
    else:
        if m and d.get("format") != m["data"] and not str(m["data"]).startswith(str(d.get("format"))):
            notes.append(f"Format {d.get('format')!r}, das Verfahren erwartet {m['data']!r}")
        raw = dp.read_bytes()
        if protected_index is not None and protected_index.fragment_hits(raw):
            problems.append("die Daten enthalten Sätze geschützter Abnahmedaten: gesperrt")
        records = [json.loads(x) for x in raw.decode("utf-8").splitlines() if x.strip()] if dp.suffix == ".jsonl" else []
        if m and m["teacher"]:
            if not d.get("teacher") or not d.get("teacher_verification"):
                problems.append("Lehrermodell und Art der Prüfung der Lehrerantworten sind Pflicht")
            unchecked = [r.get("id") for r in records if r.get("verified_by") not in methods["teacher_verification"]]
            if unchecked or not records:
                problems.append(f"Lehrerantworten ohne Prüfung ({len(unchecked)} von {len(records)}): ungeprüft wird nichts übernommen")
        if any(str(r.get("source", "")).startswith(("acceptance", "sealed", "independent")) for r in records):
            problems.append("Datensätze aus Abnahmedaten gefunden")
    return {"go": not problems, "problems": problems, "notes": notes, "hypothesis": h.get("id")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("hypothesis", type=Path)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    import protect_guard as pg
    from vyvy_core import model_pack

    res = check(json.loads(a.hypothesis.read_text(encoding="utf-8")), json.loads((ROOT / "core" / "training_methods.json").read_text(encoding="utf-8")), model_pack.load(), ROOT, pg.Index(pg.load()),
                json.loads((ROOT / "research" / "license_terms.json").read_text(encoding="utf-8")))
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else ("GO" if res["go"] else "NO-GO") + "\n" + "\n".join(f"- {p}" for p in res["problems"] + res["notes"]))
    return 0 if res["go"] else 1


if __name__ == "__main__":
    sys.exit(main())
