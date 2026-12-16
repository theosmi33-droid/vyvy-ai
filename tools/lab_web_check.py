"""Visuelle Abnahme der Weboberfläche (tools/lab_web): sieben Breiten, hell und dunkel, kurze und lange Unterhaltung mit Tabelle, geöffnete Bibliothek und Einstellungen.

Automatisch geprüft: kein seitlicher Überlauf, nichts außerhalb des Bildschirms, jede Schaltfläche mit zugänglichem Namen, Trefferflächen mindestens 44 × 44 (darunter ist ein Fehler; auch im Einstellungsdialog), kein Sprung des Eingabefelds nach
der ersten Nachricht, Antwort und Eingabe sichtbar. Schmale Breiten in WebKit mit iPhone-Eigenschaften (Touch, Mobil), breite in Chromium. WebKit-Emulation ist keine Abnahme auf einem echten iPhone.

    python tools/lab_web_check.py URL OUT_DIR      (gegen eine laufende Seite; mit --stub startet sie eine Entwicklungsseite mit Platzhaltermodell)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

WIDTHS = [320, 375, 390, 430, 768, 1280, 1440]
LONG = ("Bitte stelle drei Angebote als Tabelle gegenüber und erkläre die Unterschiede ausführlich.")

CHECK_JS = """() => {
  const W = innerWidth, H = innerHeight, out = {overflow: document.documentElement.scrollWidth - W, offscreen: [], unnamed: [], small: []};
  for (const e of document.querySelectorAll('button, input, textarea, [role=switch], a')) {
    const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
    if (r.width === 0 || r.height === 0 || cs.visibility === 'hidden' || e.closest('[hidden]') || e.closest('dialog:not([open])')) continue;
    const name = (e.getAttribute('aria-label') || e.textContent || e.getAttribute('placeholder') || e.title || '').trim();
    if (!name && e.type !== 'file') out.unnamed.push(e.outerHTML.slice(0, 80));
    if (r.right > W + 1 || r.left < -1) out.offscreen.push((e.getAttribute('aria-label') || e.textContent || e.tagName).trim().slice(0, 40));
    if ((r.width < 43.5 || r.height < 43.5) && !e.closest('.answer') && e.tagName !== 'A' && e.tagName !== 'INPUT' && e.tagName !== 'TEXTAREA') out.small.push(`${(e.getAttribute('aria-label') || e.textContent).trim().slice(0, 28)} ${Math.round(r.width)}x${Math.round(r.height)}`);
  }
  const c = document.querySelector('#composer').getBoundingClientRect(); out.composer = [Math.round(c.top), Math.round(c.bottom), H];
  return out;
}"""


def stub_server(port: int):
    """A development page with a stand-in model (never shown to a person): answers a table for the long question, a sentence otherwise."""
    import http.server
    import threading

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cloud_lab as L
    import lab_web

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _j(self, doc):
            b = json.dumps(doc).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._j([{"id": 0}] if self.path == "/slots" else {"status": "ok"})

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if "/slots/" in self.path:
                return self._j({})
            last = req["messages"][-1]["content"] if req.get("messages") else ""
            text = ("| Angebot | Preis netto | Lieferzeit |\n|---|---|---|\n| A | 1.200 € | 2 Wochen |\n| B | 980 € | 4 Wochen |\n| C | 1.050 € | 1 Woche |\n\n" + "B ist am günstigsten, C am schnellsten. " * 6
                    if "Tabelle" in last else "Skonto ist ein Preisnachlass bei schneller Zahlung.")
            sch = json.dumps(req.get("response_format") or {})
            c = json.dumps({"aktion": "antwort", "args": [], "weitere": [], "art": "wissen", "text": text}) if "aktion" in sch else (json.dumps({"tool": "none"}) if "response_format" in req else text)
            self._j({"choices": [{"message": {"content": c}, "finish_reason": "stop"}], "usage": {"completion_tokens": 6, "prompt_tokens": 30}})

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    lab = L.Lab(url, url, meta={"profil": "ENTWICKLUNG"})
    server, _ = lab_web.launch(lab, port, block=False)
    return server


def ask(pg, text: str, timeout: float = 90) -> None:
    pg.fill("#input", text)
    pg.click("#send")
    end = time.time() + timeout
    while time.time() < end:
        if pg.evaluate("() => !document.querySelector('.working') && document.querySelectorAll('.msg').length > 0 && !document.querySelector('#send').innerHTML.includes('i-stop')"):
            return
        time.sleep(0.3)


def run(url: str, out: Path) -> dict:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    rep: dict = {"url": url, "ergebnisse": [], "hinweis": "WebKit- und Chromium-Emulation, kein physisches iPhone"}
    with sync_playwright() as p:
        for theme in ("light", "dark"):
            for w in WIDTHS:
                mobile = w <= 430
                b = (p.webkit if mobile else p.chromium).launch()
                ctx = b.new_context(viewport={"width": w, "height": 844 if mobile else 900}, is_mobile=mobile and True, has_touch=mobile, device_scale_factor=2 if mobile else 1, color_scheme=theme)
                pg = ctx.new_page()
                pg.goto(url, wait_until="networkidle")
                pg.wait_for_selector("#input")
                time.sleep(0.4)
                r = {"breite": w, "modus": theme, "browser": "webkit" if mobile else "chromium"}
                r["start"] = pg.evaluate(CHECK_JS)
                pg.screenshot(path=str(out / f"{theme}-{w}-1-start.png"))
                before = r["start"]["composer"]
                ask(pg, "Erkläre mir kurz, was Skonto ist.")
                r["kurz"] = pg.evaluate(CHECK_JS)
                r["sprung_eingabe_px"] = abs(r["kurz"]["composer"][1] - before[1])
                ask(pg, LONG)
                r["lang"] = pg.evaluate(CHECK_JS)
                r["tabelle_sichtbar"] = pg.evaluate("() => !!document.querySelector('.answer table')")
                pg.screenshot(path=str(out / f"{theme}-{w}-2-gespraech.png"))
                pg.click("#lib-btn") if mobile or w < 900 else None
                time.sleep(0.4)
                r["bibliothek"] = pg.evaluate(CHECK_JS)
                pg.screenshot(path=str(out / f"{theme}-{w}-3-bibliothek.png"))
                if mobile or w < 900:
                    pg.click("#lib-close")
                    time.sleep(0.3)
                pg.click("#more-btn")
                pg.click("#open-settings")
                time.sleep(0.4)
                r["einstellungen_offen"] = pg.evaluate("() => document.querySelector('#settings').open")
                r["einstellungen"] = pg.evaluate(CHECK_JS)
                pg.screenshot(path=str(out / f"{theme}-{w}-4-einstellungen.png"))
                ctx.close()
                b.close()
                ok = all(r[k]["overflow"] <= 0 and not r[k]["offscreen"] and not r[k]["unnamed"] and not r[k]["small"] for k in ("start", "kurz", "lang", "bibliothek", "einstellungen")) and r["tabelle_sichtbar"] and r["einstellungen_offen"] and r["sprung_eingabe_px"] <= 2
                r["bestanden"] = ok
                rep["ergebnisse"].append(r)
                print(f"{theme:5} {w:5} {'ok' if ok else 'FEHLER'}  Überlauf {r['lang']['overflow']}  außerhalb {r['lang']['offscreen'][:3]}  ohne Namen {len(r['lang']['unnamed'])}  Sprung {r['sprung_eingabe_px']} px  klein {[x for k in ('start', 'lang', 'bibliothek', 'einstellungen') for x in r[k]['small']][:4]}")
    rep["bestanden"] = all(x["bestanden"] for x in rep["ergebnisse"])
    (out / "web-check.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


if __name__ == "__main__":
    if "--stub" in sys.argv:
        stub_server(7866)
        url = "http://127.0.0.1:7866"
    else:
        url = sys.argv[1]
    rep = run(url, Path(sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else "/tmp/vy/web-check"))
    print("BESTANDEN" if rep["bestanden"] else "NICHT BESTANDEN")
