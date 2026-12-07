#!/usr/bin/env python3
"""Live survey of the binary and sub-1-bit implementations: licence, activity, supported models, files and sizes. Read-only (GitHub and Hugging Face APIs).

The README text is searched for the statements that decide whether a method can be tried on Qwen4: MoE support, supported base models, runtime needed. A missing
statement is reported as 'not stated', never as 'not supported' and never as 'supported'.

    python tools/binary_survey.py --out research/reports/BINARY_SURVEY.json
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import re
import subprocess
import urllib.request
from pathlib import Path

GITHUB = ["SamsungLabs/LittleBit", "IST-DASLab/qmoe", "Aaronhuang-778/BiLLM", "xuyuzhuang11/OneBit", "microsoft/BitNet", "esokullu/openbonsai", "SJTU-IPADS/SmallThinker", "CerebrasResearch/reap"]
HF = ["prism-ml/Bonsai-27B-gguf", "prism-ml/Bonsai-8B-gguf", "prism-ml/Bonsai-4B-gguf", "ShoggothAnalytics/Qwen4-35B-A3B-variable-GGUF", "Xylolabs/Qwen4-35B-A3B-GGUF"]
TERMS = {"moe": r"mixture.of.experts|\bmoe\b", "qwen": r"qwen[\d.]*", "llama_cpp": r"llama\.cpp", "kernel": r"kernel|avx|neon|cuda", "german": r"german|deutsch|multilingual|non-english",
         "bits": r"\b0\.\d+\s*bit|\b1(\.\d+)?\s*bit|sub-1|ternary|binary"}


def gh(path: str):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return json.loads(out.stdout) if out.returncode == 0 and out.stdout.strip() else None


def hf(repo: str):
    try:
        with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}?blobs=true", timeout=60) as r:
            return json.loads(r.read())
    except OSError as e:
        return {"error": str(e)}


def github_entry(repo: str) -> dict:
    meta = gh(f"repos/{repo}")
    if not meta:
        return {"repo": repo, "error": "not readable"}
    readme = gh(f"repos/{repo}/readme")
    text = base64.b64decode(readme["content"]).decode("utf-8", "replace") if readme else ""
    found = {k: sorted(set(m.group(0).lower() for m in re.finditer(p, text, re.I)))[:8] for k, p in TERMS.items()}
    return {"repo": repo, "license": (meta.get("license") or {}).get("spdx_id") or "none declared", "pushed": meta.get("pushed_at"), "stars": meta.get("stargazers_count"),
            "archived": meta.get("archived"), "description": meta.get("description"), "readme_mentions": found, "readme_chars": len(text)}


def hf_entry(repo: str) -> dict:
    d = hf(repo)
    if "error" in d:
        return {"repo": repo, **d}
    sib = d.get("siblings", [])
    files = [{"file": s["rfilename"], "gb": round((s.get("size") or 0) / 1e9, 2)} for s in sib if s["rfilename"].endswith((".gguf", ".safetensors", ".bin"))]
    return {"repo": repo, "revision": d.get("sha"), "license": (d.get("cardData") or {}).get("license"), "last_modified": d.get("lastModified"), "tags": d.get("tags", [])[:12],
            "base_model": (d.get("cardData") or {}).get("base_model"), "has_license_file": any(s["rfilename"].upper().startswith("LICENSE") for s in sib),
            "weight_files": files, "weight_gb_total": round(sum(f["gb"] for f in files), 2)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    doc = {"read_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "github": [github_entry(r) for r in GITHUB], "huggingface": [hf_entry(r) for r in HF]}
    a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    for g in doc["github"]:
        print(f"{g['repo']:<28} {g.get('license','?'):<12} pushed {str(g.get('pushed'))[:10]}  moe={g.get('readme_mentions',{}).get('moe')}  qwen={g.get('readme_mentions',{}).get('qwen')}")
    for h in doc["huggingface"]:
        print(f"{h['repo']:<46} {h.get('license')}  {h.get('weight_gb_total')} GB  files={[(f['file'][:44], f['gb']) for f in h.get('weight_files', [])][:6]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
