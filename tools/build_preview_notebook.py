#!/usr/bin/env python3
"""Writes research/notebooks/vyvy_cloud_preview.ipynb: the interactive Vyvy test in Colab (or a Kaggle notebook).

    python tools/build_preview_notebook.py [--commit SHA] [--out research/notebooks/vyvy_cloud_preview.ipynb]

What the notebook does is real: it loads the pinned base model (and, when a folder is given, the trained MicroMoE or LoRA weights of a Kaggle kernel output),
answers German questions with research/moe/reference_infer.py (decision, free answer, routing, speed, memory) and runs the deterministic office chain on a
synthetic invoice and order. Nothing in it is simulated, no answer is pre-written, and no expert choice is shown that the model did not make. The notebook
needs no credentials, starts no server and keeps nothing alive; it works in the notebook interface only. A cloud runner is not an office mini PC: the speed
it shows is the speed of that runner.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "research" / "notebooks" / "vyvy_cloud_preview.ipynb"

INTRO = """# Vyvy Cloud Preview

Hier sprichst du mit dem echten Modell, nicht mit einer Attrappe: jede Antwort unten kommt aus einem Lauf auf dieser Notebook-Maschine.

**Was dieses Notebook tut**
- lädt das festgelegte Basismodell (Qwen 2.5 0.5B Instruct, Apache-2.0) in der Version aus `research/catalog/base_revisions.json`
- lädt auf Wunsch die trainierten Gewichte aus einem Kaggle-Lauf (MicroMoE-Ordner oder LoRA-Ordner)
- beantwortet deine deutschen Fragen: Entscheidung der Absicht, freie Antwort, Verteilung auf die Experten, Geschwindigkeit, Speicher
- rechnet eine Büroaufgabe (Rechnung gegen Bestellung) mit dem festen Rechenweg, ohne Modell

**Was es nicht tut**
- keine Zahl hier gilt für einen Büro-Mini-PC; es ist die Geschwindigkeit dieser Maschine
- keine echten Kundendaten: nur ausgedachte Fragen und Rechnungen
- nichts wird gesendet oder im Kalender geändert; es läuft nur im Notebook, ohne Server und ohne Dauerlauf

Ablauf: Zellen von oben nach unten ausführen. Ohne Gewichte antwortet das unveränderte Basismodell; mit Gewichten das trainierte. Beides nacheinander laufen zu lassen zeigt, was das Training bewirkt hat."""

SETUP = '''import os
import subprocess
import sys

REPO = "theosmi33-droid/vyvy-ai"
COMMIT = {commit}  # "main" oder ein voller Commit-Hash für einen wiederholbaren Lauf
SRC = "/content/vyvy" if os.path.isdir("/content") else "/kaggle/working/vyvy"
if not os.path.isdir(SRC):
    subprocess.run(["git", "clone", "--quiet", f"https://github.com/{{REPO}}", SRC], check=True)
    subprocess.run(["git", "-C", SRC, "checkout", "--quiet", COMMIT], check=True)
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "transformers==4.57.6", "peft==0.17.1", "safetensors", "psutil"], check=True)
sys.path[:0] = [SRC, SRC + "/runner", SRC + "/tools", SRC + "/research/moe"]
print("Code:", subprocess.run(["git", "-C", SRC, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())'''

CHOOSE = '''# Welches Modell? Nur festgelegte Basismodelle (research/catalog/base_revisions.json) sind erlaubt.
BASE = "Qwen/Qwen2.5-0.5B-Instruct"
# Leer lassen = unverändertes Basismodell. Sonst der Ordner mit den trainierten Gewichten:
#   KIND = "micromoe": der Ordner `micromoe` aus der Ausgabe des Kaggle-Laufs (enthält micromoe.safetensors)
#   KIND = "lora":     der Adapter-Ordner (enthält adapter_model.safetensors)
WEIGHTS = ""
KIND = "micromoe"'''

LOAD = '''import time
from pathlib import Path

import psutil
import torch

import bench
import reference_infer as ri

device = "cuda" if torch.cuda.is_available() else "cpu"
t0 = time.perf_counter()
weights = Path(WEIGHTS) if WEIGHTS else None
model, tok, state, cfg = ri.load_model(BASE, micromoe_dir=weights if KIND == "micromoe" else None,
                                       adapter_dir=weights if KIND == "lora" else None, device=device)
INTENTS = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
SYSTEM = bench.PROMPTS[bench.prompt_for(BASE)]
what = "Basismodell, unverändert" if weights is None else ("MicroMoE: %d Experten, Top-%d, Art %s" % (cfg["experts"], cfg["topk"], cfg["kind"]) if KIND == "micromoe" else "LoRA-Adapter")
params = sum(p.numel() for p in model.parameters())
print(f"{what} | Rechner: {device} | geladen in {time.perf_counter() - t0:.1f} s | {params / 1e6:.0f} Mio. Parameter | Speicher {psutil.Process().memory_info().rss / 2**30:.2f} GB")'''

ASK = '''def ask(text, free_new=96, show=True):
    """Eine Frage: Entscheidung der Absicht, freie Antwort, Verteilung auf die Experten, Zeiten. Alles aus diesem Lauf."""
    a = ri.answer(model, tok, state, SYSTEM, INTENTS, text, torch.device(device), 48, free_new)
    if show:
        print("Frage:        ", text)
        print("Entscheidung: ", a["decision"], "| beste drei:", ", ".join(f"{t['intent']} ({t['score']})" for t in a["top3"]))
        f = a["free_answer"]
        print("Freie Antwort:", f["text"] if f else "-")
        if f:
            print(f"              {f['tokens']} Tokens in {f['seconds']} s = {f['tokens_per_second']} Tokens/s (diese Maschine)")
        if a["routing_share_per_expert"]:
            worst = {layer: max(shares) for layer, shares in a["routing_share_per_expert"].items()}
            print("Experten:      größter Anteil je Schicht:", ", ".join(f"S{layer}: {share:.0%}" for layer, share in worst.items()))
            print("              (Anteil der Tokens je Experte, gemessen für diese Frage; 25 % bei vier Experten wäre gleichmäßig)")
        else:
            print("Experten:      dieses Modell hat keinen Router, es gibt nichts anzuzeigen")
        print(f"Speicher:      {psutil.Process().memory_info().rss / 2**30:.2f} GB")
    return a


answer = ask(input("Deine Frage: ") or "Was steht heute bei mir an?")'''

SERIES = '''import json

items = json.loads(Path(SRC, "research", "preview", "questions_de.json").read_text(encoding="utf-8"))["items"]
rows = []
for item in items:
    a = ask(item["text"], free_new=64, show=False)
    rows.append((item["group"], item["text"], item["expect"], a["decision"], (a["free_answer"] or {}).get("tokens_per_second")))
    print(f"{item['id']} {item['group']:<10} erwartet {str(item['expect']):<22} Modell {a['decision']}")
rated = [r for r in rows if r[2]]
print(f"\\nEntscheidung wie erwartet: {sum(r[2] == r[3] for r in rated)} von {len(rated)} (24 ausgedachte Fragen, keine Prüfung; die Messung läuft über die Entwicklungsmenge)")
speeds = sorted(r[4] for r in rows if r[4])
print("Mittlere Geschwindigkeit der freien Antworten:", f"{speeds[len(speeds) // 2]} Tokens/s (diese Maschine)" if speeds else "nicht gemessen")'''

OFFICE = '''# Büroaufgabe ohne Modell: eine ausgedachte Rechnung (PDF) gegen eine ausgedachte Bestellung (Excel), mit festem Rechenweg und Quellenangabe je Abweichung.
import tempfile

from vsae.office import chain, synth

case = synth.make_case(7, "de-DE", deviations=("quantity_differs", "price_differs"))
folder = Path(tempfile.mkdtemp())
(folder / "rechnung.pdf").write_bytes(case["pdf"])
(folder / "bestellung.xlsx").write_bytes(case["xlsx"])
steps = chain.run(folder / "rechnung.pdf", folder / "bestellung.xlsx", "de-DE")
print("Eingebaute Abweichungen:", [(d["kind"], d["item"]) for d in case["truth"]["deviations"]])
print("Gefundene Abweichungen: ", [(d["kind"], d["item"]) for d in steps["compare"]["deviations"]])
print("Summenprüfung:", steps["compare"]["checks"])
print()
print(steps["draft"]["text"])
print("\\n(Entwurf wird nicht gesendet; er ist ein Vorschlag.)")'''

NOTES = """## Was du hier prüfen kannst

| Frage | Wo du es siehst |
|---|---|
| Versteht das Modell deutsche Büroanfragen? | Zelle „Fragen“, Zeile Entscheidung |
| Antwortet es frei auf Deutsch? | Zeile „Freie Antwort“ |
| Wählt der Router verschiedene Experten? | Zeile „Experten“ (nur mit MicroMoE-Gewichten) |
| Wie schnell? | Tokens pro Sekunde (diese Maschine, kein Büro-Mini-PC) |
| Was hat das Training verändert? | Dasselbe mit und ohne `WEIGHTS` ausführen |

Eine hohe Router-Aktivität allein beweist keine Leistung. Der Vergleich mit dem unveränderten Basismodell und die Messung auf der Entwicklungsmenge im Forschungsbericht entscheiden."""


def cells(commit: str) -> list[dict]:
    def md(text: str) -> dict:
        return {"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)}

    def code(text: str) -> dict:
        return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": text.splitlines(keepends=True)}

    return [md(INTRO), md("## 1. Einrichten"), code(SETUP.format(commit=json.dumps(commit))), md("## 2. Modell wählen"), code(CHOOSE),
            md("## 3. Laden"), code(LOAD), md("## 4. Eine eigene Frage"), code(ASK), md("## 5. Die 24 Beispielfragen der Reihe nach"), code(SERIES),
            md("## 6. Büroaufgabe: Rechnung gegen Bestellung (fester Rechenweg, kein Modell)"), code(OFFICE), md(NOTES)]


def notebook(commit: str) -> dict:
    return {"cells": cells(commit), "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python"},
                                                    "colab": {"name": "vyvy_cloud_preview.ipynb"}}, "nbformat": 4, "nbformat_minor": 5}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--commit", default="main", help='"main" or a full commit hash the notebook checks out')
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args(argv)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(notebook(a.commit), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
