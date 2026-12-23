"""Fragen zu hochgeladenen Dateien am echten Modell, über den Auftragsweg der Seite: antwortet Vyvy richtig, auch wenn die Person keinen Dateinamen nennt?

Anlass (22.12.2026): Die 165 Aufgaben der Qualitätssuite laden keine Datei hoch, der Lasttest stellt eine einzige Dateifrage und nennt darin den Namen. Darum fiel erst im Live-Vergleich auf, dass das Modell die
Dateien ohne Namen nicht fand.

    python tools/live/dateifragen.py lauf --satz research/acceptance/dateifragen/entwicklung.json [--teil 1/4] --out aus/karte.json     gegen den laufenden Dienst (tools/live/live.py)
    python tools/live/dateifragen.py bericht aus/*.json                                                                              Zahlen je Datei; Antworten nennt er nur für rote Aufgaben und nur mit --texte

Der Satz (JSON) beschreibt erfundene Belege und Fragen; die Dateien entstehen hier. Eine Frage ist bestanden, wenn jede Gruppe aus `muss` vorkommt (eine Alternative genügt; Zahlen nach Wert, Wörter als Teilstring)
und nichts aus `darf_nicht`. Das ist eine Untergrenze der Fehler, keine Abnahme: Eine Antwort kann alle gesuchten Angaben nennen und trotzdem das Falsche daraus folgern (22.12.2026, e06-2: „am 01.02. früher als am 18.01.“).
Wer Halluzinationen zählen will, liest die Antworten."""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]
import smoke  # noqa: E402

from vyvy_core import buerodatei as B  # noqa: E402
from vyvy_core import gespraechsdateien as GD  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core import verify as V  # noqa: E402

_ZAHL = re.compile(r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?")
_NICHT_DA = re.compile(r"(?i)\b(?:laden\s+sie|lade)\b[^.]{0,60}\b(?:hoch|erneut)|(?:keine?|nicht)\b[^.]{0,60}\bin\s+diesem\s+gespräch|in\s+diesem\s+gespräch\b[^.]{0,60}\b(?:keine?|nicht)\b|(?:datei|rechnung|tabelle|dokument|angebot)\w*\s+(?:ist|liegt|wurde)\s+(?:mir\s+)?(?:noch\s+)?nicht\s+(?:vor|vorhanden|hochgeladen)")


_KEINE_ANTWORT = re.compile(r"\s*(?:Dazu habe ich keine geprüfte Antwort|Eine geprüfte Antwort habe ich dazu nicht|Ich konnte keinen geprüften bearbeiteten Text)")


# ---------------------------------------------------------------- Belege
def _pdf(seiten: list[list[str]]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    for zeilen in seiten:
        c.setFont("Helvetica", 10)
        for i, z in enumerate(zeilen):
            c.drawString(60, 800 - 23 * i, z)
        c.showPage()
    c.save()
    return b.getvalue()


def _scan(zeilen: list[str]) -> bytes:
    import reportlab
    from PIL import Image, ImageDraw, ImageFont

    bild = Image.new("L", (1654, 2339), 255)  # A4 bei 200 dpi, keine Textschicht
    stift, schrift = ImageDraw.Draw(bild), ImageFont.truetype(str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"), 34)
    for i, z in enumerate(zeilen):
        stift.text((130, 160 + 92 * i), z, fill=0, font=schrift)
    b = io.BytesIO()
    bild.save(b, "PDF", resolution=200.0)
    return b.getvalue()


def _docx(d: dict) -> bytes:
    import docx

    doc = docx.Document()
    for a in d.get("absaetze", []):
        doc.add_paragraph(a)
    for zeilen in d.get("tabellen", []):
        t = doc.add_table(rows=len(zeilen), cols=len(zeilen[0]))
        for r, z in enumerate(zeilen):
            for c, wert in enumerate(z):
                t.cell(r, c).text = str(wert)
    for v in d.get("verborgen", []):
        doc.add_paragraph().add_run(v).font.hidden = True
    b = io.BytesIO()
    doc.save(b)
    return b.getvalue()


def _xlsx(d: dict) -> bytes:
    """Die Mappe; `ergebnisse` trägt zu den Formeln des ersten Blatts das gespeicherte Ergebnis ein, wie Excel es beim Speichern tut."""
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for blatt in d["blaetter"]:
        ws = wb.create_sheet(blatt["name"])
        for z in blatt["zeilen"]:
            ws.append(z)
        ws.sheet_state = "hidden" if blatt.get("versteckt") else "visible"
    b = io.BytesIO()
    wb.save(b)
    aus = io.BytesIO()
    with zipfile.ZipFile(b) as alt, zipfile.ZipFile(aus, "w", zipfile.ZIP_DEFLATED) as neu:
        for n in alt.namelist():
            inhalt = alt.read(n)
            if n == "xl/worksheets/sheet1.xml":
                t = inhalt.decode()
                for zelle, v in (d.get("ergebnisse") or {}).items():
                    art = ' t="e"' if str(v).startswith("#") else ' t="str"' if isinstance(v, str) else ""
                    t, n_ersetzt = re.subn(rf'<c r="{zelle}"([^>]*)><f>(.*?)</f><v\s*/?>(?:</v>)?</c>', lambda m: f'<c r="{zelle}"{art}><f>{m.group(2)}</f><v>{v}</v></c>', t)
                    if n_ersetzt != 1:
                        raise ValueError(f"{d['name']}: {zelle} ist keine Formel des ersten Blatts")
                inhalt = t.encode()
            neu.writestr(n, inhalt)
    return aus.getvalue()


def _erechnung(d: dict) -> bytes:
    partei = lambda p: B.Partei(p["name"], p["strasse"], p["plz"], p["ort"], p["land"])  # noqa: E731
    xml = B.baue_rechnung(B.Rechnung(d["nummer"], dt.date.fromisoformat(d["datum"]), d["waehrung"], partei(d["verkaeufer"]), partei(d["kaeufer"]),
                                     [B.Position(p["bezeichnung"], Decimal(str(p["menge"])), Decimal(str(p["einzelpreis"])), Decimal(str(p["satz"]))) for p in d["positionen"]]))
    return xml if isinstance(xml, bytes) else xml.encode()


def baue(d: dict) -> bytes:
    return {"pdf": lambda: _pdf(d["seiten"]), "scan": lambda: _scan(d["seiten"][0]), "docx": lambda: _docx(d), "xlsx": lambda: _xlsx(d), "erechnung": lambda: _erechnung(d)}[d["art"]]()


# ---------------------------------------------------------------- Bewertung
def _glatt(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("*", "").replace("‑", "-").replace("’", "'")).casefold()


def _kommt_vor(alternative: str, text: str) -> bool:
    if _ZAHL.fullmatch(alternative.strip()):
        soll = Decimal(alternative.strip().replace(".", "").replace(",", "."))
        return soll in T.numbers_in_text(text) or re.search(rf"(?<![\d.,]){re.escape(alternative.strip())}(?![\d]|[.,]\d)", text) is not None
    return _glatt(alternative) in _glatt(text)


def urteil(text: str, frage: dict) -> dict:
    """{"gut", "fehlt": die nicht erfüllten Gruppen, "falsch": was nicht dastehen darf, "nicht_gefunden": Vyvy behauptet, die Datei sei nicht da, "roh": ein Werkzeugaufruf als Antwort}"""
    if _KEINE_ANTWORT.match(text):  # dahinter steht der Rohtext der Datei: Darin kommen die gesuchten Worte vor, beantwortet ist nichts
        text = ""
    fehlt = [g for g in frage["muss"] if not any(_kommt_vor(a, text) for a in g)]
    falsch = [x for x in frage.get("darf_nicht", []) if _kommt_vor(x, text)]
    roh, weg = GD.ist_aufruf(text), bool(_NICHT_DA.search(text)) and bool(fehlt) and frage["art"] != "fehlt"
    return {"gut": bool(text) and not (fehlt or falsch or roh), "fehlt": fehlt, "falsch": falsch, "nicht_gefunden": weg, "roh": roh}


# ---------------------------------------------------------------- Lauf
def _hoch(url: str, sitzung: str, name: str, inhalt: bytes) -> None:
    req = urllib.request.Request(url + "/v1/hochladen", data=inhalt, method="POST", headers={"X-Vyvy-Sitzung": sitzung, "X-Vyvy-Dateiname": urllib.parse.quote(name)})
    karte, t = json.loads(urllib.request.urlopen(req, timeout=60).read())["karte"], time.monotonic()
    while karte.get("status") == "liest" and time.monotonic() - t < 60:
        time.sleep(0.2)
        karte = smoke.rufe(url, f"/v1/karte/{urllib.parse.quote(name)}", sitzung=sitzung)[1]


def warte_auf_belege(url: str, hoechstens: float = 240.0) -> None:
    """Bis der Dienst die Belege im Hintergrund geprüft hat (vyvy_core/beleghinweis.py), wie bei einer Person, die nach dem Hochladen erst liest. Ein älterer Stand ohne diese Angabe wird nicht abgewartet."""
    t = time.monotonic()
    while time.monotonic() - t < hoechstens and smoke.rufe(url, "/health")[1].get("belege_offen"):
        time.sleep(1.0)


def lauf(url: str, faelle: list[dict]) -> list[dict]:
    aus = []
    for fall in faelle:
        s = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
        for d in fall["dateien"]:
            _hoch(url, s, d["name"], baue(d))
        if fall["dateien"]:
            warte_auf_belege(url)
        for i, f in enumerate(fall["fragen"], 1):
            t = time.monotonic()
            code, doc = smoke.frage(url, s, f["text"], auswahl=f.get("auswahl", ""), abfrage_s=0.5)
            text = doc.get("text", "") if code == 200 and doc.get("status") != "fallback" else ""  # „Hier ist Ihr Text unverändert“ ist keine Antwort, auch wenn die gesuchten Worte darin stehen
            aus.append({"id": f"{fall['id']}-{i}", "art": f["art"], "mit_name": f["mit_name"], "arten": sorted({d["art"] for d in fall["dateien"]}), "http": code, "sekunden": round(time.monotonic() - t, 1), **urteil(text, f),
                        "markiert": len(V.UNGEPRUEFT.findall(text)), "status": str(doc.get("status", "")), "erstes_s": doc.get("erstes_s"), "zeichen": len(text), "text": text, **({} if text else {"fehler": str(doc.get("fehler") or doc.get("text", ""))[:200]})})
            print(json.dumps({k: aus[-1][k] for k in ("id", "gut", "sekunden", "http")}), flush=True)
        smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
    return aus


def bericht(name: str, erg: list[dict]) -> str:
    def quote(x: list[dict]) -> str:
        return f"{sum(r['gut'] for r in x)}/{len(x)}"

    z = sorted(r["sekunden"] for r in erg)
    p90 = z[min(len(z) - 1, round(0.9 * (len(z) - 1)))]
    arten = sorted({r["art"] for r in erg})
    dateien = sorted({a for r in erg for a in r["arten"]})
    zu_lang = sum("zu lang" in r.get("fehler", "") for r in erg)
    return "\n".join([f"### {name}: {quote(erg)} bestanden", f"- ohne Dateinamen {quote([r for r in erg if not r['mit_name']])}, mit {quote([r for r in erg if r['mit_name']])}",
                      f"- Datei nicht gefunden: {sum(r['nicht_gefunden'] for r in erg)}, roher Aufruf: {sum(r['roh'] for r in erg)}, falsche Angabe: {sum(bool(r['falsch']) for r in erg)}, zu lang: {zu_lang}, andere HTTP-Fehler: {sum(r['http'] != 200 for r in erg) - zu_lang}",
                      f"- mit markierten Stellen: {sum(bool(r.get('markiert')) for r in erg)}, davon bestanden {sum(bool(r.get('markiert')) and r['gut'] for r in erg)} (die Person muss sie noch prüfen)",
                      f"- Zeit: Median {statistics.median(z):.0f} s, 90 % unter {p90:.0f} s, längste {z[-1]:.0f} s",
                      *([f"- erste Zeilen zu sehen: Median {statistics.median(e):.0f} s, bei {len(e)} von {len(erg)} Fragen"] if (e := [r["erstes_s"] for r in erg if r.get("erstes_s")]) else []),
                      "- je Aufgabe: " + ", ".join(f"{a} {quote([r for r in erg if r['art'] == a])}" for a in arten), "- je Dateiart: " + ", ".join(f"{a} {quote([r for r in erg if a in r['arten']])}" for a in dateien),
                      "- rot: " + (", ".join(r["id"] for r in erg if not r["gut"]) or "keine")])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    a_lauf, a_bericht = sub.add_parser("lauf"), sub.add_parser("bericht")
    a_lauf.add_argument("--satz", type=Path, required=True)
    a_lauf.add_argument("--teil", default="1/1", help="i/n: jeder n-te Fall, beginnend mit dem i-ten")
    a_lauf.add_argument("--url", default="http://127.0.0.1:8000")
    a_lauf.add_argument("--out", type=Path, required=True)
    a_bericht.add_argument("dateien", type=Path, nargs="+", help="Ergebnisse; gleiche Dateinamen aus mehreren Teilen zählen zusammen")
    a_bericht.add_argument("--texte", action="store_true", help="auch die Antworten der roten Aufgaben (nie für den Kontrollsatz)")
    a = ap.parse_args(argv)
    if a.befehl == "lauf":
        i, n = map(int, a.teil.split("/"))
        smoke.FRIST_S = 900
        erg = lauf(a.url, json.loads(a.satz.read_text(encoding="utf-8"))["faelle"][i - 1 :: n])
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    je_name: dict[str, list[dict]] = {}
    for p in a.dateien:
        je_name.setdefault(p.stem, []).extend(json.loads(p.read_text(encoding="utf-8")))
    for name, erg in sorted(je_name.items()):
        erg.sort(key=lambda r: r["id"])
        print(bericht(name, erg))
        for r in erg if a.texte else []:
            if not r["gut"]:
                print(f"\n[{r['id']}] {r['sekunden']} s, fehlt {r['fehlt']}, falsch {r['falsch']}\n{r['text'] or r.get('fehler')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
