"""QLoRA-Adapter für die Zeilenauswahl (vyvy_core/mikro_fundstelle.py): trainieren, umwandeln, vorher und nachher mit der Laufzeit des Produkts messen.

Läuft in zwei privaten Kaggle-Notebooks, von Hand gestartet; Gewichte und Adapter verlassen Kaggle nicht. Geübt wird nur der Teil „uebung“ von training/buero_daten.py.
Gemessen wird an frisch erzeugten Unterlagen des Teils „pruefung“, die bisher niemand angesehen hat (`--satz frisch` in tools/live/mikro_fundstelle.py).

Notebook 1 (GPU T4, Internet an):
    !git clone https://github.com/theosmi33-droid/vyvy-ai.git && cd vyvy-ai && git checkout <commit>
    !pip install -q transformers==5.27.1 peft==0.22.0 bitsandbytes==0.50.2 python-docx==1.2.0 simpleeval==1.0.8
    !cd vyvy-ai && python tools/live/mikro_lora.py trainiere --aus /kaggle/working/aus
    !cd vyvy-ai && python tools/live/mikro_lora.py wandle --aus /kaggle/working/aus
Notebook 2 (ohne GPU, Internet an, Ausgabe von Notebook 1 als Eingabe):
    !git clone https://github.com/theosmi33-droid/vyvy-ai.git && cd vyvy-ai && git checkout <commit>
    !pip install -q python-docx==1.2.0 simpleeval==1.0.8
    !cd vyvy-ai && python tools/live/mikro_lora.py messen --adapter /kaggle/input/<notebook-1>/aus --aus /kaggle/working/aus
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "training"))
sys.path.insert(0, str(ROOT / "tools" / "live"))

BASIS = "Qwen/Qwen3.5-4B"  # Apache 2.0
REVISION = "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"
LLAMA_REPO = "https://github.com/ggml-org/llama.cpp.git"
ENDE = "<|im_end|>"
# Nur Schichten, die der Umwandler von llama.cpp unverändert übernimmt. „linear_attn“ ordnet er um (conversion/qwen.py, _LinearAttentionVReorderBase): dort bliebe ein Adapter womöglich falsch.
ZIELE = r".*\.(mlp\.(gate_proj|up_proj|down_proj)|self_attn\.(q_proj|k_proj|v_proj|o_proj))"
PRUEFTEILE = ("richtig", "erkannt")
FEHLER = ("falsche_zeile", "falsch_genannt", "ungueltig", "unvollstaendig", "unnoetig_keine")


def vorlage(tok, nachrichten: list[dict]) -> str:
    """Die Anfrage so, wie das Modell sie im Produkt sieht: Vorlage des Modells, ohne Nachdenken."""
    return tok.apply_chat_template(nachrichten, tokenize=False, add_generation_prompt=True, enable_thinking=False)


def kodiere(tok, beispiel: dict) -> dict:
    """Token einer Übung; gelernt wird nur die Antwort samt Endezeichen, nie die Anfrage."""
    *anfrage, antwort = beispiel["messages"]
    p = tok(vorlage(tok, anfrage), add_special_tokens=False)["input_ids"]
    a = tok(antwort["content"] + ENDE, add_special_tokens=False)["input_ids"]
    return {"input_ids": p + a, "labels": [-100] * len(p) + a}


def stapel(teile: list[dict], fuellung: int) -> dict:
    n = max(len(t["input_ids"]) for t in teile)
    return {"input_ids": [t["input_ids"] + [fuellung] * (n - len(t["input_ids"])) for t in teile],
            "labels": [t["labels"] + [-100] * (n - len(t["labels"])) for t in teile],
            "attention_mask": [[1] * len(t["input_ids"]) + [0] * (n - len(t["input_ids"])) for t in teile]}


def daten(anzahl: int, pruefanteil: int) -> tuple[list[dict], list[dict]]:
    """Übung und Verlaufskontrolle, beide aus dem Teil „uebung“ und aus getrennten Startwerten. Der Teil „pruefung“ kommt hier nie vor."""
    import buero_daten

    uebung, _ = buero_daten.erzeuge("uebung", anzahl)
    kontrolle, _ = buero_daten.erzeuge("uebung", pruefanteil, ab=1_000_000)
    return uebung, kontrolle


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def _commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=True).stdout.strip()


def trainiere(a: argparse.Namespace) -> int:
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, get_linear_schedule_with_warmup

    random.seed(a.startwert)
    torch.manual_seed(a.startwert)
    tok = AutoTokenizer.from_pretrained(BASIS, revision=REVISION)
    uebung, kontrolle = daten(a.anzahl, 200)
    train = [kodiere(tok, x) for x in uebung]
    pruef = [kodiere(tok, x) for x in kontrolle]
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16)
    modell, info = AutoModelForCausalLM.from_pretrained(BASIS, revision=REVISION, quantization_config=quant, device_map={"": 0}, output_loading_info=True)
    if info["missing_keys"] or type(modell).__name__ != "Qwen3_5ForCausalLM":  # sonst trainierte man auf zufälligen Gewichten
        raise SystemExit(f"Basismodell nicht vollständig geladen: {type(modell).__name__}, fehlend {sorted(info['missing_keys'])[:5]}")
    modell.config.use_cache = False
    modell = prepare_model_for_kbit_training(modell, use_gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False})
    modell = get_peft_model(modell, LoraConfig(r=a.rang, lora_alpha=a.rang, lora_dropout=0.0, bias="none", task_type="CAUSAL_LM", target_modules=ZIELE))
    offen = [n for n, p in modell.named_parameters() if p.requires_grad]
    if not offen or any("linear_attn" in n for n in offen):
        raise SystemExit(f"Falsche Zielschichten: {offen[:5]}")
    fuellung = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id

    def rechne(teil: list[dict]):
        b = {k: torch.tensor(v, device="cuda") for k, v in stapel(teil, fuellung).items()}
        with torch.autocast("cuda", dtype=torch.float16):
            return modell(**b).loss

    def verlust() -> float:
        modell.eval()
        with torch.no_grad():
            werte = [rechne(pruef[i:i + a.stapel]).item() for i in range(0, len(pruef), a.stapel)]
        modell.train()
        return sum(werte) / len(werte)

    je_epoche = math.ceil(len(train) / (a.stapel * a.sammeln))
    opt = torch.optim.AdamW([p for p in modell.parameters() if p.requires_grad], lr=a.lernrate, weight_decay=0.01)
    plan = get_linear_schedule_with_warmup(opt, max(1, je_epoche // 10), je_epoche * a.epochen)
    skala = torch.amp.GradScaler("cuda")
    verlauf, schritt, t0 = [{"epoche": 0, "verlust": verlust()}], 0, time.monotonic()
    print(json.dumps(verlauf[0]), flush=True)
    for epoche in range(1, a.epochen + 1):
        reihe = random.sample(range(len(train)), len(train))
        for start in range(0, len(reihe), a.stapel):
            loss = rechne([train[i] for i in reihe[start:start + a.stapel]])
            if not math.isfinite(loss.item()):
                raise SystemExit(f"Verlust ist nicht endlich (Schritt {schritt}): abgebrochen, nichts wird gespeichert.")
            skala.scale(loss / a.sammeln).backward()
            if (start // a.stapel + 1) % a.sammeln and start + a.stapel < len(reihe):
                continue
            skala.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(modell.parameters(), 1.0)
            skala.step(opt)
            skala.update()
            opt.zero_grad(set_to_none=True)
            plan.step()
            schritt += 1
            if schritt % 10 == 0:
                je = (time.monotonic() - t0) / schritt
                print(json.dumps({"schritt": schritt, "von": je_epoche * a.epochen, "verlust": round(loss.item(), 4), "s_je_schritt": round(je, 2), "rest_min": round(je * (je_epoche * a.epochen - schritt) / 60)}), flush=True)
            if time.monotonic() - t0 > a.max_minuten * 60:
                break
        verlauf.append({"epoche": epoche, "schritt": schritt, "verlust": verlust()})
        print(json.dumps(verlauf[-1]), flush=True)
        if time.monotonic() - t0 > a.max_minuten * 60:
            break

    a.aus.mkdir(parents=True, exist_ok=True)
    modell.save_pretrained(a.aus / "adapter")
    modell.config.save_pretrained(a.aus / "basis-config")  # der Umwandler liest die Bauart daraus
    anfrage = uebung[0]["messages"][:-1]
    (a.aus / "training.json").write_text(json.dumps({
        "commit": _commit(), "basis": BASIS, "revision": REVISION, "ziele": ZIELE, "rang": a.rang, "lernrate": a.lernrate, "stapel": a.stapel, "sammeln": a.sammeln, "epochen": a.epochen,
        "startwert": a.startwert, "beispiele": len(train), "schritte": schritt, "vollstaendig": schritt == je_epoche * a.epochen, "minuten": round((time.monotonic() - t0) / 60),
        "daten_sha256": hashlib.sha256("".join(json.dumps(x["messages"], ensure_ascii=False) for x in uebung).encode()).hexdigest(), "verlauf": verlauf,
        "spitze_gpu_gib": round(torch.cuda.max_memory_allocated() / 1024**3, 2), "adapter_sha256": _sha(a.aus / "adapter" / "adapter_model.safetensors"),
        "vorlage_probe": {"nachrichten": anfrage, "text": vorlage(tok, anfrage)},
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def wandle(a: argparse.Namespace) -> int:
    """Adapter in das Format der Laufzeit bringen, mit dem Umwandler genau des Stands, den das Produkt nutzt."""
    commit = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))["laufzeit"]["commit"]
    llama = a.aus.parent / "llama.cpp"
    if not llama.is_dir():
        subprocess.run(["git", "init", "-q", str(llama)], check=True)
        subprocess.run(["git", "-C", str(llama), "fetch", "-q", "--depth", "1", LLAMA_REPO, commit], check=True)
        subprocess.run(["git", "-C", str(llama), "checkout", "-q", "FETCH_HEAD"], check=True)
    subprocess.run([sys.executable, str(llama / "convert_lora_to_gguf.py"), str(a.aus / "adapter"), "--base", str(a.aus / "basis-config"), "--outfile", str(a.aus / "mikro-lora.gguf"), "--outtype", "f16"], check=True)
    return 0


def vergleiche(vorher: dict, nachher: dict) -> dict:
    """Übernahme-Regel: weniger Auslassungen oder Fehlalarme, keine Fehlerart nimmt zu. `vorher` und `nachher`: je Aufgabe ihre Klasse (mikro_fundstelle.klasse)."""
    if set(vorher) != set(nachher):
        raise ValueError("Vorher und nachher wurden nicht dieselben Aufgaben gemessen.")
    zahl = {f: (sum(k == f for k in vorher.values()), sum(k == f for k in nachher.values())) for f in FEHLER}
    zugenommen = [f for f, (v, n) in zahl.items() if n > v]
    gewinn = any(zahl[f][1] < zahl[f][0] for f in ("unvollstaendig", "unnoetig_keine", "falsch_genannt"))
    return {"fehler_vorher_nachher": zahl, "zugenommen": zugenommen, "uebernehmen": gewinn and not zugenommen,
            "besser": sorted(i for i in vorher if vorher[i] not in PRUEFTEILE and nachher[i] in PRUEFTEILE),
            "schlechter": sorted(i for i in vorher if vorher[i] in PRUEFTEILE and nachher[i] not in PRUEFTEILE)}


def messen(a: argparse.Namespace) -> int:
    """Basis und Basis mit Adapter nacheinander auf derselben Maschine, mit dem Modellserver des Produkts."""
    import mikro_fundstelle as M

    subprocess.run([sys.executable, str(ROOT / "tools" / "live" / "live.py"), "einrichten"], check=True)
    probe = json.loads((a.adapter / "training.json").read_text(encoding="utf-8"))["vorlage_probe"]
    a.aus.mkdir(parents=True, exist_ok=True)
    server = M.Server(a.aus / "vorlage.server.log")
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{M.PORT}/apply-template", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"messages": probe["nachrichten"], "chat_template_kwargs": {"enable_thinking": False}}).encode())
        with urllib.request.urlopen(req, timeout=60) as r:
            text = json.loads(r.read())["prompt"]
    finally:
        server.stopp()
    if text != probe["text"]:
        (a.aus / "vorlage-abweichung.json").write_text(json.dumps({"training": probe["text"], "laufzeit": text}, ensure_ascii=False, indent=1), encoding="utf-8")
        raise SystemExit("Die Vorlage im Training weicht von der Laufzeit ab: nicht gemessen, siehe vorlage-abweichung.json.")
    liste, soll = M.aufgaben("frisch"), M.basis(M.FRISCH_AB)[1]
    M.pruefe(liste, soll)
    vorher = M.lauf("qwen", liste, a.aus / "1-basis.json", "frisch")
    nachher = M.lauf("qwen", liste, a.aus / "2-adapter.json", "frisch", lora=a.adapter / "mikro-lora.gguf")
    klassen = [{x["id"]: M.klasse(x["wahl"], soll[x["id"]]) for x in d["aufgaben"]} for d in (vorher, nachher)]
    urteil = vergleiche(*klassen)
    (a.aus / "urteil.json").write_text(json.dumps(urteil, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    bericht = M.auswerten([vorher, nachher], soll) + "\n\n" + json.dumps({k: urteil[k] for k in ("fehler_vorher_nachher", "zugenommen", "uebernehmen")}, ensure_ascii=False)
    (a.aus / "bericht.md").write_text(bericht + "\n", encoding="utf-8")
    print(bericht)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    t, w, m = (sub.add_parser(x) for x in ("trainiere", "wandle", "messen"))
    for x in (t, w, m):
        x.add_argument("--aus", type=Path, required=True)
    t.add_argument("--anzahl", type=int, default=4000)
    t.add_argument("--epochen", type=int, default=2)
    t.add_argument("--rang", type=int, default=16)
    t.add_argument("--lernrate", type=float, default=1e-4)
    t.add_argument("--stapel", type=int, default=4)
    t.add_argument("--sammeln", type=int, default=4)
    t.add_argument("--startwert", type=int, default=1)
    t.add_argument("--max-minuten", type=int, default=180)
    m.add_argument("--adapter", type=Path, required=True)
    a = ap.parse_args(argv)
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    return {"trainiere": trainiere, "wandle": wandle, "messen": messen}[a.befehl](a)


if __name__ == "__main__":
    sys.exit(main())
