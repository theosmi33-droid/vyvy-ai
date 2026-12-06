#!/usr/bin/env python3
"""Research dashboard: research/reports/DASHBOARD.html and DASHBOARD.md, built from the machine-readable files and nothing else.

    python tools/build_dashboard.py            # reads research/state.json, research/queue.json, research/results/*.json

Every number comes from a result file or the controller's state; a value that was not measured says "nicht gemessen". The page names no private holdout,
no credential and no unpublished data; model answers shown are answers to the synthetic preview questions (research/preview/questions_de.json).
It loads nothing from the network (no font, script or image from outside) and is a report, never a stop signal. The controller rebuilds it with every
state commit; a failure here is logged and never stops the controller.
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "research"
OUT_HTML = RESEARCH / "reports" / "DASHBOARD.html"
OUT_MD = RESEARCH / "reports" / "DASHBOARD.md"
NA = "nicht gemessen"

CSS = """
body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#fff;color:#1b1f23}
main{max-width:1100px;margin:0 auto;padding:24px 20px 64px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 8px;border-bottom:1px solid #c9ced4;padding-bottom:4px}
p.note{color:#4a525a;margin:4px 0 12px}
table{border-collapse:collapse;width:100%;margin:8px 0}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #e1e4e8;vertical-align:top}
th{background:#f1f3f5;font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}
.na{color:#6a737d}.ok{color:#146c2e}.bad{color:#a4262c}
code{background:#f1f3f5;padding:1px 4px;border-radius:3px}
blockquote{margin:4px 0;padding:4px 10px;border-left:3px solid #8a949e;background:#f7f8f9;white-space:pre-wrap}
"""


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def num(v, unit: str = "", digits: int = 1) -> str:
    if v is None:
        return NA
    return (f"{v:.{digits}f}".replace(".", ",") + unit) if isinstance(v, float) else f"{v}{unit}"


def pct(v) -> str:
    return NA if v is None else f"{100 * v:.1f}".replace(".", ",") + " %"


def load_results(folder: Path) -> list[dict]:
    out = []
    for p in sorted(folder.glob("EXP-*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("label"):
            d["_file"] = p.name
            out.append(d)
    return out


def measured(results: list[dict]) -> list[dict]:
    rows = []
    for r in results:
        d = r.get("decision") or {}
        if not d.get("measured"):
            continue
        speed = ((r.get("speed") or {}).get("median") or {})
        rows.append({"label": r["label"], "accuracy": d.get("accuracy"), "n": d.get("n"), "mb": r.get("size_mb"), "peak": d.get("peak_gb"),
                     "tps": speed.get("generation_tokens_per_s"), "sha": r.get("data_sha256"), "at": r.get("measured_at"), "run": r.get("workflow_run"),
                     "runtime": (r.get("machine") or {}).get("runtime_track") or "pinned"})
    return rows


def own_models(results: list[dict]) -> list[dict]:
    rows = []
    for r in results:
        g = r.get("gpu_run")
        if g:
            rows.append({"label": r["label"], "task": r.get("task"), "base": g.get("base"), "variant": g.get("variant"), "dev": g.get("dev_accuracy"),
                         "base_dev": g.get("base_dev_accuracy"), "n": g.get("dev_n"), "val": g.get("val_accuracy"), "params": g.get("parameters"),
                         "routing": g.get("routing"), "minutes": g.get("wall_minutes"), "run": r.get("workflow_run")})
    return sorted(rows, key=lambda x: x["label"])


def latest(results: list[dict], key: str) -> list[dict]:
    seen: dict[str, dict] = {}
    for r in sorted((r for r in results if r.get(key)), key=lambda r: r.get("measured_at") or ""):
        seen[r["label"]] = r
    return list(seen.values())


def table(head: list[str], rows: list[list[str]], numeric: set[int] | None = None) -> str:
    numeric = numeric or set()
    body = "".join("<tr>" + "".join(f'<td class="{"n" if i in numeric else ""}">{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return "<table><thead><tr>" + "".join(f"<th>{esc(h)}</th>" for h in head) + f"</tr></thead><tbody>{body}</tbody></table>" if rows else f'<p class="na">{NA}: noch keine Zeile.</p>'


def na_or(v: str) -> str:
    return f'<span class="na">{esc(v)}</span>' if v == NA else esc(v)


def load_classes() -> dict:
    try:
        return json.loads((RESEARCH / "product_classes.json").read_text(encoding="utf-8")).get("classes", {})
    except (OSError, ValueError):
        return {}


def class_labels(queue: dict) -> dict[str, str]:
    """Result label -> product class, from the queue (a lane 2 has its own label and class)."""
    out = {}
    for t in queue.get("tasks", []):
        p = t.get("params") or {}
        if p.get("product_class"):
            out[p["label"]] = p["product_class"]
        l2 = p.get("lane2") or {}
        if l2.get("product_class") and l2.get("label"):
            out[l2["label"]] = l2["product_class"]
    return out


def classes_section(queue: dict, results: list[dict], state: dict | None = None) -> tuple[str, str, str]:
    classes, label_class = load_classes(), class_labels(queue)
    champions = (state or {}).get("champions") or {}
    rows = []
    for key, c in classes.items():
        own = [m for m in own_models(results) if label_class.get(m["label"]) == key]
        best = max((m for m in own if m["dev"] is not None), key=lambda m: m["dev"], default=None)
        rows.append([esc(c["title"]), esc(f"{c['ram_budget_gb']} GB ({c['target_hardware']})"), esc(f"{c['weights_gb'][0]} bis {c['weights_gb'][1]} GB"),
                     esc(f"über {c['tokens_per_second_goal']} (Ziel, nicht gemessen)"), esc(", ".join(c["competitors"][:3])),
                     esc(", ".join(m["label"] for m in own)) if own else "noch kein eigenes Modell trainiert",
                     f"{esc(best['label'])}: {pct(best['dev'])}" if best else NA,
                     (f"{esc(champions[key]['label'])}: {pct(champions[key]['accuracy'])} (n={esc(champions[key]['n'])})" if champions.get(key) else NA)])
    return ("Die zwei Produktklassen", "Aus research/product_classes.json: Ziele und Suchräume, keine Messungen. Der beste eigene Wert ist die Entwicklungsmenge im Benchmark-Entscheid, getrennt je Klasse.",
            table(["Klasse", "RAM-Budget des KI-Systems", "Gewichte (Ziel)", "Tokens/s", "Wettbewerber (Auswahl)", "Eigene Läufe", "Bester Trainingswert", "Champion (gemessen, GGUF)"], rows))


def sections(state: dict, queue: dict, results: list[dict]) -> list[tuple[str, str, str]]:
    """(title, note, html table or text) in the order of the page."""
    out: list[tuple[str, str, str]] = []
    if load_classes():
        out.append(classes_section(queue, results, state))
    champ = state.get("champion")
    out.append(("Research-Champion", "Bester Wert auf der Entwicklungsmenge. Kein Produkt-Release; gemessen auf einem Cloud-Runner, nicht auf einem Büro-Mini-PC.",
                table(["Modell", "Treffer", "Fragen", "Datei (MB)", "Spitzen-RAM (GB)", "Lauf"],
                      [[esc(champ["label"]), pct(champ["accuracy"]), esc(champ["n"]), na_or(num(champ.get("size_mb"))), na_or(num(champ.get("peak_gb"), digits=2)), esc(champ.get("run"))]] if champ else [],
                      {1, 2, 3, 4})))
    rows = sorted(measured(results), key=lambda r: (str(r["sha"]), -(r["accuracy"] or 0)))
    out.append(("Vergleich aller gemessenen Modelle",
                "Gruppiert nach Version der Entwicklungsmenge (Prüfsumme in der ersten Spalte): Werte verschiedener Versionen werden nie in eine Rangliste gestellt. Geschwindigkeit: Tokens je Sekunde beim Erzeugen auf dem Runner.",
                table(["Menge", "Modell", "Treffer", "Fragen", "Datei (MB)", "Spitzen-RAM (GB)", "Tokens/s", "Laufzeit"],
                      [[f"<code>{esc((r['sha'] or '')[:8])}</code>", esc(r["label"]), pct(r["accuracy"]), esc(r["n"]), na_or(num(r["mb"])), na_or(num(r["peak"], digits=2)),
                        na_or(num(r["tps"])), esc(r["runtime"])] for r in rows], {2, 3, 4, 5, 6})))
    qa = []
    for r in sorted(latest(results, "office_qa"), key=lambda r: -(r["office_qa"].get("strict_share") or 0)):
        o = r["office_qa"]
        qa.append([esc(r["label"]), pct(o.get("strict_share")), pct(o.get("lenient_share")), esc(o.get("questions")), na_or(num(o.get("generation_tokens_per_s")))])
    out.append(("Deutsche Dokumentfragen (freie Antworten)",
                "Fragen zu ausgedachten Rechnungen mit festgelegter Antwort (research/office_qa.py). Streng: der erste genannte Wert stimmt. Locker: der Wert kommt in der Antwort vor. Ohne Beurteilungsmodell.",
                table(["Modell", "Streng", "Locker", "Fragen", "Tokens/s"], qa, {1, 2, 3, 4})))
    rel = []
    try:
        sys.path.insert(0, str(ROOT / "research"))
        import reliability

        rows_ = sorted(reliability.table(reliability.load_predictions(RESEARCH / "predictions")), key=lambda r: (str(r["sha"]), r["error_rate_among_answered"] if r["error_rate_among_answered"] is not None else 1))
        for r in rows_:
            rel.append([f"<code>{esc((r['sha'] or '')[:8])}</code>", esc(r["label"]), esc(r["n"]), esc(r["correct"]), esc(r["wrong_answer"]), esc(r["missed_refusal"]), esc(r["justified_refusal"]),
                        esc(r["unjustified_refusal"]), pct(r["error_rate_among_answered"]), pct(r["error_upper_95"]),
                        "nicht gespeichert" if r.get("ece") is None else pct(r["ece"]), "nicht gespeichert" if r.get("coverage_at_5pct_error") is None else pct(r["coverage_at_5pct_error"])])
    except Exception as exc:  # noqa: BLE001  (a report never stops the controller)
        rel = [[esc(f"nicht erzeugt: {type(exc).__name__}"), "", "", "", "", "", "", "", "", "", "", ""]]
    out.append(("Zuverlässigkeit der Entscheidung: Fehler, Verweigerungen, Reichweite des Belegs", "Je Frage ein Ausgang. Falsch beantwortet und erfundene Antwort (kein Aufgabenfall erkannt) zählen als Fehler unter den beantworteten; unberechtigte Verweigerungen sind Aufgaben, die nicht erledigt wurden. Die obere Grenze ist das einseitige exakte 95-%-Konfidenzintervall der Fehlerrate unter den beantworteten Fragen, für die Aufgabenverteilung dieser Menge und unter Unabhängigkeit; sie belegt keine Fehlerfreiheit. Kalibrierungsfehler (ECE) und Abdeckung bei höchstens 5 % Fehlern stehen nur dort, wo der Lauf das Vertrauen des Modells je Frage gespeichert hat (seit 06.12.2026); ältere Läufe zeigen „nicht gespeichert“, nie einen erfundenen Wert.",
                table(["Menge", "Modell", "Fragen", "Richtig", "Falsch", "Erfunden", "Berechtigt verweigert", "Unberechtigt verweigert", "Fehlerrate (beantwortet)", "Obere Grenze 95 %", "Kalibrierungsfehler", "Abdeckung bei ≤ 5 % Fehler"], rel, {2, 3, 4, 5, 6, 7, 8, 9, 10, 11})))
    voc = []
    for r in latest(results, "vocab_prune"):
        v = r["vocab_prune"]
        base = (v.get("full") or {}).get("tokens_per_100_chars")
        voc.append([esc(r["label"]), "voll", esc(v.get("vocab_size_config")), na_or(num(base, digits=2)), "0,0 %", "0,0 %", "0"])
        for c in v.get("cutoffs") or []:
            voc.append([esc(r["label"]), esc(f"{c['target'] // 1000}K"), esc(c.get("kept")), na_or(num(c.get("tokens_per_100_chars"), digits=2)), esc(f"{c.get('tokens_per_100_chars_change_percent', 0):+.1f} %".replace(".", ",")),
                        esc(f"{100 * c.get('corpus_tokens_split_share', 0):.2f} %".replace(".", ",")), esc(f"{c.get('saved_mb_at_4bit')} MB (4 Bit)".replace(".", ","))])
    out.append(("Vokabular-Beschneidung (VQ4-001)", "Aus dem echten Qwen-Tokenizer gebaute, beschnittene Tokenizer, dieselben synthetischen deutschen Texte neu kodiert. Kosten = mehr Tokens je 100 Zeichen. Kleiner, synthetischer Text: Ergebnis zur Methode und Größenordnung, nicht die endgültige Auswahl.",
                table(["Lauf", "Größe", "Behalten", "Tokens/100 Zeichen", "Änderung", "Aufgeteilte Tokens", "Gespart (Einbettung, Ausgabe)"], voc, {2, 3})))
    spec = []
    for r in latest(results, "spec_decode"):
        for name, c in (r["spec_decode"].get("configs") or {}).items():
            spec.append([esc(r["label"]), esc(name), na_or(num(c.get("overall_tokens_per_s"))), na_or(num(c.get("decode_tokens_per_s"))), na_or(num(c.get("ttft_ms_median"), digits=0)),
                         na_or(num(c.get("speedup_over_plain"), digits=2)), na_or(pct(c.get("identical_share")) if c.get("identical_share") is not None else NA)])
    out.append(("Spekulatives Dekodieren auf der CPU (VQ4-004)", "Antworten auf deutsche Rechnungsfragen mit n-Gramm-Entwürfen aus dem Prompt gegen reines Greedy. Gleiche Antworten sind Voraussetzung: der Anteil identischer Antworten steht dabei. Cloud-Runner, kein Büro-PC; akzeptierte Tokens je Schritt werden nicht ausgewiesen.",
                table(["Modell", "Verfahren", "Tokens/s gesamt", "Tokens/s nach erstem Token", "Erstes Token (ms)", "Faktor gegen plain", "Identisch zu plain"], spec, {2, 3, 4, 5, 6})))
    acc = []
    for r in latest(results, "gpu_run"):
        a = (r["gpu_run"] or {}).get("accounting")
        if a:
            gb = lambda v: na_or(num(round(v / 1e9, 2), digits=2) if v else NA)  # noqa: E731
            acc.append([esc(r["label"]), esc(a.get("architecture_class", "")[:60]), gb(a.get("dense_base_parameters")), gb(a.get("stored_parameters")), gb(a.get("trainable_parameters")),
                        gb(a.get("active_parameters_per_token")), na_or(num(a.get("active_over_dense_base"), digits=3))])
    out.append(("Parameter: gespeichert, trainierbar, aktiv je Token", "Nach Formel aus der Modellkonfiguration (Milliarden). Trainierbar ist nicht aktiv: bei Klasse A wird die dichte Basis für jedes Token vollständig gerechnet, aktiv ist also nie weniger als die Basis. Operatorzahl und Speicherbandbreite sind damit nicht gemessen.",
                table(["Lauf", "Architekturklasse", "Dichte Basis", "Gespeichert", "Trainierbar", "Aktiv je Token", "Aktiv/Basis"], acc, {2, 3, 4, 5, 6})))
    smoke = []
    for r in latest(results, "gpu_run"):
        g = r["gpu_run"]
        sm = g.get("smoke")
        if not sm:
            continue
        cal = sm.get("calibration") or {}
        ok = "bestanden" if sm.get("passed") else f'<span class="bad">nicht bestanden: {esc(sm.get("error") or [k for k, v in (sm.get("checks") or {}).items() if not v])}</span>'
        smoke.append([esc(r["label"]), ok if sm.get("skipped") is None else "übersprungen (CPU)", na_or(num(cal.get("estimate_gb"), digits=2)), na_or(num(sm.get("peak_reserved_gb"), digits=2)),
                      na_or(num(cal.get("ratio_estimate_over_measured"), digits=2)), esc(sm.get("visible_gpus")), na_or(num((g.get("preview") or {}).get("median_free_tokens_per_second")))])
    out.append(("GPU-Smoke-Test und VRAM-Kalibrierung", "Echte Schritte auf der Trainings-GPU vor dem Training (Geräte, Datentypen, Gradienten, Basis unverändert, Prüfpunkt) und der gemessene Speicherspitzenwert neben der Schätzung. Verhältnis unter 1: die Schätzung war zu niedrig. Letzte Spalte: Tokens/s der freien Antworten auf der Trainings-GPU (keine CPU- und keine Büro-PC-Zahl).",
                table(["Lauf", "Ergebnis", "Schätzung (GB)", "Gemessen reserviert (GB)", "Schätzung/Messung", "Sichtbare GPUs", "Tokens/s Vorschau (GPU)"], smoke, {2, 3, 4, 5, 6})))
    mine = own_models(results)
    out.append(("Eigene trainierte Vyvy-Modelle (Kaggle-Läufe)",
                "Entwicklungsmenge als Entscheidung wie im Benchmark, das unveränderte Basismodell auf denselben Fragen daneben. Nicht zum Auswählen benutzt.",
                table(["Lauf", "Aufgabe", "Basis", "Art", "Trainiert", "Basis allein", "Fragen", "Minuten"],
                      [[esc(m["label"]), esc(m["task"]), esc(m["base"]), esc(m["variant"]), pct(m["dev"]), pct(m["base_dev"]), na_or(num(m["n"])), na_or(num(m["minutes"]))] for m in mine],
                      {4, 5, 6, 7})))
    tele = []
    for r in latest(results, "gpu_run"):
        g = r["gpu_run"]
        t = g.get("telemetry")
        rate = None
        if g.get("train_sentences") and g.get("epochs") and g.get("wall_minutes"):
            rate = round(g["train_sentences"] * float(g["epochs"]) / g["wall_minutes"], 1)
        if not t:
            tele.append([esc(r["label"]), NA, NA, NA, NA, na_or(num(g.get("wall_minutes"))), na_or(num(rate))])
            continue
        gpus = t.get("per_gpu") or {}
        util = ", ".join(f"GPU {i}: {num((v.get('util_gpu') or {}).get('mean'))} %" for i, v in gpus.items()) or NA
        idle = ", ".join(f"{(v.get('idle_share') or 0):.0%}" for v in gpus.values()) or NA
        mem = ", ".join(f"{num((v.get('memory_used_mb') or {}).get('max'), digits=0)} MB" for v in gpus.values()) or NA
        tele.append([esc(r["label"]), esc(t.get("devices_listed")), esc(util), esc(idle), esc(mem), na_or(num(g.get("wall_minutes"))), na_or(num(rate))])
    out.append(("GPU-Auslastung der Trainingsläufe", "Aus nvidia-smi alle 5 Sekunden im Kernel gemessen (training/telemetry.py). Auslastung = Anteil der Messfenster mit laufendem Kernel, nicht Anteil der Höchstleistung. Ohne Telemetrie: nicht gemessen. Sätze je Minute = Trainingssätze mal Epochen durch Laufzeit.",
                table(["Lauf", "GPUs gelistet", "Auslastung (Mittel)", "Leerlauf", "Höchster Speicher", "Minuten", "Sätze/Minute"], tele, {1, 5, 6})))
    experts = []
    for m in mine:
        for layer, v in sorted((m.get("routing") or {}).items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
            experts.append([esc(m["label"]), esc(layer), esc(", ".join(f"{s:.0%}" for s in v.get("share", []))), esc(v.get("dead_experts")), na_or(num(v.get("entropy_ratio"), digits=2))])
    out.append(("Expertenauslastung", "Anteil der Tokens je Experte und Schicht; „tote“ Experten haben unter 1 %. Entropie 1,00 heißt gleichmäßig.",
                table(["Lauf", "Schicht", "Anteil je Experte", "Tote Experten", "Entropie"], experts, {1, 3, 4})))
    abl = []
    for r in latest(results, "ablation"):
        a = r["ablation"]
        if a.get("stage") not in (None, "done"):
            abl.append([esc(r["label"]), "-", f'<span class="bad">Schritt {esc(a.get("stage"))}: {esc(a.get("reason"))}</span>', NA, NA])
        for name, v in (a.get("variants") or {}).items():
            lo, hi = (v.get("interval_95") or [None, None])
            abl.append([esc(r["label"]), esc(name), pct(v.get("accuracy")), esc(v.get("n")), na_or(f"{pct(lo)} bis {pct(hi)}" if lo is not None else NA)])
    out.append(("Routing-Ablation der eigenen MicroMoE", "Dieselben Fragen, dieselben Gewichte, anderes Routing; ohne MoE = unverändertes Basismodell. Liegt der gelernte Wert im Intervall einer Variante, ist der Unterschied bei so wenigen Fragen nicht belegt.",
                table(["Lauf", "Variante", "Treffer", "Fragen", "95-%-Intervall"], abl, {2, 3})))
    exports = []
    for r in latest(results, "model_export"):
        e = r["model_export"]
        for q in e.get("quantised") or []:
            exports.append([esc(r["label"]), esc(q.get("type")), "ja" if q.get("ok") else f'<span class="bad">nein: {esc(q.get("reason"))}</span>', na_or(num(round(q["bytes"] / 2**20, 1)) if q.get("bytes") else NA)])
        if e.get("stage") != "done":
            exports.append([esc(r["label"]), "-", f'<span class="bad">Schritt {esc(e.get("stage"))}: {esc(e.get("reason"))}</span>', NA])
    out.append(("Export und Quantisierung", "Jede Zeile ein Versuch des Quantisierers; eine abgelehnte Art steht mit ihrem Grund da.", table(["Lauf", "Art", "Ergebnis", "Größe (MB)"], exports, {3})))
    answers = []
    for r in latest(results, "model_import"):
        mi = r["model_import"]
        for a in (mi.get("answers") or [])[:5]:
            free = (a.get("free_answer") or {}).get("text")
            answers.append([esc(r["label"]), esc(a.get("text")), esc(a.get("decision")), f"<blockquote>{esc(free) if free else NA}</blockquote>"])
        if mi.get("inference_error"):
            answers.append([esc(r["label"]), "-", "-", f'<span class="bad">{esc(mi["inference_error"])}</span>'])
    out.append(("Letzte Modellantworten auf die ausgedachten Fragen", "Wörtlich aus dem Lauf; Fragen aus research/preview/questions_de.json (keine Kundendaten).",
                table(["Modell", "Frage", "Entscheidung", "Freie Antwort"], answers)))
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        import idle_audit

        a = idle_audit.audit(state, queue)
        q = a["quota"]
        res_rows = [[esc(r["resource"]), f'<span class="{"bad" if r["state"].startswith(("STALE", "UNKNOWN")) else ""}">{esc(r["state"])}</span>', esc(r["why"]), esc(r.get("checked") or NA),
                     na_or(num(r.get("free_min"), digits=0))] for r in a["resources"]]
        wait_rows = [[esc(x["task"]), esc(x["lane"]), esc(x["state"]), esc(x["reason"]), esc(x["attempts"])] for lane in ("gpu", "tpu", "cpu") for x in a["waiting"][lane]["rows"]]
        cl = a.get("cloud") or {}
        kg, gh_, co = cl.get("kaggle") or {}, cl.get("github") or {}, cl.get("colab") or {}

        def age(block: dict) -> str:
            m = idle_audit.minutes_since(block.get("checked_at"), idle_audit.parse(a["now"]))
            return NA if m is None else (f"{m:.0f} min" + (" (veraltet)" if m > idle_audit.HEARTBEAT_STALE_MIN else ""))

        qk = (kg.get("quota") or {})
        gpu_q, tpu_q = qk.get("gpu"), qk.get("tpu")
        cloud_rows = [["Kaggle", esc(kg.get("state", "UNKNOWN")), esc(f"laufen {len(kg.get('running') or [])}, wartend {len(kg.get('queued') or [])}" if kg.get("state") == "READ" else (kg.get("error") or NA)), age(kg)],
                      ["Kaggle GPU-Kontingent", "READ" if gpu_q else "UNKNOWN", esc(f"{gpu_q['used_min']:.0f} von {gpu_q['total_min']:.0f} min verbraucht" if gpu_q else NA), age(kg)],
                      ["Kaggle TPU-Kontingent", "READ" if tpu_q else "UNKNOWN", esc(f"{tpu_q['used_min']:.0f} von {tpu_q['total_min']:.0f} min verbraucht" if tpu_q else "nicht gemeldet"), age(kg)],
                      ["Kaggle Sitzungsgrenze", "bestätigt" if kg.get("session_limit_confirmed") else "nicht bestätigt", esc(f"Planwert {kg.get('session_limit_plan', NA)}, höchstens gleichzeitig laufend gesehen: {kg.get('observed_running_max', NA)}"), age(kg)],
                      ["GitHub Actions", esc(gh_.get("state", "UNKNOWN")), esc(", ".join(f"{k} {v}" for k, v in sorted((gh_.get("active_by_workflow") or {}).items())) or (gh_.get("error") or "nichts aktiv")), age(gh_)],
                      ["Colab", esc(co.get("state", "UNKNOWN")), esc(co.get("why") or NA), age(co)]]
        idle_html = (table(["Anbieter", "Zustand", "Wert", "Zuletzt gelesen"], cloud_rows)
                     + table(["Ressource", "Zustand", "Grund", "Zuletzt gelesen", "Freie Minuten"], res_rows, {4})
                     + table(["Aufgabe", "Bahn", "Zustand", "Grund", "Versuche"], wait_rows, {4})
                     + table(["Messwert", "Wert"], [["Alter des letzten Heartbeats (min)", na_or(num(a["heartbeat_age_min"]))], ["Nächste Aufgabe laut Controller", esc(a["next_task"] or "keine")],
                                                   ["GPU-Minuten dieser Woche verbraucht", na_or(num(q.get("used"), digits=0))], ["GPU-Woche gesamt", na_or(num(q.get("total"), digits=0))],
                                                   ["Wochenerneuerung", esc(q.get("refresh") or NA)], ["Produktive GPU-Minuten", NA], ["Verlorene GPU-Minuten", NA], ["Vermeidbare Leerlaufminuten", NA]], {1}))
        out.append(("Leerlaufkontrolle", f"Stand {a['now']}, Heartbeat {a['heartbeat_state']}. Gelesen aus dem Zustand des Controllers, nicht aus Kaggle selbst: ein Wert ohne Quelle bleibt „{NA}“. "
                    "Die Aufteilung in produktive und verlorene GPU-Minuten wird nicht geführt, weil der Zustand keine Minuten je Lauf hält.", idle_html))
    except Exception as exc:  # noqa: BLE001  (a report never stops the controller)
        out.append(("Leerlaufkontrolle", f"nicht erzeugt: {type(exc).__name__}: {exc}", ""))
    counts: dict[str, int] = {}
    for t in queue.get("tasks", []):
        s = (state.get("tasks", {}).get(t["id"]) or {}).get("status", "pending")
        counts[s] = counts.get(s, 0) + 1
    gpu = state.get("gpu") or {}
    act = state.get("active")
    blockers = {tid: why for tid, why in (state.get("tasks_blocked") or {}).items()}
    out.append(("Controller", f"Letzter Heartbeat: {state.get('last_heartbeat') or NA}. Aktiv: {act['task'] if act else 'keine Aufgabe'}. Nächste: {state.get('next_task') or 'keine'}.",
                table(["Aufgaben", "Zahl"], [[esc(k), esc(v)] for k, v in sorted(counts.items())], {1})
                + table(["GPU-Woche", "Minuten"], [["gesamt", na_or(num(gpu.get("total")))], ["verbraucht", na_or(num(gpu.get("used")))], ["Erneuerung", esc(gpu.get("refresh") or NA)]], {1})))
    out.append(("Blocker und Sperren", "Wartet oder gesperrt; der Grund steht an der Aufgabe.", table(["Aufgabe", "Grund"], [[esc(k), esc(v)] for k, v in sorted(blockers.items())])))
    return out


def build(state: dict, queue: dict, results: list[dict], now: str | None = None) -> tuple[str, str]:
    secs = sections(state, queue, results)
    body = "".join(f"<h2>{esc(t)}</h2><p class=\"note\">{esc(n)}</p>{h}" for t, n, h in secs)
    head = (f"<h1>Vyvy Forschungsbericht</h1><p class=\"note\">Erzeugt aus <code>research/state.json</code>, <code>research/queue.json</code> und <code>research/results</code>"
            f"{' am ' + esc(now) if now else ''}. Werte ohne Messung stehen als „{NA}“. Cloud-Werte sind keine Werte eines Büro-Mini-PCs. Kein Produkt-Release.</p>")
    page = (f'<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>Vyvy Forschungsbericht</title><style>{CSS}</style></head><body><main>{head}{body}</main></body></html>")
    md = ["# Vyvy Forschungsbericht", "", f"Erzeugt aus den maschinenlesbaren Ergebnissen. Werte ohne Messung: „{NA}“. Kein Produkt-Release.", ""]
    for t, n, _h in secs:
        md += [f"## {t}", "", n, ""]
    md += ["Die Tabellen stehen in `DASHBOARD.html`; hier nur die Gliederung, damit der Bericht ohne Browser lesbar bleibt.", ""]
    return page, "\n".join(md)


def write(now: str | None = None, research: Path = RESEARCH) -> None:
    state = json.loads((research / "state.json").read_text(encoding="utf-8"))
    queue = json.loads((research / "queue.json").read_text(encoding="utf-8"))
    page, md = build(state, queue, load_results(research / "results"), now)
    (research / "reports").mkdir(exist_ok=True)
    (research / "reports" / "DASHBOARD.html").write_text(page, encoding="utf-8")
    (research / "reports" / "DASHBOARD.md").write_text(md, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    write()
    print(OUT_HTML)
    return 0


if __name__ == "__main__":
    sys.exit(main())
