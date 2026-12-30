#!/usr/bin/env python3
"""Reading German documents from images on the CPU: do the numbers come out right, how long does it take, how much memory does it need.

`make` draws synthetic invoice images with known field values (clean, slightly rotated, noisy, low resolution) so that the truth is exact and no customer data is involved. `run` asks
the multimodal model (context fixed at 4096: the first run left the model default of 262144 and measured 13 GiB of memory that belonged to the context, not to the image) for three fields per image through llama-mtmd-cli and checks each against the truth after normalisation of the digits (decimal comma, thousands dot). A field counts
only when its value is found as a whole token. The figure measures reading of printed text, not handwriting or arbitrary photos.

    python tools/vision_bench.py make --out images --n 12 --seed 7
    python tools/vision_bench.py run --cli build/bin/llama-mtmd-cli --model m.gguf --mmproj p.gguf --images images --out result.json
"""

from __future__ import annotations

import argparse
import json
import random
import re
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import subprocess
import time
from pathlib import Path

FIELDS = ("rechnungsnummer", "datum", "brutto")
PROMPT = ("Lies diese Rechnung. Antworte nur mit einer Zeile JSON mit den Schlüsseln rechnungsnummer, datum (TT.MM.JJJJ) und brutto (Gesamtbetrag in Euro mit Dezimalkomma, ohne Währungszeichen).")


def euro(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


BASE_VARIANTS = ["clean", "rotated", "noisy", "lowres"]
HARD_VARIANTS = ["blur", "shadow", "stamp", "lowcontrast", "table", "handwriting"]  # synthetic scan degradations; the printed values stay the truth, stamps and notes add distractors


def make(out: str, n: int, seed: int, variants: list[str] | None = None) -> list[dict]:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont  # imported here: only this command needs Pillow

    rnd = random.Random(seed)
    dest = Path(out)
    dest.mkdir(parents=True, exist_ok=True)
    font_path = next((p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf") if Path(p).exists()), None)
    big, small = (ImageFont.truetype(font_path, 34), ImageFont.truetype(font_path, 24)) if font_path else (ImageFont.load_default(), ImageFont.load_default())
    variants = variants or BASE_VARIANTS
    oblique = next((p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf", "/System/Library/Fonts/Supplemental/Arial Italic.ttf") if Path(p).exists()), font_path)
    note_font = ImageFont.truetype(oblique, 30) if oblique else ImageFont.load_default()
    truth = []
    for i in range(n):
        nr = f"RE-2026-{rnd.randint(1000, 9999)}"
        datum = f"{rnd.randint(1, 28):02d}.{rnd.randint(1, 12):02d}.2026"
        netto = round(rnd.uniform(80, 9000), 2)
        ust = round(netto * 0.19, 2)
        brutto = round(netto + ust, 2)
        img = Image.new("RGB", (1240, 900), "white")
        d = ImageDraw.Draw(img)
        lines = [("Rechnung", big), (f"Rechnungsnummer: {nr}", small), (f"Rechnungsdatum: {datum}", small), ("Leistung: Beratung und Pflege", small), (f"Nettobetrag: {euro(netto)} EUR", small),
                 (f"Umsatzsteuer 19 %: {euro(ust)} EUR", small), (f"Gesamtbetrag brutto: {euro(brutto)} EUR", big), ("IBAN DE02 1203 0000 0000 2020 51", small)]
        y = 80
        for text, f in lines:
            d.text((90, y), text, fill="black", font=f)
            y += 90
        v = variants[i % len(variants)]
        if v == "rotated":
            img = img.rotate(rnd.uniform(-2.5, 2.5), expand=False, fillcolor="white")
        elif v == "noisy":
            px = img.load()
            for _ in range(14000):
                px[rnd.randrange(img.width), rnd.randrange(img.height)] = (rnd.randrange(256),) * 3
            img = img.filter(ImageFilter.GaussianBlur(0.8))
        elif v == "lowres":
            img = img.resize((620, 450)).filter(ImageFilter.GaussianBlur(0.5))
        elif v == "blur":
            img = img.filter(ImageFilter.GaussianBlur(2.2))
        elif v == "shadow":  # a dark gradient from the left edge, as from a folded sheet on a scanner
            shade = Image.new("L", img.size, 0)
            sd = ImageDraw.Draw(shade)
            for x in range(0, 620):
                sd.line([(x, 0), (x, img.height)], fill=int(150 * (1 - x / 620)))
            img = Image.composite(Image.new("RGB", img.size, (30, 30, 30)), img, shade)
        elif v == "lowcontrast":
            img = Image.blend(img, Image.new("RGB", img.size, (170, 170, 170)), 0.55)
        elif v == "stamp":  # a rubber stamp with a DIFFERENT date over the page: a distractor that must not be read as the invoice date
            stamp = Image.new("RGBA", img.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(stamp)
            sd.ellipse((700, 330, 1120, 520), outline=(190, 20, 20, 200), width=6)
            sd.text((745, 390), f"BEZAHLT {rnd.randint(1, 28):02d}.{rnd.randint(1, 12):02d}.2027", fill=(190, 20, 20, 210), font=small)
            img = Image.alpha_composite(img.convert("RGBA"), stamp.rotate(12, resample=Image.BICUBIC)).convert("RGB")
        elif v == "table":  # line items with their own dates and amounts around the totals
            dt = ImageDraw.Draw(img)
            for k in range(4):
                dt.text((640, 150 + k * 52), f"Pos {k + 1}  {rnd.randint(1, 28):02d}.{rnd.randint(1, 12):02d}.2026  {euro(rnd.uniform(10, 900))}", fill="black", font=small)
        elif v == "handwriting":  # a handwritten-looking note with another amount next to the total
            note = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(note).text((660, 560), f"ok, lt. Tel. {euro(brutto * 0.98)} zahlen", fill=(20, 40, 160, 230), font=note_font)
            img = Image.alpha_composite(img.convert("RGBA"), note.rotate(-4, resample=Image.BICUBIC)).convert("RGB")
        name = f"inv{i:02d}-{v}.png"
        img.save(dest / name)
        truth.append({"file": name, "variant": v, "rechnungsnummer": nr, "datum": datum, "brutto": euro(brutto)})
    (dest / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    return truth


def field_ok(answer: str, key: str, want: str) -> bool:
    text = answer.replace(" ", " ")
    if key == "brutto":
        found = re.findall(r"\d[\d.]*,\d{2}", text)
        return want in found
    return re.search(rf"(?<![\w-]){re.escape(want)}(?![\w-])", text) is not None


def amount_value_ok(answer: str, want: str) -> bool:
    """Looser second reading: the amount is right even if the thousands dot was left out (the strict figure stays the primary one)."""
    def val(t: str) -> str:
        return t.replace(".", "")
    return val(want) in {val(f) for f in re.findall(r"\d[\d.]*,\d{2}", answer)}


def run(cli: str, model: str, mmproj: str, images: str, out: str, threads: int, extra: list[str]) -> dict:
    d = Path(images)
    truth = json.loads((d / "truth.json").read_text(encoding="utf-8"))
    rows = []
    for t in truth:
        t0 = time.time()
        p = subprocess.run([cli, "-m", model, "--mmproj", mmproj, "--image", str(d / t["file"]), "-p", PROMPT, "-n", "160", "--temp", "0", "-t", str(threads), "-c", "4096", *extra],
                           capture_output=True, text=True, timeout=1800)
        wall = time.time() - t0
        ok = {k: field_ok(p.stdout, k, t[k]) for k in FIELDS}
        rows.append({"file": t["file"], "variant": t["variant"], "wall_s": round(wall, 1), "returncode": p.returncode, "fields_ok": ok, "brutto_value_ok": amount_value_ok(p.stdout, t["brutto"]), "answer": p.stdout.strip()[:300], "stderr_tail": p.stderr[-300:] if p.returncode else ""})
    total = sum(len(r["fields_ok"]) for r in rows)
    right = sum(sum(r["fields_ok"].values()) for r in rows)
    by_variant: dict[str, list[int]] = {}
    for r in rows:
        by_variant.setdefault(r["variant"], [0, 0])
        by_variant[r["variant"]][0] += sum(r["fields_ok"].values())
        by_variant[r["variant"]][1] += len(r["fields_ok"])
    res = {"images": len(rows), "fields_right": right, "fields_total": total, "field_accuracy": round(right / total, 4) if total else None,
           "all_three_right": sum(all(r["fields_ok"].values()) for r in rows),
           "all_three_right_amount_by_value": sum(r["fields_ok"]["rechnungsnummer"] and r["fields_ok"]["datum"] and r["brutto_value_ok"] for r in rows), "extra_args": extra, "by_variant": {k: f"{a}/{b}" for k, (a, b) in by_variant.items()},
           "wall_s_median": sorted(r["wall_s"] for r in rows)[len(rows) // 2] if rows else None, "peak_rss_mib_children": round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024),
           "failed_runs": sum(r["returncode"] != 0 for r in rows), "rows": rows}
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("make")
    a.add_argument("--out", required=True)
    a.add_argument("--n", type=int, default=12)
    a.add_argument("--seed", type=int, default=7)
    a.add_argument("--variants", default="", help="comma separated: clean,rotated,noisy,lowres,blur,shadow,stamp,lowcontrast,table,handwriting (default: the first four)")
    b = sub.add_parser("run")
    for k in ("--cli", "--model", "--mmproj", "--images", "--out"):
        b.add_argument(k, required=True)
    b.add_argument("--threads", type=int, default=4)
    ns, rest = p.parse_known_args(argv)
    if ns.cmd == "make":
        make(ns.out, ns.n, ns.seed, [v for v in ns.variants.split(",") if v] or None)
        print(json.dumps({"made": ns.n}))
    else:
        res = run(ns.cli, ns.model, ns.mmproj, ns.images, ns.out, ns.threads, rest)
        print(json.dumps({k: v for k, v in res.items() if k != "rows"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
