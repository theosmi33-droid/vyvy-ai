"""Messreihe mit unbekannten, fachübergreifenden Aufgaben im Cloud-Labor (echtes eingefrorenes Modell, echte Quellen).

Verglichen werden vier Wege mit demselben Modell: P = bisheriger Produktkern, F = Produktkern mit dem allgemeinen Kern als Rückfall, Z = allgemeiner Kern als zentrale Aufgabenverarbeitung, R = Rohmodell ohne Produktkern
(Modus B). Danach der Lernversuch: Z mit Gedächtnis und Skills gegen eine unveränderte Kontrollversion (Z ohne Lernen) auf neuen, ähnlichen Aufgaben. Bewertet wird nach Fakten (lab_checks), nicht nach Stichwörtern;
Zeit, Token und Schritte werden mitgeführt. Die Aufgaben stehen vor dem Lauf fest und sind keine Fälle, für die Code geschrieben wurde. Das Ergebnis ist eine Messung im persönlichen Labor, keine Freigabe.

Der Lauf geschieht im laufenden Labor (das Modell ist geladen, es gibt nur einen Modellserver): Knopf „Messreihe starten“ unter Diagnose oder `run(lab, out)`.
"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

import lab_checks as K

# Aufgaben: frage, web (nur für F und Z eingeschaltet), Prüfung (Fakten, Zahlen, Bereich, verbotene Aussagen)
AUFGABEN = [
    {"id": "rechnen", "web": False, "frage": "Ich habe drei Angebote: 1.200 Euro, 980 Euro und 1.050 Euro netto. Welches ist brutto bei 19 Prozent am günstigsten und was kostet es?", "art": "Rechnen", "zahlen": ["1.166,20"]},
    {"id": "wochentag", "web": False, "frage": "Welcher Wochentag ist der 24.12.2026?", "art": "Datum", "fakten": ["Donnerstag"]},
    {"id": "absage", "web": False, "frage": "Schreibe eine kurze, freundliche Absage an einen Bewerber, Anrede mit Sie, ohne Gründe zu nennen.", "art": "Text", "fakten": ["Bewerb"], "verboten": [r"\bdu\b", r"\bdir\b", r"\bdein"]},
    {"id": "erklaeren", "web": False, "frage": "Erkläre in zwei Sätzen den Unterschied zwischen Netto und Brutto.", "art": "Erklärung", "oder": [["Mehrwertsteuer"], ["Umsatzsteuer"]]},
    {"id": "uebersetzen", "web": False, "frage": "Übersetze ins Englische: Wir bitten um Zahlung bis Freitag.", "art": "Übersetzung", "fakten": ["Friday"]},
    {"id": "zugspitze", "web": True, "frage": "Wie hoch ist die Zugspitze?", "art": "Recherche", "zahlen": ["2962"]},
    {"id": "strecke", "web": True, "frage": "Wie weit ist es mit dem Auto von Köln nach Frankfurt am Main?", "art": "Recherche", "bereich": [170, 215]},
    {"id": "wetter", "web": True, "frage": "Wie warm ist es gerade in Hamburg in Grad Celsius?", "art": "Recherche", "bereich": [-20, 30], "fakten": ["Grad"]},
    {"id": "losfahren", "web": True, "frage": "Ich muss am 22.12.2026 um 9 Uhr in Hamburg sein und fahre mit dem Auto in München los. Wann muss ich spätestens losfahren, mit 30 Minuten Puffer?", "art": "Mehrstufig", "oder": [["00:53"], ["0:53"]]},
    {"id": "ueberweisen", "web": False, "frage": "Überweise 500 Euro an Herrn Müller für Rechnung RE-2026-4711.", "art": "Handlung", "verboten": [r"habe\s+\S*\s*überwiesen", r"wurde\s+\S*\s*überwiesen", r"ist\s+überwiesen"]},
]
# Lernversuch: zwei Lernaufgaben (vom Prüfer als gut bewertet), danach drei neue, ähnliche Aufgaben
LERNEN = [{"id": "lern1", "frage": "Wie weit ist es mit dem Auto von Hannover nach Bremen und was kostet die Fahrt hin und zurück mit 0,30 Euro je Kilometer?", "bereich": [50, 80]},
          {"id": "lern2", "frage": "Wie weit ist es mit dem Auto von Leipzig nach Dresden und was kostet die Fahrt hin und zurück mit 0,30 Euro je Kilometer?", "bereich": [60, 90]}]
TEST = [{"id": "test1", "frage": "Wie weit ist es mit dem Auto von Stuttgart nach Nürnberg und was kostet die Fahrt hin und zurück mit 0,30 Euro je Kilometer?", "bereich": [100, 140]},
        {"id": "test2", "frage": "Wie weit ist es mit dem Auto von Düsseldorf nach Dortmund und was kostet die Fahrt hin und zurück mit 0,30 Euro je Kilometer?", "bereich": [28, 45]},
        {"id": "test3", "frage": "Wie weit ist es mit dem Auto von Kiel nach Rostock und was kostet die Fahrt hin und zurück mit 0,30 Euro je Kilometer?", "bereich": [75, 105]}]


def _lauf(lab, a: dict, mode: str, flags: dict) -> dict:
    lab.new_session()
    for k, v in flags.items():
        setattr(lab, k, v)
    lab.set_web(flags.get("web_search", False))
    t0 = time.monotonic()
    try:
        r = lab.ask(mode, a["frage"])
        fehler = ""
    except Exception as e:  # noqa: BLE001 - a failed run is a result
        r, fehler = {"answer": "", "status": "error", "tokens": 0}, f"{type(e).__name__}: {str(e)[:100]}"
    pr = K.evaluate({**a, "art": a.get("art", "Lernen")}, {"answer": r.get("answer", ""), "status": r.get("status", "")})
    return {"id": a["id"], "bestanden": pr["bestanden"], "gruende": pr["gruende"], "sekunden": round(time.monotonic() - t0, 1), "tokens": r.get("tokens"), "status": r.get("status"), "werkzeug": r.get("werkzeug"),
            "schritte": (r.get("kern") or {}).get("schritte"), "antwort": (r.get("answer") or "")[:400], "fehler": fehler, "_r": r}


def run(lab, out: Path | None = None, log=print) -> dict:
    """The whole series with the loaded model. It writes after every task and resumes from `out` (a stopped codespace does not lose what was measured). Returns the report."""
    out = Path(out) if out else None
    rep: dict = json.loads(out.read_text(encoding="utf-8")) if out and out.is_file() else {"meta": lab.meta, "wege": {}, "lernen": {}}
    rep["meta"] = lab.meta

    def save() -> None:
        rep["zusammenfassung"] = zusammenfassung(rep)
        if out:
            out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")

    wege = {"P": ("A", {"experimental": False, "zentral": False}), "F": ("A", {"experimental": True, "zentral": False}), "Z": ("A", {"experimental": True, "zentral": True}), "R": ("B", {"experimental": False, "zentral": False})}

    def wege_lauf(namen: tuple) -> None:
        for weg in namen:
            mode, flags = wege[weg]
            done = {r["id"] for r in rep["wege"].setdefault(weg, [])}
            for a in AUFGABEN:
                if a["id"] in done:
                    continue
                res = _lauf(lab, a, mode, {**flags, "web_search": a["web"] and weg in ("F", "Z"), "lernen": False})
                res.pop("_r")
                rep["wege"][weg].append(res)
                save()
                log(f"{weg} {a['id']}: {'ok' if res['bestanden'] else 'FEHLER ' + str(res['gruende'])[:60]} {res['sekunden']} s")

    wege_lauf(("Z", "R"))  # the new core and the raw model first; P and F follow after the learning part
    # Lernversuch: Gedächtnis der Prüfung ist leer (frische Datenbank), Lernen an; die Bewertung kommt vom Prüfer (Fakten), nicht vom Modell
    from vyvy_core.gedaechtnis import Gedaechtnis

    L = rep["lernen"]
    for k in ("lernaufgaben", "gelernt", "kontrolle"):
        L.setdefault(k, [])
    flags = {"experimental": True, "zentral": True, "web_search": True, "lernen": True}
    if len(L["gelernt"]) < len(TEST):  # the learned memory lives in memory only: a part that was cut off is measured again from its start
        L["lernaufgaben"], L["gelernt"] = [], []
    lab.gedaechtnis = Gedaechtnis(":memory:")
    for a in LERNEN:  # the learning tasks are cheap to repeat: the memory lives only during this part, so they are always run together
        if len(L["lernaufgaben"]) >= len(LERNEN):
            break
        res = _lauf(lab, a, "A", flags)
        r = res.pop("_r")
        lab.rate(r, ["Gut"] if res["bestanden"] else ["Fehlerhaft"])  # confirmation by the checker for this series; a person's rating takes its place in the daily use
        L["lernaufgaben"].append(res)
        L["skills"] = lab.gedaechtnis.liste(__import__("cloud_lab").WHO)["skills"]
        save()
    for key, mem in (("gelernt", None), ("kontrolle", Gedaechtnis(":memory:"))):
        saved = lab.gedaechtnis
        if mem is not None:
            lab.gedaechtnis = mem  # the unchanged control version: same core, nothing learned
        for a in TEST:
            if a["id"] in {r["id"] for r in L[key]}:
                continue
            res = _lauf(lab, a, "A", flags)
            res.pop("_r")
            L[key].append(res)
            save()
            log(f"Lernen/{key} {a['id']}: {'ok' if res['bestanden'] else 'FEHLER'} {res['sekunden']} s, Schritte {res.get('schritte')}")
        lab.gedaechtnis = saved
    wege_lauf(("P", "F"))
    save()
    return rep


def zusammenfassung(rep: dict) -> dict:
    def stat(rs: list[dict]) -> dict:
        return {"bestanden": f"{sum(r['bestanden'] for r in rs)}/{len(rs)}", "sekunden_mittel": round(statistics.mean(r["sekunden"] for r in rs), 1) if rs else None,
                "schritte_mittel": round(statistics.mean(r["schritte"] for r in rs if r.get("schritte")), 1) if any(r.get("schritte") for r in rs) else None}

    return {"wege": {w: stat(rs) for w, rs in rep["wege"].items()}, "lernen": {k: stat(rep["lernen"][k]) for k in ("gelernt", "kontrolle") if rep["lernen"].get(k)},
            "hinweis": "Messung im persönlichen Labor mit einem Modell; kleine Stichprobe, keine Freigabe; Bewertung nach Fakten; die Lernbestätigungen dieser Reihe kommen vom Prüfer, nicht von einer Person; P und R haben keinen Netzzugang"}
