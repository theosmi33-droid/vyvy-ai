#!/usr/bin/env python3
"""German texts for calibration and evaluation of the Qwen4 reductions: introductions of German Wikipedia articles (CC BY-SA 4.0), office, law and everyday topics.

Calibration and evaluation use DIFFERENT articles. Qwen4 has most likely seen Wikipedia in training, so the numbers measure what a reduction destroys relative to
the original, not generalisation to unseen text. The output keeps title, revision id and URL of every article.

    python research/qwen4/fetch_german_texts.py --out texts.json
"""

from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request
from pathlib import Path

CALIBRATION = ["Kündigung (Arbeitsrecht)", "Mietvertrag", "Rechnung", "Umsatzsteuer (Deutschland)", "Datenschutz-Grundverordnung", "Buchführung", "Bürgerliches Gesetzbuch",
               "Handelsregister", "Arbeitszeugnis", "Kaufvertrag", "Gesellschaft mit beschränkter Haftung", "Urlaub (Arbeitsrecht)"]
EVALUATION = ["Elektronische Rechnung", "Bundesrepublik Deutschland", "Kündigungsfrist", "Betriebsrat", "Sozialversicherung (Deutschland)", "Photosynthese", "Rhein", "Fußball-Weltmeisterschaft 2014"]
QUANT_CALIBRATION = ["Geschäftsbrief", "Angebot (Wirtschaft)", "Mahnung", "Skonto", "Lieferschein", "Auftragsbestätigung", "Gewährleistung", "Handelsgesetzbuch", "Einkommensteuer (Deutschland)",
                     "Arbeitsvertrag", "Betriebsvereinbarung", "Datenschutz", "E-Mail", "Terminplanung", "Projektmanagement", "Buchhaltung", "Jahresabschluss", "Inventur", "Werkvertrag",
                     "Allgemeine Geschäftsbedingungen", "Verbraucherschutz", "Insolvenz", "Mehrwertsteuer", "Österreich", "Schweiz", "Wien", "Zürich", "Berlin", "Klimawandel", "Elektromobilität",
                     "Künstliche Intelligenz", "Tabellenkalkulation", "Textverarbeitung", "Digitalisierung", "Handwerk", "Bauwesen", "Maschinenbau", "Logistik", "Personalwesen", "Kundenservice"]
API = "https://de.wikipedia.org/w/api.php"


def article(title: str) -> dict | None:
    q = urllib.parse.urlencode({"action": "query", "prop": "extracts|revisions", "explaintext": 1, "rvprop": "ids", "titles": title, "format": "json", "redirects": 1})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "vyvy-ai-research/1.0 (https://github.com/theosmi33-droid/vyvy-ai)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        pages = json.loads(r.read())["query"]["pages"]
    page = next(iter(pages.values()))
    text = (page.get("extract") or "").strip()
    if len(text) < 800:
        return None
    return {"title": page["title"], "revid": page["revisions"][0]["revid"], "text": text[:6000], "url": "https://de.wikipedia.org/wiki/" + urllib.parse.quote(page["title"].replace(" ", "_"))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--quant-calibration", type=Path, help="also write a plain text file of the German calibration articles for the importance matrix (disjoint from the evaluation articles)")
    a = p.parse_args(argv)
    if a.quant_calibration:
        assert not set(QUANT_CALIBRATION) & set(EVALUATION), "calibration and evaluation articles must be disjoint"
        texts = [x["text"] for x in (article(t) for t in QUANT_CALIBRATION) if x]
        a.quant_calibration.write_text("\n\n".join(t[:6000] for t in texts), encoding="utf-8")
        print(json.dumps({"quant_calibration_articles": len(texts), "chars": sum(min(len(t), 6000) for t in texts)}))
    doc: dict = {"license": "CC BY-SA 4.0 (Wikipedia contributors)", "articles": {}, "calibration": [], "evaluation": []}
    for key, titles in (("calibration", CALIBRATION), ("evaluation", EVALUATION)):
        for t in titles:
            art = article(t)
            if art:
                doc["articles"][art["title"]] = {k: art[k] for k in ("revid", "url")}
                doc[key].append(art["text"])
    a.out.write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"calibration_articles": len(doc["calibration"]), "evaluation_articles": len(doc["evaluation"]),
                      "chars": [sum(map(len, doc["calibration"])), sum(map(len, doc["evaluation"]))]}))
    return 0 if doc["calibration"] and doc["evaluation"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
