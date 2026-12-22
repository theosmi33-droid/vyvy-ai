#!/usr/bin/env python3
"""Last und Bedienung am laufenden Dienst mit echtem Modell (Strang 6, Eigentümer 22.12.2026): mehrere Sitzungen zugleich, dazu die Seite in einem echten Browser.

    python tools/live/live.py start --profil alltag            vorher: Modellserver und Dienst laufen auf diesem Rechner
    python tools/live/lasttest.py last [--sitzungen 1,2,3,4]    je Sitzung ein eigener synthetischer Scan, alle fragen gleichzeitig; danach Abbruch und Reste
    python tools/live/lasttest.py browser [--bilder ORDNER]     dieselben Schritte auf der Seite (Chromium über playwright, nur zum Prüfen, kein Bestandteil des Produkts)

Jede Sitzung hat eine andere Rechnungsnummer und einen anderen Betrag: steht die Nummer einer anderen in der Antwort, ist die Trennung verletzt. Ziele (Faktenkarte unter 3 s, Schnellaktion unter 1 s, Dateifrage unter
45 s, Abbruch in etwa 2 s) werden als erreicht oder verfehlt genannt und beenden den Lauf nicht; Exit 1 gibt es bei falschen oder vermischten Antworten, HTTP-Fehlern und Resten nach dem Ende der Gespräche.
Grenzen: virtuelle Maschine mit Nachbarn, synthetische Dateien; keine Aussage über einen Büro-PC."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live"), str(ROOT / "tools" / "benchmark")]
import live  # noqa: E402
import smoke  # noqa: E402

from vyvy_core import vorspann  # noqa: E402

ZIELE = {"karte_s": 3.0, "schnell_s": 1.0, "dateifrage_s": 45.0, "abbruch_s": 2.5}
FRAGE = "Lies die Datei {name} und nenne mir die Rechnungsnummer und den Gesamtbetrag."
ERLAUBT = re.compile(r"vorspann-[0-9a-f]{16}-[0-9a-f]{16}\.(?:bin|platte)")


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


def abbruch(url: str, modell_url: str) -> dict:
    """Eine lange Aufgabe beginnen, abbrechen und messen, wann der Modellserver aufhört zu rechnen."""
    def rechnet() -> bool:
        with urllib.request.urlopen(modell_url + "/slots", timeout=10) as r:
            return any(x.get("is_processing") for x in json.loads(r.read()))

    s = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
    d = smoke.auftrag(url, s, {"frage": "Schreibe einen ausführlichen Brief über die Vorteile einer guten Ablage im Büro, mindestens zwei Seiten."})[1]
    t = time.monotonic()
    while not rechnet() and time.monotonic() - t < 30:
        time.sleep(0.2)
    time.sleep(6)
    lief, t = rechnet(), time.monotonic()
    code = smoke.rufe(url, "/v1/auftrag/" + d["auftrag"], "DELETE", sitzung=s)[0]
    bestaetigt = time.monotonic() - t
    while rechnet() and time.monotonic() - t < 120:
        time.sleep(0.1)
    r = {"http": code, "lief": lief, "bestaetigt_s": round(bestaetigt, 2), "abbruch_s": round(time.monotonic() - t, 1)}
    smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
    return r


def reste() -> dict:
    """Was nach dem Ende aller Gespräche noch da ist: Dateien, Sitzungsordner, fremde Dateien bei den Modellzuständen; dazu die Prüfung des Vorspanns auf der Platte."""
    dateien = live.HOME / "daten" / "dateien"
    r = {"sitzungsordner": len(list(dateien.iterdir())) if dateien.is_dir() else 0, "dateien": sum(1 for p in dateien.rglob("*") if p.is_file()) if dateien.is_dir() else 0,
         "fremde_slot_dateien": sum(1 for p in live.slot_ordner().iterdir() if not ERLAUBT.fullmatch(p.name)) if live.slot_ordner().is_dir() else 0}
    platte = live.HOME / "vorspann"
    if platte.is_dir() and any(platte.iterdir()):
        p = subprocess.run([sys.executable, str(ROOT / "tools" / "service" / "vorspann_pruefen.py"), str(platte), "--pack", live.modell_cfg()["paket"]], capture_output=True, text=True)
        r["vorspann"] = (p.stdout.strip().splitlines() or [p.stderr[-200:]])[-1]
        r["vorspann_ok"] = p.returncode == 0
    return r


def ziel(name: str, wert: float | None) -> str:
    return "–" if wert is None else f"{wert:g} s ({'erreicht' if wert <= ZIELE[name] else 'verfehlt'}, Ziel {ZIELE[name]:g} s)".replace(".", ",")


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
    return aus + ([f"Reste: {rest}"] if rest["sitzungsordner"] or rest["dateien"] or rest["fremde_slot_dateien"] or rest.get("vorspann_ok") is False else [])


def warte_auf_vorspann(frist: float = 1500) -> float:
    t = time.monotonic()
    while len({p.stem for p in live.slot_ordner().glob("vorspann-*")}) < len(vorspann.HAEUFIG) and time.monotonic() - t < frist:
        time.sleep(1)
    return round(time.monotonic() - t, 1)


def last(url: str, modell_url: str, stufen: list[int]) -> int:
    ordner = live.HOME / "lasttest"
    ordner.mkdir(parents=True, exist_ok=True)
    alle = [beleg(i) for i in range(max(stufen))]
    for b in alle:
        schreibe_scan(b, ordner / b["name"])
    print(json.dumps({"art": "vorspann", "gewartet_s": warte_auf_vorspann()}), flush=True)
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
    ab = abbruch(url, modell_url)
    time.sleep(3)
    rest = reste()
    print(json.dumps({"art": "abbruch", **ab}), json.dumps({"art": "reste", **rest}, ensure_ascii=False), sep="\n")
    print(tabelle(laeufe, ab, rest, smoke.rufe(url, "/health")[1]["slots"]))
    for m in (schlecht := maengel(laeufe, ab, rest)):
        print("MANGEL:", m)
    return 1 if schlecht else 0


def browser(url: str, bilder: Path) -> int:
    from playwright.sync_api import expect, sync_playwright

    bilder.mkdir(parents=True, exist_ok=True)
    b, r, fehler, fremd = beleg(7), {}, [], []
    schreibe_scan(b, bilder / b["name"])
    warte_auf_vorspann()

    def zeit(name: str, seit: float) -> None:
        r[name] = round(time.monotonic() - seit, 2)

    with sync_playwright() as p:
        chrom = p.chromium.launch(channel="chrome")  # der Browser des Rechners; geladen wird keiner
        seite = chrom.new_context(viewport={"width": 1200, "height": 900}, locale="de-DE").new_page()
        seite.on("console", lambda m: fehler.append(m.text) if m.type == "error" else None)
        seite.on("pageerror", lambda e: fehler.append(str(e)))
        seite.on("request", lambda q: fremd.append(q.url) if not q.url.startswith((url, "data:", "blob:")) else None)
        seite.goto(url)
        antworten = seite.locator("#verlauf > li.antwort")
        for d in ("#dateien", "#schnell"):
            if seite.locator(d).get_attribute("open") is None:
                seite.locator(f"{d} > summary").click()
        t = time.monotonic()
        seite.set_input_files("#datei", str(bilder / b["name"]))
        expect(seite.get_by_text(b["brutto"]).first).to_be_visible(timeout=60_000)
        zeit("karte_s", t)
        seite.screenshot(path=str(bilder / "1-faktenkarte.png"), full_page=True)
        seite.select_option("#aktion", "steuer")
        seite.locator('#schnellformular input[name="betrag"]:visible').fill(b["netto"])
        seite.locator('#schnellformular input[name="satz"]:visible').fill("19")
        n, t = antworten.count(), time.monotonic()
        seite.click("#schnellknopf")
        expect(antworten).to_have_count(n + 1, timeout=10_000)
        zeit("schnell_s", t)
        seite.fill("#frage", FRAGE.format(name=b["name"]))
        n, t = antworten.count(), time.monotonic()
        seite.click("#senden")
        expect(antworten).to_have_count(n + 1, timeout=900_000)
        zeit("dateifrage_s", t)
        r["antwort"] = urteil(antworten.last.inner_text(), b, [])
        seite.screenshot(path=str(bilder / "2-antwort.png"), full_page=True)
        seite.fill("#frage", "Schreibe einen ausführlichen Brief über gute Ablage im Büro, mindestens zwei Seiten.")
        seite.click("#senden")
        seite.wait_for_timeout(8000)
        r["status_beim_rechnen"] = seite.locator("#status").inner_text()
        t = time.monotonic()
        seite.click("#abbrechen")
        expect(seite.locator("#abbrechen")).to_be_hidden(timeout=30_000)
        zeit("abbruch_s", t)
        seite.click("#neu")
        expect(seite.locator("#verlauf > li")).to_have_count(0, timeout=15_000)
        r["dateien_nach_neuem_gespraech"] = seite.locator("#dateiliste li").count()
        seite.set_viewport_size({"width": 375, "height": 800})
        r["breite_mobil"] = seite.evaluate("document.documentElement.scrollWidth")
        seite.screenshot(path=str(bilder / "3-mobil.png"), full_page=True)
        chrom.close()
    time.sleep(3)
    r.update(konsolenfehler=fehler, fremde_adressen=sorted(set(fremd)), reste=reste())
    print(json.dumps({"art": "browser", **r}, ensure_ascii=False))
    print("### Browser (Chromium)\n\n" + "\n".join(f"- {k}: {ziel(k, r[k])}" for k in ZIELE) + f"\n- Antwort {r['antwort']}, Fehler in der Konsole {len(fehler)}, Aufrufe fremder Adressen {len(set(fremd))}, Reste {json.dumps(r['reste'], ensure_ascii=False)}")
    ok = r["antwort"] == "richtig" and not fehler and not fremd and not r["dateien_nach_neuem_gespraech"] and r["breite_mobil"] <= 375 and not maengel({}, {"http": 200, "lief": True}, r["reste"])
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("befehl", choices=["last", "browser"])
    ap.add_argument("--sitzungen", default="1,2,3,4")
    ap.add_argument("--bilder", type=Path, default=live.HOME / "bilder")
    a = ap.parse_args(argv)
    url, modell_url = (f"http://127.0.0.1:{live.CFG['ports'][k]}" for k in ("dienst", "modell"))
    return last(url, modell_url, [int(x) for x in a.sitzungen.split(",")]) if a.befehl == "last" else browser(url, a.bilder)


if __name__ == "__main__":
    raise SystemExit(main())
