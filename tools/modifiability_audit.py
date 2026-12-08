#!/usr/bin/env python3
"""Modifiability as a selection criterion (owner decision 09.12.2026): what we can really DO with a model, per criterion, with the evidence and, where an artifact is missing, the explicit statement that it is missing.

Criteria: unquantised original weights, complete tensor structure, model configuration, tokenizer and vocabulary, architecture implementation (library and runtime), training support, exportability, own GGUF conversion, own
quantisation, commercial modification rights, commercial redistribution rights, dependencies and third-party licences, reproducible local inference without vendor services. Each is `ja`, `teilweise`, `nein` or `unbelegt`.

Open weights are NOT the reproducible original training: the report states separately what is documented of the training (named data sets, recipe) and never counts it as available when only the weights are.
The licence reading comes from research/license_terms.json (our reading for technical planning, no legal advice).

    python tools/modifiability_audit.py [--packs qwen3.5-4b,nemotron-3.5-bolt-e2b,...] [--out research/reports/MODIFIABILITY.json] [--md research/reports/MODIFIABILITY.md]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUB = "https://huggingface.co"
GH_RAW = "https://raw.githubusercontent.com"
GH_API = "https://api.github.com"
OPEN_DTYPES = ("bfloat16", "float16", "float32", "bf16", "fp16", "fp32")
CRITERIA = ["unquantisierte Originalgewichte", "vollständige Tensorstruktur", "Modellkonfiguration", "Tokenizer und Vokabular", "Architekturimplementierung (Bibliothek)", "Architektur in der Laufzeit", "Trainingsunterstützung", "Exportierbarkeit",
            "eigene GGUF-Konvertierung", "eigene Quantisierung", "kommerzielle Modifikationsrechte", "kommerzielle Weitervertriebsrechte", "Abhängigkeiten und Drittlizenzen", "lokale Inferenz ohne Herstellerdienste"]


def http(url: str, as_json: bool = False):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "vyvy-audit"}), timeout=60) as r:
        data = r.read().decode("utf-8", "replace")
    return json.loads(data) if as_json else data


def hub_file(repo: str, revision: str, name: str) -> str | None:
    try:
        return http(f"{HUB}/{repo}/raw/{revision}/{name}")
    except OSError:
        return None


def converter_classes(repo: str, commit: str, get=http) -> set[str]:
    """Architecture classes the HF->GGUF converter of THIS commit knows: every `ModelBase.register("X", ...)` of convert_hf_to_gguf.py and of the files of its `conversion/` package."""
    names = ["convert_hf_to_gguf.py"]
    try:
        listing = get(f"{GH_API}/repos/{repo}/contents/conversion?ref={commit}", True)
        names += [f"conversion/{x['name']}" for x in listing if x["name"].endswith(".py")]
    except OSError:
        pass

    def one(n: str) -> set[str]:
        try:
            text = get(f"{GH_RAW}/{repo}/{commit}/{n}")
        except OSError:
            return set()
        return {c for m in re.finditer(r"ModelBase\.register\(([^)]*)\)", text) for c in re.findall(r'"([^"]+)"', m.group(1))}

    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        return set().union(*ex.map(one, names))


def runtime_has_arch(repo: str, commit: str, arch: str | None, get=http) -> bool | None:
    if not arch:
        return None
    try:
        return f'"{arch}"' in get(f"{GH_RAW}/{repo}/{commit}/src/llama-arch.cpp")
    except OSError:
        return None


EXTRA = ["Reproduzierbarkeit der herstellerseitigen Ableitung", "Trainings- und Recovery-Verfahren für die abgeleiteten Gewichte"]


def row(status: str, evidence: str) -> dict:
    return {"status": status, "evidence": evidence}


def judge(rec_original: dict | None, rec_files: dict | None, config: dict | None, license_terms: dict, converter: set[str], runtime_arch_ok: bool | None, runtime_ref: str, card_license: str | None, base_chain: list[str], derivation: dict | None = None) -> dict:
    """The fourteen criteria from the records; pure function (tested without a network)."""
    out = {}
    o = rec_original or {}
    safet = [f for f in o.get("files", []) if f["path"].endswith(".safetensors") and f.get("weight")]
    cfg = config or {}
    dtype = cfg.get("dtype") or cfg.get("torch_dtype") or (cfg.get("text_config") or {}).get("dtype") or (cfg.get("text_config") or {}).get("torch_dtype")
    if safet and dtype and str(dtype).lower() in OPEN_DTYPES:
        out[CRITERIA[0]] = row("ja", f"{', '.join(f['path'] for f in safet)} ({dtype}) bei {o['repo']}@{o['revision'][:12]}")
    elif safet:
        out[CRITERIA[0]] = row("teilweise", f"Safetensors vorhanden, Genauigkeit nicht lesbar ({dtype})")
    else:
        out[CRITERIA[0]] = row("nein", "keine Originalgewichte als Safetensors im Eintrag" if rec_original else "kein Eintrag für ein Original: nur quantisierte Dateien oder unbekannt")
    names = {f["path"] for f in o.get("files", [])}
    index = "model.safetensors.index.json" in names or any(re.search(r"model-\d+-of-\d+\.safetensors", n) for n in names)
    out[CRITERIA[1]] = row("ja" if (safet and (index or len(safet) == 1)) else "unbelegt", "Safetensors-Dateien mit Index oder als Einzeldatei" if safet else "keine Safetensors")
    out[CRITERIA[2]] = row("ja" if "config.json" in names else "nein", "config.json" if "config.json" in names else "config.json fehlt")
    tok = [n for n in names if n in ("tokenizer.json", "tokenizer.model", "vocab.json", "tokenizer_config.json")]
    out[CRITERIA[3]] = row("ja" if tok else "nein", ", ".join(sorted(tok)) or "kein Tokenizer im Repository")
    custom = bool((config or {}).get("auto_map")) or "custom_code" in (o.get("tags") or [])
    lib = o.get("library")
    arch = ((config or {}).get("architectures") or [None])[0]
    if lib == "transformers" and not custom:
        out[CRITERIA[4]] = row("ja", f"Klasse {arch} in der Transformers-Bibliothek (kein Modellcode aus dem Repository)")
    elif custom:
        out[CRITERIA[4]] = row("teilweise", f"{arch}: eigener Modellcode im Repository (auto_map), von dort geladen; Pflege liegt beim Hersteller")
    else:
        out[CRITERIA[4]] = row("unbelegt", f"Bibliothek {lib}")
    gguf_arch = (rec_files or {}).get("gguf_architecture")
    out[CRITERIA[5]] = row({True: "ja", False: "nein", None: "unbelegt"}[runtime_arch_ok], f"GGUF-Architektur {gguf_arch!r} in src/llama-arch.cpp von {runtime_ref}" if gguf_arch else "keine offizielle GGUF-Datei, Architektur der Laufzeit nicht prüfbar")
    out[CRITERIA[6]] = row("ja" if (lib == "transformers" and not custom and safet) else ("teilweise" if safet else "nein"), "Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)" if (lib == "transformers" and not custom and safet) else "Originalgewichte vorhanden, aber eigener Modellcode oder keine Bibliotheksklasse" if safet else "keine Originalgewichte")
    conv = bool(arch and arch in converter)
    out[CRITERIA[7]] = row("ja" if conv else "nein", f"{arch} ist im Konverter {runtime_ref} registriert" if conv else f"{arch} ist im Konverter {runtime_ref} nicht registriert")
    out[CRITERIA[8]] = row("ja" if (conv and safet and runtime_arch_ok) else ("teilweise" if conv and safet else "nein"), "Konverter, Originalgewichte und Laufzeit passen zusammen" if (conv and safet and runtime_arch_ok) else "es fehlt: " + ", ".join(x for x, ok in (("Konverter", conv), ("Originalgewichte", bool(safet)), ("Architektur in der Laufzeit", bool(runtime_arch_ok))) if not ok))
    out[CRITERIA[9]] = row(out[CRITERIA[8]]["status"], "llama-quantize arbeitet auf der eigenen F16/BF16-GGUF-Datei (Tensortypen, Wichtungsmatrix, Per-Tensor-Überschreibungen); setzt die Umwandlung voraus")
    lic = (license_terms.get("licenses") or {}).get((card_license or "").lower()) or (license_terms.get("licenses") or {}).get("other")
    out[CRITERIA[10]] = row("ja" if lic and lic["commercial_use"] == "ja" and str(lic["modification"]).startswith("ja") else ("nein" if lic and lic["commercial_use"] == "nein" else "unbelegt"), f"{lic['name']}: Nutzung {lic['commercial_use']}, Änderung {lic['modification']}; Bedingungen: {'; '.join(lic['conditions'])}" if lic else "Lizenz unbekannt")
    out[CRITERIA[11]] = row("ja" if lic and str(lic["redistribution"]).startswith("ja") else ("nein" if lic and lic["commercial_use"] == "nein" else "unbelegt"), f"Weitergabe: {lic['redistribution']}" if lic else "Lizenz unbekannt")
    base_txt = " -> ".join(base_chain)
    out[CRITERIA[12]] = row("teilweise" if base_chain else "unbelegt", (f"Basismodell-Kette laut Karte: {base_txt}. Die Lizenzen dieser Vorstufen sind NICHT einzeln geprüft und gelten für die Weitergabe mit; Abhängigkeiten der Laufzeit (llama.cpp MIT, Compiler, Systembibliotheken) stehen im Modellmanifest" if base_chain else "Karte nennt kein Basismodell; Vorstufen und Drittlizenzen unbelegt"))
    if derivation:  # weights that the maker derived from a base (ternary packing, QAT): the base is ours to modify, the derived weights are the maker's result
        if not derivation.get("reproducible"):
            out[CRITERIA[0]] = row("teilweise", f"nur die Basis ({o.get('repo')}) liegt unquantisiert vor; die abgeleiteten Hauptgewichte vor der Packung sind nicht veröffentlicht. " + out[CRITERIA[0]]["evidence"])
            for k in (CRITERIA[8], CRITERIA[9]):
                out[k] = row("teilweise", "eigene Umwandlung und Standard-Quantisierung der BASIS möglich, ergibt aber NICHT die abgeleiteten Gewichte des Herstellers; deren Güte lässt sich nicht aus der Basis nachbauen")
        out[EXTRA[0]] = row("ja" if derivation.get("reproducible") else "nein", derivation.get("note", ""))
        out[EXTRA[1]] = row("teilweise" if not derivation.get("reproducible") else "ja", "Eigene Verfahren (Training der Basis mit LoRA, DPO, Destillation über tools/train_preflight.py; eigene PTQ im Fork-Quantisierer) sind möglich, aber ein veröffentlichtes Erholungsverfahren (quantisierungsbewusstes Training) für diese Gewichte gibt es nicht; ein eigenes wäre ein neuer Forschungsversuch mit Hypothese und Kontrolle, nicht erprobt")
    gated = o.get("gated") or (rec_files or {}).get("gated")
    out[CRITERIA[13]] = row("ja" if (not gated and rec_files and runtime_arch_ok) else "unbelegt", "Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig" if (not gated and rec_files and runtime_arch_ok) else "offizielle GGUF-Datei oder Laufzeitunterstützung fehlt")
    return out


def missing_artifacts(rec_original: dict | None, base_exists: bool | None) -> list[str]:
    """Artifacts that the repository does NOT hold, said out loud (the owner decision: missing artifacts are documented, open weights are not the reproducible training)."""
    names = {f["path"] for f in (rec_original or {}).get("files", [])}
    out = ["Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository" + (f"; die Karte nennt Datensätze: {', '.join(rec_original['datasets'])}" if (rec_original or {}).get("datasets") else "; die Karte nennt keine"),
           "Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository", "Zwischen-Checkpoints und Optimiererzustände: nicht im Repository"]
    if "generation_config.json" not in names:
        out.append("generation_config.json (empfohlene Sampling-Parameter): fehlt")
    out.append("Basisgewichte vor dem Nachtraining: " + {True: "unter dem genannten Basismodell veröffentlicht (Revision nicht aufgenommen)", False: "unter dem genannten Namen nicht auffindbar", None: "kein Basismodell genannt oder nicht prüfbar"}[base_exists])
    return out


def hub_exists(repo: str | None) -> bool | None:
    if not repo:
        return None
    try:
        return bool(http(f"{HUB}/api/models/{repo}", True).get("id"))
    except OSError:
        return False


def training_documentation(rec_original: dict | None) -> dict:
    """What the card says of the ORIGINAL training: named data sets, nothing more. Open weights are no reproducible training."""
    ds = (rec_original or {}).get("datasets") or []
    return {"named_datasets": ds, "statement": "Datensätze werden genannt (Auswahl, Menge und Rezept des Ursprungstrainings sind damit nicht belegt)" if ds else "Trainingsdaten und Rezept des Ursprungstrainings sind nicht belegt; offene Gewichte sind keine reproduzierbare Ursprungsausbildung"}


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(ROOT))
    from vyvy_core import model_pack

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--packs", default="qwen3.5-4b,nemotron-3.5-bolt-e2b,gemma-4-e2b-qat,ternary-bonsai-2-4b,ternary-bonsai-2-9b,minicpm5-2b,granite-4.2-3b")
    p.add_argument("--out")
    p.add_argument("--md")
    a = p.parse_args(argv)
    packs = model_pack.load()
    lic_terms = json.loads((ROOT / "research" / "license_terms.json").read_text(encoding="utf-8"))
    results = {}
    cache: dict = {}
    for pid in [x for x in a.packs.split(",") if x]:
        pk = packs[pid]
        rec_o = json.loads((ROOT / pk.provenance["original"]).read_text(encoding="utf-8")) if pk.provenance.get("original") else None
        rec_f = json.loads((ROOT / pk.provenance["files"]).read_text(encoding="utf-8")) if pk.provenance.get("files") else None
        config = json.loads(hub_file(rec_o["repo"], rec_o["revision"], "config.json") or "null") if rec_o else None
        key = (pk.runtime["repo"], pk.runtime["commit"])
        if key not in cache:
            cache[key] = converter_classes(*key)
        arch_ok = runtime_has_arch(*key, (rec_f or {}).get("gguf_architecture"))
        base = [(rec_o or {}).get("base_model")] if (rec_o or {}).get("base_model") else []
        card_license = (rec_o or {}).get("license_name") or (rec_o or {}).get("license") or pk.license
        if card_license == "other":
            card_license = (rec_o or {}).get("license_name")
        results[pid] = {"license_card": card_license, "original": (rec_o or {}).get("repo"), "original_revision": (rec_o or {}).get("revision"), "runtime": f"{key[0]}@{key[1]}",
                        "criteria": judge(rec_o, rec_f, config, lic_terms, cache[key], arch_ok, f"{key[0]}@{key[1][:12]}", str(card_license).lower() if card_license else None, [str(b) for b in base], pk.derivation or None),
                        "training": training_documentation(rec_o), "missing": missing_artifacts(rec_o, hub_exists(base[0] if base else None))}
    if a.out:
        Path(a.out).write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md = markdown(results)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    print(md)
    return 0


def markdown(results: dict) -> str:
    pids = list(results)
    lines = ["| Kriterium | " + " | ".join(pids) + " |", "|---|" + "---|" * len(pids)]
    for c in CRITERIA + EXTRA:
        if any(c in results[p]["criteria"] for p in pids):
            lines.append(f"| {c} | " + " | ".join(results[p]["criteria"].get(c, {"status": "-"})["status"] for p in pids) + " |")
    lines.append("")
    for p in pids:
        lines += [f"#### {p} (Original {results[p]['original']}@{(results[p]['original_revision'] or '-')[:12]}, Lizenz laut Karte: {results[p]['license_card']})", ""]
        for c in [x for x in CRITERIA + EXTRA if x in results[p]["criteria"]]:
            r = results[p]["criteria"][c]
            lines.append(f"- **{c}: {r['status']}** – {r['evidence']}")
        lines += [f"- **Ursprungstraining:** {results[p]['training']['statement']}", "- **Fehlende Artefakte (ausdrücklich):**"] + [f"  - {m}" for m in results[p]["missing"]] + [""]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
