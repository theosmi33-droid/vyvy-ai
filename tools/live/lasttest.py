#!/usr/bin/env python3
"""Last und Bedienung am laufenden Dienst mit echtem Modell (Strang 6, Eigentümer 22.12.2026): mehrere Sitzungen zugleich, dazu die Seite in einem echten Browser.

    python tools/live/live.py start --profil alltag            vorher: Modellserver und Dienst laufen auf diesem Rechner
    python tools/live/lasttest.py last [--sitzungen 1,2,3,4]    je Sitzung ein eigener synthetischer Scan, alle fragen gleichzeitig; danach Abbruch und Reste
    python tools/live/lasttest.py browser [--bilder ORDNER]     die Schritte einer Person auf der Seite: Dateien hochladen (auch kaputte), Faktenkarte, Abgleich, Schnellaktionen, Frage, Abbruch, Neues Gespräch
                                                                (Chrome über playwright, nur zum Prüfen, kein Bestandteil des Produkts)
    … --compose tools/service/compose.yaml                      dasselbe gegen den Container: der Dienst hat dort kein Netz nach außen, erreichbar ist nur 127.0.0.1:8000. Was nur im Container zu sehen ist (Reste,
                                                                Modellserver), liest `docker compose exec` mit den Befehlen `reste`, `bereit` und `frei` dieses Programms

Jede Sitzung hat eine andere Rechnungsnummer und einen anderen Betrag: steht die Nummer einer anderen in der Antwort, ist die Trennung verletzt. Die Ziele für den Büro-PC ohne Grafikkarte
(core/release_readiness_cloud_v1.json, Profil B) werden als erreicht oder verfehlt genannt und beenden den Lauf nicht; Exit 1 gibt es bei falschen oder vermischten Antworten, HTTP-Fehlern und Resten nach dem Ende der Gespräche.
Grenzen: virtuelle Maschine mit Nachbarn, synthetische Dateien; keine Aussage über einen Büro-PC."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live"), str(ROOT / "tools" / "benchmark")]
import live  # noqa: E402
import smoke  # noqa: E402

from vyvy_core import vorspann  # noqa: E402

FRAGE = "Lies die Datei {name} und nenne mir die Rechnungsnummer und den Gesamtbetrag."
ERLAUBT = re.compile(r"vorspann-[0-9a-f]{16}-[0-9a-f]{16}\.(?:bin|platte)")


def ziele() -> dict[str, float]:
    """Die Grenzen des Eigentümers für den Büro-PC ohne Grafikkarte; bei der Dateifrage zählt, was der Prozessor kann."""
    z = json.loads((ROOT / "core" / "release_readiness_cloud_v1.json").read_text(encoding="utf-8"))["profile"]["B"]["ziele"]
    avx512 = live.BEFEHLE["avx512"] <= live.prozessor()[1]
    return {"karte_s": z["karte_s"], "schnell_s": z["schnell_s"], "dateifrage_s": z["dateifrage_avx512_s" if avx512 else "dateifrage_avx2_s"], "abbruch_s": z["abbruch_s"]}


def beleg(i: int) -> dict:
    """Die Rechnung der Sitzung i: eigene Nummer, eigener Betrag."""
    netto = 1000 + 100 * i
    de = lambda x: f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")  # noqa: E731
    return {"nummer": f"48{i}7", "netto": de(netto), "steuer": de(netto * 0.19), "brutto": de(netto * 1.19), "name": f"beleg-{i}.pdf"}


def schreibe_scan(b: dict, ziel: Path) -> None:
    import cpu_levers

    alt = cpu_levers.SCAN_ZEILEN
    cpu_levers.SCAN_ZEILEN = tuple({"Rechnungsnummer: 4711": f"Rechnungsnummer: {b['nummer']}", "Nettobetrag 1.000,00 Euro": f"Nettobetrag {b['netto']} Euro", "Umsatzsteuer 19 % 190,00 Euro": f"Umsatzsteuer 19 % {b['steuer']} Euro",
                                    "Gesamtbetrag 1.190,00 Euro": f"Gesamtbetrag {b['brutto']} Euro"}.get(z, z) for z in alt)
    try:
        cpu_levers.scan_pdf(ziel)
    finally:
        cpu_levers.SCAN_ZEILEN = alt


def urteil(text: str, eigen: dict, fremde: list[dict]) -> str:
    """„richtig“, „falsch“ oder „vermischt“ (Nummer oder Betrag einer anderen Sitzung)."""
    if any(f["nummer"] in text or f["brutto"] in text for f in fremde):
        return "vermischt"
    return "richtig" if eigen["nummer"] in text and eigen["brutto"] in text else "falsch"


def eine_sitzung(url: str, i: int, alle: list[dict], ordner: Path, los: threading.Barrier, aus: list[dict]) -> None:
    b, r = alle[i], {"sitzung": i + 1}
    try:
        s = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
        t = time.monotonic()
        req = urllib.request.Request(url + "/v1/hochladen", data=(ordner / b["name"]).read_bytes(), method="POST", headers={"X-Vyvy-Sitzung": s, "X-Vyvy-Dateiname": b["name"]})
        karte = json.loads(urllib.request.urlopen(req, timeout=60).read())["karte"]
        while karte.get("status") == "liest" and time.monotonic() - t < 60:
            time.sleep(0.1)
            karte = smoke.rufe(url, f"/v1/karte/{b['name']}", sitzung=s)[1]
        r["karte_s"] = round(time.monotonic() - t, 2)
        r["karte"] = "richtig" if b["nummer"] in json.dumps(karte) and b["brutto"] in json.dumps(karte, ensure_ascii=False) else "unvollständig"
        t = time.monotonic()
        code, d = smoke.rufe(url, "/v1/schnell", "POST", {"aktion": "steuer", "betrag": b["netto"], "satz": "19", "richtung": "netto"}, sitzung=s)
        r.update(schnell_s=round(time.monotonic() - t, 3), schnell="richtig" if code == 200 and b["brutto"] in d["text"] else "falsch")
        los.wait(120)
        t, gewartet, codes = time.monotonic(), 0.0, []
        code, d = smoke.auftrag(url, s, {"frage": FRAGE.format(name=b["name"])})
        codes.append(code)
        letzte, st = t, {"status": "wartet"}
        while code in (200, 202) and st["status"] not in ("fertig", "fehler", "abgebrochen") and time.monotonic() - t < 1500:
            time.sleep(1.0)
            code, st = smoke.rufe(url, "/v1/auftrag/" + d["auftrag"], sitzung=s)
            jetzt = time.monotonic()
            gewartet += jetzt - letzte if st.get("status") == "wartet" else 0.0
            letzte = jetzt
            codes.append(code)
        text = (st.get("ergebnis") or {}).get("text", "")
        r.update(dateifrage_s=round(time.monotonic() - t, 1), gewartet_s=round(gewartet, 1), http=sorted(set(codes)), status=st.get("status"), antwort=urteil(text, b, [x for x in alle if x is not b]) if text else st.get("fehler", "keine Antwort"))
        smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
    except Exception as e:  # noqa: BLE001 - ein Fehler ist ein Ergebnis
        r["fehler"] = f"{type(e).__name__}: {str(e)[:150]}"
        los.abort()
    aus.append(r)


def rechnet() -> bool:
    with urllib.request.urlopen(f"http://127.0.0.1:{live.CFG['ports']['modell']}/slots", timeout=10) as r:
        return any(x.get("is_processing") for x in json.loads(r.read()))


def modell_frei(frist: float = 120.0) -> dict:
    """Wartet, bis der Modellserver nicht mehr rechnet; die Uhrzeit steht dabei, weil der Aufrufer im Container-Betrieb ein anderer Prozess ist."""
    lief, ende = rechnet(), time.time() + frist
    while rechnet() and time.time() < ende:
        time.sleep(0.05)
    return {"lief": lief, "um": time.time()}


class Innen:
    """Was nur dort zu sehen ist, wo Dienst und Modellserver laufen: auf diesem Rechner direkt, im Container über `docker compose exec`."""

    def __init__(self, compose: Path | None = None) -> None:
        self.compose = compose

    def __call__(self, befehl: str, *worte: str) -> dict:
        if self.compose is None:
            return INNEN[befehl](*worte)
        compose = ["docker", "compose", "-f", str(self.compose)]
        p = subprocess.run([*compose, "exec", "-T", "dienst", "/opt/venv/bin/python", "tools/live/lasttest.py", befehl, *worte], capture_output=True, text=True)
        try:
            r = json.loads(p.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            raise RuntimeError(f"{befehl} im Container: Exit {p.returncode}, {p.stderr[-300:]}") from None
        if worte:
            protokoll = subprocess.run([*compose, "logs"], capture_output=True, text=True, check=True)
            r["inhalt_gefunden"] += ["docker compose logs"] if any(w in protokoll.stdout + protokoll.stderr for w in worte) else []
        return r


def abbruch(url: str, innen: Innen) -> dict:
    """Eine lange Aufgabe beginnen, abbrechen und messen, wann der Modellserver aufhört zu rechnen."""
    s = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
    d = smoke.auftrag(url, s, {"frage": "Schreibe einen ausführlichen Brief über die Vorteile einer guten Ablage im Büro, mindestens zwei Seiten."})[1]
    aus: dict = {}
    warte = threading.Thread(target=lambda: aus.update(innen("frei")))
    time.sleep(12)  # der Brief ist jetzt sicher in Arbeit
    warte.start()
    time.sleep(3)  # bis dahin läuft auch der Beobachter im Container
    t = time.time()
    code = smoke.rufe(url, "/v1/auftrag/" + d["auftrag"], "DELETE", sitzung=s)[0]
    bestaetigt = time.time() - t
    warte.join()
    smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
    return {"http": code, "lief": aus["lief"] and aus["um"] > t, "bestaetigt_s": round(bestaetigt, 2), "abbruch_s": round(aus["um"] - t, 1)}


def kennworte(belege: list[dict]) -> list[str]:
    """Was nur in den hochgeladenen Belegen steht: erkannter Text des Scans, Betrag, Dateiname."""
    return [w for b in belege for w in (f"Rechnungsnummer: {b['nummer']}", b["brutto"], b["name"])]


def inhalt_gefunden(worte: list[str]) -> list[str]:
    """Dateien in Protokollen, Daten, Slots, Vorspann-Ordner und temporärem Ordner, in denen eines der Kennworte steht. Den Vorspann selbst (Zahlen, kein Text) prüft vorspann_pruefen.py.
    Der temporäre Ordner gehört außerhalb des Containers allen Programmen: dort zählen nur Dateien, die seit dem Start des Modellservers geändert wurden."""
    start, temp = live.HOME / "modell.pid", Path(tempfile.gettempdir())
    seit = start.stat().st_mtime if start.is_file() else time.time()
    orte = (live.HOME / "logs", live.HOME / "daten", live.slot_ordner(), Path(os.environ.get("VYVY_VORSPANN_ORDNER") or live.HOME / "vorspann"), temp)
    aus = []
    for p, ort in {Path(o) / n: ort for ort in orte for o, _, namen in os.walk(ort) for n in namen}.items():
        try:
            inhalt = b"" if ERLAUBT.fullmatch(p.name) or not p.is_file() or ort == temp and p.stat().st_mtime < seit else p.read_bytes()
        except OSError:  # gehört einem anderen Benutzer, kann also nicht vom Dienst stammen
            continue
        if any(w.encode() in inhalt for w in worte):
            aus.append(str(p))
    return sorted(aus)


def reste(*worte: str) -> dict:
    """Was nach dem Ende aller Gespräche noch da ist: Dateien, Sitzungsordner, fremde Dateien bei den Modellzuständen, Inhalt der Belege; dazu die Prüfung des Vorspanns auf der Platte."""
    dateien = live.HOME / "daten" / "dateien"
    r = {"sitzungsordner": len(list(dateien.iterdir())) if dateien.is_dir() else 0, "dateien": sum(1 for p in dateien.rglob("*") if p.is_file()) if dateien.is_dir() else 0,
         "fremde_slot_dateien": sum(1 for p in live.slot_ordner().iterdir() if not ERLAUBT.fullmatch(p.name)) if live.slot_ordner().is_dir() else 0, "inhalt_gefunden": inhalt_gefunden(list(worte))}
    platte = Path(os.environ.get("VYVY_VORSPANN_ORDNER") or live.HOME / "vorspann")
    if platte.is_dir() and any(platte.iterdir()):
        p = subprocess.run([sys.executable, str(ROOT / "tools" / "service" / "vorspann_pruefen.py"), str(platte), "--pack", _paket()], capture_output=True, text=True)
        zeilen = p.stdout.strip().splitlines() or [p.stderr[-200:]]
        r["vorspann"] = " | ".join([*(z for z in zeilen[:-1] if "BEANSTANDET" in z), zeilen[-1]])
        r["vorspann_ok"] = p.returncode == 0
    return r


def ziel(name: str, wert: float | None) -> str:
    grenze = ziele()[name]
    return "–" if wert is None else f"{wert:g} s ({'erreicht' if wert <= grenze else 'verfehlt'}, Ziel {grenze:g} s)".replace(".", ",")


def tabelle(laeufe: dict[int, list[dict]], ab: dict, rest: dict, plaetze: int) -> str:
    z = [f"### Last mit {plaetze} Modellplätzen", "", "| Sitzungen zugleich | Faktenkarte (Scan) höchstens | Schnellaktion höchstens | Dateifrage je Sitzung | davon gewartet | Antworten |", "|---|---|---|---|---|---|"]
    for n, rs in laeufe.items():
        rs = sorted(rs, key=lambda r: r.get("dateifrage_s") or 0)
        z.append(f"| {n} | {ziel('karte_s', max((r['karte_s'] for r in rs if 'karte_s' in r), default=None))} | {ziel('schnell_s', max((r['schnell_s'] for r in rs if 'schnell_s' in r), default=None))} | "
                 f"{', '.join(ziel('dateifrage_s', r.get('dateifrage_s')) if n == 1 else str(r.get('dateifrage_s', '–')).replace('.', ',') + ' s' for r in rs)} | {', '.join(str(r.get('gewartet_s', '–')).replace('.', ',') + ' s' for r in rs)} | "
                 f"{', '.join(r.get('fehler') or r.get('antwort', '–') for r in rs)} |")
    return "\n".join([*z, "", f"Abbruch: Modell frei nach {ziel('abbruch_s', ab.get('abbruch_s'))}. Reste nach dem Ende aller Gespräche: {json.dumps(rest, ensure_ascii=False)}"])


def maengel(laeufe: dict[int, list[dict]], ab: dict, rest: dict) -> list[str]:
    aus = [f"{n} Sitzungen, Sitzung {r['sitzung']}: {r.get('fehler') or r.get('antwort')}, HTTP {r.get('http')}" for n, rs in laeufe.items() for r in rs
           if r.get("fehler") or r.get("antwort") != "richtig" or r.get("schnell") != "richtig" or set(r.get("http", [])) - {200, 202}]
    if ab.get("http") != 200 or not ab.get("lief"):
        aus.append(f"Abbruch: {ab}")
    return aus + ([f"Reste: {rest}"] if rest["sitzungsordner"] or rest["dateien"] or rest["fremde_slot_dateien"] or rest.get("inhalt_gefunden") or rest.get("vorspann_ok") is False else [])


def warte_auf_vorspann(frist: float = 2400) -> dict:
    """Alle Fassungen liegen bereit und der Modellserver ruht: ab dann ist eine Frage der Alltagsfall."""
    t = time.monotonic()
    while (n := len({p.stem for p in live.slot_ordner().glob("vorspann-*")})) < len(vorspann.HAEUFIG) and time.monotonic() - t < frist:
        time.sleep(1)
    return {"fassungen": n, "gewartet_s": round(time.monotonic() - t, 1)}


def _paket() -> str:
    """Das Modellpaket nach der Datei, die der laufende Modellserver geladen hat: im Container wählt der Einstieg das Profil nach dem Arbeitsspeicher, dieser Aufruf hier kennt es nicht."""
    alle = (live.CFG["modell"], *live.CFG["profile"].values())
    try:
        befehl = Path(f"/proc/{int((live.HOME / 'modell.pid').read_text())}/cmdline").read_text()
        return next(m["paket"] for m in alle if m["datei"] in befehl)
    except (OSError, ValueError, StopIteration):
        return alle[0]["paket"]


INNEN = {"reste": lambda *worte: reste(*worte), "bereit": lambda: warte_auf_vorspann(), "frei": lambda: modell_frei()}


def last(url: str, stufen: list[int], innen: Innen) -> int:
    ordner = live.HOME / "lasttest"
    ordner.mkdir(parents=True, exist_ok=True)
    alle = [beleg(i) for i in range(max(stufen))]
    for b in alle:
        schreibe_scan(b, ordner / b["name"])
    print(json.dumps({"art": "vorspann", **innen("bereit")}), flush=True)
    laeufe: dict[int, list[dict]] = {}
    for n in stufen:
        los, aus = threading.Barrier(n), []
        faeden = [threading.Thread(target=eine_sitzung, args=(url, i, alle[:n], ordner, los, aus)) for i in range(n)]
        for f in faeden:
            f.start()
        for f in faeden:
            f.join()
        laeufe[n] = aus
        for r in aus:
            print(json.dumps({"art": "last", "zugleich": n, **r}, ensure_ascii=False), flush=True)
    ab = abbruch(url, innen)
    time.sleep(3)
    rest = innen("reste", *kennworte(alle))
    print(json.dumps({"art": "abbruch", **ab}), json.dumps({"art": "reste", **rest}, ensure_ascii=False), sep="\n")
    print(tabelle(laeufe, ab, rest, smoke.rufe(url, "/health")[1]["slots"]))
    for m in (schlecht := maengel(laeufe, ab, rest)):
        print("MANGEL:", m)
    return 1 if schlecht else 0


def schreibe_dateien(ordner: Path, b: dict) -> dict[str, Path]:
    """Synthetische Bürodateien: derselbe Vorgang als Scan, Angebot (andere Summe), E-Rechnung, Word und Excel; dazu eine kaputte und eine geschützte PDF."""
    import datetime as dt
    import io
    from decimal import Decimal

    import docx
    import openpyxl
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas

    from vyvy_core import buerodatei as B

    puffer = io.BytesIO()
    c = canvas.Canvas(puffer)
    for i, z in enumerate(("Muster Bau GmbH", "Angebot", "Angebotsnummer: AN-2026-12", "Angebotsdatum: 01.12.2026", "Nettobetrag 1.500,00 Euro", "Umsatzsteuer 19 % 285,00 Euro", "Gesamtbetrag 1.785,00 Euro")):
        c.drawString(72, 780 - 20 * i, z)
    c.save()
    geschuetzt = PdfWriter(clone_from=PdfReader(io.BytesIO(puffer.getvalue())))
    geschuetzt.encrypt("nur-fuer-den-test")
    g = io.BytesIO()
    geschuetzt.write(g)
    netto = Decimal(b["netto"].replace(".", "").replace(",", "."))
    v, k = B.Partei("Muster Bau GmbH", "Musterweg 1", "10115", "Berlin", "DE"), B.Partei("Beispiel AG", "Nebenstraße 2", "20095", "Hamburg", "DE")
    xml = B.baue_rechnung(B.Rechnung(f"RE-{b['nummer']}", dt.date(2026, 12, 5), "EUR", v, k, [B.Position("Fliesenarbeiten Bad", Decimal(1), netto, Decimal(19))]))
    d, w, wb, x = docx.Document(), io.BytesIO(), openpyxl.Workbook(), io.BytesIO()
    d.add_paragraph(f"Bericht zur Rechnung {b['nummer']}")
    d.save(w)
    for zeile in (["Leistung", "Betrag"], ["Fliesen", 600], ["Fugen", 400], ["Summe", "=SUM(B2:B3)"]):
        wb.active.append(zeile)
    wb.save(x)
    dateien = {"angebot-12.pdf": puffer.getvalue(), "erechnung-7.xml": xml, "bericht.docx": w.getvalue(), "zahlen.xlsx": x.getvalue(), "kaputt.pdf": b"%PDF-1.7 abgeschnitten", "geschuetzt.pdf": g.getvalue()}
    for name, inhalt in dateien.items():
        (ordner / name).write_bytes(inhalt)
    schreibe_scan(b, ordner / b["name"])
    return {n: ordner / n for n in (*dateien, b["name"])}


def browser(url: str, bilder: Path, innen: Innen) -> int:
    from playwright.sync_api import expect, sync_playwright

    bilder.mkdir(parents=True, exist_ok=True)
    b, r, fehler, fremd = beleg(7), {}, [], []
    dateien = schreibe_dateien(bilder, b)
    r["vorspann"] = innen("bereit")

    def zeit(name: str, seit: float) -> None:
        r[name] = round(time.monotonic() - seit, 2)

    with sync_playwright() as p:
        chrom = p.chromium.launch(channel="chrome")  # der Browser des Rechners; geladen wird keiner
        seite = chrom.new_context(viewport={"width": 1200, "height": 900}, locale="de-DE").new_page()
        seite.set_default_timeout(20_000)
        seite.on("console", lambda m: fehler.append(m.text) if m.type == "error" else None)
        seite.on("pageerror", lambda e: fehler.append(str(e)))
        seite.on("request", lambda q: fremd.append(q.url) if not q.url.startswith((url, "data:", "blob:")) else None)
        seite.goto(url)
        verlauf, antworten = seite.locator("#verlauf > li"), seite.locator("#verlauf > li.antwort")

        def oeffne(d: str) -> None:
            if seite.locator(d).get_attribute("open") is None:
                seite.locator(f"{d} > summary").click()

        def bild(name: str) -> None:
            seite.screenshot(path=str(bilder / f"{name}.png"), full_page=True)

        def wege(name: str) -> None:  # was das Eingabefeld tun soll: „Fragen“, „In Dateien finden“ …
            seite.locator("#ziele label", has_text=name).click()

        # Hochladen: der Scan wird gelesen und trägt den Hinweis der Texterkennung
        t = time.monotonic()
        seite.set_input_files("#datei", str(dateien[b["name"]]))
        karte = verlauf.filter(has_text=b["brutto"]).first
        expect(karte).to_be_visible(timeout=60_000)
        zeit("karte_s", t)
        r["scan_hinweis"] = bool(re.search(r"(?i)OCR|Texterkennung", karte.inner_text()))
        gute = ["angebot-12.pdf", "erechnung-7.xml", "bericht.docx", "zahlen.xlsx"]
        seite.set_input_files("#datei", [str(dateien[n]) for n in gute])
        expect(seite.locator("#dateiliste li")).to_have_count(1 + len(gute), timeout=60_000)
        for text in ("„angebot-12.pdf“", f"RE-{b['nummer']}", "Blatt „Sheet“", "„bericht.docx“"):
            expect(verlauf.filter(has_text=text).first).to_be_visible(timeout=30_000)
        bild("1-faktenkarten")
        # kaputt und geschützt: ein Satz, keine Datei im Gespräch, die Seite arbeitet weiter
        fehler_vorher = len(fehler)
        seite.set_input_files("#datei", [str(dateien["kaputt.pdf"]), str(dateien["geschuetzt.pdf"])])
        abgelehnt = seite.locator("#verlauf > li.fehler")
        expect(abgelehnt).to_have_count(2, timeout=30_000)
        r["abgelehnt"] = [z.inner_text()[:160] for z in abgelehnt.all()]
        r["dateien_im_gespraech"] = seite.locator("#dateiliste li").count()
        del fehler[fehler_vorher:]  # die beiden abgelehnten Aufrufe (HTTP 422) meldet Chrome in der Konsole, das ist hier gewollt
        # Textstellen im Scan (Freigabekriterium 1.10): Auszug mit Wortlaut, Ort und Lesehinweis, nie als Antwort
        wege("In Dateien finden")
        fremde_wahl = seite.locator("#dateiliste input:checked")
        while fremde_wahl.count():
            fremde_wahl.first.uncheck()
        seite.locator("#dateiliste li", has_text=b["name"]).locator("input").check()
        seite.fill("#frage", "Wie hoch ist der Gesamtbetrag?")
        seite.click("#senden")
        auszug = seite.locator("#verlauf > li.fundstellen")
        expect(auszug).to_have_count(1, timeout=900_000)
        r["textstellen"] = textstellen_urteil(auszug.locator("h3").all_inner_texts(), auszug.locator("blockquote").all_inner_texts(), auszug.locator("ul.beachten").all_inner_texts(), auszug.locator("span.meta").inner_text(), b["brutto"])
        bild("2-textstellen")
        # Abgleich: Angebot gegen E-Rechnung
        seite.click("#abgleichchip")
        for name in ("angebot-12.pdf", "erechnung-7.xml"):
            seite.locator("#abgleichdateien label", has_text=name).locator("input").check()
        n, t = antworten.count(), time.monotonic()
        seite.click("#abgleichformular button[type=submit]")
        expect(antworten).to_have_count(n + 1)
        zeit("abgleich_s", t)
        text = antworten.last.inner_text()
        r["abgleich"] = "richtig" if "abweichend" in text and "1.785,00" in text and b["brutto"] in text else text[:300]
        bild("2-abgleich")
        # Schnellaktionen, ohne Modell
        oeffne("#schnell")
        r["schnell"] = {}
        for aktion, felder, soll in (("steuer", {"betrag": b["netto"], "satz": "19"}, b["brutto"]), ("skonto", {"betrag": "1.190,00", "satz": "2", "datum": "2026-12-05", "tage": "14"}, "1.166,20"),
                                     ("zahlungserinnerung", {"nummer": "RE-7", "datum": "2026-12-05", "betrag": "1.190,00", "frist": "2027-01-18"}, "18.01.2027")):
            seite.select_option("#aktion", aktion)
            for name, wert in felder.items():
                seite.locator(f'#schnellformular [name="{name}"]:visible').fill(wert)
            n, t = antworten.count(), time.monotonic()
            seite.click("#schnellknopf")
            expect(antworten).to_have_count(n + 1)
            r["schnell_s"] = max(r.get("schnell_s", 0), round(time.monotonic() - t, 2))
            r["schnell"][aktion] = "richtig" if soll in antworten.last.inner_text() else antworten.last.inner_text()[:200]
        # die Frage zum Scan, danach ein Abbruch und Neues Gespräch
        wege("Fragen")
        seite.fill("#frage", FRAGE.format(name=b["name"]))
        n, t = antworten.count(), time.monotonic()
        seite.click("#senden")
        expect(antworten).to_have_count(n + 1, timeout=900_000)
        zeit("dateifrage_s", t)
        r["antwort"] = urteil(antworten.last.inner_text(), b, [])
        r["sternchen"] = "**" in antworten.last.inner_text()
        bild("3-antwort")
        seite.fill("#frage", "Schreibe einen ausführlichen Brief über gute Ablage im Büro, mindestens zwei Seiten.")
        seite.click("#senden")
        seite.wait_for_timeout(8000)
        r["status_beim_rechnen"] = seite.locator("#status").inner_text()
        t = time.monotonic()
        seite.click("#abbrechen")
        expect(seite.locator("#abbrechen")).to_be_hidden(timeout=30_000)
        zeit("abbruch_s", t)
        r["frage_nach_abbruch"] = len(seite.locator("#frage").input_value())
        oeffne("#formular > details:first-of-type")
        seite.fill("#auswahl", "Ein Satz aus dem alten Gespräch.")
        seite.click("#neu")
        expect(verlauf).to_have_count(0)
        r["alter_text_nach_neuem_gespraech"] = len(seite.locator("#frage").input_value() + seite.locator("#auswahl").input_value())
        r["dateien_nach_neuem_gespraech"] = seite.locator("#dateiliste li").count()
        seite.set_viewport_size({"width": 375, "height": 800})
        r["breite_mobil"] = seite.evaluate("document.documentElement.scrollWidth")
        bild("4-mobil")
        chrom.close()
    time.sleep(3)
    r.update(konsolenfehler=fehler, fremde_adressen=sorted(set(fremd)), reste=innen("reste", *kennworte([b]), "AN-2026-12", "bericht.docx"))
    print(json.dumps({"art": "browser", **r}, ensure_ascii=False))
    schlecht = browser_maengel(r)
    print("### Browser (Chrome)" + (", Container ohne Netz nach außen" if innen.compose else "") + "\n\n" + "\n".join(f"- {k}: {ziel(k, r[k])}" for k in ziele()) + f"\n- Abgleich {r['abgleich_s']} s, {r['abgleich']}; Schnellaktionen {', '.join(f'{k} {v}' for k, v in r['schnell'].items())}"
          f"\n- Abgelehnt: {' | '.join(r['abgelehnt'])}\n- Textstellen {r['textstellen']}\n- Antwort {r['antwort']},Konsolenfehler {len(fehler)}, Aufrufe fremder Adressen {len(set(fremd))}, Reste {json.dumps(r['reste'], ensure_ascii=False)}")
    for m in schlecht:
        print("MANGEL:", m)
    return 1 if schlecht else 0


def textstellen_urteil(ueberschriften: list[str], zeilen: list[str], hinweise: list[str], fuss: str, betrag: str) -> str:
    """„richtig“ oder was an der Darstellung fehlt."""
    fehlt = [name for name, da in (("Überschrift", ueberschriften == ["Gefundene Textstellen (Auszug)"]), ("Zeile mit dem Betrag", any(betrag in z for z in zeilen)),
                                   ("Lesehinweis", any("Texterkennung" in h for h in hinweise)), ("„keine Antwort der KI“", "keine Antwort der KI" in fuss)) if not da]
    return "fehlt: " + ", ".join(fehlt) if fehlt else "richtig"


def browser_maengel(r: dict) -> list[str]:
    soll = {"textstellen": "richtig", "antwort": "richtig", "abgleich": "richtig","scan_hinweis": True, "sternchen": False, "konsolenfehler": [], "fremde_adressen": [], "dateien_nach_neuem_gespraech": 0, "alter_text_nach_neuem_gespraech": 0, "dateien_im_gespraech": 5}
    aus = [f"{k}: {r.get(k)!r}, erwartet {v!r}" for k, v in soll.items() if r.get(k) != v]
    aus += [f"Schnellaktion {k}: {v}" for k, v in r["schnell"].items() if v != "richtig"]
    aus += [f"Seite auf 375 Punkten Breite: {r['breite_mobil']} Punkte breit"] if r["breite_mobil"] > 375 else []
    return aus + maengel({}, {"http": 200, "lief": True}, r["reste"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("befehl", choices=["last", "browser", *INNEN])
    ap.add_argument("worte", nargs="*", help="nur für „reste“: Kennworte aus den Belegen, die nirgends mehr stehen dürfen")
    ap.add_argument("--sitzungen", default="1,2,3,4")
    ap.add_argument("--bilder", type=Path, default=live.HOME / "bilder")
    ap.add_argument("--compose", type=Path, default=None, help="der Dienst läuft im Container dieser Compose-Datei")
    a = ap.parse_args(argv)
    if a.befehl in INNEN:
        print(json.dumps(INNEN[a.befehl](*a.worte), ensure_ascii=False))
        return 0
    url, innen = f"http://127.0.0.1:{live.CFG['ports']['dienst']}", Innen(a.compose)
    return last(url, [int(x) for x in a.sitzungen.split(",")], innen) if a.befehl == "last" else browser(url, a.bilder, innen)


if __name__ == "__main__":
    raise SystemExit(main())
