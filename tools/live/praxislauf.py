"""Vyvy wie auf einem 8-GB-Büro-PC: Modellserver und Dienst mit Ordnersuche und Aktionsvertrag, bedient über HTTP wie von der Seite, mit erfundenen Unterlagen eines kleinen Betriebs.

    python tools/live/praxislauf.py baue --satz entwicklung --out DIR                      nur die Unterlagen schreiben
    python tools/live/praxislauf.py lauf --satz entwicklung --modell F.gguf --out aus/p.json   nur in einer begrenzten cgroup (.github/workflows/last-und-browser.yml, Umfang praxislauf)

Sätze: tests/daten/praxis_<satz>.json. „entwicklung“ darf zum Feinjustieren gelesen werden, „kontrolle“ prüft danach einmal nach, „gegen“ und „welle“ prüfen nur Vorschläge und Hauptfeld, je einmal ohne Nachbessern; danach sind sie nur noch Regressionssätze („gegen“ seit dem Stand nach 64cdad2d).
„massstab“: nur freie Büroaufgaben mit gerechnetem Soll; jede Antwort steht vollständig im Ergebnis und wird dort von Hand gegen das Soll gelesen. „kalender“: dasselbe für Feiertage und Zeiträume; der Ablauf misst daneben den Stand 5de67816 ohne die Kalenderstufen.
„entwuerfe“ und „entwuerfe2“: Schreibbitten ohne Datei, Dienst wie im Windows-Paket mit --dateien-woertlich; jeder Text steht vollständig im Ergebnis, mit der Angabe, ob er als Entwurf gekennzeichnet war. „entwuerfe2“ und „entwuerfe3“ prüfen je einmal nach, was nach dem Satz davor geändert wurde.
Mit --code bedient derselbe Lauf den Dienst eines anderen Standes (Vorher-Werte am selben Satz).
Eine Fundstellenfrage gilt als richtig, wenn alle nötigen Zeichenfolgen in den gezeigten Zeilen der richtigen Datei stehen; eine Frage ohne Antwort in den Unterlagen, wenn nichts gezeigt wird.
Danach wird mit demselben Index ohne Modell nachgesehen, woran eine verfehlte Frage lag: Zeile nicht im Index (Lesen, Sperre), nicht unter den Stellen für das Modell (Suche) oder dort und nicht gewählt (Modell).
Vorschläge und freie Aufgaben werden nur aufgezeichnet; beurteilt werden sie von Hand. Selbst erzeugte Sätze sind kein Nachweis durch den Auditor."""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

SAETZE = ("entwicklung", "kontrolle", "gegen", "welle", "massstab", "kalender", "entwuerfe", "entwuerfe2", "entwuerfe3")
PORT_DIENST = 8000
FRIST_S = 600  # core/live_start.json


def satz(name: str) -> dict:
    return json.loads((ROOT / "tests" / "daten" / f"praxis_{name}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Unterlagen
def _docx(d: dict) -> bytes:
    from docx import Document

    w = Document()
    for z in d.get("zeilen", []):
        w.add_paragraph(z)
    if t := d.get("tabelle"):
        tab = w.add_table(rows=0, cols=len(t["kopf"]))
        tab.style = "Table Grid"
        for reihe in [t["kopf"], *t["zeilen"]]:
            for zelle, wert in zip(tab.add_row().cells, reihe):
                zelle.text = str(wert)
    b = io.BytesIO()
    w.save(b)
    return b.getvalue()


def _xlsx(d: dict) -> bytes:
    from openpyxl import Workbook

    w = Workbook()
    for z in d.get("zeilen", []):
        w.active.append([z])
    if t := d.get("tabelle"):
        for reihe in [t["kopf"], *t["zeilen"]]:
            w.active.append([str(x) for x in reihe])
    b = io.BytesIO()
    w.save(b)
    return b.getvalue()


def _pdf(d: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    breite, hoehe = A4
    y = hoehe - 60
    c.setFont("Helvetica", 10)
    for z in d.get("zeilen", []):
        if y < 60:
            c.showPage()
            c.setFont("Helvetica", 10)
            y = hoehe - 60
        c.drawString(60, y, z)
        y -= 14
    if t := d.get("tabelle"):
        tab = Table([t["kopf"], *[[str(x) for x in r] for r in t["zeilen"]]])
        tab.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
        _, h = tab.wrapOn(c, breite - 120, y)
        if y - h - 10 < 40:
            c.showPage()
            y = hoehe - 60
        tab.drawOn(c, 60, y - h - 10)
    c.save()
    return b.getvalue()


def _scan(d: dict, r: random.Random) -> bytes:
    """Alle Seiten als leicht schiefes Graustufenbild ohne Textschicht."""
    import pypdfium2 as pdfium
    from PIL import Image

    quelle = pdfium.PdfDocument(_pdf(d))
    schief = r.uniform(-0.6, 0.6)
    bilder = [seite.render(scale=200 / 72, grayscale=True).to_pil().rotate(schief, resample=Image.BICUBIC, fillcolor=255) for seite in quelle]
    quelle.close()
    b = io.BytesIO()
    bilder[0].save(b, "PDF", resolution=200.0, save_all=True, append_images=bilder[1:])
    return b.getvalue()


def schreibe(doc: dict, ziel: Path) -> dict[str, str]:
    """Zurück: Pfad im Satz → Pfad im Ordner mit Endung."""
    r, namen = random.Random(5), {}
    for d in doc["dokumente"]:
        art = d["format"]
        namen[d["pfad"]] = f"{d['pfad']}.{'pdf' if art == 'scan' else art}"
        pfad = ziel / namen[d["pfad"]]
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(_scan(d, r) if art == "scan" else {"docx": _docx, "xlsx": _xlsx, "pdf": _pdf}[art](d))
    return namen


# ---------------------------------------------------------------- Bewerten
_KOPF = re.compile(r"^(.*?), (?:Seite \d+, Zeile \d+|Blatt „.*“, Zeile \d+|(?:Absatz|Tabellenzeile|Zeile) \d+):$")


def gezeigt(text: str) -> list[dict]:
    """Die wörtlichen Zeilen der Anzeige mit ihrer Datei (mikro_fundstelle.anzeige)."""
    datei, aus = "", []
    for z in text.split("\n"):
        if z.startswith("  ") and datei:
            aus.append({"datei": datei, "text": z[2:]})
        else:
            datei = m[1] if (m := _KOPF.match(z)) else ""
    return aus


def enthaelt(zeilen: list[dict], datei: str, noetig: list[str]) -> bool:
    text = " ".join(" ".join(z["text"].split()) for z in zeilen if z["datei"] == datei or z["datei"].startswith("Datei "))
    return all(" ".join(n.split()) in text for n in noetig)


def urteil(f: dict, datei: str | None, status: str, text: str) -> str:
    if status == "keine":
        return "richtig" if datei is None else "nichts gezeigt"
    if status != "ok":
        return "Zeit oder Fehler"
    return "richtig" if datei is not None and enthaelt(gezeigt(text), datei, f["noetig"]) else "anderes gezeigt"


def stelle(w: dict) -> str:
    """Woran eine verfehlte beantwortbare Frage lag."""
    for schluessel, name in (("im_index", "Lesen oder Sperre"), ("in_fenster", "Suche")):
        if not w.get(schluessel):
            return name
    return "Modell"


def tabelle(doc: dict) -> str:
    aus = [f"Satz {doc['satz']}: {doc['dateien']} Dateien, eingelesen {doc['einlesen_s']} s nach dem Start des Dienstes ({doc['stand'].get('stand')}). Speichergrenze {doc['grenze_mib']} MiB, Spitze {doc.get('spitze_mib')} MiB, oom_kill {doc.get('oom_kill')}.", "",
           "| Fragenart | Anzahl | richtig | nichts gezeigt | anderes gezeigt | Zeit oder Fehler |", "|---" * 6 + "|"]
    fragen = doc["fragen"]
    for art in [*dict.fromkeys(w["art"] for w in fragen), None]:
        x = [w for w in fragen if art is None or w["art"] == art]
        aus.append(f"| {art or 'alle'} | {len(x)} | " + " | ".join(str(sum(w["urteil"] == u for w in x)) for u in ("richtig", "nichts gezeigt", "anderes gezeigt", "Zeit oder Fehler")) + " |")
    falsch = [w for w in fragen if w["urteil"] != "richtig" and "im_index" in w]
    if falsch:
        stellen = [stelle(w) for w in falsch]
        aus.append("\nNicht richtig, nach Stelle: " + ", ".join(f"{n} {stellen.count(n)}" for n in dict.fromkeys(stellen)) + ".")
    for name, werte in (("bis zur Vorschau", [w["vorschau_s"] for w in fragen if w["vorschau_s"] is not None]), ("bis zum Ergebnis", [w["s"] for w in fragen]),
                        ("Vorschlag", [w["s"] for w in doc["bitten"]]), ("freie Aufgabe", [w["s"] for w in doc["aufgaben"]])):
        if werte:
            werte = sorted(werte)
            aus.append(f"Sekunden {name}: Median {statistics.median(werte):.1f}, p90 {werte[max(0, -(-len(werte) * 9 // 10) - 1)]:.1f}, längstens {werte[-1]:.1f} (n = {len(werte)}).")
    if doc["satz"] in ("massstab", "kalender") or doc["satz"].startswith("entwuerfe"):
        aus.append(volltext(doc["aufgaben"]))
    return "\n".join(aus)


def soll_da(soll: list[str], text: str) -> bool:
    """Nur ein Anhalt: ob jede Soll-Angabe wörtlich vorkommt (Tausenderpunkte gelten nicht). Das Urteil fällt beim Lesen der ganzen Antwort."""
    def glatt(s: str) -> str:
        return re.sub(r"(?<=\d)[.'’](?=\d{3}(?!\d))", "", " ".join(s.split()))

    return all(glatt(x) in glatt(text) for x in soll)


def volltext(aufgaben: list[dict]) -> str:
    """Jede Aufgabe mit Soll, vollständiger Antwort und allen Hinweisen."""
    aus = []
    for a in aufgaben:
        anhalt = ("Soll wörtlich da" if soll_da(a["soll"], a["text"]) else "Soll nicht wörtlich da") if a["soll"] else "kein Wert erwartet"
        hinweise = "\n".join(f"Hinweis: {h}" for h in a["hinweise"]) or "Hinweis: keiner"
        if "entwurf" in a:
            anhalt += " – als Entwurf gekennzeichnet" if a["entwurf"] else " – NICHT als Entwurf gekennzeichnet"
        aus.append(f"\n### {a['id']} ({a['art']}) – {a['status']}, {a['s']} s – {anhalt}\n\n````text\nBitte: {a['bitte']}\nSoll: {'; '.join(a['soll']) or '–'}\n\n{a['text']}\n\n{hinweise}\n````")
    return "\n".join(aus)


# ---------------------------------------------------------------- Der Lauf
def _auftrag(url: str, sitzung: str, pfad: str, koerper: dict) -> dict:
    """Wie die Seite: Auftrag anlegen und abfragen, bis er endet. Misst, wann die Vorschau da war."""
    import smoke

    t0, vorschau_s, stellen = time.monotonic(), None, []
    code, d = smoke.rufe(url, pfad, "POST", koerper, sitzung)
    if code != 202:
        return {"status": f"HTTP {code}", "text": d.get("fehler", ""), "s": round(time.monotonic() - t0, 2), "vorschau_s": None, "stellen": [], "hinweise": []}
    kennung = d["auftrag"]
    while True:
        time.sleep(0.25)
        code, d = smoke.rufe(url, f"/v1/auftrag/{kennung}", sitzung=sitzung)
        vorab = d.get("vorab") or {}
        if vorschau_s is None and vorab.get("stellen"):
            vorschau_s, stellen = round(time.monotonic() - t0, 2), vorab["stellen"]
        if code != 200 or d.get("status") in ("fertig", "fehler", "abgebrochen") or time.monotonic() - t0 > 400:
            break
    ergebnis = d.get("ergebnis") or {}
    status = ergebnis.get("status") or ("fertig" if d.get("status") == "fertig" else d.get("status") or f"HTTP {code}")
    return {"status": status, "text": ergebnis.get("text") or d.get("fehler", ""), "s": round(time.monotonic() - t0, 2), "vorschau_s": vorschau_s, "stellen": stellen, "hinweise": ergebnis.get("hinweise") or [], "entwurf": bool(ergebnis.get("entwurf"))}


def _nachsehen(daten: Path, ordner: Path, einbetter, werte: list[dict]) -> None:
    """Ohne Modell, mit dem Index des Laufs: Wo ging eine Zeile verloren?"""
    from vyvy_core import ordner_index as I
    from vyvy_core import ordner_rag as R
    from vyvy_core.auth import Identity

    who = Identity("u1", "live", frozenset({"buero"}))
    rag = R.OrdnerRag(daten / "ordner", einbetter, mandant="live", rollen=frozenset({"buero"}))
    rag.verknuepfe(ordner)
    rag.gib_frei(".")
    rag.indexiere_start()
    rag.warte(1800)
    c = I.oeffne(rag.db, I.marke(einbetter))
    try:
        index: dict[str, list[dict]] = {}
        for datei, zeilen in c.execute("SELECT datei, zeilen FROM abschnitt ORDER BY id"):
            index.setdefault(datei, []).extend({"datei": datei, "text": z["text"]} for z in json.loads(zeilen))
    finally:
        c.close()
    for w in werte:
        passagen = R.passende(rag.search(who, w["frage"], k=R.STELLEN), w["frage"], [], time.strftime("%Y-%m-%d"), R.FENSTER_MAX)
        teile = R.stufen(passagen, R.STUFE_1) if passagen else [[]]
        w["angebot"] = [p.meta["name"] for p in passagen]
        if w["datei"]:
            w["im_index"] = enthaelt(index.get(w["datei"], []), w["datei"], w["noetig"])
            w["in_fenster"] = enthaelt(R._zeilen(passagen), w["datei"], w["noetig"])
            w["in_stufe1"] = enthaelt(R._zeilen(teile[0]), w["datei"], w["noetig"])


def lauf(name: str, modell_datei: Path, out: Path, code_dir: Path = ROOT) -> None:
    import dateifragen as DF
    import mikro_fundstelle as W
    import mikro_stress as S
    import live
    import smoke

    from vyvy_core import ordner_index as I

    cg = S._cgroup()
    grenze = (cg / "memory.max").read_text().strip() if (cg / "memory.max").exists() else "max"
    if grenze == "max":
        raise SystemExit("Ohne Speichergrenze wird nicht gemessen: in einer begrenzten cgroup starten (systemd-run --scope -p MemoryMax=…).")
    out.parent.mkdir(parents=True, exist_ok=True)
    vorlage = satz(name)
    doc = {"satz": name, "commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=code_dir).stdout.strip(), "grenze_mib": int(grenze) // S.MIB, "fragen": [], "bitten": [], "aufgaben": []}

    def speichere() -> None:
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    with tempfile.TemporaryDirectory() as t:
        ordner, daten = Path(t) / "ordner", Path(t) / "daten"
        daten.mkdir()
        namen = schreibe(vorlage, ordner)
        inhalte = {p: (ordner / p).read_bytes() for p in namen.values()}
        doc["dateien"] = len(namen)
        url, protokoll = f"http://127.0.0.1:{PORT_DIENST}", out.with_suffix(".dienst.log").open("wb")
        slots = Path(t) / "slots"
        slots.mkdir()
        server = W.Server(out.with_suffix(".server.log"), ersetze={"--slot-save-path": str(slots)})  # wie tools/live/live.py: der feste Vorspann wird gespeichert und je Gespräch geladen
        t0 = time.monotonic()
        dienst = subprocess.Popen([sys.executable, "-m", "vyvy_core.dienst", "--host", "127.0.0.1", "--port", str(PORT_DIENST), "--pack", "qwen3.5-4b", "--mandant", "live", "--nativ", "--rate", "1000", "--frist", str(FRIST_S), "--slot-ordner", str(slots),
                                   "--ordner", str(ordner), "--ordner-modell", str(modell_datei.resolve()), "--ordner-server", str(live.server_pfad()), "--aktionen",
                                   *(["--dateien-woertlich"] if name.startswith("entwuerfe") else [])],
                                  stdout=protokoll, stderr=subprocess.STDOUT, cwd=code_dir, env={**os.environ, "VYVY_SERVER_URL": f"http://127.0.0.1:{W.PORT}", "VYVY_DATEN": str(daten)})
        try:
            for _ in range(120):
                try:
                    if smoke.rufe(url, "/health")[0] == 200:
                        break
                except OSError:
                    time.sleep(1)
            def sitzung() -> str:
                return smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]

            s = sitzung()  # die erfundenen Unterlagen ausdrücklich freigeben; ein älterer Stand (`code_dir`) kennt den Weg nicht und antwortet 404
            code = smoke.rufe(url, "/v1/ordner/freigabe", "POST", {"ordner": ".", "bestaetigt": True}, sitzung=s)[0]
            if code not in (200, 404):
                raise SystemExit(f"Der Ordner lässt sich nicht freigeben: HTTP {code}")
            smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)

            def stand() -> dict:
                s = sitzung()
                d = smoke.rufe(url, "/v1/ordner", sitzung=s)[1]
                smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
                return d

            if vorlage["fragen"]:
                s = sitzung()  # eine Person fragt, sobald die Seite offen ist
                doc["sofort"] = _auftrag(url, s, "/v1/ordner/auftrag", {"frage": vorlage["fragen"][0]["frage"]})
                smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
            while time.monotonic() - t0 < 1800:
                d = stand()
                if "liest_ein" not in d:
                    raise SystemExit(f"Der Stand des Ordners ist nicht lesbar: {d}")
                if d["fehler"] or (not d["liest_ein"] and "noch eingelesen" not in d["stand"]):
                    break
                time.sleep(1)
            doc.update(einlesen_s=round(time.monotonic() - t0, 1), stand=stand())

            for f in vorlage["fragen"]:
                datei = namen[f["datei"]] if f.get("datei") else None
                s = sitzung()
                r = _auftrag(url, s, "/v1/ordner/auftrag", {"frage": f["frage"]})
                smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
                w = {"id": f["id"], "art": f["art"], "frage": f["frage"], "datei": datei, "noetig": f["noetig"], **r, "urteil": urteil(f, datei, r["status"], r["text"])}
                doc["fragen"].append(w)
                speichere()
                print(json.dumps({x: w[x] for x in ("id", "art", "status", "urteil", "vorschau_s", "s")}, ensure_ascii=False), flush=True)
            for b in vorlage["bitten"]:
                s, dateien, belege_s = sitzung(), [], None
                if b.get("datei"):
                    n = Path(namen[b["datei"]]).name
                    DF._hoch(url, s, n, inhalte[namen[b["datei"]]])
                    t1 = time.monotonic()
                    DF.warte_auf_belege(url)
                    belege_s = round(time.monotonic() - t1, 1)
                    dateien = [n]
                t1 = time.monotonic()
                code, antwort = smoke.rufe(url, "/v1/aktion", "POST", {"bitte": b["bitte"], "dateien": dateien}, s)
                smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
                doc["bitten"].append({**b, "code": code, "antwort": antwort, "s": round(time.monotonic() - t1, 2), "belege_s": belege_s})
                speichere()
                print(json.dumps({"id": b["id"], "code": code, "status": antwort.get("status")}, ensure_ascii=False), flush=True)
            for a in vorlage["aufgaben"]:
                s = sitzung()
                r = _auftrag(url, s, "/v1/auftrag", {"frage": a["bitte"], **({"land": a["land"]} if a.get("land") else {})})
                smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
                doc["aufgaben"].append({**a, **{k: r[k] for k in ("status", "text", "s", "hinweise")}, **({"entwurf": r.get("entwurf", False)} if name.startswith("entwuerfe") else {})})
                speichere()
                print(json.dumps({"id": a["id"], "status": r["status"], "s": r["s"]}, ensure_ascii=False), flush=True)
            doc["lebt"] = server.p.poll() is None and dienst.poll() is None
        finally:
            doc.update(spitze_mib=int((cg / "memory.peak").read_text()) // S.MIB if (cg / "memory.peak").exists() else None, oom_kill=S._zahlen(cg / "memory.events").get("oom_kill"))
            speichere()
            dienst.terminate()
            dienst.wait(30)
            protokoll.close()
            server.stopp()
        if doc["fragen"]:
            _nachsehen(daten, ordner, I.Einbetter.festgelegt([str(live.server_pfad())], modell_datei.resolve()), doc["fragen"])
    speichere()
    print(tabelle(doc))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    b, la = sub.add_parser("baue"), sub.add_parser("lauf")
    la.add_argument("--modell", type=Path, required=True)
    la.add_argument("--code", type=Path, default=ROOT, help="Arbeitsbaum, dessen Dienst bedient wird")
    for x in (b, la):
        x.add_argument("--satz", choices=SAETZE, default="entwicklung")
        x.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.befehl == "baue":
        print(f"{len(schreibe(satz(a.satz), a.out))} Dateien in {a.out}")
    else:
        lauf(a.satz, a.modell, a.out, a.code.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
