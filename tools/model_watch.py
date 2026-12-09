#!/usr/bin/env python3
"""Model watch: new small open models that could matter for Vyvy, from the official Hugging Face interface (read only, no key), checked against the licence policy and the two memory classes. It reports; it never
changes a model pack and never decides: a candidate goes through stage 1 (tools/model_qualify.py) like every other.

Per model repository that has GGUF files: licence class (permitted: Apache-2.0, MIT, BSD; conditional: any other named licence, to be read by a lawyer first; excluded: non-commercial or research-only;
unknown), architecture, total parameters (from the GGUF header), a hint of the active parameters when the name carries one (`A1B`, `A0.6B`), the smallest and the usual 4-bit file sizes, which class a file fits
by size (a file size is not the total memory: it is measured at qualification), last change. `known` = already a pack; `new` = not seen before.

    python tools/model_watch.py [--out research/upstream/model_watch.json] [--report research/reports/MODEL_WATCH.md]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HF = "https://huggingface.co/api"
PERMITTED = re.compile(r"(?i)^(?:apache-2\.0|apache|mit|bsd-[23]-clause|bsd|isc|unlicense|cc0-1\.0)$")
EXCLUDED = re.compile(r"(?i)non-?commercial|research|cc-by-nc|-nc|fair-noncommercial|gpl-3|agpl")
ACTIVE_HINT = re.compile(r"(?i)(?:^|[-_.])a(\d+(?:\.\d+)?)b(?:$|[-_.])")


def licence_class(card_license: str | None, license_name: str | None = None) -> str:
    lic = (card_license or "").strip()
    if not lic:
        return "unknown"
    if EXCLUDED.search(lic) or EXCLUDED.search(license_name or ""):
        return "excluded"
    return "permitted" if PERMITTED.match(lic) else "conditional"


def active_hint(repo_name: str) -> float | None:
    m = ACTIVE_HINT.search(repo_name)
    return float(m.group(1)) if m else None


AUXILIARY = re.compile(r"(?i)mmproj|projector|draft|dflash|vocab|imatrix|lora|adapter|-of-\d{5}")  # a vision projector, a draft head or a shard is not the model file


def sizes_gb(tree: list[dict]) -> dict[str, float]:
    return {t["path"]: round(t.get("size", 0) / 1e9, 2) for t in tree if isinstance(t, dict) and t.get("path", "").endswith(".gguf") and t.get("size") and not AUXILIARY.search(t["path"])}


def fits(sizes: dict[str, float], limits: dict) -> dict:
    smallest = min(sizes.values()) if sizes else None
    return {"smallest_file_gb": smallest, "edge": bool(smallest and smallest <= limits["edge_file_gb"]), "professional": bool(smallest and smallest <= limits["professional_file_gb"])}


def get_json(url: str):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "vyvy-model-watch"}), timeout=30) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


def scan(sources: dict, known_repos: set[str], seen: dict, fetch=get_json) -> dict:
    out = dict(seen)
    european = set(sources.get("european_orgs", []))
    hints = tuple(h.lower() for h in sources.get("european_hints", []))
    for org in [*sources["orgs"], *[o for o in sorted(european) if o not in sources["orgs"]]]:
        models = fetch(f"{HF}/models?author={urllib.parse.quote(org)}&sort=lastModified&direction=-1&limit={sources['limits']['per_org']}") or []
        for m in models if isinstance(models, list) else []:
            rid = m.get("id", "")
            is_gguf = bool(rid) and ("gguf" in json.dumps(m.get("tags", [])).lower() or "gguf" in rid.lower())
            if not rid or not (is_gguf or org in european):  # European organisations are also followed without a GGUF file: the original (safetensors) is the start of an own quantisation
                continue
            if rid in out and out[rid].get("last_modified") == m.get("lastModified"):
                continue
            info = fetch(f"{HF}/models/{rid}") or {}
            tree = fetch(f"{HF}/models/{rid}/tree/main") or []
            card = info.get("cardData") or {}
            g = info.get("gguf") or {}
            sz = sizes_gb(tree if isinstance(tree, list) else [])
            if g.get("total"):  # a file far smaller than even a 1-bit packing of the header's parameter count belongs to another part (projector, adapter, draft head)
                sz = {k: v for k, v in sz.items() if v >= g["total"] / 1e9 * 0.1}
            lang = card.get("language")
            lang = [lang] if isinstance(lang, str) else [x for x in (lang or []) if isinstance(x, str)]
            if not is_gguf:  # no file list to read the size from: estimated from the parameter count at about 4.5 bits per weight, said so and never taken for a measurement
                total = ((info.get("safetensors") or {}).get("total")) or 0
                sz = {"geschätzt (4,5 Bit je Gewicht)": round(total / 1e9 * 0.5625, 2)} if total else {}
                g = {"total": total, "architecture": None}
            out[rid] = {"repo": rid, "org": org, "european": org in european or any(h in rid.lower() for h in hints), "source_format": "gguf" if is_gguf else "safetensors", "languages": lang[:12], "german_card": "de" in [x.lower() for x in lang],
                        "config_model_type": (info.get("config") or {}).get("model_type"), "license": card.get("license"), "license_class": licence_class(card.get("license"), card.get("license_name")), "architecture": g.get("architecture"),
                        "total_b": round(g["total"] / 1e9, 2) if g.get("total") else None, "active_b_hint_from_name": active_hint(rid.split("/")[-1]), "last_modified": m.get("lastModified"), "downloads": m.get("downloads"),
                        "files_gb": dict(sorted(sz.items(), key=lambda kv: kv[1])[:6]), **fits(sz, sources["limits"]), "status": "bekannt (Modellpaket)" if rid in known_repos else "neu"}
    return out


def shortlist(watch: dict) -> list[dict]:
    """New, permitted or conditional, with a file that fits a class: the ones that deserve a look."""
    rows = [r for r in watch.values() if r["status"] == "neu" and r["license_class"] in ("permitted", "conditional") and (r["edge"] or r["professional"])]
    return sorted(rows, key=lambda r: (r["license_class"] != "permitted", not r["edge"], -(r.get("downloads") or 0)))


def markdown(watch: dict) -> str:
    sl = shortlist(watch)
    out = ["# Modellbeobachtung", "", f"{len(watch)} Modell-Repositories mit GGUF-Dateien beobachtet, {sum(r['status'] == 'neu' for r in watch.values())} davon ohne Modellpaket. Die Liste meldet nur; entschieden wird in der Qualifikation (Stufe 1). Dateigröße ist nicht der KI-Gesamtspeicher.", "",
           "## Kurzliste: neu, Lizenz erlaubt oder bedingt, Datei passt in eine Klasse", "", "| Repository | Lizenz | Klasse | Architektur | gesamt Mrd. | aktiv (Hinweis im Namen) | kleinste Datei GB | Edge | Professional |", "|---|---|---|---|---|---|---|---|---|"]
    for r in sl[:40]:
        out.append(f"| {r['repo']} | {r['license']} | {r['license_class']} | {r['architecture'] or '-'} | {r['total_b'] or '-'} | {r['active_b_hint_from_name'] or '-'} | {r['smallest_file_gb'] or '-'} | {'ja' if r['edge'] else '-'} | {'ja' if r['professional'] else '-'} |")
    ex = [r for r in watch.values() if r["license_class"] == "excluded"]
    out += ["", f"Ausgeschlossen wegen der Lizenz (nicht kommerziell, nur Forschung): {', '.join(r['repo'] for r in ex[:15]) or 'keine'}."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=ROOT / "research" / "upstream" / "model_watch.json")
    p.add_argument("--report", type=Path, default=ROOT / "research" / "reports" / "MODEL_WATCH.md")
    a = p.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    from vyvy_core import model_pack

    sources = json.loads((ROOT / "research" / "upstream" / "model_sources.json").read_text(encoding="utf-8"))
    known = {p.repo for p in model_pack.load().values()}
    seen = json.loads(a.out.read_text(encoding="utf-8"))["models"] if a.out.exists() else {}
    t0 = time.time()
    watch = scan(sources, known, seen)
    a.out.write_text(json.dumps({"updated": time.strftime("%Y-%m-%d", time.gmtime()), "models": watch}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    a.report.write_text(markdown(watch), encoding="utf-8")
    print(json.dumps({"observed": len(watch), "new": sum(r["status"] == "neu" for r in watch.values()), "shortlist": len(shortlist(watch)), "seconds": round(time.time() - t0)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
