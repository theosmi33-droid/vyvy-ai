"""Abnahme der echten Browseroberfläche des Cloud-Labors: ein Handy-Browser (iPhone-Größe, Chromium) bedient die Oberfläche wie die Person es tut: Fragen eintippen, Dateien anhängen, Modell wechseln, neues Gespräch.

Aufgezeichnet wird, was die Oberfläche tatsächlich anzeigt (Antworttexte, Messwerte, Bildschirmfotos). Der Lauf ist nur dann eine Modellabnahme, wenn der Server hinter der Oberfläche das echte Modell ist; das Ergebnis
nennt deshalb die Verbindung (Backend, Profil, Prüfsumme, Commit) so, wie die Oberfläche sie selbst anzeigt.

    python tools/lab_browser_probe.py URL OUT_DIR   (Server und Modell laufen bereits; nur zum Entwickeln gegen einen laufenden Server)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path


def wait_answer(page, before: int, timeout: float = 420.0) -> str:
    """Wait until a new assistant bubble exists, no longer says that it is loading or working, and its text has been stable for three seconds."""
    end, last, stable = time.monotonic() + timeout, "", 0.0
    while time.monotonic() < end:
        bots = page.locator('[data-testid="bot"]')
        n = bots.count()
        text = bots.nth(n - 1).inner_text() if n > before else ""
        if text and "arbeitet" not in text:
            if text == last:
                stable += 0.5
                if stable >= 3.0:
                    return text
            else:
                last, stable = text, 0.0
        else:
            last, stable = text, 0.0
        time.sleep(0.5)
    return "ZEITÜBERSCHREITUNG: " + last


def ask(page, text: str, files: list[str] | None = None) -> str:
    before = page.locator('[data-testid="bot"]').count()
    if files:
        page.set_input_files('input[type="file"]', files)
        time.sleep(1.0)
    box = page.get_by_placeholder("Nachricht schreiben").first
    box.fill(text)
    box.press("Enter")
    return wait_answer(page, before)


def drive(url: str, out: Path, files_dir: Path | None = None, professional: bool = False) -> dict:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    rep: dict = {"url_gepruft": url, "schritte": []}

    def step(name: str, **kw):
        rep["schritte"].append({"schritt": name, **kw})

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(**p.devices["iPhone 13"])
        page = ctx.new_page()
        page.goto(url, wait_until="networkidle", timeout=60000)
        page.get_by_placeholder("Nachricht schreiben").first.wait_for(timeout=60000)
        page.screenshot(path=str(out / "01-start.png"))
        rep["status_angezeigt"] = page.locator("body").inner_text()[:900]
        for k, q in enumerate(["Was habe ich morgen im Kalender?", "Woher hast du die Info?", "Welches Datum haben wir?", "Wie ist das Wetter?"], 1):
            t0 = time.monotonic()
            step("persönlich: " + q, antwort=ask(page, q), sekunden=round(time.monotonic() - t0, 1))
        page.screenshot(path=str(out / "02-vier-fragen.png"))
        if files_dir is not None:
            fs = sorted(str(f) for f in files_dir.iterdir())
            page.get_by_role("button", name="Einstellungen").first.click()
            time.sleep(0.8)
            page.get_by_role("checkbox", name="Demodaten").first.check()
            time.sleep(1.5)
            for q, names in [("Wie hoch ist die Summe der Preise in den Angeboten?", ["angebote.xlsx"]), ("Wie hoch ist die Monatsmiete im Mietvertrag?", ["vertrag.pdf"]), ("Und die Kaution?", []),
                             ("Wie hoch ist der Bruttobetrag der Rechnung RE-2026-4711?", ["rechnung.png"]), ("Wie lang ist die Lieferfrist im gescannten Brief?", ["scan.pdf"])]:
                t0 = time.monotonic()
                step("Datei: " + q, dateien=names, antwort=ask(page, q, [f for f in fs if Path(f).name in names] or None), sekunden=round(time.monotonic() - t0, 1))
            page.screenshot(path=str(out / "03-dateien.png"))
        page.get_by_role("button", name="Einstellungen").first.click()
        time.sleep(0.8)
        page.get_by_text("Neues Gespräch").first.click()
        time.sleep(1.0)
        step("neues Gespräch: Folgefrage ohne Vorgänger", antwort=ask(page, "Und die Kaution?"))
        page.get_by_role("button", name="Einstellungen").first.click()
        time.sleep(0.8)
        page.get_by_text("Messwerte").first.click()
        time.sleep(0.5)
        rep["messwerte_angezeigt"] = page.locator("body").inner_text()[-1500:]
        page.screenshot(path=str(out / "04-messwerte.png"))
        if professional:
            page.get_by_role("button", name="Einstellungen").first.click()
            time.sleep(0.8)
            page.get_by_label("Modell").first.click()
            page.get_by_text("Professional").first.click()
            step("Modellwechsel Professional", antwort=ask(page, "Welches Datum haben wir?"))
            page.screenshot(path=str(out / "05-professional.png"))
        ctx.close()
        b.close()
    (out / "browser-probe.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


if __name__ == "__main__":
    print(json.dumps(drive(sys.argv[1], Path(sys.argv[2])), ensure_ascii=False, indent=1)[:4000])
