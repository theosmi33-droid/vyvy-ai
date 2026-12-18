#!/usr/bin/env python3
"""LoRA-Training des Vyvy-Adapters auf der eingefrorenen Originalrevision von Gemma 4 E2B (Edge).

Die Gewichte des Basismodells bleiben unverändert und eingefroren; trainiert werden nur die zusätzlichen Adaptermatrizen der sieben Projektionen im Textdecoder. Verlust nur auf der
Assistentenausgabe (Schritt-JSON des Kerns), nie auf System-, Nutzer- und Werkzeugtext. Läuft auf einem Kaggle-Kernel (tools/vyvy_adapter_job.py), nicht lokal.

    python tools/vyvy_adapter_train.py --out out --smoke          # kurzer technischer Lauf: Parameternamen, Maske, endlicher Verlust, Speichern und Wiederaufnahme
    python tools/vyvy_adapter_train.py --out out                  # regulärer Lauf, setzt einen vorhandenen Zwischenstand in --out/ckpt fort
    python tools/vyvy_adapter_train.py --out out --resume-check   # prüft nur, ob ein Zwischenstand zu Daten und Konfiguration passt

Festgeschrieben: Originalrevision und Dateiprüfsummen (research/provenance), Daten (data/train_vyvy/manifest.json), Seed 42. Keine Auswahl eines günstigen Seeds, kein zweiter Lauf, bis das
Ergebnis günstiger aussieht: ein Lauf, eine Konfiguration, ein Ergebnis.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_REPO = "google/gemma-4-E2B-it-qat-q4_0-unquantized"
BASE_REVISION = "6befbaca7398925921802abd1f277b495b78b738"
PROVENANCE = ROOT / "research" / "provenance" / "gemma-4-e2b-it-qat-unquantized.json"
PROJEKTIONEN = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
AUSSCHLUSS = ("vision", "audio", "visual", "image", "embed_vision", "embed_audio")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def lade_daten(ordner: Path, menge: str) -> list[dict]:
    manifest = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
    pfad = ordner / f"{menge}.jsonl"
    if sha256(pfad) != manifest["dateien"][menge]["sha256"]:
        raise SystemExit(f"{pfad}: Prüfsumme weicht vom Manifest ab")
    return [json.loads(z) for z in pfad.read_text(encoding="utf-8").splitlines() if z.strip()]


def pruefe_original(ordner: Path) -> dict:
    """Die geladene Revision ist die festgeschriebene: Prüfsummen der Gewichtsdatei und des Tokenizers gegen die Aufnahme in research/provenance."""
    aufnahme = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    if aufnahme["revision"] != BASE_REVISION or aufnahme["repo"] != BASE_REPO:
        raise SystemExit("research/provenance nennt eine andere Revision als dieses Skript")
    belege = {}
    for f in aufnahme["files"]:
        if f.get("sha256") and (ordner / f["path"]).exists():
            ist = sha256(ordner / f["path"])
            if ist != f["sha256"]:
                raise SystemExit(f"{f['path']}: SHA-256 weicht von der Aufnahme ab ({ist})")
            belege[f["path"]] = ist
    if "model.safetensors" not in belege:
        raise SystemExit("model.safetensors nicht geprüft")
    return belege


def tokenisiere(tok, messages: list[dict], max_len: int) -> dict | None:
    """Eingabe und Ziel getrennt: Der Zielschritt ist die letzte Assistentennachricht. Die Vorlage des Modells baut den Prompt; der Text danach ist genau der Schritt samt Turn-Ende. Weicht die volle
    Vorlage vom Prompt plus Schritt ab, ist die Maske nicht sicher und das Beispiel wird verworfen (und gezählt)."""
    prompt = tok.apply_chat_template(messages[:-1], add_generation_prompt=True, tokenize=False)
    voll = tok.apply_chat_template(messages, tokenize=False)
    if not voll.startswith(prompt) or messages[-1]["content"] not in voll[len(prompt):]:
        return None
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    v_ids = tok(voll, add_special_tokens=False)["input_ids"]
    if v_ids[: len(p_ids)] != p_ids or len(v_ids) > max_len:
        return None
    labels = [-100] * len(p_ids) + v_ids[len(p_ids):]
    return {"input_ids": v_ids, "labels": labels}


def antwortbereich(labels: list[int]) -> tuple[int, int]:
    """(index of the first answer token, number of trailing logit positions to keep): the logits at positions erste-1 .. n-1 predict the labels erste .. n-1."""
    erste = next(i for i, l in enumerate(labels) if l != -100)
    if any(l == -100 for l in labels[erste:]):
        raise ValueError("Maske nicht zusammenhängend")
    return erste, len(labels) - erste + 1


def zielmodule(modell) -> list[str]:
    """Vollständige Namen der Linearschichten der sieben Projektionen im Textdecoder (nicht Bild, Ton, Embeddings)."""
    import torch

    namen = []
    for n, m in modell.named_modules():
        if not isinstance(m, torch.nn.Linear) and type(m).__name__ not in ("Linear4bit", "Linear8bitLt"):
            continue
        if n.rsplit(".", 1)[-1] in PROJEKTIONEN and "layers" in n and not any(x in n for x in AUSSCHLUSS) and ("language_model" in n or "text" in n or not any("language_model" in k for k, _ in modell.named_modules())):
            namen.append(n)
    return namen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "train_vyvy"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--resume-check", action="store_true")
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--micro-batch", type=int, default=1, choices=[1])
    ap.add_argument("--batch", type=int, default=16, help="effektive Batchgröße")
    ap.add_argument("--max-len", type=int, default=3072)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--save-every", type=int, default=20)
    ap.add_argument("--model-dir", default="", help="bereits geladener Ordner der Originalrevision (sonst Download der festgeschriebenen Revision)")
    a = ap.parse_args()

    import numpy as np
    import torch
    import transformers
    from peft import LoraConfig, get_peft_model
    from transformers import AutoTokenizer

    out = Path(a.out)
    (out / "ckpt").mkdir(parents=True, exist_ok=True)
    random.seed(a.seed)
    np.random.seed(a.seed)
    torch.manual_seed(a.seed)
    log = (out / "train_log.jsonl").open("a", encoding="utf-8")

    def melde(**k):
        k["t"] = round(time.time())
        print(json.dumps(k, ensure_ascii=False), flush=True)
        log.write(json.dumps(k, ensure_ascii=False) + "\n")
        log.flush()

    if a.model_dir:
        ordner = Path(a.model_dir)
    else:
        from huggingface_hub import snapshot_download

        ordner = Path(snapshot_download(BASE_REPO, revision=BASE_REVISION, allow_patterns=["*.json", "*.safetensors", "*.jinja", "tokenizer*"]))
    belege = pruefe_original(ordner)
    melde(ereignis="original_geprueft", revision=BASE_REVISION, dateien=belege)

    tok = AutoTokenizer.from_pretrained(ordner)
    bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    dtype = torch.bfloat16 if bf16 else torch.float16
    klasse = None
    for name in ("AutoModelForImageTextToText", "AutoModelForCausalLM"):
        try:
            klasse = getattr(transformers, name)
            modell = klasse.from_pretrained(ordner, torch_dtype=dtype, device_map={"": 0} if torch.cuda.is_available() else None)
            break
        except (ValueError, KeyError, OSError) as e:
            melde(ereignis="laden_fehlgeschlagen", klasse=name, fehler=str(e)[:200])
            klasse = None
    if klasse is None:
        raise SystemExit("das Modell lässt sich mit keiner Klasse laden")
    for p in modell.parameters():
        p.requires_grad_(False)
    ziele = zielmodule(modell)
    if not ziele:
        raise SystemExit("keine Zielmodule gefunden")
    cfg = LoraConfig(r=a.rank, lora_alpha=a.alpha, lora_dropout=0.0, bias="none", target_modules=ziele, task_type="CAUSAL_LM")
    modell = get_peft_model(modell, cfg)
    trainierbar = [(n, p.numel()) for n, p in modell.named_parameters() if p.requires_grad]
    fremd = [n for n, _ in trainierbar if "lora_" not in n]
    if fremd:
        raise SystemExit(f"trainierbar außerhalb des Adapters: {fremd[:5]}")
    for n, p in modell.named_parameters():
        if p.requires_grad:
            p.data = p.data.float()
    melde(ereignis="adapter", klasse=klasse.__name__, zielmodule=len(ziele), trainierbare_tensoren=len(trainierbar), trainierbare_parameter=sum(c for _, c in trainierbar), beispiele_namen=[n for n, _ in trainierbar[:4]], dtype=str(dtype))
    modell.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    modell.enable_input_require_grads()

    train = lade_daten(Path(a.data), "train")
    val = lade_daten(Path(a.data), "val")
    if a.smoke:
        train, val = train[:12], val[:4]
    seq = {}
    verworfen = {"train": 0, "val": 0}
    for name, menge in (("train", train), ("val", val)):
        seq[name] = []
        for b in menge:
            t = tokenisiere(tok, b["messages"], a.max_len)
            if t is None:
                verworfen[name] += 1
            else:
                seq[name].append(t)
    melde(ereignis="daten", train=len(seq["train"]), val=len(seq["val"]), verworfen=verworfen, aktive_tokens_erstes=sum(1 for x in seq["train"][0]["labels"] if x != -100) if seq["train"] else 0)
    if not seq["train"] or verworfen["train"] > 0.05 * len(train):
        raise SystemExit("zu viele Beispiele ohne sichere Maske")
    probe = seq["train"][0]
    aktiv = tok.decode([t for t, l in zip(probe["input_ids"], probe["labels"]) if l != -100])
    melde(ereignis="maske_probe", aktiver_text=aktiv[:300], laenge=len(probe["input_ids"]))

    dev = next(modell.parameters()).device
    parameter = [p for p in modell.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(parameter, lr=a.lr, weight_decay=0.0, betas=(0.9, 0.999))
    rng = random.Random(a.seed)
    reihenfolge = list(range(len(seq["train"])))
    rng.shuffle(reihenfolge)
    akk = max(1, a.batch // a.micro_batch)
    schritte_gesamt = max(1, math.ceil(len(reihenfolge) * a.epochs / (akk * a.micro_batch)))
    if a.smoke:
        schritte_gesamt = 3
    warm = max(1, int(0.05 * schritte_gesamt))

    def faktor(s: int) -> float:
        return (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, schritte_gesamt - warm)))

    sched = torch.optim.lr_scheduler.LambdaLR(opt, faktor)
    scaler = torch.amp.GradScaler("cuda", enabled=not bf16 and torch.cuda.is_available())
    schritt, pos = 0, 0
    zustand = out / "ckpt" / "state.pt"
    konfig_hash = hashlib.sha256(json.dumps({"daten": json.loads((Path(a.data) / "manifest.json").read_text())["dateien"], "rank": a.rank, "alpha": a.alpha, "lr": a.lr, "batch": a.batch, "seed": a.seed, "epochs": a.epochs, "max_len": a.max_len}, sort_keys=True).encode()).hexdigest()
    if zustand.exists():
        z = torch.load(zustand, map_location="cpu", weights_only=False)
        if z["konfig"] != konfig_hash:
            raise SystemExit("der Zwischenstand gehört zu anderen Daten oder einer anderen Konfiguration: keine stille Fortsetzung")
        modell.load_state_dict({k: v.to(dev) for k, v in z["adapter"].items()}, strict=False)
        opt.load_state_dict(z["opt"])
        sched.load_state_dict(z["sched"])
        if z.get("scaler"):
            scaler.load_state_dict(z["scaler"])
        schritt, pos, reihenfolge = z["schritt"], z["pos"], z["reihenfolge"]
        torch.set_rng_state(z["rng_torch"])
        melde(ereignis="fortgesetzt", schritt=schritt, pos=pos)
    if a.resume_check:
        melde(ereignis="zwischenstand_passt" if zustand.exists() else "kein_zwischenstand")
        return 0

    def verlust(batch: list[dict]):
        """Loss on the answer only. One sequence at a time and only the logits of the answer positions: the full vocabulary (262k) times 1.2k tokens in float32 is 1.3 GB and ran the T4 out of memory (smoke 2, 18.12.2026)."""
        assert len(batch) == 1, "micro-batch 1"
        x = batch[0]
        erste, k = antwortbereich(x["labels"])
        ids = torch.tensor([x["input_ids"]], dtype=torch.long, device=dev)
        with torch.autocast("cuda", dtype=dtype, enabled=torch.cuda.is_available()):
            logits = modell(input_ids=ids, attention_mask=torch.ones_like(ids), logits_to_keep=k).logits
        lg = logits[:, :-1].float().reshape(-1, logits.shape[-1])
        zl = torch.tensor(x["labels"][erste:], dtype=torch.long, device=dev)
        assert lg.shape[0] == zl.shape[0], (lg.shape, zl.shape)
        return torch.nn.functional.cross_entropy(lg, zl, ignore_index=-100, reduction="sum"), int((zl != -100).sum())

    def bewerte() -> float:
        modell.eval()
        s, n = 0.0, 0
        with torch.no_grad():
            for x in seq["val"]:
                l, k = verlust([x])
                s += float(l)
                n += k
        modell.train()
        return s / max(1, n)

    def speichere(ende: bool = False):
        modell.save_pretrained(out / ("adapter" if ende else "ckpt/adapter"))
        torch.save({"schritt": schritt, "pos": pos, "reihenfolge": reihenfolge, "opt": opt.state_dict(), "sched": sched.state_dict(), "scaler": scaler.state_dict() if scaler.is_enabled() else None,
                    "adapter": {k: v.detach().cpu() for k, v in modell.state_dict().items() if "lora_" in k}, "rng_torch": torch.get_rng_state(), "konfig": konfig_hash}, zustand)

    modell.train()
    v0 = bewerte()
    melde(ereignis="val_vor_training", val_verlust=round(v0, 4))
    while schritt < schritte_gesamt:
        opt.zero_grad(set_to_none=True)
        summe, tokens = 0.0, 0
        stapel = [seq["train"][reihenfolge[(pos + i) % len(reihenfolge)]] for i in range(akk * a.micro_batch)]
        pos += akk * a.micro_batch
        gesamt_tokens = sum(sum(1 for t in x["labels"][1:] if t != -100) for x in stapel)
        for i in range(akk):
            l, k = verlust(stapel[i * a.micro_batch:(i + 1) * a.micro_batch])
            if not torch.isfinite(l):
                raise SystemExit(f"Verlust nicht endlich bei Schritt {schritt} (fp16-Überlauf möglich: {dtype})")
            scaler.scale(l / max(1, gesamt_tokens)).backward()
            summe += float(l)
            tokens += k
        scaler.unscale_(opt)
        norm = float(torch.nn.utils.clip_grad_norm_(parameter, 1.0))
        scaler.step(opt)
        scaler.update()
        sched.step()
        schritt += 1
        melde(ereignis="schritt", schritt=schritt, von=schritte_gesamt, verlust=round(summe / max(1, tokens), 4), norm=round(norm, 3), lr=sched.get_last_lr()[0], speicher_mb=round(torch.cuda.max_memory_allocated() / 2**20) if torch.cuda.is_available() else 0)
        if schritt % a.save_every == 0 and schritt < schritte_gesamt:
            speichere()
    speichere(ende=True)
    v1 = bewerte()
    manifest = {"basis": {"repo": BASE_REPO, "revision": BASE_REVISION, "dateien": belege}, "daten": json.loads((Path(a.data) / "manifest.json").read_text())["dateien"], "konfiguration": {"rank": a.rank, "alpha": a.alpha, "lr": a.lr, "batch": a.batch, "micro_batch": a.micro_batch,
                "epochen": a.epochs, "seed": a.seed, "max_len": a.max_len, "dtype": str(dtype), "projektionen": list(PROJEKTIONEN)}, "ergebnis": {"schritte": schritt, "val_verlust_vorher": round(v0, 4), "val_verlust_nachher": round(v1, 4)},
                "adapter": {"zielmodule": len(ziele), "tensoren": len(trainierbar), "parameter": sum(c for _, c in trainierbar), "datei_sha256": {f.name: sha256(f) for f in (out / "adapter").iterdir() if f.is_file()}},
                "umgebung": {"torch": torch.__version__, "transformers": transformers.__version__, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"}, "smoke": a.smoke}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    melde(ereignis="fertig", val_verlust_vorher=round(v0, 4), val_verlust_nachher=round(v1, 4))
    return 0


if __name__ == "__main__":
    sys.exit(main())
