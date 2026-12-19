#!/usr/bin/env python3
"""Automatic pre-filter for challengers (owner decision 09.12.2026): a new model must first show that it deserves attention; nobody searches by hand.

Input: the model watch (research/upstream/model_watch.json), the independent signals (research/upstream/eval_signals.json, EuroEval German), the model packs and the registry (the champion per class is the FALLBACK
or STABLE entry). Per watched repository the gates, each `ja`, `nein` or `offen` with its reason:

  licence            permitted (Apache-2.0, MIT, ...) or conditional (to be read by a lawyer); excluded (non-commercial, research only) fails
  runtime            the GGUF architecture exists in src/llama-arch.cpp of the pinned runtime (CPU inference with our runtime, no vendor service)
  memory             a file that fits the class by size (the total memory is measured later)
  modifiable         the unquantised original is public as safetensors and has a library class (not custom code only)
  DACH potential     the German benchmark score is not clearly worse than the champion's (margin 0.8 rank points) or the card names German; no signal at all is `offen`
  pinnable           a repository revision exists (always true on the hub; the pack records it)

Verdict: `kurzer Test` (all gates ja or offen, and the German signal better than or near the champion, or German claimed), `archivieren` (a gate fails), `beobachten` (everything else). A verdict is a
recommendation for the short standardised comparison (tools/champion_challenger.py), never a product decision. Rankings, downloads and maker benchmarks are a pre-selection only.

    python tools/challenger_filter.py [--md research/reports/CHALLENGERS.md]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
MARGIN = 0.8


def gate(status: str, why: str) -> dict:
    return {"status": status, "why": why}


def gates(entry: dict, champion_score: float | None, signal: dict | None, arch_known: bool | None, original: dict | None) -> dict:
    """The gates of one watched repository. `original` = {"safetensors": bool, "library": str, "custom": bool} of the unquantised original, or None when it could not be determined."""
    g = {}
    lc = entry.get("license_class")
    g["licence"] = gate("ja" if lc == "permitted" else ("offen" if lc == "conditional" else "nein"), f"{entry.get('license')} ({lc})")
    g["runtime"] = gate({True: "ja", False: "nein", None: "offen"}[arch_known], f"Architektur {entry.get('architecture')!r} in der festgelegten Laufzeit" if arch_known is not None else "Architektur unbekannt")
    fits = entry.get("edge") or entry.get("professional")
    g["memory"] = gate("ja" if fits else "nein", f"kleinste Datei {entry.get('smallest_file_gb')} GB, Edge {'ja' if entry.get('edge') else 'nein'}, Professional {'ja' if entry.get('professional') else 'nein'}")
    if original is None:
        g["modifiable"] = gate("offen", "Original nicht bestimmt")
    else:
        ok = original.get("safetensors") and not original.get("custom")
        g["modifiable"] = gate("ja" if ok else ("offen" if original.get("safetensors") else "nein"), "unquantisiertes Original als Safetensors" + (", eigener Modellcode" if original.get("custom") else "") if original.get("safetensors") else "kein Original als Safetensors")
    if signal is not None and champion_score is not None:
        diff = signal["score"] - champion_score
        g["dach"] = gate("ja" if diff <= MARGIN else "nein", f"EuroEval deutsch {signal['score']} ({signal['type']}) gegen Champion {champion_score}: {diff:+.2f}")
    elif entry.get("german_card"):
        g["dach"] = gate("offen", "Karte nennt Deutsch, kein unabhängiges Signal")
    else:
        g["dach"] = gate("offen", "kein Signal und keine Angabe zu Deutsch")
    if entry.get("european") or entry.get("languages") is not None:
        doc = entry.get("license_class") == "permitted" and bool(entry.get("languages"))
        g["eu_dokumentation"] = gate("ja" if doc else "offen", ("Lizenz erlaubt und Sprachangabe der Karte vorhanden" if doc else "Lizenz oder Sprachangabe fehlt") + "; Zusammenfassung der Trainingsdaten und Urheberrechtsstrategie des Anbieters (Art. 53 KI-VO) sind nicht automatisch prüfbar: Fachprüfung vor jeder Verwendung")
    g["pinnable"] = gate("ja", "Revision der Plattform")
    return g


def verdict(g: dict, signal: dict | None, champion_score: float | None) -> str:
    if any(x["status"] == "nein" for x in g.values()):
        return "archivieren"
    near = signal is not None and champion_score is not None and signal["score"] <= champion_score + 0.3
    claimed = g["dach"]["status"] == "offen" and "nennt Deutsch" in g["dach"]["why"]
    return "kurzer Test" if (near or claimed) and all(x["status"] in ("ja", "offen") for x in g.values()) else "beobachten"


def run(watch: dict, signals: dict, registry: dict, packs: dict, arch_names: set[str], original_of=lambda entry: None, champion_repo_by_class: dict | None = None) -> list[dict]:
    from eval_sources import lookup

    champs = {}
    for cls, roles in registry["classes"].items():
        if roles.get("planned"):
            continue  # a planned cloud class has no champion before the first EU GPU run
        ref = roles.get("stable") or roles.get("fallback")
        pk = packs[ref["pack"]]
        sig = lookup(signals, (champion_repo_by_class or {}).get(ref["pack"], pk.provenance.get("original") and json.loads((ROOT / pk.provenance["original"]).read_text(encoding="utf-8"))["repo"] or pk.repo))
        champs[cls] = sig["score"] if sig else None
    champion = min((s for s in champs.values() if s is not None), default=None)  # the strongest German signal among the champions: a challenger must not be clearly worse than the best champion it could replace
    known = {pk.repo for pk in packs.values()}
    out = []
    for e in watch.values():
        if e["repo"] in known or e["status"] != "neu":
            continue
        base = re.sub(r"(?i)[-_]?gguf$", "", e["repo"])
        sig = lookup(signals, base)
        g = gates(e, champion, sig, (e.get("architecture") in arch_names) if e.get("architecture") else None, original_of(e))
        out.append({"repo": e["repo"], "european": bool(e.get("european")), "gates": g, "verdict": verdict(g, sig, champion), "euroeval": sig and {"score": sig["score"], "type": sig["type"], "rank": sig["rank"]}})
    return sorted(out, key=lambda r: ({"kurzer Test": 0, "beobachten": 1, "archivieren": 2}[r["verdict"]], (r["euroeval"] or {"score": 99})["score"]))


def signal_candidates(signals: dict, known_ids: set[str], champion: float | None, max_b: float = 10.5, margin: float = 0.5) -> list[dict]:
    """The second path: models that an INDEPENDENT benchmark ranks near or above the champion although no watched GGUF repository named them. Open weights, commercial use, up to `max_b` billion parameters, a
    base or reasoning variant is shown but marked (a base model is no assistant; a reasoning model is rated with its thinking). `known_ids` = repository ids of packs and of the registry."""
    from eval_sources import normal

    known = {normal(k) for k in known_ids}
    out, seen = [], set()
    for e in signals["models"]:
        n = normal(e["name"])
        if champion is None or e["score"] > champion + margin or n in known or n in seen or not e["commercial"] or not e["open"] or not e["params_b"] or e["params_b"] > max_b:
            continue
        seen.add(n)
        note = {"🧠": "Basismodell, kein Assistent", "🤔": "mit Denken bewertet, das Produkt läuft ohne Denken", "📝": "Instruktionsmodell ohne Denken"}.get(e["type"], "andere Art")
        out.append({"model": e["name"], "score": e["score"], "rank": e["rank"], "params_b": e["params_b"], "note": note, "better_than_champion": e["score"] < champion})
    return out


def markdown(rows: list[dict], champion: float | None, signals: dict, extra: list[dict] | None = None) -> str:
    lines = ["# Herausforderer: automatischer Vorfilter", "", f"Quelle der unabhängigen Signale: {signals['benchmark']} ({signals['kind']}, abgerufen am {signals['fetched_on']}). Stärkster Champion in der deutschen Bewertung: {champion}. Grenzen: " + "; ".join(signals["limits"]) + ".", "",
             "Das Ergebnis empfiehlt nur den kurzen Vergleich (`tools/champion_challenger.py`); eine Produktentscheidung entsteht daraus nie.", "", "| Repository | Urteil | Europa | EuroEval deutsch | Lizenz | Laufzeit | Speicher | Original | Deutsch |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows[:60]:
        g = r["gates"]
        e = r["euroeval"]
        lines.append(f"| {r['repo']} | **{r['verdict']}** | {'ja' if r.get('european') else '-'} | {e['score'] if e else '-'} | {g['licence']['status']} | {g['runtime']['status']} | {g['memory']['status']} | {g['modifiable']['status']} | {g['dach']['status']} |")
    if extra is not None:
        lines += ["", "## Modelle, die ein unabhängiger Maßstab nahe am Champion sieht (zweiter Weg, unabhängig von der Beobachtungsliste)", "", "| Modell | EuroEval deutsch | Rang | Parameter Mrd. | Hinweis |", "|---|---|---|---|---|"]
        lines += [f"| {x['model']} | {x['score']}{' (besser als der Champion)' if x['better_than_champion'] else ''} | {x['rank']} | {x['params_b']} | {x['note']} |" for x in extra]
    return "\n".join(lines) + "\n"


def http_json(url: str):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "vyvy-watch"}), timeout=40) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    from vyvy_core import model_pack, model_registry

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--md", type=Path, default=ROOT / "research" / "reports" / "CHALLENGERS.md")
    a = ap.parse_args(argv)
    watch = json.loads((ROOT / "research" / "upstream" / "model_watch.json").read_text(encoding="utf-8"))["models"]
    signals = json.loads((ROOT / "research" / "upstream" / "eval_signals.json").read_text(encoding="utf-8"))
    packs = model_pack.load()
    reg = model_registry.load()
    rt = packs["qwen3.5-4b"].runtime
    import urllib.request as ur

    arch = ur.urlopen(f"https://raw.githubusercontent.com/{rt['repo']}/{rt['commit']}/src/llama-arch.cpp", timeout=60).read().decode("utf-8", "replace")
    names = set(re.findall(r'"([a-z0-9_.-]+)"', arch))

    def original_of(entry):
        info = http_json(f"https://huggingface.co/api/models/{entry['repo']}") or {}
        base = (info.get("cardData") or {}).get("base_model")
        base = base[0] if isinstance(base, list) and base else base
        if not isinstance(base, str):
            return None
        o = http_json(f"https://huggingface.co/api/models/{base}") or {}
        return {"safetensors": any(s["rfilename"].endswith(".safetensors") for s in o.get("siblings", [])), "library": o.get("library_name"), "custom": "custom_code" in (o.get("tags") or [])} if o else None

    rows = run(watch, signals, reg, packs, names, original_of)
    import eval_sources

    champ = (eval_sources.lookup(signals, "Qwen/Qwen3.5-4B") or {"score": None})["score"]
    known_ids = {pk.repo for pk in packs.values()} | {json.loads((ROOT / pk.provenance["original"]).read_text(encoding="utf-8"))["repo"] for pk in packs.values() if pk.provenance.get("original") and not pk.derivation}  # the original of a DERIVED package (a ternary Bonsai) is no package itself
    extra = signal_candidates(signals, known_ids, champ)
    a.md.write_text(markdown(rows, champ, signals, extra), encoding="utf-8")
    print(f"{len(rows)} Herausforderer geprüft: " + ", ".join(f"{k} {sum(r['verdict'] == k for r in rows)}" for k in ("kurzer Test", "beobachten", "archivieren")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
